Global Human-Brain AI
A single Gradio app combining:
Gemini text generation
Supabase email/password authentication
Per-user cloud conversation memory
Gemini Google Search grounding (toggle in the UI)
Microphone/upload audio input with Gemini transcription
Hindi/English Edge-TTS spoken replies
1. Install
Python 3.10+ is recommended.
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
2. Configure Supabase
Create a Supabase project.
In Authentication settings, enable Email provider.
Keep email confirmation enabled for a public app. Users must confirm email before signing in.
Open SQL Editor and run schema.sql.
Copy the Project URL and the publishable/anon key.
The app uses the signed-in user's JWT and Row Level Security. Do NOT put the Supabase service_role key in this app.
3. Configure Gemini
Create a Gemini API key in Google AI Studio and set GEMINI_API_KEY. Google Search grounding may have model, region, quota, and billing availability limits.
4. Set environment variables
Copy .env.example values into your hosting provider's Secrets/Environment settings. Do not commit real keys to GitHub.
5. Run
python app.py
Open the local Gradio URL printed in the terminal.
Important behavior and limitations
Each account gets a separate memory partition using the Supabase Auth user UUID.
Voice is used for speech-to-text; it is NOT biometric identity verification.
Edge-TTS requires an internet connection and sends text to an online speech service.
Audio transcription is sent to Gemini. Tell users before they submit sensitive recordings.
The app currently offers Hindi and Indian-English output voices. Transcription can accept other languages, but output voice selection is limited to these two.
For production, add rate limiting, password reset, email verification UX, HTTPS, retention controls, and monitoring.
A logged-in session is held in Gradio server-side state. For a high-traffic public deployment, use a production authentication/session architecture and review token refresh/expiry handling.
load_history is limited to the latest 30 database messages; the chat model retrieves the latest 8 messages as memory context.
