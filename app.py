import os
import uuid
import json
import asyncio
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

app = FastAPI(title="Global Human-Brain AI - Ultra Fast")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

os.makedirs("audio_files", exist_ok=True)

# सबसे तेज़ और सबसे ज़्यादा काम करने वाले मॉडल सबसे पहले
MODELS_PRIORITY = [
    "gemini-3.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-3.8-flash",
    "gemini-helium"
]

VOICE_MAP = {
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
    "ur": "ur-PK-UzmaNeural",
    "mr": "mr-IN-AarohiNeural",
    "bn": "bn-IN-TanishaaNeural",
}

def _call_gemini_sync(model_name: str, contents, is_json: bool):
    config = {"response_mime_type": "application/json"} if is_json else {}
    res = gemini_client.models.generate_content(
        model=model_name,
        contents=contents,
        config=config
    )
    return res.text if res and res.text else None

async def generate_super_fast(contents, is_json: bool = False) -> str:
    """हर मॉडल को अधिकतम 6 सेकंड देता है—अगर अटका तो तुरंत अगले मॉडल पर जाता है"""
    for model_name in MODELS_PRIORITY:
        try:
            text = await asyncio.wait_for(
                asyncio.to_thread(_call_gemini_sync, model_name, contents, is_json),
                timeout=6.0
            )
            if text:
                return text
        except Exception as e:
            print(f"[Fast-Skip] {model_name} skipped: {e}")
            continue

    fallback = "Namaste! Main aapki baat sun raha hoon, bataiye main aapki kya madad kar sakta hoon?"
    if is_json:
        return json.dumps({"reply": fallback, "name": "NONE", "info": "NONE", "task": "NONE", "due_time": "Jaldi"})
    return fallback

def _web_search_sync(query: str) -> str:
    try:
        with DDGS(timeout=3) as ddgs:
            results = list(ddgs.text(query, max_results=2))
        if not results:
            return "No results."
        return "\n".join([f"- {r['title']}: {r['body']}" for r in results])
    except Exception:
        return "Web search skipped."

def _get_user_and_history_sync(user_id: str):
    identity = "Dost"
    history = "Koi purani baat nahi."
    try:
        u_res = supabase.table("user_profiles").select("*").eq("user_id", user_id).execute()
        if u_res.data:
            u = u_res.data[0]
            identity = f"Naam: {u.get('name', 'Dost')}, Jaankari: {u.get('details', '')}"
        else:
            supabase.table("user_profiles").insert({"user_id": user_id, "name": "Dost", "details": ""}).execute()
    except Exception:
        pass

    try:
        h_res = supabase.table("chat_history").select("role, message").eq("user_id", user_id).order("created_at", desc=True).limit(6).execute()
        if h_res.data:
            history = "\n".join([f"{m['role']}: {m['message']}" for m in h_res.data[::-1]])
    except Exception:
        pass

    return identity, history

def _save_all_db_sync(user_id: str, user_text: str, reply_text: str, ai_data: dict):
    """यह बैकग्राउंड में सेव होगा ताकि यूजर को रिप्लाई के लिए इंतज़ार न करना पड़े"""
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

        supabase.table("chat_history").insert([
            {"user_id": user_id, "role": "user", "message": user_text},
            {"user_id": user_id, "role": "assistant", "message": reply_text}
        ]).execute()
    except Exception as e:
        print(f"Background DB save error: {e}")

async def text_to_speech(text: str) -> Optional[str]:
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
    return {"status": "Ultra-Fast Brain Active!"}

@app.get("/audio/{filename}")
async def get_audio(filename: str):
    file_path = f"audio_files/{filename}"
    if os.path.exists(file_path):
        return FileResponse(file_path, media_type="audio/mpeg")
    return {"error": "Audio not found"}

