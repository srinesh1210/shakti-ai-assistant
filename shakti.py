import os
import re
import sys
import json
import math
import time
import wave
import random
import shutil
import asyncio
import datetime
import tempfile
import threading
import subprocess
from pathlib import Path
from urllib.parse import quote_plus

import requests
import pygame
import pyautogui
import pyperclip
import speech_recognition as sr
import edge_tts
from dotenv import load_dotenv
from google import genai
from google.genai import types

try:
    import pygetwindow as gw
except Exception:
    gw = None
try:
    import keyboard
except Exception:
    keyboard = None

load_dotenv(Path(__file__).with_name(".env"), encoding="utf-8-sig")

# =============================================================== CONFIG
API_KEY = os.getenv("GEMINI_API_KEY", "")
USER_NAME = "Srinesh"
USER_NAME_TE = "శ్రీనేష్"

VOICE_PREFERRED = os.getenv("SHAKTI_VOICE", "te-IN-ShrutiNeural")
SPEECH_RATE = os.getenv("SHAKTI_RATE", "+0%")
FOLLOWUP_SECONDS = 6

UNDERSTAND_MODELS = ["gemini-2.5-flash", "gemini-3-flash-preview", "gemini-flash-latest"]

HOME = Path.home()
FOLDERS = {
    "documents": HOME / "Documents",
    "downloads": HOME / "Downloads",
    "desktop": HOME / "Desktop",
    "pictures": HOME / "Pictures",
}
APP_TITLES = {
    "chrome": "Google Chrome", "word": "- Word", "paint": "- Paint",
    "notepad": "Notepad", "calculator": "Calculator", "vscode": "Visual Studio Code",
}
PROTECTED_TITLES = ("visual studio code", "powershell", "terminal", "command prompt")

STOP = threading.Event()
pygame.mixer.init()
pyautogui.FAILSAFE = True
recognizer = sr.Recognizer()
recognizer.dynamic_energy_threshold = True
recognizer.pause_threshold = 0.8
client = None
VOICE = None


# =============================================================== VOICE OUTPUT
def pick_voice():
    try:
        voices = asyncio.run(edge_tts.list_voices())
        te = [v for v in voices if v["Locale"].lower().startswith("te-in")]
        print("Telugu voices available:", [(v["ShortName"], v["Gender"]) for v in te])
        names = [v["ShortName"] for v in te]
        if VOICE_PREFERRED in names:
            return VOICE_PREFERRED
        female = [v["ShortName"] for v in te if v["Gender"] == "Female"]
        if female:
            return female[0]
    except Exception as e:
        print("[voice list failed - internet?]", str(e)[:100])
    return None


