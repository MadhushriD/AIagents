
import anthropic
from dotenv import load_dotenv

load_dotenv()

MODEL = "claude-sonnet-5-5"

client = anthropic.Anthropic()


def ask(prompt):
    response = client.messages.create(
        model=MODEL,
        max_tokens=500,
        messages=[
            {"role": "user", "content": prompt}
        ]
    )

    return "".join(
        block.text
        for block in response.content
        if block.type == "text"
    )


def main():
    print("Claude Sonnet Chatbot is ready!")
    print("Type 'exit' to stop.\n")

    while True:
        prompt = input("You: ").strip()

        if not prompt:
            continue

        if prompt.lower() in ["exit", "quit"]:
            print("Goodbye!")
            break

        try:
            reply = ask(prompt)
            print("\nClaude Sonnet:", reply, "\n")

        except anthropic.AuthenticationError:
            print("Invalid API key. Check your .env file.")
            break

        except anthropic.APIStatusError as e:
            print(f"API error {e.status_code}: {e.message}\n")

        except anthropic.APIConnectionError:
            print("Network error. Check your internet connection.\n")


if __name__ == "__main__":
    main()
