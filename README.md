SHAKTI (శక్తి) — Telugu Voice AI Desktop Assistant

SHAKTI is a Jarvis-style voice assistant for Windows. It listens to Telugu, English, or mixed Telugu-English commands, replies in a Telugu female voice, and performs real tasks on your computer: opening apps, playing YouTube songs, searching Google, typing in Word and drawing shapes in Paint.

Status: work in progress. Built as a personal learning project in Python.

Features
Wake word: say "Shakti", "Hi Shakti" or "Hey Shakti" (also హాయ్ శక్తి / శక్తి). No restart needed between commands.
Telugu speech recognition using Google Speech Recognition (te-IN and en-IN).
Telugu female voice using Microsoft Edge TTS (te-IN-ShrutiNeural), with a gTTS fallback.
AI brain: Gemini understands natural Telugu/English audio and returns structured actions. If Gemini is unavailable, an offline keyword mode takes over automatically.
Multi-step commands: e.g. "Google open cheyyi, cat photos search cheyyi, tarvata Paint open cheyyi". Steps run one at a time so mouse and keyboard actions never collide.
Follow-up window: after a task, SHAKTI keeps listening for a few seconds without needing the wake word again.
What SHAKTI can do
Area	Commands
YouTube	Open YouTube, play a song (prefers official uploads), search, pause/resume, close tab
Google	Open Google, search, Google Images search
Word	Open Word, type your name or a paragraph, save as
Paint	Open Paint, draw a circle, line, house, simple Iron Man helmet
Gmail	Open Gmail or inbox, prepare an email draft (never sends)
Windows	Open Chrome, Notepad, Calculator, VS Code, folders; screenshot; minimize/close window
Safety design
Gemini can only choose from a fixed allowlist of actions. It never runs shell commands.
All inputs are cleaned before use.
SHAKTI asks for voice confirmation before closing a window or overwriting a Word file.
Emails are only drafted. You press Send yourself.
It will not close its own VS Code/terminal window.
Emergency stop: Ctrl + Shift + Q, or move the mouse to the top-left corner of the screen.
API keys are kept in a .env file that is excluded from Git.
Architecture
Microphone → Telugu speech-to-text → wake word check
          → Gemini (audio → JSON actions)  [fallback: offline keyword parser]
          → allowlisted action registry → task runner (sequential)
          → Telugu text-to-speech reply
Setup (Windows)
Install Python 3.11 or 3.12 (tick "Add Python to PATH").
Clone the repo and open it in VS Code:
git clone https://github.com/YOUR_USERNAME/shakti-telugu-voice-assistant.git
cd shakti-telugu-voice-assistant
Create and activate a virtual environment:
python -m venv .venv
.venv\Scripts\activate

If PowerShell blocks activation, run Set-ExecutionPolicy -Scope Process Bypass first. 4. Install dependencies:

pip install -r requirements.txt

If pyaudio fails: pip install pipwin then pipwin install pyaudio. 5. Create a file named .env in the project folder with one line:

GEMINI_API_KEY=your_key_here

Get a key from Google AI Studio. The key is optional: without it SHAKTI runs in offline keyword mode. 6. Run:

python shakti.py
Example commands
"Shakti" → SHAKTI greets you and listens
"YouTube open cheyyi"
"Naatu Naatu song play cheyyi"
"Cat photos search cheyyi"
"Word open chesi naa peru type cheyyi"
"Paint open chesi circle veyyi"
"Shakti exit"
Limitations
The wake word uses speech recognition, not a trained wake-word engine, so it can miss or trigger by mistake in noisy rooms.
Telugu recognition accuracy is lower than English, especially for song names.
Speech recognition and Edge TTS need an internet connection.
SHAKTI can open a YouTube video but cannot verify that playback actually started.
Paint and Word automation depends on windows opening in time; avoid touching the mouse and keyboard while it works.
Offline keyword mode cannot hold free conversation or write paragraphs.
Roadmap
Split into modules (core/, voice/, automation/) with unit tests
Real wake-word engine (e.g. Porcupine)
Open the Nth search result
Package as a Windows .exe
Tech stack

Python · SpeechRecognition · Google Gemini API · edge-tts · PyAutoGUI · pygame · PyGetWindow

Author

Vangala Srinesh Goud — final-year ECE student, Telangana, India
