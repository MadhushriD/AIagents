import anthropic
from dotenv import load_dotenv

load_dotenv()  # reads ANTHROPIC_API_KEY from the .env file

client = anthropic.Anthropic()

MODEL = "claude-haiku-5-5"
SYSTEM_PROMPT = (
    "Give Details about Cooking dish"
)

# MODEL = "claude-sonnet-5-5"
# SYSTEM_PROMPT = (
#     "You are a police sketch artist. You need to collect specific details "
#     "about this individual being sketched"
# )

# MODEL = "claude-opus-5-5"
# SYSTEM_PROMPT = (
#     "You are a police sketch artist. You need to collect specific details "
#     "about this individual being sketched"
# )


def ask_claude(messages):
    return client.beta.messages.create(
        model=MODEL,
        max_tokens=1000,
        system=SYSTEM_PROMPT,
        messages=messages,
        # If a safety check declines a request, retry it on a fallback model
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )


def main():
    conversation = []   # sent to Claude, so it remembers earlier answers
    chat_history = []   # used by the 'history' command

    while True:
        user_input = input("Provide specific details about food: ").strip()

        if not user_input:
            continue
        if user_input.lower() in ["exit", "quit"]:
            print("Goodbye!")
            break
        if user_input.lower() == "history":
            print("\n--- Chat History ---")
            for i, (u, b) in enumerate(chat_history):
                print(f"{i+1}. You: {u}\n ChatBot: {b}")
            print("--------------\n")
            continue

        messages = conversation + [{"role": "user", "content": user_input}]

        try:
            response = ask_claude(messages)
        except anthropic.AuthenticationError:
            print("Invalid API key. Check ANTHROPIC_API_KEY in your .env file.")
            break
        except anthropic.APIStatusError as e:
            print(f"API error {e.status_code}: {e.message}\n")
            continue
        except anthropic.APIConnectionError:
            print("Network error. Check your internet connection.\n")
            continue

        if response.stop_reason == "refusal":
            print("\nChatBot: Sorry, I can't help with that request.\n")
            continue

        reply = "".join(block.text for block in response.content if block.type == "text")
        conversation = messages + [{"role": "assistant", "content": response.content}]
        chat_history.append((user_input, reply))

        print("\nChatBot:", reply)
        print("To end chat, please type 'exit' or 'quit'. Type 'history' to view past conversations.\n")


if __name__ == "__main__":
    main()