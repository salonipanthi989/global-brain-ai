import os
import asyncio
import tempfile
import edge_tts
import gradio as gr
from google import genai
from google.genai import types
from supabase import create_client
from duckduckgo_search import DDGS

# 1. API Keys & Clients Setup
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
supabase = create_client(os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY"))

# 2. Live Internet Search Tool (DuckDuckGo)
def search_web(query: str) -> str:
    """Internet se aaj ki taaza khabar aur live jaankari nikalta hai."""
    try:
        results = DDGS().text(query, max_results=3)
        return "\n".join([f"- {r['title']}: {r['body']}" for r in results])
    except Exception as e:
        return f"Search error: {e}"

# 3. Text-to-Speech (AI ko natural insani awaaz mein bolne ke liye)
async def make_voice_reply(text: str, voice_name: str) -> str:
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    temp_file.close()
    communicate = edge_tts.Communicate(text, voice_name)
    await communicate.save(temp_file.name)
    return temp_file.name

# 4. Main Brain + Memory + Voice Function
def talk_to_ai(user_text, user_audio, voice_choice, chat_history):
    if chat_history is None:
        chat_history = []

    # Purani baatein Supabase se nikalna
    context = ""
    try:
        past = supabase.table("ai_memory").select("role, content").eq("user_id", "saloni").order("id", desc=True).limit(6).execute().data
        context = "\n".join([f"{m['role']}: {m['content']}" for m in reversed(past)])
    except Exception:
        pass

    system_prompt = (
        f"Tum ek insani dimag jaisa smart Global AI Companion ho. User ka naam Saloni hai. "
        f"Jawab natural, chhota aur bolchal ki bhasha mein dena taaki sunne mein acha lage (symbols jaise * ya # mat lagana). "
        f"Purani baatein: {context}"
    )

    contents = []
    user_display_msg = ""

    # Agar user ne Mic se bola hai
    if user_audio is not None:
        audio_file = client.files.upload(file=user_audio)
        contents.append(audio_file)
        contents.append("Is audio mein user ne jo bola hai uska jawab do.")
        user_display_msg = "🎤 [Voice Message]"
    # Agar user ne Type kiya hai
    elif user_text and user_text.strip() != "":
        contents.append(user_text)
        user_display_msg = user_text
    else:
        return chat_history, None, ""

    # Gemini Brain se jawab lena (Live Search ke saath)
    try:
        res = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=[search_web]
            )
        )
        reply = res.text or "Maaf karna, main samajh nahi paaya."

        # Supabase Memory mein save karna
        try:
            supabase.table("ai_memory").insert([
                {"user_id": "saloni", "role": "user", "content": user_display_msg},
                {"user_id": "saloni", "role": "assistant", "content": reply}
            ]).execute()
        except Exception:
            pass

        # Jawab ko Awaaz (MP3) mein badalna
        voice_map = {
            "Hindi/Hinglish (Swara - Female)": "hi-IN-SwaraNeural",
            "Hindi/Hinglish (Madhur - Male)": "hi-IN-MadhurNeural",
            "English (Neerja - Female)": "en-IN-NeerjaNeural"
        }
        selected_voice = voice_map.get(voice_choice, "hi-IN-SwaraNeural")
        audio_reply_path = asyncio.run(make_voice_reply(reply, selected_voice))

        chat_history.append({"role": "user", "content": user_display_msg})
        chat_history.append({"role": "assistant", "content": reply})

        return chat_history, audio_reply_path, ""

    except Exception as e:
        chat_history.append({"role": "assistant", "content": f"Error: {e}"})
        return chat_history, None, ""

# 5. Gradio Dual-Input UI (Text + Mic + Speaker)
with gr.Blocks(title="Global Human-Brain AI - Week 2") as demo:
    gr.Markdown("## 🧠 Global Human-Brain AI (Voice + Memory + Live Search)")
    
    voice_selector = gr.Dropdown(
        choices=[
            "Hindi/Hinglish (Swara - Female)",
            "Hindi/Hinglish (Madhur - Male)",
            "English (Neerja - Female)"
        ],
        value="Hindi/Hinglish (Swara - Female)",
        label="AI ki Awaaz Chunein"
    )
    
    chatbot = gr.Chatbot(height=380)
    audio_output = gr.Audio(label="AI ki Awaaz (Autoplay)", autoplay=True)
    
    with gr.Row():
        txt_input = gr.Textbox(placeholder="Yahan likhein ya bagal mein Mic dabayein...", scale=4)
        mic_input = gr.Audio(sources=["microphone"], type="filepath", label="🎤 Bolein", scale=2)
    
    send_btn = gr.Button("Bhejein (Send)", variant="primary")

    send_btn.click(
        fn=talk_to_ai,
        inputs=[txt_input, mic_input, voice_selector, chatbot],
        outputs=[chatbot, audio_output, txt_input]
    )
    txt_input.submit(
        fn=talk_to_ai,
        inputs=[txt_input, mic_input, voice_selector, chatbot],
        outputs=[chatbot, audio_output, txt_input]
    )

demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
