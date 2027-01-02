import os
import uuid
import json
import time
import edge_tts
import speech_recognition as sr
from typing import Optional
from pydub import AudioSegment
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from google import genai
from google.genai import types
from supabase import create_client, Client
from duckduckgo_search import DDGS
from langdetect import detect

load_dotenv()

app = FastAPI(title="Global Human-Brain AI - Production Ready")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

os.makedirs("audio_files", exist_ok=True)

# 1. Zero-Error Multi-Model Fallback List (कभी Busy या Error नहीं देगा)
MODELS_PRIORITY = [
    "gemini-3.8-flash",       # सबसे स्मार्ट और Vision/JSON के लिए बेस्ट
    "gemini-3.5-flash-lite",  # अल्ट्रा-फास्ट और हाई-कैपेसिटी बैकअप
    "gemini-helium"           # पावरफुल जनरल इंटेलिजेंस बैकअप
]

VOICE_MAP = {
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
    "ur": "ur-PK-UzmaNeural",
    "mr": "mr-IN-AarohiNeural",
    "bn": "bn-IN-TanishaaNeural",
}

def generate_safe_response(contents, is_json: bool = False) -> str:
    """अगर एक मॉडल बिज़ी हो या एरर दे, तो तुरंत अगले मॉडल पर स्विच करता है"""
    config = {"response_mime_type": "application/json"} if is_json else {}
    
    for model_name in MODELS_PRIORITY:
        try:
            response = gemini_client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config
            )
            if response and response.text:
                return response.text
        except Exception as e:
            print(f"[Failover] {model_name} busy/failed: {e}")
            time.sleep(0.4)
            continue

    if is_json:
        return json.dumps({
            "reply": "Network thoda slow tha, par main aapki baat sun raha hoon! Bataiye main aapki kya madad kar sakta hoon?",
            "name": "NONE",
            "info": "NONE",
            "task": "NONE",
            "due_time": "Jaldi"
        })
    return "Namaste! Main aapki madad ke liye taiyar hoon, bataiye kya kaam hai?"

def speech_to_text(audio_path: str) -> str:
    wav_path = audio_path + ".wav"
    try:
        AudioSegment.from_file(audio_path).export(wav_path, format="wav")
        recognizer = sr.Recognizer()
        with sr.AudioFile(wav_path) as source:
            audio_data = recognizer.record(source)
            text = recognizer.recognize_google(audio_data, language="hi-IN")
    except Exception:
        text = ""
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)
    return text

def web_search(query: str) -> str:
    try:
        results = DDGS().text(query, max_results=3)
        if not results:
            return "Koi taaza web result nahi mila."
        return "\n".join([f"- {r['title']}: {r['body']}" for r in results])
    except Exception:
        return "Web search abhi available nahi hai."

def get_or_create_user(user_id: str) -> str:
    try:
        res = supabase.table("user_profiles").select("*").eq("user_id", user_id).execute()
        if res.data:
            user = res.data[0]
            return f"Naam: {user.get('name', 'Dost')}, Jaankari: {user.get('details', 'Kuch nahi')}"
        supabase.table("user_profiles").insert({"user_id": user_id, "name": "Dost", "details": ""}).execute()
        return "Bilkul Naya User"
    except Exception:
        return "Dost"

def get_recent_history(user_id: str, limit: int = 8) -> str:
    try:
        res = supabase.table("chat_history").select("role, message").eq("user_id", user_id).order("created_at", desc=True).limit(limit).execute()
        if not res.data:
            return "Koi purani baat nahi hai."
        messages = res.data[::-1]
        return "\n".join([f"{m['role']}: {m['message']}" for m in messages])
    except Exception:
        return "Koi purani baat nahi hai."

def save_chat_message(user_id: str, role: str, message: str):
    try:
        supabase.table("chat_history").insert({
            "user_id": user_id,
            "role": role,
            "message": message
        }).execute()
    except Exception as e:
        print(f"History save error: {e}")

async def text_to_speech(text: str) -> str:
    try:
        lang = detect(text)
    except Exception:
        lang = "hi"
    voice = VOICE_MAP.get(lang, "hi-IN-SwaraNeural")
    filename = f"audio_files/{uuid.uuid4()}.mp3"
    await edge_tts.Communicate(text, voice).save(filename)
    return filename

# --- ROUTES ---

@app.get("/ping")
def keep_alive():
    """Render server ko sone se bachane ke liye"""
    return {"status": "Global Human-Brain AI is active 24x7!"}

@app.get("/audio/{filename}")
async def get_audio(filename: str):
    file_path = f"audio_files/{filename}"
    if os.path.exists(file_path):
        return FileResponse(file_path, media_type="audio/mpeg")
    return {"error": "Audio file not found"}

