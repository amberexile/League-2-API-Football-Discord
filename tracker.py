import os
import json
import requests
from bs4 import BeautifulSoup

API_KEY = os.environ["API_FOOTBALL_KEY"].strip()
WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Newport"
LEAGUE_ID = 42
STATE_FILE = "state.json"
API_BASE = "https://" + "v3.football.api-sports.io"
BBC_TABLE_URL = "https://" + "www.bbc.co.uk/sport/football/league-two/table"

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

def get_bbc_team_rank(team_name):
    res = requests.get(BBC_TABLE_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    soup = BeautifulSoup(res.text, "html.parser")
    for row in soup.select("table tbody tr"):
        cols = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        if len(cols) >= 3 and any(team_name in col for col in cols):
            rank_digits = "".join(ch for ch in cols[0] if ch.isdigit())
            if rank_digits:
                pts = cols[-2]
                return int(rank_digits), pts
    return None, None

def main():
    state = load_state()
    alerts = []

    raw_res = requests.get(
        f"{API_BASE}/fixtures?league={LEAGUE_ID}&live=all",
        headers=HEADERS
    )
    live_res = raw_res.json()

    live_fixtures = live_res.get("response", [])
    rank, pts = get_bbc_team_rank(TARGET_TEAM)
    print("BBC Newport Rank:", rank, "Pts:", pts)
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

    rank, pts = get_bbc_team_rank(TARGET_TEAM)
    if rank is not None:
        prev_rank = state.get("newport_rank")
        if prev_rank and rank != prev_rank:
            direction = "📈 UP" if rank < prev_rank else "📉 DOWN"
            alerts.append(
                f"{direction} **Live Table Shift:** **{TARGET_TEAM}** moved from **{prev_rank}th** to **{rank}th** ({pts} pts)."
            )
        state["newport_rank"] = rank

    if alerts:
        send_discord("\n".join(alerts))
    else:
        send_discord("⏱️ **NO CHANGES**")
    save_state(state)

if __name__ == "__main__":
    main()
