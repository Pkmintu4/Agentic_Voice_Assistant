import os
import webbrowser
import struct
import json
import numpy as np
import google.generativeai as genai
import speech_recognition as sr
import pyttsx3
import pvporcupine
import pyaudio
from dotenv import load_dotenv
import pyautogui
import keyboard
import time
import requests
from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
import threading
from history import HistoryManager
from youtube_play_module_for_jarvis import play_youtube
import whatsapp_client
import email_client
import screen_brightness_control as sbc

from PySide6.QtCore import QThread
from listening_ui import GlowingOrb, JarvisUISignals

jarvis_signals = None

# Try to import Ollama
try:
    import ollama
    OLLAMA_AVAILABLE = True
except ImportError:
    OLLAMA_AVAILABLE = False
    print("⚠️  Ollama not installed. Offline LLM will be unavailable.")

# Try to import Vosk (offline STT)
try:
    from vosk import Model, KaldiRecognizer
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False
    print("⚠️  Vosk not installed. Offline STT will be unavailable.")
    print("   Install with: pip install vosk")



# Load .env for API Keys
# Load .env for API Keys
load_dotenv()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
PORCUPINE_ACCESS_KEY = os.getenv("PORCUPINE_ACCESS_KEY")

# Check for Porcupine key
if not PORCUPINE_ACCESS_KEY:
    print("⚠️  WARNING: PORCUPINE_ACCESS_KEY not found in .env file!")
    print("   Wake word detection may not work.")

# Validate API keys
if not GOOGLE_API_KEY:
    print("⚠️  WARNING: GOOGLE_API_KEY not found in .env file!")
    print("   Please create a .env file with your API keys.")
    print("   See .env.example for reference.")

# Configure Gemini
try:
    genai.configure(api_key=GOOGLE_API_KEY)
    model = genai.GenerativeModel("gemini-2.0-flash")
except Exception as e:
    print(f"❌ Error configuring Gemini: {e}")
    model = None

# Text-to-speech setup
try:
    engine = pyttsx3.init()
    speech_rate = int(os.getenv("SPEECH_RATE", "180"))
    engine.setProperty('rate', speech_rate)
    
    # Try to set voice type (0=male, 1=female)
    voices = engine.getProperty('voices')
    voice_id = int(os.getenv("TTS_VOICE", "0"))
    if voices and voice_id < len(voices):
        engine.setProperty('voice', voices[voice_id].id)
except Exception as e:
    print(f"❌ Error initializing TTS: {e}")
    engine = None

def speak(text):
    """Text-to-speech function with error handling"""
    print(f"🗣️ Jarvis: {text}")
    
    if jarvis_signals:
        jarvis_signals.set_state.emit("speaking")
        
    if engine:
        try:
            engine.say(text)
            engine.runAndWait()
        except Exception as e:
            print(f"❌ TTS Error: {e}")
    else:
        print("⚠️  TTS engine not available")
        
    if jarvis_signals:
        jarvis_signals.set_state.emit("idle")

# Control Volume
def change_volume(action):
    """Control system volume with error handling"""
    try:
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(
            IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))

        if action == "up":
            volume.VolumeStepUp(None)
        elif action == "down":
            volume.VolumeStepDown(None)
        elif action == "mute":
            volume.SetMute(1, None)
        elif action == "unmute":
            volume.SetMute(0, None)
    except Exception as e:
        print(f"❌ Volume control error: {e}")
        speak("Sorry, I couldn't change the volume.")

# Control Brightness
def change_brightness(action):
    """Control screen brightness natively"""
    try:
        current = sbc.get_brightness()[0]
        if action == "up":
            sbc.set_brightness(min(100, current + 15))
        elif action == "down":
            sbc.set_brightness(max(0, current - 15))
    except Exception as e:
        print(f"❌ Brightness control error: {e}")
        speak("Sorry, I couldn't change the screen brightness.")