def clean_for_speech(text):
    text = re.sub(r"```.*?```", " ", str(text or ""), flags=re.S)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[`{}\[\]<>|\\*_#]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:400]


def speak(text):
    text = clean_for_speech(text)
    if not text:
        return
    print("SHAKTI:", text)
    mp3 = os.path.join(tempfile.gettempdir(), "shakti_voice.mp3")
    try:
        if VOICE:
            async def _go():
                await edge_tts.Communicate(text, VOICE, rate=SPEECH_RATE).save(mp3)
            asyncio.run(_go())
        else:
            from gtts import gTTS
            gTTS(text=text, lang="te").save(mp3)
        pygame.mixer.music.load(mp3)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            time.sleep(0.05)
        pygame.mixer.music.unload()
    except Exception as e:
        print("[voice error]", str(e)[:120])
    time.sleep(0.4)


# =============================================================== LISTENING
def calibrate():
    with sr.Microphone() as src:
        print("Calibrating microphone (stay quiet 2 seconds)...")
        recognizer.adjust_for_ambient_noise(src, duration=2)


def hear(timeout=5, limit=8):
    try:
        with sr.Microphone() as src:
            return recognizer.listen(src, timeout=timeout, phrase_time_limit=limit)
    except sr.WaitTimeoutError:
        return None
    except Exception as e:
        print("[mic error]", str(e)[:100])
        time.sleep(1)
        return None


def transcribe(audio, langs=("te-IN", "en-IN")):
    out = []
    for lang in langs:
        try:
            out.append(recognizer.recognize_google(audio, language=lang).lower())
        except sr.UnknownValueError:
            pass
        except sr.RequestError as e:
            print("[speech service error]", str(e)[:100])
            break
    return out


WAKE_KEYS = ["shakt", "sakt", "shakthi", "శక్త", "షక్త", "సక్త"]
FILLERS = {"hi", "hey", "hello", "ok", "okay", "హాయ్", "ఏయ్", "హే", "హలో", "ఓకే"}


def is_wake(texts):
    return any(k in t for t in texts for k in WAKE_KEYS)


def remainder_words(texts):
    best = 0
    for t in texts:
        words = [w for w in re.split(r"[\s,.!?]+", t) if w]
        words = [w for w in words if not any(k in w for k in WAKE_KEYS) and w not in FILLERS]
        best = max(best, len(words))
    return best


def greeting(texts):
    t = " ".join(texts)
    n = USER_NAME_TE
    if any(x in t for x in ("hey", "ఏయ్", "హే")):
        return random.choice([f"హాయ్ {n}! నేను సిద్ధంగా ఉన్నాను. ఏం చేద్దాం?",
                              f"హేయ్ {n}! చెప్పు, ఏం చేయాలి?"])
    if any(x in t for x in ("hi", "హాయ్", "hello", "హలో")):
        return random.choice([f"హాయ్ {n}! ఎలా ఉన్నావు? చెప్పు, నేను నీకు ఎలా సహాయం చేయగలను?",
                              f"హాయ్ {n}! చెప్పు, ఏం చేయాలి?"])
    return random.choice([f"చెప్పు {n}, నేను వింటున్నాను.", f"చెప్పు {n}, ఏం కావాలి?"])


YES_WORDS = ["yes", "yeah", "ok", "okay", "sare", "avunu", "haa", "అవును", "సరే", "ఓకే", "అలాగే", "హా", "చేయి", "చెయ్యి"]
NO_WORDS = ["no", "nope", "kaadu", "వద్దు", "కాదు", "లేదు", "ఆపు", "cancel"]


def confirm(question_te):
    speak(question_te)
    audio = hear(timeout=6, limit=4)
    if not audio:
        return False
    texts = " ".join(transcribe(audio))
    if any(w in texts for w in NO_WORDS):
        return False
    return any(w in texts for w in YES_WORDS)


# =============================================================== GEMINI BRAIN
SYSTEM_PROMPT = f"""You are the language brain of SHAKTI, a Telugu female AI desktop assistant for Windows.
The user is {USER_NAME} ({USER_NAME_TE}). The audio is Telugu, English, or mixed. It may begin with a wake word
(Shakti / శక్తి / Hi Shakti) - ignore the wake word.
Return ONLY valid JSON:
{{
 "telugu_text": "what the user said in Telugu script",
 "english_text": "English translation",
 "ack_te": "one short Telugu sentence acknowledging the task, addressed to {USER_NAME_TE}, e.g. 'సరే {USER_NAME_TE}, YouTube ఓపెన్ చేస్తున్నాను.' Empty if there is no task.",
 "clarify_te": "ONLY if the request is ambiguous: one short Telugu question. Otherwise empty.",
 "actions": [ {{"action": "...", "query": "", "text": "", "app": "", "name": "", "folder": "", "to": "", "subject": "", "body": "", "reply_te": ""}} ]
}}
Allowed actions (use ONLY these; fill only the fields each needs):
 open_app(app: chrome|notepad|calculator|paint|word|vscode)   switch_app(app: same list)
 open_google   google_search(query)   google_images(query)
 open_youtube   youtube_play(query)   youtube_search(query)   youtube_pause   youtube_resume   youtube_close_tab
 word_open   word_type(text)   word_save_as(name)
 paint_open   draw_circle   draw_line   draw_house   draw_ironman
 gmail_open   gmail_inbox   gmail_compose(to, subject, body)
 type_text(text)   screenshot   open_folder(folder: documents|downloads|desktop|pictures)
 minimize_window   close_window
 chat(reply_te)   exit
Rules:
 - "naa peru / నా పేరు / my name" means the text "{USER_NAME}".
 - For "write a paragraph about ..." put the full paragraph in word_type.text (English or Telugu as asked, under 150 words).
 - youtube_play query = song/video name in Roman letters plus "official" if it is a film song.
 - Several tasks in one sentence -> several actions in order. Word/Paint actions open their app themselves if needed.
 - Greetings, thanks, small talk, questions -> one "chat" action with a warm, short Telugu reply_te addressed to {USER_NAME_TE}.
 - "stop listening", "Shakti sleep", "Shakti exit", "bye" -> action exit.
 - Never invent other actions. Never output shell commands. If the audio is silent/noise/unclear -> actions: [].
"""


def understand(audio):
    wav = audio.get_wav_data(convert_rate=16000, convert_width=2)
    last = None
    for model in UNDERSTAND_MODELS:
        try:
            resp = client.models.generate_content(
                model=model,
                contents=[types.Part.from_bytes(data=wav, mime_type="audio/wav"),
                          "Understand this audio and respond with the JSON."],
                config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT,
                                                   response_mime_type="application/json"),
            )
            text = re.sub(r"^```(?:json)?|```$", "", resp.text.strip()).strip()
            return json.loads(text)
        except Exception as e:
            last = e
    print("[Gemini error]", str(last)[:150])
    return None


# =============================================================== OFFLINE KEYWORD BRAIN (no API key needed)
STOPW = {"shakti", "hi", "hey", "play", "song", "songs", "video", "youtube", "open", "please", "search",
         "google", "on", "in", "lo", "cheyyi", "cheyyu", "chey", "chesi", "for", "the", "a", "photos",
         "photo", "images", "image", "vethuku", "vetuku", "ప్లే", "పాట", "ఓపెన్", "చేయి", "చెయ్యి",
         "సెర్చ్", "వెతుకు", "లో", "యూట్యూబ్", "గూగుల్", "ఫోటోలు", "ఫోటో", "చేసి", "చెయ్యు"}


def offline_query(text):
    words = [w for w in re.split(r"[\s,.!?]+", text) if w]
    return " ".join(w for w in words if w not in STOPW and not any(k in w for k in WAKE_KEYS))


def understand_offline(audio):
    texts = transcribe(audio)
    if not texts:
        return {"actions": []}
    t = " ".join(texts)
    q = offline_query(texts[-1])
    acts = []

    def has(*w):
        return any(x in t for x in w)

    if has("exit", "bye", "stop listening", "sleep", "ఆపు", "బై"):
        acts.append({"action": "exit"})
    elif has("good morning", "గుడ్ మార్నింగ్"):
        acts.append({"action": "chat", "reply_te": f"గుడ్ మార్నింగ్ {USER_NAME_TE}! ఈరోజు ఏం చేద్దాం?"})
    elif has("thank", "థాంక్స్", "థాంక్యూ"):
        acts.append({"action": "chat", "reply_te": f"నీకు సహాయం చేయడం సంతోషంగా ఉంది {USER_NAME_TE}!"})
    elif has("youtube", "యూట్యూబ్", "యూ ట్యూబ్", "play", "ప్లే", "song", "పాట"):
        if has("play", "ప్లే", "song", "పాట") and q:
            acts.append({"action": "youtube_play", "query": q})
        elif has("search", "సెర్చ్", "వెతుకు") and q:
            acts.append({"action": "youtube_search", "query": q})
        else:
            acts.append({"action": "open_youtube"})
    elif has("photo", "image", "ఫోటో", "ఇమేజ్"):
        acts.append({"action": "google_images", "query": q})
    elif has("search", "సెర్చ్", "వెతుకు"):
        acts.append({"action": "google_search", "query": q})
    elif has("paint", "పెయింట్"):
        if has("circle", "సర్కిల్", "వృత్తం"):
            acts.append({"action": "draw_circle"})
        elif has("house", "ఇల్లు", "హౌస్"):
            acts.append({"action": "draw_house"})
        elif has("line", "లైన్", "రేఖ"):
            acts.append({"action": "draw_line"})
        else:
            acts.append({"action": "paint_open"})
    elif has("word", "వర్డ్"):
        if has("my name", "naa peru", "నా పేరు", "పేరు"):
            acts.append({"action": "word_type", "text": USER_NAME})
        else:
            acts.append({"action": "word_open"})
    elif has("my name", "naa peru", "నా పేరు"):
        acts.append({"action": "type_text", "text": USER_NAME})
    elif has("gmail", "జీమెయిల్"):
        acts.append({"action": "gmail_open"})
    elif has("google", "గూగుల్"):
        acts.append({"action": "open_google"})
    elif has("chrome", "క్రోమ్"):
        acts.append({"action": "open_app", "app": "chrome"})
    elif has("screenshot", "స్క్రీన్‌షాట్", "స్క్రీన్ షాట్"):
        acts.append({"action": "screenshot"})

    ack = f"సరే {USER_NAME_TE}, చేస్తున్నాను." if acts and acts[0]["action"] not in ("chat", "exit") else ""
    return {"telugu_text": t, "english_text": texts[-1], "ack_te": ack, "actions": acts}


# =============================================================== HELPERS
def clean(s, n=120):
    s = re.sub(r"[\x00-\x1f\"'`<>|&^%$;{}\[\]\\]", " ", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:n]


