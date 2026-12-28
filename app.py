import os
from google import genai
from google.genai import types
from supabase import create_client
import gradio as gr

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
supabase = create_client(os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY"))

def chat(msg, history):
    context = ""
    try:
        past = supabase.table("ai_memory").select("role, content").eq("user_id", "saloni").order("id", desc=True).limit(6).execute().data
        context = "\n".join([f"{m['role']}: {m['content']}" for m in reversed(past)])
    except Exception:
        pass

    try:
        res = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=msg,
            config=types.GenerateContentConfig(
                system_instruction=f"Tum ek insani dimag jaisa smart Global AI Companion ho. User ka naam Saloni hai. Purani baatein: {context}"
            )
        )
        reply = res.text
        try:
            supabase.table("ai_memory").insert([
                {"user_id": "saloni", "role": "user", "content": msg},
                {"user_id": "saloni", "role": "assistant", "content": reply}
            ]).execute()
        except Exception:
            pass
        return reply
    except Exception as e:
        return f"Gemini Error: {e}"

gr.ChatInterface(fn=chat, title="Global Human-Brain AI").launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