# Take Screenshot
def take_screenshot():
    """Take and save a screenshot"""
    try:
        # Create screenshots directory in Pictures if it doesn't exist
        screenshot_dir = os.path.join(os.path.expanduser("~"), "Screenshots")
        if not os.path.exists(screenshot_dir):
            os.makedirs(screenshot_dir)
        
        timestamp = time.strftime("%Y%m%d-%H%M%S")
        screenshot_path = os.path.join(screenshot_dir, f"screenshot_{timestamp}.png")
        screenshot = pyautogui.screenshot()
        screenshot.save(screenshot_path)
        speak(f"Screenshot taken and saved to {screenshot_path}!")
        return screenshot_path
    except Exception as e:
        print(f"❌ Screenshot error: {e}")
        speak("Sorry, I couldn't take a screenshot.")
        return None

# Lock Screen
def lock_screen():
    os.system("rundll32.exe user32.dll,LockWorkStation")
    speak("Locking your computer.")

# Media Play/Pause
def media_control(action):
    """Control media playback"""
    try:
        if action == "play_pause":
            keyboard.send('play/pause media')
        elif action == "next":
            keyboard.send('next track media')
        elif action == "previous":
            keyboard.send('previous track media')
    except Exception as e:
        print(f"❌ Media control error: {e}")
        speak("Sorry, I couldn't control the media.")

# Search and Open App
def search_and_open_app(app_name):
    try:
        keyboard.press('windows')
        keyboard.release('windows')
        time.sleep(1)
        pyautogui.typewrite(app_name, interval=0.1)
        time.sleep(1)
        keyboard.press('enter')
        keyboard.release('enter')
        speak(f"Opening {app_name}.")
    except Exception as e:
        print("❌ Error opening app:", e)
        speak(f"Sorry, I couldn't open {app_name}.")

# Speech recognition setup
recognizer = sr.Recognizer()

# Vosk offline STT setup
vosk_model = None
vosk_recognizer = None

def initialize_vosk():
    """Initialize Vosk offline speech recognition model"""
    global vosk_model, vosk_recognizer
    
    if not VOSK_AVAILABLE:
        return False
    
    try:
        # Get model path from environment variable or use default
        model_path = os.getenv("VOSK_MODEL_PATH", "vosk-model-en-us-0.22")
        
        # Check if model exists
        if not os.path.exists(model_path):
            print(f"⚠️  Vosk model not found at: {model_path}")
            print(f"   Please download a model from: https://alphacephei.com/vosk/models")
            print(f"   Set VOSK_MODEL_PATH in .env to point to the model directory")
            return False
        
        vosk_model = Model(model_path)
        vosk_recognizer = KaldiRecognizer(vosk_model, 16000)
        print("✅ Vosk offline STT initialized successfully")
        return True
    except Exception as e:
        print(f"❌ Error initializing Vosk: {e}")
        return False



class InternetMonitor:
    """Monitors internet connection in the background"""
    def __init__(self, interval=30):
        self.interval = interval
        self.is_online = False
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.thread.start()
        # Initial check (blocking but fast)
        self.check_connection()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.0)

    def _monitor_loop(self):
        while self.running:
            self.check_connection()
            time.sleep(self.interval)

    def check_connection(self):
        try:
            requests.get("https://www.google.com", timeout=3)
            if not self.is_online:
                print("\n🌐 Internet connection restored.")
                self.is_online = True
        except:
            if self.is_online:
                print("\n📴 Internet connection lost.")
                self.is_online = False

# Global internet monitor
internet_monitor = InternetMonitor()

# Initialize History Manager
history_manager = HistoryManager()

def listen_online(audio_data, timeout=5, phrase_time_limit=10):
    """Online speech recognition using Google Speech Recognition"""
    try:
        # Improved recognition for Indian English context
        query = recognizer.recognize_google(audio_data, language="en-IN")
        print(f"👤 You (Online): {query}")
        return query
    except sr.UnknownValueError:
        speak("Sorry, I didn't catch that. Could you repeat?")
        return None
    except sr.RequestError as e:
        print(f"❌ Online recognition error: {e}")
        return None