@app.get("/checkin/{user_id}")
async def proactive_checkin(user_id: str):
    """App khulte hi AI user ka haal-chaal aur pending reminders yaad dilayega"""
    try:
        identity = get_or_create_user(user_id)
        rems = supabase.table("reminders").select("*").eq("user_id", user_id).eq("is_done", False).execute().data
        rem_text = ", ".join([f"{r['task']} ({r['due_time']})" for r in rems]) if rems else "Koi pending reminder nahi hai"

        prompt = f"""
        Tum 'Global Human-Brain AI' ho—ek caring aur proactive personal AI. User ne abhi app khola hai.
        User Profile: {identity}
        Pending Reminders: {rem_text}
        
        User ko unke naam se chhota, friendly welcome message do (2-3 lines mein). Agar koi pending reminder hai toh pyaar se yaad dilao, warna unka haal-chaal poochho.
        """
        greeting = generate_safe_response(prompt)
        audio_path = await text_to_speech(greeting)
        
        return {
            "greeting": greeting,
            "reminders": rems,
            "audio_url": f"/{audio_path}"
        }
    except Exception as e:
        return {
            "greeting": "Namaste! Bataiye aaj main aapki kya madad kar sakta hoon?",
            "reminders": [],
            "error": str(e)
        }

@app.post("/chat")
async def unified_brain_chat(
    user_id: str = Form(...),
    message: Optional[str] = Form(None),
    use_search: bool = Form(False),
    audio: Optional[UploadFile] = File(None),
    image: Optional[UploadFile] = File(None)
):
    """Main All-in-One Brain: Text + Voice + Vision + Memory + Web Search"""
    try:
        # 1. Agar Mic se audio aaya hai toh text mein badlein
        if audio:
            temp_audio = f"audio_files/{uuid.uuid4()}_{audio.filename}"
            with open(temp_audio, "wb") as f:
                f.write(await audio.read())
            spoken = speech_to_text(temp_audio)
            if spoken:
                message = spoken
            if os.path.exists(temp_audio):
                os.remove(temp_audio)

        if not message and not image:
            return {"reply": "Kripya kuch likhein, bolein ya koi photo bhejein."}

        user_text = message or "Is photo ko dhyaan se dekho aur batao ismein kya hai."

        # 2. User Profile, Pichli Chat History aur Live Web Search ikattha karein
        identity = get_or_create_user(user_id)
        history = get_recent_history(user_id)
        search_context = web_search(user_text) if use_search else "Web search off hai."

        # 3. Ek hi AI call mein Jawab + Memory Extraction (2x Fast)
        system_prompt = f"""
        Tum 'Global Human-Brain AI' ho—ek बेहद समझदार, caring aur insaanon jaisa sochne wala personal AI.
        User Profile: {identity}
        Recent Conversation:
        {history}
        Live Web Search Info: {search_context}

        User ne abhi kaha: "{user_text}"

        Apna jawab sirf valid JSON format mein do:
        {{
            "reply": "User ko dene wala natural aur helpful jawab (Hinglish/Hindi/English jisme user ne baat ki ho)",
            "name": "Agar user ne naya naam bataya ho toh likho, warna NONE",
            "info": "Agar user ne apne baare mein koi nayi baat (shehar, kaam, pasand) batayi ho toh likho, warna NONE",
            "task": "Agar user ne koi reminder/kaam yaad rakhne ko kaha ho toh likho, warna NONE",
            "due_time": "Reminder ka samay ya 'Jaldi'"
        }}
        """

        contents = [system_prompt]

        # 4. Vision Support: Agar user ne photo bheji hai
        if image:
            img_bytes = await image.read()
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type=image.content_type))

        raw_json = generate_safe_response(contents, is_json=True)
        
        try:
            ai_data = json.loads(raw_json)
        except Exception:
            ai_data = {"reply": raw_json, "name": "NONE", "info": "NONE", "task": "NONE", "due_time": "Jaldi"}

        reply_text = ai_data.get("reply", "Main samajh gaya, bataiye aage kya karna hai?")

        # 5. Profile, Reminders aur Chat History Supabase mein update karein
        try:
            updates = {}
            if ai_data.get("name") and ai_data["name"] != "NONE":
                updates["name"] = ai_data["name"]
            if ai_data.get("info") and ai_data["info"] != "NONE":
                existing = supabase.table("user_profiles").select("details").eq("user_id", user_id).execute().data
                old_info = existing[0].get("details", "") if existing else ""
                updates["details"] = f"{old_info}, {ai_data['info']}".strip(", ")
            if updates:
                supabase.table("user_profiles").update(updates).eq("user_id", user_id).execute()

            if ai_data.get("task") and ai_data["task"] != "NONE":
                supabase.table("reminders").insert({
                    "user_id": user_id,
                    "task": ai_data["task"],
                    "due_time": ai_data.get("due_time", "Jaldi"),
                    "is_done": False
                }).execute()
        except Exception as db_err:
            print(f"DB Update Error: {db_err}")

        save_chat_message(user_id, "user", user_text)
        save_chat_message(user_id, "assistant", reply_text)

        # 6. Jawab ki Voice (MP3) banayein
        audio_file = await text_to_speech(reply_text)

        return {
            "user_text": user_text,
            "reply": reply_text,
            "audio_url": f"/{audio_file}"
        }
        # --- FRONTEND (HTML) और SERVER START ---

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    """आपका HTML पेज खोलने के लिए"""
    if os.path.exists("index.html"):
        with open("index.html", "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Global Human-Brain AI is Live!</h1>"

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("app:app", host="0.0.0.0", port=port)

    except Exception as e:
        print(f"Critical Chat Error: {e}")
        return {
            "reply": "Main aapki baat samajh raha hoon, ek chhota sa technical glitch aaya tha. Kripya dobara poochhein!"
        }
