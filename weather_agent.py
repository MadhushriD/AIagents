import json
import urllib.parse
import urllib.request

import anthropic
from dotenv import load_dotenv

load_dotenv()  # reads ANTHROPIC_API_KEY from the .env file

MODEL = "claude-haiku-5-5"

client = anthropic.Anthropic()

SYSTEM_PROMPT = (
    "You are a helpful weather assistant. Use the get_weather tool to get real "
    "forecasts, then give practical advice (umbrella, sunscreen, jacket) in 2-4 "
    "short sentences."
)

# ---------- The tool: a normal Python function ----------
# Open-Meteo is free and needs no API key.

def fetch_json(url):
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def get_weather(city):
    # Step 1: city name -> latitude/longitude
    query = urllib.parse.urlencode({"name": city, "count": 1})
    places = fetch_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    if not places.get("results"):
        return {"error": f"City '{city}' not found."}
    place = places["results"][0]

    # Step 2: latitude/longitude -> 3-day forecast
    query = urllib.parse.urlencode({
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "daily": "temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max,precipitation_sum",
        "timezone": "auto",
        "forecast_days": 3,
    })
    forecast = fetch_json(f"https://api.open-meteo.com/v1/forecast?{query}")
    daily = forecast["daily"]

    days = []
    for i, date in enumerate(daily["time"]):
        days.append({
            "date": date,
            "max_temp_c": daily["temperature_2m_max"][i],
            "min_temp_c": daily["temperature_2m_min"][i],
            "rain_chance_percent": daily["precipitation_probability_max"][i],
            "rain_mm": daily["precipitation_sum"][i],
        })
    return {"city": place["name"], "country": place.get("country"), "forecast": days}


# ---------- Tell Claude the tool exists ----------
TOOLS = [{
    "name": "get_weather",
    "description": "Get today's and the next 2 days' weather forecast for a city.",
    "input_schema": {
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "City name, e.g. Vijayapura"},
        },
        "required": ["city"],
        "additionalProperties": False,
    },
    "strict": True,
}]


# ---------- The agent loop ----------
def run_agent(question):
    messages = [{"role": "user", "content": question}]

    while True:
        response = client.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            output_config={"effort": "low"},
        )

        # Claude is done: return its final answer
        if response.stop_reason != "tool_use":
            if response.stop_reason == "refusal":
                return "Sorry, I can't help with that request."
            return "".join(b.text for b in response.content if b.type == "text")

        # Claude wants to use a tool: run it and send back the result
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                city = block.input["city"]
                print(f"  [Agent is checking the weather for {city}...]")
                try:
                    output = get_weather(city)
                except Exception as e:
                    output = {"error": f"Weather service failed: {e}"}
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(output),
                })
        messages.append({"role": "user", "content": results})


def main():
    print("=== Weather Agent === (type 'exit' to stop)")
    print("Try: Should I carry an umbrella in Vijayapura tomorrow?\n")
    while True:
        question = input("You: ").strip()
        if not question:
            continue
        if question.lower() in ["exit", "quit"]:
            print("Goodbye!")
            break

        try:
            reply = run_agent(question)
        except anthropic.AuthenticationError:
            print("Invalid API key. Check ANTHROPIC_API_KEY in your .env file.")
            break
        except anthropic.APIStatusError as e:
            print(f"API error {e.status_code}: {e.message}\n")
            continue
        except anthropic.APIConnectionError:
            print("Network error. Check your internet connection.\n")
            continue

        print(f"\nAgent: {reply}\n")


if __name__ == "__main__":
    main()