def listen_offline_vosk_stream(timeout=5, phrase_time_limit=10):
    """Offline speech recognition using Vosk with direct microphone stream"""
    if not VOSK_AVAILABLE or not vosk_recognizer:
        return None
    
    try:
        # Vosk requires 16kHz mono PCM audio
        CHUNK = 4096
        FORMAT = pyaudio.paInt16
        CHANNELS = 1
        RATE = 16000
        
        pa = pyaudio.PyAudio()
        stream = pa.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK
        )
        
        vosk_recognizer.SetWords(True)
        print("🎤 Listening with Vosk (Offline)...")
        
        if jarvis_signals:
            jarvis_signals.set_state.emit("listening")
        
        result_text = ""
        start_time = time.time()
        
        try:
            while True:
                # Check timeout
                if time.time() - start_time > timeout:
                    break
                
                # Read audio chunk
                data = stream.read(CHUNK, exception_on_overflow=False)
                
                # Process with Vosk
                if vosk_recognizer.AcceptWaveform(data):
                    result = json.loads(vosk_recognizer.Result())
                    if 'text' in result and result['text']:
                        result_text = result['text']
                        # If we got a result and enough time has passed, stop
                        if time.time() - start_time > 1.0:  # At least 1 second of audio
                            break
        finally:
            if jarvis_signals:
                jarvis_signals.set_state.emit("idle")
        
        # Get final result
        final_result = json.loads(vosk_recognizer.FinalResult())
        if 'text' in final_result and final_result['text']:
            if result_text:
                result_text += " " + final_result['text']
            else:
                result_text = final_result['text']
        
        stream.stop_stream()
        stream.close()
        pa.terminate()
        
        if result_text.strip():
            print(f"👤 You (Offline): {result_text}")
            return result_text.strip()
        return None
        
    except Exception as e:
        print(f"❌ Vosk recognition error: {e}")
        return None

def listen_offline_vosk(audio_data):
    """Offline speech recognition using Vosk from speech_recognition AudioData"""
    if not VOSK_AVAILABLE or not vosk_recognizer:
        return None
    
    try:
        # Convert AudioData to raw bytes
        # speech_recognition provides audio in different formats
        # We need 16kHz mono PCM for Vosk
        wav_data = audio_data.get_wav_data()
        
        # Skip WAV header (44 bytes) to get raw PCM data
        if len(wav_data) > 44:
            raw_audio = wav_data[44:]
            
            vosk_recognizer.SetWords(True)
            
            # Process audio in chunks
            chunk_size = 4000
            result_text = ""
            
            for i in range(0, len(raw_audio), chunk_size):
                chunk = raw_audio[i:i + chunk_size]
                if vosk_recognizer.AcceptWaveform(chunk):
                    result = json.loads(vosk_recognizer.Result())
                    if 'text' in result and result['text']:
                        result_text = result['text']
            
            # Get final result
            final_result = json.loads(vosk_recognizer.FinalResult())
            if 'text' in final_result and final_result['text']:
                if result_text:
                    result_text += " " + final_result['text']
                else:
                    result_text = final_result['text']
            
            if result_text.strip():
                print(f"👤 You (Offline): {result_text}")
                return result_text.strip()
        
        return None
        
    except Exception as e:
        print(f"❌ Vosk recognition error: {e}")
        return None

