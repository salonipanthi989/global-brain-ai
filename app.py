import os
from google import genai
from google.genai import types
from supabase import create_client, Client
from duckduckgo_search import DDGS
import gradio as gr

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

client = genai.Client(api_key=GEMINI_API_KEY)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

def search_web(query: str) -> str:
    with DDGS() as ddgs:
        results = [r['body'] for r in ddgs.text(query, max_results=3)]
    return "\n".join(results) if results else "Koi live result nahi mila."

def save_memory(user_id: str, role: str, content: str):
    supabase.table("ai_memory").insert({
        "user_id": user_id, "role": role, "content": content
    }).execute()

def load_memory(user_id: str, limit: int = 10):
    res = supabase.table("ai_memory").select("role, content")\
        .eq("user_id", user_id).order("id", desc=True).limit(limit).execute()
    return list(reversed(res.data))

def human_ai_brain(user_message: str, history, user_id: str = "global_user_1"):
    past_chats = load_memory(user_id)
    memory_context = "\n".join([f"{m['role']}: {m['content']}" for m in past_chats])
    
    system_instruction = f"""
    Tum ek insani dimag ki tarah sochne wale Global AI Companion ho. 
    Tumhara maksad duniya ke har insaan ki dil se madad karna hai.
    - User ki bhasha aur emotion samajh kar natural insano ki tarah baat karo.
    - Zarurat padne par 'search_web' tool ka use karke live aur sachchi jankari do.
    - Purani baatein jo tumhe yaad hain:
    {memory_context}
    """
    
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=user_message,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=[search_web],
            temperature=0.7
        )
    )
    
    ai_reply = response.text
    save_memory(user_id, "user", user_message)
    save_memory(user_id, "assistant", ai_reply)
    return ai_reply

demo = gr.ChatInterface(
    fn=human_ai_brain,
    title="Global Human-Brain AI",
    description="Permanent Cloud Memory + Live Internet Search + Human-Like Reasoning"
)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    demo.launch(server_name="0.0.0.0", server_port=port)
