import os
import uuid
import edge_tts
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse
from dotenv import load_dotenv
from google import genai
from supabase import create_client, Client
from duckduckgo_search import DDGS
from langdetect import detect

load_dotenv()

app = FastAPI(title="Unified AI - Week 1 & 2 (Voice + Memory + User Identity)")

gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

os.makedirs("audio_files", exist_ok=True)

# Bhasha ke hisaab se Edge-TTS ki natural aawazein
VOICE_MAP = {
    "hi": "hi-IN-SwaraNeural",      # Hindi
    "en": "en-IN-NeerjaNeural",     # Indian English
    "ur": "ur-PK-UzmaNeural",       # Urdu
    "mr": "mr-IN-AarohiNeural",     # Marathi
    "bn": "bn-IN-TanishaaNeural",   # Bengali
    "es": "es-ES-ElviraNeural",     # Spanish
}

def web_search(query: str) -> str:
    results = DDGS().text(query, max_results=3)
    return "\n".join([f"- {r['title']}: {r['body']}" for r in results])

def get_user_profile(user_id: str) -> str:
    """Supabase se user ki pehchan aur profile nikalna"""
    res = supabase.table("user_profiles").select("*").eq("user_id", user_id).execute()
    if res.data:
        user = res.data[0]
        return f"User Name: {user.get('name', 'Unknown')}, Details: {user.get('details', 'None')}"
    return "Naya User (Abhi naam ya details pata nahi hain)"

def update_user_profile(user_id: str, conversation: str):
    """Agar user ne apna naam ya koi khas baat batayi hai toh use save karna"""
    prompt = f"""
    Is baat-cheet se dekho kya user ne apna naam, shehar, ya koi pasand batayi hai?
    Agar haan, toh sirf short summary likho (jaise: Naam: Rahul, Shehar: Bhopal). Agar kuch naya nahi bataya toh sirf 'NONE' likho.
    Baat-cheet: {conversation}
    """
    res = gemini_client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
    info = res.text.strip()
    if info != "NONE":
        existing = supabase.table("user_profiles").select("*").eq("user_id", user_id).execute()
        if existing.data:
            old_details = existing.data[0].get("details", "")
            supabase.table("user_profiles").update({"details": f"{old_details} | {info}"}).eq("user_id", user_id).execute()
        else:
            supabase.table("user_profiles").insert({"user_id": user_id, "details": info}).execute()

async def text_to_speech(text: str) -> str:
    """Jawab ki bhasha pehchan kar usme MP3 audio banana"""
    try:
        lang = detect(text)
    except:
        lang = "hi"
    
    voice = VOICE_MAP.get(lang, "hi-IN-SwaraNeural")
    filename = f"audio_files/{uuid.uuid4()}.mp3"
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(filename)
    return filename

@app.post("/interact")
async def unified_interact(
    user_id: str = Form(...),
    message: str = Form(None),
    use_search: bool = Form(False),
    audio: UploadFile = File(None)
):
    # 1. User ki pehchan aur purani baatein (Memory) load karna
    user_identity = get_user_profile(user_id)
    past_chats = (
        supabase.table("chat_memory")
        .select("role, content")
        .eq("user_id", user_id)
        .order("id", desc=True)
        .limit(6)
        .execute()
    )
    history = "\n".join([f"{m['role']}: {m['content']}" for m in reversed(past_chats.data)])

    # 2. Input prepare karna (Text ya Voice Audio)
    contents = []
    user_text_for_db = message or "[Voice Message]"

    if audio:
        temp_audio_path = f"audio_files/in_{uuid.uuid4()}.wav"
        with open(temp_audio_path, "wb") as f:
            f.write(await audio.read())
        uploaded_audio = gemini_client.files.upload(file=temp_audio_path)
        contents.append(uploaded_audio)
        os.remove(temp_audio_path)

    # 3. Web Search (agar text message hai aur search on hai)
    search_context = ""
    if use_search and message:
        search_context = f"\nInternet Search Results:\n{web_search(message)}\n"

    # 4. Master Prompt (Identity + Memory + Multilingual Instruction)
    system_prompt = f"""
    Tum ek smart, friendly aur multilingual AI assistant ho.
    - User ki Pehchan: {user_identity}
    - Agar user naya hai toh pyaar se uska naam pooch sakte ho. Agar pehle se jaante ho toh uske naam se baat karo.
    - User jis bhasha mein (Hindi, English, Hinglish, Marathi, Urdu, etc.) baat kare, bilkul usi bhasha mein jawab do.
    
    Purani Baatein:
    {history}
    {search_context}
    User ka naya message: {message if message else 'Audio sun kar jawab do'}
    """
    contents.append(system_prompt)

    # 5. Gemini se jawab lena
    response = gemini_client.models.generate_content(
        model="gemini-2.5-flash",
        contents=contents,
    )
    ai_reply = response.text

    # 6. Memory aur User Profile update karna
    supabase.table("chat_memory").insert([
        {"user_id": user_id, "role": "User", "content": user_text_for_db},
        {"user_id": user_id, "role": "AI", "content": ai_reply}
    ]).execute()
    
    update_user_profile(user_id, f"User: {user_text_for_db} | AI: {ai_reply}")

    # 7. Jawab ko Voice (MP3) mein badalna
    audio_file_path = await text_to_speech(ai_reply)

    return {
        "user_identity": user_identity,
        "reply_text": ai_reply,
        "audio_url": f"/get-audio/{os.path.basename(audio_file_path)}"
    }

@app.get("/get-audio/{filename}")
async def get_audio(filename: str):
    """Frontend par audio play karne ke liye endpoint"""
    return FileResponse(f"audio_files/{filename}", media_type="audio/mpeg")