def listen(timeout=5, phrase_time_limit=10):
    """Speech recognition routing to Google (Online) -> Vosk (Offline fallback)"""
    is_online = internet_monitor.is_online
    
    # If using Vosk stream (when offline)
    if not is_online:
        if not vosk_recognizer:
            if not initialize_vosk():
                speak("I am offline and offline speech recognition is not available.")
                return None
        print("📴 Offline mode: Using Vosk (local) STT...")
        result = listen_offline_vosk_stream(timeout, phrase_time_limit)
        return result

    try:
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=1)
            recognizer.dynamic_energy_threshold = True
            
            print("🎧 Listening for your command...")
            
            if jarvis_signals:
                jarvis_signals.set_state.emit("listening")
            try:
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
            finally:
                if jarvis_signals:
                    jarvis_signals.set_state.emit("idle")
            
            # Primary Online: Google
            if is_online:
                print("🌐 Online mode: Using Google Speech Recognition...")
                query = listen_online(audio)
                return query
                
            return None
            
    except sr.WaitTimeoutError:
        print("⏱️  Listening timeout - no speech detected")
        return None
    except Exception as e:
        print(f"❌ Listening error: {e}")
        speak("Sorry, I encountered an error with the microphone.")
        return None

# ✅ Fixed Gemini call with improved error handling
def ask_ollama(prompt):
    """Query local Ollama instance"""
    if not OLLAMA_AVAILABLE:
        return None
        
    try:
        model_name = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
        response = ollama.chat(model=model_name, messages=[
            {
                'role': 'user',
                'content': f"You are Maxi, an assistant like Siri. Be extremely concise. Answer in one short direct sentence. User: {prompt}",
            },
        ])
        return response['message']['content']
    except Exception as e:
        print(f"❌ Ollama Error: {e}")
        return None

def ask_ai(prompt):
    """Query AI (Gemini Online -> Ollama fallback)"""
    
    # 1. Try Gemini if Online
    if internet_monitor.is_online and model:
        try:
            # Extremely concise prompt for Siri-like behavior
            enhanced_prompt = f"""You are Maxi, a helpful voice assistant like Siri. 
Be extremely concise and direct. Answer the user's question in one single, short sentence.
User question: {prompt}"""
            
            response = model.generate_content(
                [enhanced_prompt],
                generation_config=genai.types.GenerationConfig(
                    max_output_tokens=60, # Further reduced for conciseness
                    temperature=0.7
                )
            )
            return response.text.strip()
        except Exception as e:
            print(f"❌ Gemini Error: {e}")
            # Fallback to Ollama
    
    # 2. Try Ollama (Fallback if offline or Gemini fails)
    if OLLAMA_AVAILABLE:
        print("🔄 Falling back to local brain (Ollama)...")
        response = ask_ollama(prompt)
        if response:
            return response
        if not internet_monitor.is_online:
            return "I am offline and my local brain is not available."
        
    # 3. Fallback
    return "Sorry, I'm having trouble connecting to my brain right now."

def generate_email_body(subject):
    """Generates a professional email body using Gemini based on a subject."""
    if not internet_monitor.is_online or not model:
        if OLLAMA_AVAILABLE:
            return ask_ollama(f"Write a professional and concise email body for the subject: '{subject}'") or "Offline: Could not generate email body."
        return "Offline: Could not generate email body."
    
    try:
        prompt = f"Write a professional and concise email body for the subject: '{subject}'. Do not include the subject line or headers, just the body text."
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        print(f"❌ Gemini Email Error: {e}")
        if OLLAMA_AVAILABLE:
            return ask_ollama(f"Write a professional and concise email body for the subject: '{subject}'") or f"Could not generate email body for '{subject}'."
        return f"Could not generate email body for '{subject}'."