def clean_text(s, n=3000):
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(s or ""))[:n]


def app_path(exe):
    try:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                    return winreg.QueryValue(k, None).strip('"')
            except OSError:
                continue
    except ImportError:
        pass
    return shutil.which(exe)


def open_url(url):
    chrome = app_path("chrome.exe")
    if chrome:
        subprocess.Popen([chrome, url])
        return True
    import webbrowser
    webbrowser.open(url)
    return False


def titles():
    try:
        return [t for t in gw.getAllTitles() if t] if gw else []
    except Exception:
        return []


def focus_window(part):
    if not gw:
        return False
    for w in gw.getAllWindows():
        if w.title and part.lower() in w.title.lower() and "3d" not in w.title.lower():
            try:
                if w.isMinimized:
                    w.restore()
                w.activate()
                time.sleep(0.6)
                return True
            except Exception:
                continue
    return False


def wait_for_window(part, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if STOP.is_set():
            return False
        if focus_window(part):
            return True
        time.sleep(1)
    return False


def active_title():
    try:
        w = gw.getActiveWindow() if gw else None
        return (w.title or "") if w else ""
    except Exception:
        return ""


def paste_text(text):
    pyperclip.copy(text)
    time.sleep(0.15)
    pyautogui.hotkey("ctrl", "v")


# =============================================================== ACTIONS
def a_open_app(p):
    app = clean(p.get("app")).lower()
    exes = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe"}
    if app == "chrome":
        path = app_path("chrome.exe")
        if not path:
            return False, "Chrome ఈ కంప్యూటర్‌లో కనిపించలేదు."
        subprocess.Popen([path])
    elif app == "word":
        return a_word_open(p)
    elif app == "vscode":
        code = shutil.which("code")
        if not code:
            return False, "VS Code కనిపించలేదు."
        subprocess.Popen([code])
    elif app in exes:
        subprocess.Popen([exes[app]])
    else:
        return False, "ఆ అప్లికేషన్ అనుమతించిన జాబితాలో లేదు."
    return True, f"{app} ఓపెన్ చేశాను."


def a_switch_app(p):
    app = clean(p.get("app")).lower()
    if app in APP_TITLES and focus_window(APP_TITLES[app]):
        return True, f"{app} విండోకి మారాను."
    return False, "ఆ విండో ఓపెన్ లో కనిపించలేదు."


def a_open_google(p):
    open_url("https://www.google.com")
    return True, "Google ఓపెన్ చేశాను."


def a_google_search(p):
    q = clean(p.get("query"))
    if not q:
        return False, "ఏం వెతకాలో అర్థం కాలేదు."
    open_url(f"https://www.google.com/search?q={quote_plus(q)}")
    return True, f"{q} కోసం Google లో వెతికాను."


def a_google_images(p):
    q = clean(p.get("query"))
    if not q:
        return False, "ఏ ఫోటోలు కావాలో అర్థం కాలేదు."
    open_url(f"https://www.google.com/search?tbm=isch&q={quote_plus(q)}")
    return True, f"{q} ఫోటోలు Google Images లో చూపిస్తున్నాను."


def a_open_youtube(p):
    open_url("https://www.youtube.com")
    return True, "YouTube ఓపెన్ చేశాను."


def youtube_pick(query):
    try:
        r = requests.get("https://www.youtube.com/results", params={"search_query": query},
                         headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}, timeout=10)
        parts = r.text.split('"videoRenderer":{"videoId":"')[1:9]
    except Exception:
        return None
    q = query.lower()
    best, best_score = None, -99
    for i, part in enumerate(parts):
        vid = part[:11]
        t = re.search(r'"title":\{"runs":\[\{"text":"(.*?)"\}', part)
        c = re.search(r'"ownerText":\{"runs":\[\{"text":"(.*?)"', part)
        title = t.group(1) if t else ""
        chan = (c.group(1) if c else "").lower()
        tl = title.lower()
        score = -i * 0.1
        if "official" in tl:
            score += 3
        if any(x in chan for x in ("vevo", "t-series", "lahari", "aditya", "sony", "zee", "topic", "official")):
            score += 2
        for bad in ("reaction", "cover", "remix", "karaoke", "shorts", "status", "mashup"):
            if bad in tl and bad not in q:
                score -= 4
        if score > best_score:
            best, best_score = (vid, title), score
    return best


