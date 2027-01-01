import os
import asyncio
import tempfile
import edge_tts
import gradio as gr
from google import genai
from google.genai import types
from supabase import create_client
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
supabase = create_client(os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY"))
async def make_voice_reply(text, voice_name):
temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
temp_file.close()
communicate = edge_tts.Communicate(text, voice_name)
await communicate.save(temp_file.name)
return temp_file.name