def classify_intent(command):
    cmd_lower = command.lower().strip()
    
    # Fast reliable bypasses to prevent LLM hallucinations and speed up response
    # These are sites that strictly should open in a browser
    web_only = [
        "youtube", "google", "email", "gmail", "chatgpt", "github", 
        "stackoverflow", "amazon", "reddit", "facebook"
    ]
    
    if cmd_lower.startswith("open "):
        target = cmd_lower.replace("open ", "", 1).strip()
        if target in web_only:
            return {"intent": "open_website", "target": target}
        else:
            # For everything else (WhatsApp, Spotify, Calculator, VS Code), use Windows search
            return {"intent": "open_app", "target": target}
            
    if cmd_lower.startswith("play") and "youtube" not in cmd_lower:
        # e.g., "play song"
        target = cmd_lower.replace("play", "", 1).strip()
        return {"intent": "youtube_search", "target": target}
        
    # Robust fast bypass for WhatsApp messaging
    if "whatsapp" in cmd_lower and not cmd_lower.startswith("open "):
        # Almost all other phrasing involving "whatsapp" implies sending a message
        return {"intent": "send_whatsapp", "target": cmd_lower}
        
    # Fast bypass for OS / System commands
    system_cmds = [
        "volume", "mute", "unmute", "brightness", "shut down", 
        "shutdown", "lock screen", "screenshot", "screen shot"
    ]
    if any(k in cmd_lower for k in system_cmds):
        return {"intent": "system_command", "target": cmd_lower}

    media_cmds = ["pause", "resume", "next track", "previous track", "skip track"]
    if any(k in cmd_lower for k in media_cmds):
        return {"intent": "media_control", "target": cmd_lower}

    if not OLLAMA_AVAILABLE:
        # Rule-based fallback if LLM routing fails or isn't available
        return {"intent": "chat", "target": command}
        
    prompt = f"""You are an intent classifier for a voice assistant.
Classify the user command into an intent and extract the target. The target MUST be a single string, NEVER a JSON object or list.

Available Intents: 
- open_website: For simply opening websites without searching (e.g., 'open youtube', 'open spotify'). DO NOT USE for 'open whatsapp'.
- youtube_search: CRITICAL: Use this if the user wants to PLAY or SEARCH something ON YouTube.
- send_email: For sending emails.
- send_whatsapp: For SENDING WhatsApp messages to a contact (e.g. 'send message to mom').
- open_app: For launching local Windows applications.
- media_control: For playing/pausing music, next/prev track.
- system_command: For shutdown, lock screen, screenshot, volume control.
- chat: For general questions or anything else not covered above.

User command: "{command}"

Respond ONLY with valid JSON in this exact format, where target is a single string:
{{"intent": "...", "target": "..."}}
"""
    try:
        model_name = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
        response = ollama.chat(model=model_name, messages=[
            {'role': 'user', 'content': prompt}
        ])
        content = response['message']['content'].strip()
        
        # Clean markdown if present
        if content.startswith('```json'):
            content = content.replace('```json', '').replace('```', '').strip()
        elif content.startswith('```'):
            content = content.replace('```', '').strip()
            
        return json.loads(content)
    except Exception as e:
        print(f"❌ Intent Classification Error: {e}")
        # Rule-based fallback if LLM routing fails
        cmd_lower = command.lower().strip()
        if cmd_lower.startswith("open "):
            target = cmd_lower.replace("open ", "", 1).strip()
            return {"intent": "open_website", "target": target}
        elif cmd_lower.startswith("play "):
            target = cmd_lower.replace("play ", "", 1).strip()
            return {"intent": "youtube_search", "target": target}
        elif cmd_lower.startswith("send email"):
            target = cmd_lower.replace("send email", "", 1).strip()
            return {"intent": "send_email", "target": target}
        elif cmd_lower.startswith("send message to") or cmd_lower.startswith("whatsapp"):
            target = cmd_lower.replace("send message to", "").replace("whatsapp", "").strip()
            return {"intent": "send_whatsapp", "target": target}
            
        return {"intent": "chat", "target": command}

