import os
import json
import requests

API_KEY = os.environ["API_FOOTBALL_KEY"].strip()
WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Newport"
LEAGUE_ID = 42
SEASON = 2026
STATE_FILE = "state.json"
BASE_URL = "https://" + "v3.football.api-sports.io"

HEADERS = {
    "x-apisports-key": API_KEY
}

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {"scores": {}, "newport_rank": None}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def send_discord(message):
    requests.post(WEBHOOK_URL, json={"content": message})

def main():
    state = load_state()

    standings_res = requests.get(
        f"{BASE_URL}/standings?league={LEAGUE_ID}&season={SEASON}",
        headers=HEADERS
    ).json()

    print("Errors:", standings_res.get("errors"))
    print("Results count:", standings_res.get("results"))

    try:
        table = standings_res["response"][0]["league"]["standings"][0]
        for row in table:
            if TARGET_TEAM in row["team"]["name"]:
                print("Found team:", row["team"]["name"], "Rank:", row["rank"])
                state["newport_rank"] = row["rank"]
                break
    except (IndexError, KeyError) as e:
        print("Table lookup failed:", e)

    save_state(state)

if __name__ == "__main__":
    main()
