import anthropic
from dotenv import load_dotenv

load_dotenv()  # reads ANTHROPIC_API_KEY from the .env file

# An older model that still supports temperature
MODEL = "claude-haiku-4-5"

# Temperature only works on the older API version, so ask for it explicitly
client = anthropic.Anthropic(default_headers={"anthropic-version": "2023-06-01"})


def ask(prompt, temperature):
    response = client.messages.create(
        model=MODEL,
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
        # SDK 1.x and later has no temperature argument, so send it this way
        extra_body={"temperature": temperature},
    )
    return "".join(block.text for block in response.content if block.type == "text")


def read_temperature():
    while True:
        value = input("Temperature (0.0 to 1.0): ").strip()
        try:
            number = float(value)
        except ValueError:
            print("Please type a number, for example 0.7")
            continue
        if 0.0 <= number <= 1.0:
            return number
        print("It must be between 0.0 and 1.0")


def main():
    temperature = read_temperature()
    print("Type 'temp' to change the temperature, or 'exit' to stop.\n")

    while True:
        prompt = input("You: ").strip()

        if not prompt:
            continue
        if prompt.lower() in ["exit", "quit"]:
            print("Goodbye!")
            break
        if prompt.lower() == "temp":
            temperature = read_temperature()
            continue

        try:
            reply = ask(prompt, temperature)
        except anthropic.AuthenticationError:
            print("Invalid API key. Check ANTHROPIC_API_KEY in your .env file.")
            break
        except anthropic.APIStatusError as e:
            print(f"API error {e.status_code}: {e.message}\n")
            continue
        except anthropic.APIConnectionError:
            print("Network error. Check your internet connection.\n")
            continue

        print(f"\nClaude (temperature {temperature}): {reply}\n")


if __name__ == "__main__":
    main()