import base64
from pathlib import Path

import anthropic
import cv2                          # webcam: pip install opencv-python
import sounddevice as sd
import speech_recognition as sr

# Reuse the ears and mouth from the voice assistant
from voice_assistant import listen, speak

MODEL = "claude-sonnet-5-5"  # Sonnet is great at understanding photos
PHOTO_FILE = Path(__file__).parent / "last_photo.jpg"
CAMERA = 0                   # 0 = built-in webcam, 1 = USB camera

client = anthropic.Anthropic()

SYSTEM_PROMPT = (
    "You are Jarvis, a friendly assistant with eyes. You get a webcam photo and a "
    "spoken question. Answer about what you can see. If you are not sure, say so. "
    "Your answer is READ ALOUD: 1-3 short sentences, no markdown, no emojis."
)


# ---------- EYES: webcam -> photo ----------
def take_photo():
    camera = cv2.VideoCapture(CAMERA, cv2.CAP_DSHOW)  # DSHOW opens faster on Windows
    if not camera.isOpened():
        raise RuntimeError("Cannot open the webcam. Is another app (Zoom, Teams) using it?")
    for _ in range(10):  # skip the first frames: the camera needs a moment to adjust light
        camera.read()
    ok, frame = camera.read()
    camera.release()
    if not ok:
        raise RuntimeError("The webcam did not return a picture.")

    # Make it smaller: faster upload and cheaper
    height, width = frame.shape[:2]
    if width > 1024:
        frame = cv2.resize(frame, (1024, int(height * 1024 / width)))

    cv2.imwrite(str(PHOTO_FILE), frame)  # save it so students can see what the AI saw
    cv2.imshow("What Jarvis sees", frame)
    cv2.waitKey(1500)                    # show the photo for 1.5 seconds
    cv2.destroyAllWindows()

    _, jpg = cv2.imencode(".jpg", frame)
    return base64.standard_b64encode(jpg.tobytes()).decode("utf-8")


# ---------- BRAIN: photo + question -> answer ----------
def look_and_answer(photo, question):
    response = client.messages.create(
        model=MODEL,
        max_tokens=1000,
        system=SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image",
                 "source": {"type": "base64", "media_type": "image/jpeg", "data": photo}},
                {"type": "text", "text": question},
            ],
        }],
        output_config={"effort": "low"},
    )
    if response.stop_reason == "refusal":
        return "Sorry, I can't help with that."
    return "".join(block.text for block in response.content if block.type == "text")


def main():
    print("=== Jarvis with Eyes (webcam + voice) ===")
    print("Hold something up to the camera, press Enter and ask:")
    print("  'What am I holding?'  'What colour is my shirt?'  'Read this text'")
    print("  'How many fingers am I showing?'   Say 'bye' to finish.")
    speak("Hello! I am Jarvis. Show me something and ask me about it.")

    while True:
        try:
            question = listen()
        except sr.RequestError:
            speak("I cannot reach the speech service. Please check the internet.")
            continue
        except sd.PortAudioError:
            print("No microphone found. Plug one in and try again.")
            break

        if not question:
            speak("Sorry, I did not catch that.")
            continue
        print(f"🧑 You said: {question}")
        if any(word in question.lower() for word in ["bye", "stop", "exit"]):
            speak("Goodbye!")
            break

        try:
            print("📸 Taking a photo...")
            photo = take_photo()
            print("🧠 Thinking...")
            answer = look_and_answer(photo, question)
        except RuntimeError as e:
            print(e)
            speak("I cannot see anything. Please check the webcam.")
            continue
        except anthropic.AuthenticationError:
            print("Invalid API key. Check ANTHROPIC_API_KEY in your .env file.")
            break
        except (anthropic.APIStatusError, anthropic.APIConnectionError):
            speak("Sorry, I could not reach my brain. Please try again.")
            continue

        speak(answer)


if __name__ == "__main__":
    main()
