import os
import json
from datetime import datetime, timezone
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
            data = json.load(f)
            data.setdefault("scores", {})
            data.setdefault("finished", [])
            data.setdefault("newport_rank", None)
            return data
    return {"scores": {}, "finished": [], "newport_rank": None}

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
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    raw_res = requests.get(
        f"{API_BASE}/fixtures?league={LEAGUE_ID}&date={today_str}",
        headers=HEADERS
    )
    fixtures = raw_res.json().get("response", [])

    live_statuses = {"1H", "HT", "2H", "ET", "BT", "P", "LIVE"}
    finished_statuses = {"FT", "AET", "PEN"}

    has_active_or_newly_finished = False

    for match in fixtures:
        fix_id = str(match["fixture"]["id"])
        status = match["fixture"]["status"]["short"]
        elapsed = match["fixture"]["status"]["elapsed"]
        home = match["teams"]["home"]["name"]
        away = match["teams"]["away"]["name"]
        h_goals = match["goals"]["home"] or 0
        a_goals = match["goals"]["away"] or 0
        current_score = f"{h_goals}-{a_goals}"

        if status in live_statuses:
            has_active_or_newly_finished = True
            prev_score = state["scores"].get(fix_id)
            if prev_score and prev_score != current_score:
                alerts.append(f"⚽ **GOAL!** ({elapsed}') **{home} {h_goals} - {a_goals} {away}**")
            state["scores"][fix_id] = current_score

        elif status in finished_statuses and fix_id not in state["finished"]:
            has_active_or_newly_finished = True
            prev_score = state["scores"].get(fix_id)
            if prev_score and prev_score != current_score:
                alerts.append(f"⚽ **LATE GOAL!** (90+') **{home} {h_goals} - {a_goals} {away}**")
            alerts.append(f"🏁 **FULL TIME:** **{home} {h_goals} - {a_goals} {away}**")
            state["scores"][fix_id] = current_score
            state["finished"].append(fix_id)

    # Exit quietly if no games are live and no games just finished
    if not has_active_or_newly_finished:
        print("No live or newly finished League Two matches right now.")
        return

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