def execute_command(command):
    """Executes a single command using Local LLM Routing"""
    # NLP Pre-processing: Remove common conversational prefixes
    prefixes = [
        "i want to ", "can you ", "please ", "could you ", "maxi ", "hey maxi ", 
        "just ", "asking to ", "would you "
    ]
    
    cleaned_command = command.lower()
    for prefix in prefixes:
        if cleaned_command.startswith(prefix):
            cleaned_command = cleaned_command.replace(prefix, "", 1).strip()
            
    print(f"🧠 Routing command locally with Ollama: '{cleaned_command}'")
    classification = classify_intent(cleaned_command)
    print(f"📊 Intent classified as: {classification}")
    
    intent = classification.get("intent", "chat")
    target = classification.get("target", "")
    
    # Failsafe if the LLM hallucinated a dict/list for the target
    if isinstance(target, dict):
        target = " ".join(str(v) for v in target.values())
    elif isinstance(target, list):
        target = " ".join(str(x) for x in target)
        
    target_lower = str(target).lower() if target else ""
    
    response_text = ""
    executed = False

    if intent == "open_website":
        web_shortcuts = {
            "youtube": "https://www.youtube.com",
            "google": "https://www.google.com",
            "email": "https://mail.google.com",
            "gmail": "https://mail.google.com",
            "chatgpt": "https://chat.openai.com",
            "github": "https://github.com",
            "stackoverflow": "https://stackoverflow.com",
            "netflix": "https://www.netflix.com",
            "amazon": "https://www.amazon.com",
            "linkedin": "https://www.linkedin.com",
            "twitter": "https://twitter.com",
            "x": "https://twitter.com",
            "instagram": "https://www.instagram.com",
            "facebook": "https://www.facebook.com",
            "whatsapp": "https://web.whatsapp.com",
            "reddit": "https://www.reddit.com",
            "spotify": "https://open.spotify.com",
            "twitch": "https://www.twitch.tv"
        }
        
        url = ""
        # Look for partial matches in the target
        matched_site = None
        for site, site_url in web_shortcuts.items():
            if site in target_lower:
                matched_site = site
                url = site_url
                break
                
        if not matched_site:
            domain = target_lower.replace(" ", "")
            if not domain:
                domain = "google.com" # fallback
            elif "." not in domain:
                domain += ".com"
            url = f"https://www.{domain}"
            matched_site = domain
            
        response_text = f"Opening {matched_site.capitalize()}."
        speak(response_text)
        webbrowser.open(url)
        executed = True

    elif intent == "youtube_search":
        response_text = f"Searching YouTube for {target}..."
        speak(response_text)
        result = play_youtube(target)
        if result['status'] == 'success':
            response_text = f"Playing {result['title']} on YouTube."
            speak(f"Playing {result['title']}.") 
        else:
            response_text = "Sorry, I couldn't find that video."
            speak(response_text)
        executed = True

    elif intent == "open_app":
        response_text = f"Opening {target}."
        search_and_open_app(target)
        executed = True

    elif intent == "media_control":
        if "next" in target_lower or "skip" in target_lower:
            media_control("next")
            response_text = "Skipping track."
        elif "prev" in target_lower or "back" in target_lower:
            media_control("previous")
            response_text = "Previous track."
        else:
            media_control("play_pause")
            response_text = "Media toggled."
        speak(response_text)
        executed = True

    elif intent == "system_command":
        if "shut" in target_lower or "off" in target_lower:
            response_text = "Shutting down your PC."
            speak(response_text)
            os.system("shutdown /s /t 1")
        elif "lock" in target_lower:
            lock_screen()
            response_text = "Locking your computer."
        elif "screen" in target_lower or "capture" in target_lower:
            path = take_screenshot()
            response_text = f"Screenshot taken and saved to {path}." if path else "Sorry, I couldn't take a screenshot."
        elif "up" in target_lower or "increase" in target_lower:
            if "brightness" in target_lower:
                change_brightness("up")
                response_text = "Increasing brightness."
                speak(response_text)
            else:
                change_volume("up")
                response_text = "Increasing volume."
                speak(response_text)
        elif "down" in target_lower or "decrease" in target_lower:
            if "brightness" in target_lower:
                change_brightness("down")
                response_text = "Decreasing brightness."
                speak(response_text)
            else:
                change_volume("down")
                response_text = "Decreasing volume."
                speak(response_text)
        elif "unmute" in target_lower:
            change_volume("unmute")
            response_text = "Volume unmuted."
            speak(response_text)
        elif "mute" in target_lower:
            change_volume("mute")
            response_text = "Volume muted."
            speak(response_text)
        executed = True
        
    elif intent == "send_whatsapp":
        # Target usually contains something like "mom saying hello"
        parts = target_lower.split(" saying ", 1)
        if len(parts) == 1:
            parts = target_lower.split(" message ", 1)
            
        if len(parts) == 2:
            recipient = parts[0].strip()
            message = parts[1].strip()
        else:
            # Maybe the command itself parsed better
            if " to " in cleaned_command:
                message_part, recipient_part = cleaned_command.rsplit(" to ", 1)
                recipient = recipient_part.replace("on whatsapp", "").replace("in whatsapp", "").strip()
                # Ensure we strip 'message' or 'send' prefixes properly
                message = message_part.replace("message", "", 1).replace("send", "", 1).strip()
            else:
                recipient = target
                message = ""
                
        # Existing Whatsapp contacts mapping logic can reside in whatsapp_client ideally, 
        # but let's do a simple pass-through to existing fallback
        if recipient and message:
            speak(f"Sending WhatsApp message to {recipient}")
            success = whatsapp_client.send_whatsapp_message(recipient, message)
            if success:
                response_text = "Message sent successfully."
                speak(response_text)
            else:
                response_text = "Failed to send WhatsApp message."
                speak(response_text)
        else:
            speak("I couldn't clearly parse the recipient or message from that command.")
        executed = True
        
    elif intent == "send_email":
        # Target usually contains something like "bob about meeting"
        recipient_email = target
        subject = "No Subject"
        if " about " in target_lower:
            recipient_email, subject = target_lower.split(" about ", 1)
        elif " with subject " in target_lower:
            recipient_email, subject = target_lower.split(" with subject ", 1)
            
        # Strip trailing intro words
        if recipient_email.startswith("to "):
            recipient_email = recipient_email[3:].strip()
            
        # Natural speech to text symbol conversions
        recipient_email = recipient_email.replace(" at the rate ", "@").replace(" at ", "@").replace(" dot ", ".")
        recipient_email = recipient_email.strip().replace(" ", "")
        
        # Auto-append .com for standard domains if the user forgot or stt omitted it
        if any(recipient_email.endswith(domain) for domain in ["@gmail", "@yahoo", "@outlook", "@hotmail", "@icloud"]):
            recipient_email += ".com"
        
        if "@" not in recipient_email or "." not in recipient_email:
            speak(f"I'm sorry, '{recipient_email}' doesn't look like a valid email address.")
        else:
            speak(f"Generating content for email to {recipient_email} regarding {subject}...")
            
            # Generate body using Gemini (this still uses API since it's full generation)
            body = generate_email_body(subject)
            
            speak(f"Sending email now.")
            success, msg = email_client.send_email(recipient_email, subject, body)
            
            if success:
                response_text = f"Email sent to {recipient_email}."
                speak(response_text)
            else:
                response_text = f"Failed to send email: {msg}"
                speak(response_text)
        executed = True

    return executed, response_text

