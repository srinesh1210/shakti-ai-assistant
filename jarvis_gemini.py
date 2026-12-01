
import os
import re
import sys
import time
import wave
import tempfile
import webbrowser
import subprocess
import urllib.parse
import tkinter as tk

import pyautogui
import pyttsx3
import speech_recognition as sr
from google import genai
from google.genai import types


# =========================================================
# SHAKTI - Windows voice assistant
# =========================================================

MY_NAME = "Srinesh"
WAKE_WORDS = ("shakti", "శక్తి")
TRANSCRIPTION_MODEL = "gemini-3.8-flash"
TTS_MODEL = "gemini-3.8-flash-tts"
VOICE_NAME = "Kore"  # Keep your existing Gemini voice

SAMPLE_RATE = 16000
LISTEN_TIMEOUT = 8
PHRASE_LIMIT = 10

client = genai.Client(
    api_key=os.environ.get("GEMINI_API_KEY", "")
)

recognizer = sr.Recognizer()
recognizer.dynamic_energy_threshold = True

ACTIVE = False
RUNNING = True


# =========================================================
# SPEECH OUTPUT
# Gemini TTS -> Windows local voice fallback
# =========================================================

def local_speak(text):
    """Speak without using Gemini quota."""
    try:
        engine = pyttsx3.init()
        voices = engine.getProperty("voices")

        # Prefer a female-sounding installed voice when available.
        for voice in voices:
            description = (
                voice.name + " " + str(voice.id)
            ).lower()

            if any(word in description for word in
                   ("female", "zira", "aria", "jenny", "samantha")):
                engine.setProperty("voice", voice.id)
                break

        engine.setProperty("rate", 165)
        engine.setProperty("volume", 1.0)
        engine.say(text)
        engine.runAndWait()
        engine.stop()
    except Exception as exc:
        print("Local voice unavailable:", exc)


def speak(text):
    """Use the same Gemini Kore voice when quota permits."""
    print(f"\nSHAKTI: {text}")

    try:
        response = client.models.generate_content(
            model=TTS_MODEL,
            contents=text,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=(
                            types.PrebuiltVoiceConfig(
                                voice_name=VOICE_NAME
                            )
                        )
                    )
                )
            )
        )

        audio_part = response.candidates[0].content.parts[0]
        audio_bytes = audio_part.inline_data.data

        with tempfile.NamedTemporaryFile(
            suffix=".wav", delete=False
        ) as file:
            wav_path = file.name

        # Gemini TTS output is PCM audio at 24 kHz.
        with wave.open(wav_path, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)
            wav.writeframes(audio_bytes)

        try:
            import pygame
            pygame.mixer.init()
            pygame.mixer.music.load(wav_path)
            pygame.mixer.music.play()

            while pygame.mixer.music.get_busy():
                time.sleep(0.1)

            pygame.mixer.music.unload()
        finally:
            try:
                os.remove(wav_path)
            except OSError:
                pass

    except Exception as exc:
        print("Gemini TTS unavailable:", exc)
        print("Using local voice fallback.")
        local_speak(text)


# =========================================================
# SPEECH RECOGNITION
# Gemini returns one concise English interpretation.
# It does NOT choose Windows actions.
# =========================================================

def transcribe(audio):
    wav_bytes = audio.get_wav_data(convert_rate=SAMPLE_RATE)

    prompt = """
    Interpret this recording as a Windows voice command.
    If it is spoken in Telugu or mixed Telugu-English,
    translate it into concise English while preserving the
    user's intended command and search terms.

    Return ONLY the recognized command in English.
    Do not answer the command.
    Do not suggest actions.
    Do not add explanations.
    If speech is unclear, return UNCLEAR.
    """

    response = client.models.generate_content(
        model=TRANSCRIPTION_MODEL,
        contents=[
            prompt,
            types.Part.from_bytes(
                data=wav_bytes,
                mime_type="audio/wav"
            )
        ]
    )

    return (response.text or "").strip()


# =========================================================
# WINDOWS ACTIONS
# =========================================================

def open_url(url):
    webbrowser.open_new_tab(url)


def open_paint():
    subprocess.Popen(["mspaint.exe"])


def open_notepad():
    subprocess.Popen(["notepad.exe"])


def open_word():
    # Works if Word is installed and registered with Windows.
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "winword"],
                         shell=False)
    except Exception:
        open_url("https://www.office.com/")


def open_gmail():
    open_url("https://mail.google.com/")


