import os
import json
import requests

API_KEY = os.environ["API_FOOTBALL_KEY"]
WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]
LEAGUE_ID = 42       # EFL League Two
SEASON = 2026        # Update to current start year of the season (e.g., 2026 for 2026/27)
TARGET_TEAM = "Newport County"
STATE_FILE = "state.json"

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

    # 1. Fetch Live League Two Fixtures (1 API Call)
   raw_res = requests.get(
        "https://api-sports.io",
        headers=HEADERS
    )
    print("Status Code:", raw_res.status_code)
    print("Raw Response:", raw_res.text)
    live_res = raw_res.json()

    live_fixtures = live_res.get("response", [])
    
    # Stop early if no League Two games are currently live (saves your daily API limit)
    if not live_fixtures:
        print("No live League Two matches right now.")
        return

    # 2. Check for Goal Alerts across all live matches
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

    # 3. Fetch Standings to check Newport County's Live Position (1 API Call)
    # Note: Verify if your API plan updates standings live; if not, calculate live points from base table + live_fixtures
    standings_res = requests.get(
        f"https://api-sports.io/standings?league={LEAGUE_ID}&={SEASON}",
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

    # 4. Post to Discord & Save State
    if alerts:
        send_discord("\n".join(alerts))
    save_state(state)

if __name__ == "__main__":
    main()