@app.get("/checkin/{user_id}")
async def proactive_checkin(user_id: str):
    try:
        identity, _ = await asyncio.to_thread(_get_user_and_history_sync, user_id)
        rems_res = await asyncio.to_thread(
            lambda: supabase.table("reminders").select("*").eq("user_id", user_id).eq("is_done", False).execute().data
        )
        rem_text = ", ".join([f"{r['task']} ({r['due_time']})" for r in rems_res]) if rems_res else "Koi pending reminder nahi"

        prompt = f"Tum caring personal AI ho. Profile: {identity}. Reminders: {rem_text}. User ko unke naam se 2 line mein friendly welcome do aur reminder ho toh yaad dilao."
        greeting = await generate_super_fast(prompt, is_json=False)
        
        audio_url = None
        try:
            audio_file = await asyncio.wait_for(text_to_speech(greeting), timeout=4.0)
            audio_url = f"/{audio_file}"
        except Exception:
            pass

        return {"greeting": greeting, "reminders": rems_res or [], "audio_url": audio_url}
    except Exception:
        return {"greeting": "Namaste! Bataiye aaj main aapki kya madad kar sakta hoon?", "reminders": []}

@app.post("/chat")
async def unified_brain_chat(
    user_id: str = Form(...),
    message: Optional[str] = Form(None),
    use_search: bool = Form(False),
    audio: Optional[UploadFile] = File(None),
    image: Optional[UploadFile] = File(None)
):
    try:
        if not message and not image:
            return {"reply": "Kripya kuch likhein ya photo bhejein."}

        user_text = message or "Is photo ko dekho aur batao ismein kya hai."

        # 1. Database aur Web Search ko PARALLEL (ek saath) chalayein (max 3.5 sec)
        db_task = asyncio.to_thread(_get_user_and_history_sync, user_id)
        search_task = asyncio.to_thread(_web_search_sync, user_text) if use_search else asyncio.sleep(0, result="Off")

        (identity, history), search_context = await asyncio.wait_for(
            asyncio.gather(db_task, search_task),
            timeout=4.0
        )

        # 2. AI Prompt
        system_prompt = f"""
        Tum 'Global Human-Brain AI' ho—insaanon jaisa samajhdar aur caring personal AI.
        Profile: {identity}
        History: {history}
        Web Info: {search_context}
        User: "{user_text}"

        Sirf JSON mein jawab do:
        {{
            "reply": "Natural helpful jawab (Hinglish/Hindi/English jisme user ne baat ki ho)",
            "name": "Naya naam bataya ho toh likho warna NONE",
            "info": "Koi nayi personal jaankari batayi ho toh likho warna NONE",
            "task": "Koi reminder/kaam kaha ho toh likho warna NONE",
            "due_time": "Samay ya 'Jaldi'"
        }}
        """

        contents = [system_prompt]
        if image:
            img_bytes = await image.read()
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type=image.content_type))

        # 3. Super-fast AI Response
        raw_json = await generate_super_fast(contents, is_json=True)
        try:
            ai_data = json.loads(raw_json)
        except Exception:
            ai_data = {"reply": raw_json, "name": "NONE", "info": "NONE", "task": "NONE", "due_time": "Jaldi"}

        reply_text = ai_data.get("reply", "Main samajh gaya, bataiye aage kya karna hai?")

        # 4. Database mein save karne ka kaam BACKGROUND mein chhod dein (0 sec wait!)
        asyncio.create_task(asyncio.to_thread(_save_all_db_sync, user_id, user_text, reply_text, ai_data))

        # 5. Voice TTS (max 3.5 second wait, warna bina audio ke turant text bhej dega)
        audio_url = None
        try:
            audio_file = await asyncio.wait_for(text_to_speech(reply_text), timeout=3.5)
            audio_url = f"/{audio_file}"
        except Exception:
            pass

        return {
            "user_text": user_text,
            "reply": reply_text,
            "audio_url": audio_url
        }

    except Exception as e:
        print(f"Chat Error: {e}")
        return {"reply": "Main aapki baat sun raha hoon! Ek chhota sa network delay aaya tha, kripya dobara bhejein."}

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    if os.path.exists("index.html"):
        with open("index.html", "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Global Human-Brain AI is Live!</h1>"

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("app:app", host="0.0.0.0", port=port)