def run_maxi():
    utterance = listen()
    if utterance:
        utterance_lower = utterance.lower()
        
        # Smart Split Logic
        # We split by " and " but we want to avoid splitting things like "rock and roll"
        # Heuristic: split if the word after "and" is a command starter
        
        potential_commands = utterance_lower.split(" and ")
        final_commands = []
        
        # Command starters (verbs/keywords) that likely start a new independent command
        command_starters = [
            "open", "launch", "shutdown", "increase", "decrease", "mute", "unmute",
            "take", "screenshot", "lock", "pause", "play", "next", "previous", "send"
        ]
        
        if potential_commands:
            current_command = potential_commands[0]
            
            for part in potential_commands[1:]:
                # Check if this part starts with a known command verb
                is_new_command = any(part.strip().startswith(starter) for starter in command_starters)
                
                if is_new_command:
                    final_commands.append(current_command)
                    current_command = part
                else:
                    # It's likely part of the previous command (e.g. "play rock and roll")
                    current_command += " and " + part
            
            final_commands.append(current_command)
        
        # Execute commands
        for cmd in final_commands:
            print(f"🤖 Processing command: {cmd}")
            executed, response = execute_command(cmd)
            
            # If not a recognized local command, and it's solely one command in the list, ask AI
            # If we have multiple commands, we probably shouldn't send partial sentence fragments to AI unless specifically asked?
            # Current logic: if it's not a command, send to AI.
            if not executed:
                # If we have multiple segments and one isn't a command, it might be chat.
                # If the user said "open youtube and tell me a joke", first part executes, second part goes to AI.
                response_text = ask_ai(cmd)
                speak(response_text)
                
            # Log history
            if executed or response: # if executed or we got an AI response
                history_manager.add_entry(cmd, response if not executed else response)

