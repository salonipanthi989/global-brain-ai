import os
import uuid
import edge_tts
import speech_recognition as sr
from pydub import AudioSegment
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse
from dotenv import load_dotenv
from google import genai
from supabase import create_client, Client
from duckduckgo_search import DDGS
from langdetect import detect

load_dotenv()

app = FastAPI(title="Unified AI - Exact Week 1 & 2")

gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

os.makedirs("audio_files", exist_ok=True)

VOICE_MAP = {
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
    "ur": "ur-PK-UzmaNeural",
    "mr": "mr-IN-AarohiNeural",
    "bn": "bn-IN-TanishaaNeural",
}

def speech_to_text(audio_path: str) -> str:
    """1. Audio ko pehle Text mein badalna (Speech-to-Text)"""
    wav_path = audio_path + ".wav"
    AudioSegment.from_file(audio_path).export(wav_path, format="wav")
    
    recognizer = sr.Recognizer()
    with sr.AudioFile(wav_path) as source:
        audio_data = recognizer.record(source)
        try:
            # Hindi aur English dono samajhne ke liye hi-IN
            text = recognizer.recognize_google(audio_data, language="hi-IN")
        except Exception:
            text = ""
    
    if os.path.exists(wav_path):
        os.remove(wav_path)
    return text

def web_search(query: str) -> str:
    """2. Internet Search"""
    results = DDGS().text(query, max_results=3)
    return "\n".join([f"- {r['title']}: {r['body']}" for r in results])

def get_or_create_user(user_email_or_id: str) -> str:
    """3. User ko pehchanne aur uski purani profile nikalne ke liye"""
    res = supabase.table("user_profiles").select("*").eq("user_id", user_email_or_id).execute()
    if res.data:
        user = res.data[0]
        return f"Pehchana hua User -> Naam: {user.get('name', 'Pata nahi')}, Jaankari: {user.get('details', 'Kuch nahi')}"
    else:
        supabase.table("user_profiles").insert({"user_id": user_email_or_id, "name": "Naya Dost", "details": ""}).execute()
        return "Bilkul Naya User (Pehli baar aaya hai, iska naam pooch kar save karo)"

def update_user_identity(user_id: str, user_text: str):
    """Agar user apna naam ya koi khas baat bataye toh profile update karna"""
    check_prompt = f"""
    User ne kaha: "{user_text}"
    Kya ismein user ka naam ya koi personal jaankari (shehar, kaam, pasand) hai? 
    Agar naam hai toh format do: NAME: <naam> | INFO: <baaki jaankari>
    Agar sirf jaankari hai toh: INFO: <jaankari>
    Agar kuch nahi hai toh sirf likho: NONE
    """
    res = gemini_client.models.generate_content(model="gemini-2.5-flash-lite", contents=check_prompt).text.strip()
    if res != "NONE":
        existing = supabase.table("user_profiles").select("*").eq("user_id", user_id).execute().data[0]
        updates = {}
        if "NAME:" in res:
            name_part = res.split("NAME:")[1].split("|")[0].strip()
            updates["name"] = name_part
        if "INFO:" in res:
            info_part = res.split("INFO:")[1].strip()
            old_info = existing.get("details", "")
            updates["details"] = f"{old_info}, {info_part}".strip(", ")
        if updates:
            supabase.table("user_profiles").update(updates).eq("user_id", user_id).execute()

async def text_to_speech(text: str) -> str:
    """4. Jawab ko usi bhasha ki aawaz mein badalna (Edge-TTS)"""
    try:
        lang = detect(text)
    except Exception:
        lang = "hi"
    voice = VOICE_MAP.get(lang, "hi-IN-SwaraNeural")
    filename = f"audio_files/{uuid.uuid4()}.mp3"
    await edge_tts.Communicate(text, voice).save(filename)
    return filename

@app.post("/chat")
async def chat_endpoint(
    user_id: str = Form(...),
    message: str = Form(None),
    use_search: bool = Form(False),
    audio: UploadFile = File(None)
):
    try:
        # Step 1: Agar audio aaya hai (aur khali file nahi hai) toh Speech-to-Text chalayein
        if audio and audio.filename:
            temp_path = f"audio_files/temp_{uuid.uuid4()}"
            with open(temp_path, "wb") as f:
                f.write(await audio.read())
            user_text = speech_to_text(temp_path)
            os.remove(temp_path)
            if not user_text:
                return {"error": "Aawaz saaf sunai nahi di, kripya dobara bolein."}
        else:
            user_text = message

        if not user_text:
            return {"error": "Kripya koi message likhein ya audio bhejein."}

        # Step 2: User ko pehchanein aur purani memory nikalen
        user_identity = get_or_create_user(user_id)
        past_chats = (
            supabase.table("chat_memory")
            .select("role, content")
            .eq("user_id", user_id)
            .order("id", desc=True)
            .limit(6)
            .execute()
        )
        history = "\n".join([f"{m['role']}: {m['content']}" for m in reversed(past_chats.data)])

        # Step 3: Web Search
        search_data = f"\nInternet Search Results:\n{web_search(user_text)}\n" if use_search else ""

        # Step 4: Gemini Brain
        prompt = f"""
        Tum ek personal AI assistant ho.
        User Pehchan: {user_identity}
        Purani Baatein:
        {history}
        {search_data}
        User ne kaha: {user_text}
        
        Nirdesh: User jis bhasha mein baat kare usi mein jawab do. Agar user pehli baar aaya hai toh uska naam zaroor poochho.
        """
        ai_reply = gemini_client.models.generate_content(model="gemini-2.5-flash-lite", contents=prompt).text

        # Step 5: Memory aur User Pehchan update karna
        supabase.table("chat_memory").insert([
            {"user_id": user_id, "role": "User", "content": user_text},
            {"user_id": user_id, "role": "AI", "content": ai_reply}
        ]).execute()
        update_user_identity(user_id, user_text)

        # Step 6: Edge-TTS se Audio banana
        audio_path = await text_to_speech(ai_reply)

        return {
            "recognized_speech": user_text,
            "user_identity": user_identity,
            "reply_text": ai_reply,
            "audio_url": f"/audio/{os.path.basename(audio_path)}"
        }
    except Exception as e:
        return {"error_details": str(e)}
@app.get("/")
def home():
    return {"status": "Global Brain AI Live Hai! Test karne ke liye /docs par jayein."}
@app.get("/audio/{filename}")
async def get_audio(filename: str):
    return FileResponse(f"audio_files/{filename}", media_type="audio/mpeg")

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 10000))
    uvicorn.run(app, host="0.0.0.0", port=port)
