import OS
import uuid
import edge_tts
import speech_recognition as sr
from pydub import AudioSegment
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from google import genai
from supabase import create_client, Client
from duckduckgo_search import DDGS
from langdetect import detect

load_dotenv()

app = FastAPI(title="Unified AI - Complete (Week 1 to 4)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

os.makedirs("audio_files", exist_ok=True)
MODEL_NAME = "gemini-3.5-flash-lite"

VOICE_MAP = {
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
    "ur": "ur-PK-UzmaNeural",
    "mr": "mr-IN-AarohiNeural",
    "bn": "bn-IN-TanishaaNeural",
}

def speech_to_text(audio_path: str) -> str:
    wav_path = audio_path + ".wav"
    AudioSegment.from_file(audio_path).export(wav_path, format="wav")
    recognizer = sr.Recognizer()
    with sr.AudioFile(wav_path) as source:
        audio_data = recognizer.record(source)
        try:
            text = recognizer.recognize_google(audio_data, language="hi-IN")
        except Exception:
            text = ""
    if os.path.exists(wav_path):
        os.remove(wav_path)
    return text

def web_search(query: str) -> str:
    try:
        results = DDGS().text(query, max_results=3)
        return "\n".join([f"- {r['title']}: {r['body']}" for r in results])
    except Exception:
        return "Web search abhi available nahi hai."

def get_or_create_user(user_id: str) -> str:
    res = supabase.table("user_profiles").select("*").eq("user_id", user_id).execute()
    if res.data:
        user = res.data[0]
        return f"Naam: {user.get('name', 'Dost')}, Jaankari: {user.get('details', 'Kuch nahi')}"
    supabase.table("user_profiles").insert({"user_id": user_id, "name": "Dost", "details": ""}).execute()
    return "Bilkul Naya User"

def extract_identity_and_reminders(user_id: str, user_text: str):
    """Baat-cheet se User Profile aur Reminders dono nikal kar save karna"""
    prompt = f"""
    User ne kaha: "{user_text}"
    Ismein se 2 cheezein check karo:
    1. Kya user ne apna naam ya koi personal jaankari (shehar, kaam, pasand) batayi hai?
    2. Kya user ne koi reminder, kaam, ya task yaad rakhne ko kaha hai?
    
    Exact is format mein jawab do (jo na ho wahan NONE likho):
    NAME: <naam ya NONE>
    INFO: <jaankari ya NONE>
    TASK: <kaam ka naam ya NONE>
    TIME: <samay/din ya 'Jaldi'>
    """
    res = gemini_client.models.generate_content(model=MODEL_NAME, contents=prompt).text
    lines = {line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip() for line in res.splitlines() if ":" in line}

    # Profile update
    updates = {}
    if lines.get("NAME") and lines["NAME"] != "NONE":
        updates["name"] = lines["NAME"]
    if lines.get("INFO") and lines["INFO"] != "NONE":
        existing = supabase.table("user_profiles").select("details").eq("user_id", user_id).execute().data[0]
        old_info = existing.get("details", "")
        updates["details"] = f"{old_info}, {lines['INFO']}".strip(", ")
    if updates:
        supabase.table("user_profiles").update(updates).eq("user_id", user_id).execute()

    # Reminder save
    if lines.get("TASK") and lines["TASK"] != "NONE":
        supabase.table("reminders").insert({
            "user_id": user_id,
            "task": lines["TASK"],
            "due_time": lines.get("TIME", "Jaldi")
        }).execute()

async def text_to_speech(text: str) -> str:
    try:
        lang = detect(text)
    except Exception:
        lang = "hi"
    voice = VOICE_MAP.get(lang, "hi-IN-SwaraNeural")
    filename = f"audio_files/{uuid.uuid4()}.mp3"
    await edge_tts.Communicate(text, voice).save(filename)
    return filename

@app.get("/checkin/{user_id}")
async def proactive_checkin(user_id: str):
    """Week 3: AI khud user ka haal-chaal aur pending reminders yaad dilayega"""
    try:
        identity = get_or_create_user(user_id)
        rems = supabase.table("reminders").select("*").eq("user_id", user_id).eq("is_done", False).execute().data
        rem_text = ", ".join([f"{r['task']} ({r['due_time']})" for r in rems]) if rems else "Koi pending reminder nahi hai"

        prompt = f"""
        Tum ek caring aur proactive personal AI ho. User ne abhi app khola hai.
        User Profile: {identity}
        Pending Reminders: {rem_text}
        
        User ko unke naam se chhota, friendly welcome message do (2-3 lines mein). Agar koi pending reminder hai toh pyaar se yaad dilao, warna unka haal-chaal poochho.
        """
        greeting = gemini_client.models.generate_content(model=MODEL_NAME, contents=prompt).text
        audio_path = await text_to_speech(greeting)
        return {
            "greeting": greeting,
            "reminders": rems,
            "audio_url": f"/audio/{os.path.basename(audio_path)}"
        }
    except Exception as e:
        return {"error_details": str(e)}

@app.post("/chat")
async def chat_endpoint(
    user_id: str = Form(...),
    message: str = Form(None),
    use_search: bool = Form(False),
    audio: UploadFile = File(None)
):
    try:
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
            return {"error": "Kripya koi message likhein ya bolein."}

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
        rems = supabase.table("reminders").select("task, due_time").eq("user_id", user_id).eq("is_done", False).execute().data

        search_data = f"\nInternet Search Results:\n{web_search(user_text)}\n" if use_search else ""

        prompt = f"""
        Tum ek smart, friendly aur proactive personal AI assistant ho.
        User Pehchan: {user_identity}
        User ke Active Reminders: {rems}
        Purani Baatein:
        {history}
        {search_data}
        User ne kaha: {user_text}
        
        Nirdesh: User jis bhasha mein baat kare usi mein jawab do. Agar user ne koi reminder lagane ko kaha hai toh confirm karo ki reminder save kar liya gaya hai.
        """
        ai_reply = gemini_client.models.generate_content(model=MODEL_NAME, contents=prompt).text

        supabase.table("chat_memory").insert([
            {"user_id": user_id, "role": "User", "content": user_text},
            {"user_id": user_id, "role": "AI", "content": ai_reply}
        ]).execute()
        extract_identity_and_reminders(user_id, user_text)

        audio_path = await text_to_speech(ai_reply)
        updated_rems = supabase.table("reminders").select("*").eq("user_id", user_id).eq("is_done", False).execute().data

        return {
            "recognized_speech": user_text,
            "user_identity": user_identity,
            "reply_text": ai_reply,
            "reminders": updated_rems,
            "audio_url": f"/audio/{os.path.basename(audio_path)}"
        }
    except Exception as e:
        return {"error_details": str(e)}

@app.get("/audio/{filename}")
async def get_audio(filename: str):
    return FileResponse(f"audio_files/{filename}", media_type="audio/mpeg")

@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    """Week 4: Complete Dual-Panel Frontend UI (Chat + Voice + Reminders)"""
    return """
    <!DOCTYPE html>
    <html lang="hi">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Global Brain AI</title>
        <style>
            body { font-family: 'Segoe UI', sans-serif; background: #0f172a; color: #f8fafc; margin: 0; display: flex; justify-content: center; height: 100vh; }
            .app-container { display: flex; width: 100%; max-width: 1000px; height: 95vh; margin: auto; background: #1e293b; border-radius: 16px; overflow: hidden; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }
            .sidebar { width: 30%; background: #111827; padding: 20px; border-right: 1px solid #334155; display: flex; flex-direction: column; }
            .chat-area { width: 70%; display: flex; flex-direction: column; padding: 20px; }
            h2 { margin-top: 0; color: #38bdf8; font-size: 20px; }
            input[type="text"] { width: 100%; padding: 10px; border-radius: 8px; border: 1px solid #334155; background: #1e293b; color: white; box-sizing: border-box; margin-bottom: 10px; }
            .btn { padding: 10px 15px; border: none; border-radius: 8px; cursor: pointer; font-weight: bold; background: #2563eb; color: white; }
            .btn-mic { background: #10b981; }
            .btn-mic.recording { background: #ef4444; animation: pulse 1s infinite; }
            @keyframes pulse { 0% { opacity: 1; } 50% { opacity: 0.6; } 100% { opacity: 1; } }
            #messages { flex: 1; overflow-y: auto; padding: 10px; display: flex; flex-direction: column; gap: 12px; }
            .msg { max-width: 80%; padding: 12px 16px; border-radius: 12px; line-height: 1.5; }
            .user-msg { background: #2563eb; align-self: flex-end; }
            .ai-msg { background: #334155; align-self: flex-start; }
            .input-bar { display: flex; gap: 10px; margin-top: 10px; }
            .input-bar input { margin-bottom: 0; flex: 1; }
            .rem-item { background: #1e293b; padding: 10px; border-radius: 8px; margin-bottom: 8px; border-left: 4px solid #38bdf8; font-size: 14px; }
            @media (max-width: 700px) { .app-container { flex-direction: column; } .sidebar, .chat-area { width: 100%; height: 50%; } }
        </style>
    </head>
    <body>
        <div class="app-container">
            <div class="sidebar">
                <h2>🧠 Global Brain AI</h2>
                <label style="font-size:12px; color:#94a3b8;">User Email / ID:</label>
                <input type="text" id="userId" value="salonipanthi989@gmail.com">
                <button class="btn" onclick="startCheckIn()" style="width:100%; margin-bottom:15px;">🔄 Connect & Check-In</button>
                <label style="font-size:14px; margin-bottom:15px; display:block;">
                    <input type="checkbox" id="useSearch"> 🌐 Live Web Search
                </label>
                <h3 style="font-size:16px; color:#38bdf8; margin-bottom:10px;">⏰ Active Reminders</h3>
                <div id="reminderList" style="overflow-y:auto; flex:1;">Connect dabakar reminders dekhein...</div>
            </div>
            <div class="chat-area">
                <div id="messages"></div>
                <div class="input-bar">
                    <input type="text" id="msgInput" placeholder="Apna message likhein..." onkeypress="if(event.key==='Enter') sendText()">
                    <button class="btn" onclick="sendText()">Send</button>
                    <button class="btn btn-mic" id="micBtn" onclick="toggleMic()">🎤 Mic</button>
                </div>
            </div>
        </div>
        <audio id="aiAudio" hidden></audio>

        <script>
            let mediaRecorder, audioChunks = [], isRecording = false;

            function addMessage(text, isUser) {
                const box = document.getElementById("messages");
                const div = document.createElement("div");
                div.className = "msg " + (isUser ? "user-msg" : "ai-msg");
                div.innerText = text;
                box.appendChild(div);
                box.scrollTop = box.scrollHeight;
            }

            function renderReminders(rems) {
                const list = document.getElementById("reminderList");
                if (!rems || rems.length === 0) {
                    list.innerHTML = "<div style='color:#64748b; font-size:13px;'>Koi pending reminder nahi hai.</div>";
                    return;
                }
                list.innerHTML = rems.map(r => `<div class="rem-item"><b>${r.task}</b><br><span style="color:#94a3b8; font-size:12px;">🕒 ${r.due_time}</span></div>`).join("");
            }

            function playAudio(url) {
                if (!url) return;
                const audio = document.getElementById("aiAudio");
                audio.src = url;
                audio.play().catch(e => console.log("Audio autoplay blocked:", e));
            }

            async function startCheckIn() {
                const uid = document.getElementById("userId").value;
                document.getElementById("messages").innerHTML = "";
                addMessage("AI aapki profile aur reminders check kar raha hai...", false);
                const res = await fetch(`/checkin/${encodeURIComponent(uid)}`);
                const data = await res.json();
                document.getElementById("messages").lastChild.remove();
                if (data.greeting) {
                    addMessage(data.greeting, false);
                    renderReminders(data.reminders);
                    playAudio(data.audio_url);
                }
            }

            async function sendData(fd) {
                addMessage("Soch raha hoon...", false);
                const res = await fetch("/chat", { method: "POST", body: fd });
                const data = await res.json();
                document.getElementById("messages").lastChild.remove();
                if (data.error || data.error_details) {
                    addMessage("⚠️ " + (data.error || data.error_details), false);
                    return;
                }
                if (fd.has("audio")) addMessage("🎤 " + data.recognized_speech, true);
                addMessage(data.reply_text, false);
                renderReminders(data.reminders);
                playAudio(data.audio_url);
            }

            function sendText() {
                const inp = document.getElementById("msgInput");
                if (!inp.value.trim()) return;
                addMessage(inp.value, true);
                const fd = new FormData();
                fd.append("user_id", document.getElementById("userId").value);
                fd.append("message", inp.value);
                fd.append("use_search", document.getElementById("useSearch").checked);
                inp.value = "";
                sendData(fd);
            }

            async function toggleMic() {
                const btn = document.getElementById("micBtn");
                if (!isRecording) {
                    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                    mediaRecorder = new MediaRecorder(stream);
                    audioChunks = [];
                    mediaRecorder.ondataavailable = e => audioChunks.push(e.data);
                    mediaRecorder.onstop = () => {
                        const blob = new Blob(audioChunks, { type: "audio/webm" });
                        const fd = new FormData();
                        fd.append("user_id", document.getElementById("userId").value);
                        fd.append("use_search", document.getElementById("useSearch").checked);
                        fd.append("audio", blob, "voice.webm");
                        sendData(fd);
                    };
                    mediaRecorder.start();
                    isRecording = true;
                    btn.innerText = "⏹️ Stop";
                    btn.classList.add("recording");
                } else {
                    mediaRecorder.stop();
                    isRecording = false;
                    btn.innerText = "🎤 Mic";
                    btn.classList.remove("recording");
                }
            }

            window.onload = startCheckIn;
        </script>
    </body>
    </html>
    """

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 10000))
    uvicorn.run(app, host="0.0.0.0", port=port)
