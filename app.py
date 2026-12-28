import os
from google import genai
from google.genai import types
from supabase import create_client
import gradio as gr

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
supabase = create_client(os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY"))

def chat(msg, history):
    try:
        past = supabase.table("ai_memory").select("role, content").eq("user_id", "saloni").order("id", desc=True).limit(6).execute().data
        context = "\n".join([f"{m['role']}: {m['content']}" for m in reversed(past)])
        
        res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=msg,
            config=types.GenerateContentConfig(
                system_instruction=f"Tum ek insani dimag jaisa smart Global AI ho. Purani baatein: {context}"
            )
        )
        reply = res.text
        supabase.table("ai_memory").insert([
            {"user_id": "saloni", "role": "user", "content": msg},
            {"user_id": "saloni", "role": "assistant", "content": reply}
        ]).execute()
        return reply
    except Exception as e:
        return f"Error: {e}"

gr.ChatInterface(fn=chat, title="Global Human-Brain AI").launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