# Wake Word Listener
def wake_word_listener():
    """Listen for wake word using Porcupine with error handling"""
    wake_word = os.getenv("WAKE_WORD", "jarvis").lower()
    
    try:
        porcupine = pvporcupine.create(
            access_key=PORCUPINE_ACCESS_KEY,
            keywords=[wake_word]  # ✅ Configurable wake word
        )
    except Exception as e:
        print(f"❌ Error initializing Porcupine: {e}")
        print("⚠️  Make sure PORCUPINE_ACCESS_KEY is set in .env file")
        return

    try:
        pa = pyaudio.PyAudio()
        audio_stream = pa.open(
            rate=porcupine.sample_rate,
            channels=1,
            format=pyaudio.paInt16,
            input=True,
            frames_per_buffer=porcupine.frame_length
        )

        print(f"🎤 Listening for 'Hey {wake_word.capitalize()}'...")
        print("💡 Press Ctrl+C to stop")

        try:
            while True:
                pcm = audio_stream.read(porcupine.frame_length, exception_on_overflow=False)
                pcm = struct.unpack_from("h" * porcupine.frame_length, pcm)

                keyword_index = porcupine.process(pcm)
                if keyword_index >= 0:
                    print("🎯 Wake word detected!")
                    speak("Yes, I'm listening...")
                    run_maxi()
        except KeyboardInterrupt:
            print("\n🛑 Stopped by user.")
            speak("Goodbye!")
        finally:
            audio_stream.close()
            pa.terminate()
            porcupine.delete()
    except Exception as e:
        print(f"❌ Error in wake word listener: {e}")
        speak("Sorry, there was an error with the wake word detection.")

# Start the Assistant
def start_jarvis():
    print("=" * 50)
    print("🤖 Jarvis Voice Assistant - Starting...")
    print("=" * 50)
    
    # Validate essential components before starting
    if not GOOGLE_API_KEY:
        print("⚠️  WARNING: GOOGLE_API_KEY not configured!")
        print("   Some features may not work properly.")
        print()
    
    if not engine:
        print("⚠️  WARNING: TTS engine failed to initialize!")
        print("   Voice responses may not work.")
        print()
    
    # Initialize Vosk for offline STT (if available)
    print("📥 Initializing offline speech recognition...")
    if initialize_vosk():
        print("   ✅ Offline STT ready (Vosk)")
    else:
        print("   ⚠️  Offline STT unavailable (install Vosk and download model)")
    
    # Start internet monitor
    print("🌐 Starting background internet monitor...")
    internet_monitor.start()
    
    if internet_monitor.is_online:
        print("   ✅ Internet connection: Available (Online STT enabled)")
    else:
        print("   📴 Internet connection: Not available (Offline STT only)")
    
    print()
    print("✅ Initialization complete. Starting wake word listener...")
    print()
    
    wake_word_listener()

class JarvisAudioWorker(QThread):
    def run(self):
        start_jarvis()

if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    import sys
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    
    jarvis_signals = JarvisUISignals()
    ui = GlowingOrb()
    
    # Safely connect cross-thread signals to UI slots
    jarvis_signals.set_state.connect(ui.set_state)
    ui.show()
    
    worker = JarvisAudioWorker()
    worker.start()
    
    sys.exit(app.exec())