def draw_circle():
    """
    Open Paint and draw a circle on the canvas.
    Adjust coordinates if your screen layout differs.
    """
    open_paint()
    time.sleep(2.0)

    try:
        # Use a screen-size-aware position.
        screen_w, screen_h = pyautogui.size()
        x = int(screen_w * 0.35)
        y = int(screen_h * 0.30)
        diameter = min(220, int(screen_w * 0.20))

        pyautogui.moveTo(x, y)
        pyautogui.dragRel(
            diameter, diameter,
            duration=0.7,
            button="left"
        )
    except Exception as exc:
        print("Could not draw circle:", exc)


# =========================================================
# COMMAND PARSER
# Only recognized intents trigger actions.
# =========================================================

def clean(text):
    text = text.lower().strip()
    text = re.sub(r"[^\w\s'-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def remove_wake_word(text):
    text = clean(text)
    text = re.sub(r"^(hey|hi|hello)\s+", "", text)

    for wake in WAKE_WORDS:
        if text.startswith(wake):
            text = text[len(wake):].strip()
            break

    return text.strip(" ,-")


def extract_query(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return match.group(1).strip(" .?!")
    return ""


def handle_command(raw_text):
    """
    Return True to keep running.
    Return False only for an explicit exit command.
    """
    global ACTIVE, RUNNING

    text = clean(raw_text)
    if not text or text == "unclear":
        return True

    print(f"You: {raw_text}")

    # Exit commands take priority and prevent other actions.
    exit_patterns = [
        r"\b(exit|quit|shutdown yourself|close yourself)\b",
        r"\b(stop listening and close|terminate yourself)\b",
        r"\b(goodbye|good bye|bye shakti|shakti bye)\b",
        r"\bstop yourself\b",
    ]

    if any(re.search(p, text) for p in exit_patterns):
        ACTIVE = False
        speak("Thank you, Srinesh. Bye!")
        RUNNING = False
        return False

    # Sleep: stop acting, but keep listening for the wake word.
    sleep_patterns = [
        r"\bgo to sleep\b",
        r"\bshakti sleep\b",
        r"\bstop responding\b",
        r"\bdeactivate\b",
        r"\bstop listening\b",
    ]

    if any(re.search(p, text) for p in sleep_patterns):
        ACTIVE = False
        speak("సరే శ్రీనేష్. మీరు Shakti అని పిలిచినప్పుడు మళ్లీ సిద్ధంగా ఉంటాను.")
        return True

    # A wake word activates the assistant.
    has_wake = any(w in text for w in WAKE_WORDS)

    if not ACTIVE:
        if not has_wake:
            print("Ignored: say Shakti to activate.")
            return True

        ACTIVE = True
        text = remove_wake_word(text)

        if not text:
            speak("చెప్పండి శ్రీనేష్, నేను వింటున్నాను.")
            return True

    # Remove wake word when already active too.
    text = remove_wake_word(text)

    if not text:
        return True

    # -----------------------------------------------------
    # Google Images: "open cat images", "show dog pictures"
    # -----------------------------------------------------
    image_query = extract_query(
        text,
        [
            r"(?:open|show|search for|find)\s+(.+?)\s+images?\b",
            r"(?:open|show|search for|find)\s+(.+?)\s+pictures?\b",
            r"google images?\s+(?:for|of)\s+(.+)",
        ]
    )

    if image_query:
        query = urllib.parse.quote_plus(image_query)
        open_url("https://www.google.com/search?tbm=isch&q=" + query)
        speak(f"తప్పకుండా శ్రీనేష్. {image_query} images తెరుస్తున్నాను.")
        return True

    # -----------------------------------------------------
    # Explicit Google search: "search Google for cats"
    # -----------------------------------------------------
    google_query = extract_query(
        text,
        [
            r"(?:search|google)\s+(?:google\s+)?for\s+(.+)",
            r"search google\s+(.+)",
            r"google search\s+(.+)",
        ]
    )

    if google_query:
        query = urllib.parse.quote_plus(google_query)
        open_url("https://www.google.com/search?q=" + query)
        speak(f"శ్రీనేష్, {google_query} కోసం Google లో వెతుకుతున్నాను.")
        return True

    # -----------------------------------------------------
    # YouTube: only when the user explicitly says YouTube.
    # -----------------------------------------------------
    youtube_query = extract_query(
        text,
        [
            r"(?:search|find)\s+youtube\s+for\s+(.+)",
            r"youtube\s+(?:search|for)\s+(.+)",
            r"(?:play|listen to)\s+(.+?)\s+on youtube",
        ]
    )

    if youtube_query:
        query = urllib.parse.quote_plus(youtube_query)
        open_url("https://www.youtube.com/results?search_query=" + query)
        speak(f"సరే శ్రీనేష్, YouTube లో {youtube_query} వెతుకుతున్నాను.")
        return True

    # "Open YouTube" opens the site without searching.
    if re.search(r"\b(open|launch|start)\s+youtube\b", text):
        open_url("https://www.youtube.com/")
        speak("YouTube తెరుస్తున్నాను, శ్రీనేష్.")
        return True

    # -----------------------------------------------------
    # Google homepage: must not be mistaken for a search.
    # -----------------------------------------------------
    if re.fullmatch(
        r"(?:please\s+)?(?:open|launch|go to)\s+(?:google|google home)",
        text
    ):
        open_url("https://www.google.com/")
        speak("Google తెరుస్తున్నాను, శ్రీనేష్.")
        return True

    # -----------------------------------------------------
    # Paint
    # -----------------------------------------------------
    if re.search(r"\b(paint|mspaint)\b", text):
        if re.search(r"\b(circle|draw|drawing)\b", text):
            draw_circle()
            speak("Paint లో circle గీశాను, శ్రీనేష్.")
        else:
            open_paint()
            speak("Paint తెరిచాను, శ్రీనేష్.")
        return True

    # -----------------------------------------------------
    # Other applications
    # -----------------------------------------------------
    if re.search(r"\b(open|launch|start)\s+(?:gmail|email)\b", text):
        open_gmail()
        speak("Gmail తెరిచాను, శ్రీనేష్.")
        return True

    if re.search(r"\b(open|launch|start)\s+(?:word|microsoft word)\b", text):
        open_word()
        speak("Word తెరిచాను, శ్రీనేష్.")
        return True

    if re.search(r"\b(open|launch|start)\s+(?:notepad)\b", text):
        open_notepad()
        speak("Notepad తెరిచాను, శ్రీనేష్.")
        return True

    # -----------------------------------------------------
    # Open a website if a URL/domain is explicitly provided.
    # -----------------------------------------------------
    website = extract_query(
        text,
        [r"\bopen\s+(https?://\S+)", r"\bopen\s+([\w.-]+\.(?:com|in|org|net))\b"]
    )

    if website:
        url = website if website.startswith("http") else "https://" + website
        open_url(url)
        speak("తప్పకుండా శ్రీనేష్. వెబ్‌సైట్ తెరిచాను.")
        return True

    # Never guess a Windows action.
    speak("క్షమించండి శ్రీనేష్, ఆ command స్పష్టంగా అర్థం కాలేదు. మరోసారి చెప్పండి.")
    return True


# =========================================================
# MAIN LISTENING LOOP
# No action loop: one spoken command is parsed once.
# Keeps listening until explicit sleep or exit.
# =========================================================

def main():
    global RUNNING

    if not os.environ.get("GEMINI_API_KEY"):
        print("ERROR: GEMINI_API_KEY is not set.")
        print('PowerShell: $env:GEMINI_API_KEY="YOUR_API_KEY"')
        return

    speak("నమస్కారం శ్రీనేష్. నేను Shakti. నన్ను Shakti అని పిలిచి command ఇవ్వండి.")

    try:
        with sr.Microphone() as source:
            print("\n🎤 Listening... Say 'Shakti' to activate.")

            recognizer.adjust_for_ambient_noise(source, duration=0.7)

            while RUNNING:
                try:
                    audio = recognizer.listen(
                        source,
                        timeout=LISTEN_TIMEOUT,
                        phrase_time_limit=PHRASE_LIMIT
                    )
                except sr.WaitTimeoutError:
                    continue

                try:
                    command = transcribe(audio)
                    if not command or command.strip().lower() == "unclear":
                        print("Speech unclear. Please repeat.")
                        continue

                    if not handle_command(command):
                        break

                except Exception as exc:
                    print("Command processing error:", exc)
                    # Do not terminate listening for ordinary API errors.
                    continue

    except KeyboardInterrupt:
        print("\nStopping SHAKTI...")
    except Exception as exc:
        print("Microphone/startup error:", exc)
    finally:
        RUNNING = False
        print("SHAKTI stopped. Thank you, Srinesh. Bye!")


if __name__ == "__main__":
    main()
