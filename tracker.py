import os
import json
import requests

API_KEY = os.environ["API_FOOTBALL_KEY"].strip()
WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Newport"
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
    alerts = []
    standings_res = requests.get(
        f"{BASE_URL}/standings?league={LEAGUE_ID}&season={SEASON}",
        headers=HEADERS
    ).json()

    print("Standings Response:", json.dumps(standings_res))
    raw_res = requests.get(
        f"{BASE_URL}/fixtures?league=42&live=all",
        headers=HEADERS
    )
    print("Requests remaining today:", raw_res.headers.get("x-ratelimit-requests-remaining"))
    print("Status Code:", raw_res.status_code)
    live_res = raw_res.json()

    live_fixtures = live_res.get("response", [])
    if not live_fixtures:
        print("No live matches right now.")
        return

    for match in live_fixtures:
        fix_id = str(match["fixture"]["id"])
        home = match["teams"]["home"]["name"]
        away = match["teams"]["away"]["name"]
        h_goals = match["goals"]["home"] or 0
        a_goals = match["goals"]["away"] or 0
        elapsed = match["fixture"]["status"]["elapsed"]
        current_score = f"{h_goals}-{a_goals}"

        prev_score = state["scores"].get(fix_id)
        if prev_score and prev_score != current_score:
            alerts.append(f"⚽ **GOAL!** ({elapsed}') **{home} {h_goals} - {a_goals} {away}**")

        state["scores"][fix_id] = current_score

    standings_res = requests.get(
        f"{BASE_URL}/standings?league=42&season=2026",
        headers=HEADERS
    ).json()

    try:
        table = standings_res["response"][0]["league"]["standings"][0]
        for row in table:
            if TARGET_TEAM in row["team"]["name"]:
                rank = row["rank"]
                pts = row["points"]
                prev_rank = state.get("newport_rank")

                if prev_rank and rank != prev_rank:
                    direction = "📈 UP" if rank < prev_rank else "📉 DOWN"
                    alerts.append(
                        f"{direction} **Live Table Shift:** **{TARGET_TEAM}** moved from **{prev_rank}th** to **{rank}th** ({pts} pts)."
                    )
                state["newport_rank"] = rank
                break
    except (IndexError, KeyError):
        pass

    if alerts:
        send_discord("\n".join(alerts))
    else:
        send_discord("⏱️ **NO CHANGES**")
    save_state(state)

if __name__ == "__main__":
    main()
