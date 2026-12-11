import anthropic
import pyttsx3                      # text -> speech (works offline)
import sounddevice as sd            # records from the microphone
import speech_recognition as sr     # speech -> text
from dotenv import load_dotenv

load_dotenv()  # reads ANTHROPIC_API_KEY from the .env file

MODEL = "claude-haiku-5-5"   # fast replies matter for voice
LISTEN_SECONDS = 5           # how long to record each time
SAMPLE_RATE = 16000          # 16,000 sound samples per second
LANGUAGE = "en-IN"           # Indian English accent (try "kn-IN" for Kannada, "hi-IN" for Hindi)

client = anthropic.Anthropic()
recognizer = sr.Recognizer()

SYSTEM_PROMPT = (
    "You are Jarvis, a friendly voice assistant for engineering students. "
    "Your answer will be READ ALOUD, so: reply in 1-3 short sentences, "
    "no bullet points, no markdown, no emojis, no code."
)


# ---------- EARS: microphone -> text ----------
def listen():
    input("\n🎤 Press Enter and speak...")
    print(f"   Listening for {LISTEN_SECONDS} seconds...")
    audio = sd.rec(int(LISTEN_SECONDS * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                   channels=1, dtype="int16")
    sd.wait()  # wait until recording is finished

    # Wrap the raw sound in the format SpeechRecognition understands
    audio_data = sr.AudioData(audio.tobytes(), SAMPLE_RATE, 2)
    try:
        # Free Google speech service: the audio is sent to Google to turn into text
        return recognizer.recognize_google(audio_data, language=LANGUAGE)
    except sr.UnknownValueError:
        return None  # could not understand


# ---------- BRAIN: text -> answer ----------
def think(conversation):
    response = client.messages.create(
        model=MODEL,
        max_tokens=1000,
        system=SYSTEM_PROMPT,
        messages=conversation,
        output_config={"effort": "low"},
    )
    if response.stop_reason == "refusal":
        return "Sorry, I can't help with that."
    return "".join(block.text for block in response.content if block.type == "text")


# ---------- MOUTH: text -> speech ----------
def speak(text):
    print(f"🤖 Jarvis: {text}")
    engine = pyttsx3.init()          # a fresh engine each time avoids a Windows freeze
    engine.setProperty("rate", 175)  # speaking speed
    engine.say(text)
    engine.runAndWait()
    engine.stop()


def main():
    print("=== Voice Assistant (Jarvis) ===")
    print("Say 'bye' or 'stop' to finish.")
    conversation = []  # memory, so you can ask follow-up questions
    speak("Hello! I am Jarvis. How can I help you?")

    while True:
        try:
            text = listen()
        except sr.RequestError:
            speak("I cannot reach the speech service. Please check the internet.")
            continue
        except sd.PortAudioError:
            print("No microphone found. Plug one in and try again.")
            break

        if not text:
            speak("Sorry, I did not catch that. Please try again.")
            continue
        print(f"🧑 You said: {text}")

        if any(word in text.lower() for word in ["bye", "stop", "exit"]):
            speak("Goodbye! All the best for your studies.")
            break

        conversation.append({"role": "user", "content": text})
        try:
            reply = think(conversation)
        except anthropic.AuthenticationError:
            print("Invalid API key. Check ANTHROPIC_API_KEY in your .env file.")
            break
        except (anthropic.APIStatusError, anthropic.APIConnectionError):
            conversation.pop()  # forget the question that failed
            speak("Sorry, I could not reach my brain. Please try again.")
            continue

        conversation.append({"role": "assistant", "content": reply})
        speak(reply)


if __name__ == "__main__":
    main()