def verify_youtube(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        for t in titles():
            if t.lower().rstrip().endswith("youtube") or " - youtube" in t.lower():
                return t
        time.sleep(1)
    return None


def a_youtube_play(p):
    q = clean(p.get("query"))
    if not q:
        return False, "ఏ పాట ప్లే చేయాలో అర్థం కాలేదు."
    pick = youtube_pick(q)
    if not pick:
        open_url(f"https://www.youtube.com/results?search_query={quote_plus(q)}")
        return True, "వీడియో సరిగ్గా ఎంచుకోలేకపోయాను, YouTube search results చూపిస్తున్నాను."
    vid, title = pick
    print(f"[YouTube pick] {title}  ({vid})")
    open_url(f"https://www.youtube.com/watch?v={vid}")
    if verify_youtube():
        return True, "YouTube లో వీడియో ఓపెన్ చేశాను. ప్లే అవుతుందో లేదో నువ్వు ఒకసారి చూడు."
    return False, "YouTube పేజీ ఓపెన్ అయిందో లేదో నిర్ధారించలేకపోయాను."


def a_youtube_search(p):
    q = clean(p.get("query"))
    if not q:
        return False, "ఏం వెతకాలో అర్థం కాలేదు."
    open_url(f"https://www.youtube.com/results?search_query={quote_plus(q)}")
    return True, f"{q} కోసం YouTube లో వెతికాను."


def _youtube_key(key, msg):
    if "youtube" not in active_title().lower() and not focus_window("YouTube"):
        return False, "YouTube విండో కనిపించలేదు."
    pyautogui.press(key)
    return True, msg


def a_youtube_pause(p):
    return _youtube_key("k", "పాజ్ చేశాను.")


def a_youtube_resume(p):
    return _youtube_key("k", "మళ్ళీ ప్లే చేశాను.")


def a_youtube_close_tab(p):
    if "youtube" not in active_title().lower() and not focus_window("YouTube"):
        return False, "YouTube ట్యాబ్ కనిపించలేదు."
    pyautogui.hotkey("ctrl", "w")
    return True, "YouTube ట్యాబ్ మూసేశాను."


def a_word_open(p):
    path = app_path("winword.exe")
    if not path:
        return False, "ఈ కంప్యూటర్‌లో Word ఇన్‌స్టాల్ అయినట్లు కనిపించలేదు."
    subprocess.Popen([path, "/w"])
    if wait_for_window(APP_TITLES["word"], 25):
        return True, "Word ఓపెన్ చేశాను."
    return False, "Word ఓపెన్ అవ్వడానికి చాలా సమయం పడుతోంది."


def a_word_type(p):
    text = clean_text(p.get("text"))
    if not text:
        return False, "ఏం టైప్ చేయాలో అర్థం కాలేదు."
    if not focus_window(APP_TITLES["word"]):
        ok, msg = a_word_open(p)
        if not ok:
            return False, msg
    time.sleep(1)
    paste_text(text)
    return True, "Word లో టైప్ చేశాను."


def a_word_save_as(p):
    name = re.sub(r"[^\w \-]", "", clean(p.get("name"), 60)).strip() or "SHAKTI Notes"
    target = FOLDERS["documents"] / f"{name}.docx"
    if not focus_window(APP_TITLES["word"]):
        return False, "Word విండో కనిపించలేదు."
    overwrite = target.exists()
    if overwrite and not confirm(f"{name} ఫైల్ ఇప్పటికే ఉంది. ఓవర్‌రైట్ చేయమంటావా?"):
        return False, "సరే, సేవ్ చేయలేదు."
    pyautogui.press("f12")
    time.sleep(2)
    paste_text(str(target))
    time.sleep(0.3)
    pyautogui.press("enter")
    if overwrite:
        time.sleep(1)
        pyautogui.hotkey("alt", "y")
    time.sleep(2)
    return True, f"{name} గా Documents లో సేవ్ చేశాను."


def ensure_paint():
    if not focus_window(APP_TITLES["paint"]):
        subprocess.Popen(["mspaint.exe"])
        if not wait_for_window(APP_TITLES["paint"], 15):
            return False
    pyautogui.hotkey("win", "up")
    time.sleep(1.2)
    return True


def a_paint_open(p):
    return (True, "Paint ఓపెన్ చేశాను.") if ensure_paint() else (False, "Paint ఓపెన్ అవ్వలేదు.")


def draw_strokes(strokes, cx, cy, size):
    old = pyautogui.PAUSE
    pyautogui.PAUSE = 0
    try:
        for stroke in strokes:
            pts = [(cx + x * size, cy + y * size) for x, y in stroke]
            pyautogui.moveTo(*pts[0])
            pyautogui.mouseDown()
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                steps = max(2, int(math.hypot(x2 - x1, y2 - y1) / 6))
                for s in range(1, steps + 1):
                    if STOP.is_set():
                        return False
                    pyautogui.moveTo(x1 + (x2 - x1) * s / steps, y1 + (y2 - y1) * s / steps)
                    time.sleep(0.004)
            pyautogui.mouseUp()
        return True
    finally:
        pyautogui.mouseUp()
        pyautogui.PAUSE = old


SHAPES = {
    "circle": [[(math.cos(math.radians(d)), math.sin(math.radians(d))) for d in range(0, 375, 4)]],
    "line": [[(-1, 0), (1, 0)]],
    "house": [
        [(-.7, 0), (.7, 0), (.7, .9), (-.7, .9), (-.7, 0)],
        [(-.85, 0), (0, -.8), (.85, 0), (-.85, 0)],
        [(-.15, .9), (-.15, .4), (.15, .4), (.15, .9)],
        [(.3, .15), (.55, .15), (.55, .4), (.3, .4), (.3, .15)],
    ],
    "ironman": [
        [(0, -1), (.55, -.9), (.8, -.5), (.8, .2), (.6, .7), (.3, 1), (0, 1.05),
         (-.3, 1), (-.6, .7), (-.8, .2), (-.8, -.5), (-.55, -.9), (0, -1)],
        [(.15, -.1), (.6, -.2), (.6, 0), (.15, .05), (.15, -.1)],
        [(-.15, -.1), (-.6, -.2), (-.6, 0), (-.15, .05), (-.15, -.1)],
        [(-.5, -.55), (.5, -.55)],
        [(-.3, .55), (.3, .55)], [(-.3, .72), (.3, .72)],
    ],
}


def _draw(shape, label):
    if not ensure_paint():
        return False, "Paint ఓపెన్ అవ్వలేదు."
    w, h = pyautogui.size()
    size = int(min(w, h) * (0.25 if shape != "line" else 0.3))
    done = draw_strokes(SHAPES[shape], w // 2, int(h * 0.55), size)
    return (True, f"{label} గీశాను.") if done else (False, "డ్రాయింగ్ ఆపేశాను.")


def a_draw_circle(p):
    return _draw("circle", "సర్కిల్")


def a_draw_line(p):
    return _draw("line", "సరళ రేఖ")


def a_draw_house(p):
    return _draw("house", "ఇల్లు")


def a_draw_ironman(p):
    return _draw("ironman", "Iron Man హెల్మెట్ స్కెచ్")


def a_gmail_open(p):
    open_url("https://mail.google.com")
    return True, "Gmail ఓపెన్ చేశాను. లాగిన్ అవసరమైతే నువ్వే చేయాలి."


def a_gmail_inbox(p):
    open_url("https://mail.google.com/mail/u/0/#inbox")
    return True, "Gmail inbox ఓపెన్ చేశాను."


def a_gmail_compose(p):
    to = clean(p.get("to"), 100)
    to = to if re.fullmatch(r"[\w.+-]+@[\w-]+\.[\w.-]+", to) else ""
    url = ("https://mail.google.com/mail/?view=cm&fs=1"
           f"&to={quote_plus(to)}&su={quote_plus(clean(p.get('subject'), 150))}"
           f"&body={quote_plus(clean_text(p.get('body'), 1500))}")
    open_url(url)
    return True, "ఇమెయిల్ డ్రాఫ్ట్ సిద్ధం చేశాను. చూసి నువ్వే Send నొక్కాలి, నేను పంపను."


def a_type_text(p):
    text = clean_text(p.get("text") or p.get("query"), 1500)
    if not text:
        return False, "ఏం టైప్ చేయాలో అర్థం కాలేదు."
    paste_text(text)
    return True, "టైప్ చేశాను."


def a_screenshot(p):
    folder = FOLDERS["pictures"] / "SHAKTI"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot_{datetime.datetime.now():%Y%m%d_%H%M%S}.png"
    pyautogui.screenshot(str(path))
    return True, "స్క్రీన్‌షాట్ Pictures లోని SHAKTI ఫోల్డర్‌లో సేవ్ చేశాను."


def a_open_folder(p):
    folder = FOLDERS.get(clean(p.get("folder")).lower())
    if not folder or not folder.exists():
        return False, "ఆ ఫోల్డర్ అనుమతించిన జాబితాలో లేదు."
    os.startfile(str(folder))
    return True, "ఫోల్డర్ ఓపెన్ చేశాను."


def a_minimize_window(p):
    w = gw.getActiveWindow() if gw else None
    if not w:
        return False, "యాక్టివ్ విండో కనిపించలేదు."
    w.minimize()
    return True, "విండో మినిమైజ్ చేశాను."


def a_close_window(p):
    w = gw.getActiveWindow() if gw else None
    if not w or not w.title:
        return False, "యాక్టివ్ విండో కనిపించలేదు."
    if any(x in w.title.lower() for x in PROTECTED_TITLES):
        return False, "ఈ విండోను నేను మూసివేయను, ఇది నా కంట్రోల్ విండో."
    if not confirm("ఈ విండో మూసేయమంటావా? అవును లేదా కాదు అని చెప్పు."):
        return False, "సరే, మూసివేయలేదు."
    w.close()
    return True, "విండో మూసేశాను."


def a_chat(p):
    return True, clean_text(p.get("reply_te"), 400) or "చెప్పు, నేను వింటున్నాను."


def a_exit(p):
    return True, "EXIT"


ACTIONS = {
    "open_app": a_open_app, "switch_app": a_switch_app,
    "open_google": a_open_google, "google_search": a_google_search, "google_images": a_google_images,
    "open_youtube": a_open_youtube, "youtube_play": a_youtube_play, "youtube_search": a_youtube_search,
    "youtube_pause": a_youtube_pause, "youtube_resume": a_youtube_resume, "youtube_close_tab": a_youtube_close_tab,
    "word_open": a_word_open, "word_type": a_word_type, "word_save_as": a_word_save_as,
    "paint_open": a_paint_open, "draw_circle": a_draw_circle, "draw_line": a_draw_line,
    "draw_house": a_draw_house, "draw_ironman": a_draw_ironman,
    "gmail_open": a_gmail_open, "gmail_inbox": a_gmail_inbox, "gmail_compose": a_gmail_compose,
    "type_text": a_type_text, "screenshot": a_screenshot, "open_folder": a_open_folder,
    "minimize_window": a_minimize_window, "close_window": a_close_window,
    "chat": a_chat, "exit": a_exit,
}


# =============================================================== TASK MANAGER
def run_plan(actions):
    STOP.clear()
    last_msg = ""
    for i, item in enumerate(actions, 1):
        name = str(item.get("action", "")).strip().lower()
        fn = ACTIONS.get(name)
        if not fn:
            print(f"[blocked] '{name}' is not an allowed action")
            speak("ఆ పని చేయడానికి నాకు అనుమతి లేదు.")
            return None
        if STOP.is_set():
            speak(f"ఆపేశాను {USER_NAME_TE}.")
            return None
        try:
            ok, msg = fn(item)
        except pyautogui.FailSafeException:
            speak(f"ఎమర్జెన్సీ స్టాప్ చేశాను {USER_NAME_TE}.")
            return None
        except Exception as e:
            print(f"[error in {name}]", repr(e)[:200])
            ok, msg = False, "ఈ పని పూర్తి చేయలేకపోయాను, ఏదో లోపం జరిగింది."
        print(f"[step {i}] {name} -> {'OK' if ok else 'FAILED'}")
        if msg == "EXIT":
            speak(f"సరే {USER_NAME_TE}, మళ్ళీ కలుద్దాం.")
            return "exit"
        last_msg = msg
        if not ok:
            speak(msg)
            return None
    if last_msg:
        speak(last_msg)
    return None


def handle_command(audio):
    global client
    data = understand(audio) if client else None
    if data is None:
        if client:
            print("[Gemini unavailable - switching to offline keyword mode]")
        client = None
        data = understand_offline(audio)
    print("You (Telugu) :", data.get("telugu_text", ""))
    print("You (English):", data.get("english_text", ""))
    if data.get("clarify_te"):
        speak(data["clarify_te"])
        return "clarify"
    actions = data.get("actions") or []
    if not actions:
        return "none"
    if data.get("ack_te") and any(a.get("action") != "chat" for a in actions):
        speak(data["ack_te"])
    return run_plan(actions) or "done"


# =============================================================== MAIN LOOP
def main():
    global client, VOICE
    client = genai.Client(api_key=API_KEY) if API_KEY else None
    print("Brain:", "Gemini (falls back to offline keywords if it fails)" if client else "offline keywords")
    VOICE = pick_voice()
    print("Voice in use:", VOICE or "gTTS fallback (Google Telugu voice)")
    if keyboard:
        try:
            keyboard.add_hotkey("ctrl+shift+q", STOP.set)
            print("Emergency stop: Ctrl+Shift+Q")
        except Exception as e:
            print("[hotkey unavailable]", e)
    calibrate()
    speak(f"శక్తి సిద్ధంగా ఉంది {USER_NAME_TE}. శక్తి అని పిలువు.")
    print("\nSay 'Shakti' to wake me. Ctrl+C to quit.\n")

    try:
        while True:
            audio = hear(timeout=5, limit=5)
            if not audio:
                continue
            texts = transcribe(audio)
            if not texts:
                continue
            print("[heard]", texts)
            if not is_wake(texts):
                continue

            if remainder_words(texts) >= 2:
                cmd_audio = audio
            else:
                speak(greeting(texts))
                cmd_audio = hear(timeout=8, limit=12)
                if not cmd_audio:
                    speak(f"నేను వింటున్నాను {USER_NAME_TE}, మళ్ళీ శక్తి అని పిలువు.")
                    continue

            result = handle_command(cmd_audio)
            while result not in ("exit", "none", "error") and FOLLOWUP_SECONDS:
                follow = hear(timeout=FOLLOWUP_SECONDS, limit=12)
                if not follow:
                    break
                result = handle_command(follow)
            if result == "exit":
                break
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()