import os
import json
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Newport"
STATE_FILE = "state.json"
BBC_TABLE_URL = "https://" + "www.bbc.co.uk/sport/football/league-two/table"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            data = json.load(f)
            data.setdefault("active_matches", {})
            data.setdefault("finished", [])
            data.setdefault("newport_rank", None)
            return data
    return {"active_matches": {}, "finished": [], "newport_rank": None}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def send_discord(message):
    requests.post(WEBHOOK_URL, json={"content": message})

def get_bbc_team_rank(team_name):
    res = requests.get(BBC_TABLE_URL, headers=HEADERS, timeout=15)
    soup = BeautifulSoup(res.text, "html.parser")
    for row in soup.select("table tbody tr"):
        cols = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        if len(cols) >= 3 and any(team_name in col for col in cols):
            rank_digits = "".join(ch for ch in cols[0] if ch.isdigit())
            if rank_digits:
                pts = cols[-2]
                return int(rank_digits), pts
    return None, None

def get_bbc_matches(date_str):
    url = (
        "https://"
        + f"web-cdn.api.bbci.co.uk/wc-poll-data/container/sport-data-scores-fixtures"
        + f"?selectedEndDate={date_str}&selectedStartDate={date_str}"
        + "&todayDate=" + date_str
        + "&urn=urn%3Abbc%3Asportsdata%3Afootball%3Atournament%3Aleague-two&useSdApi=false"
    )
    res = requests.get(url, headers=HEADERS, timeout=15)
    print("BBC API Status:", res.status_code)
    data = res.json()
    matches = []

    for group in data.get("eventGroups", []):
        for sec in group.get("secondaryGroups", []):
            for ev in sec.get("events", []):
                home = ev.get("home", {})
                away = ev.get("away", {})
                h_name = home.get("fullName") or home.get("shortName")
                a_name = away.get("fullName") or away.get("shortName")
                h_score = home.get("score")
                a_score = away.get("score")
                status = ev.get("status", "")
                period = ev.get("periodLabel", {}).get("value", "") if isinstance(ev.get("periodLabel"), dict) else ""

                if h_name and a_name and h_score is not None and a_score is not None:
                    matches.append({
                        "id": str(ev.get("id") or f"{h_name}_vs_{a_name}"),
                        "home": h_name,
                        "away": a_name,
                        "h_goals": int(h_score),
                        "a_goals": int(a_score),
                        "status": f"{status} {period}".strip()
                    })
    return matches

def main():
    state = load_state()
    alerts = []

    # Temporarily hardcoded to 2026-12-12 for testing; change to line below after test:
    # date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    

    matches = get_bbc_matches(date_str)
    print(f"Found {len(matches)} matches on BBC Sport.")

    has_live_or_new_ft = False

    for m in matches:
        fix_id = m["id"]
        home, away = m["home"], m["away"]
        h_goals, a_goals = m["h_goals"], m["a_goals"]
        status = m["status"]
        current_score = f"{h_goals}-{a_goals}"
        is_ft = "POST" in status.upper() or "FT" in status.upper() or "FULL" in status.upper()

        if is_ft:
            if fix_id not in state["finished"]:
                has_live_or_new_ft = True
                prev = state["active_matches"].get(fix_id)
                if prev and prev["score"] != current_score:
                    alerts.append(f"⚽ **LATE GOAL!** (90+') **{home} {h_goals} - {a_goals} {away}**")
                alerts.append(f"🏁 **FULL TIME:** **{home} {h_goals} - {a_goals} {away}**")
                state["finished"].append(fix_id)
                state["active_matches"].pop(fix_id, None)
        else:
            has_live_or_new_ft = True
            prev = state["active_matches"].get(fix_id)
            if prev and prev["score"] != current_score:
                alerts.append(f"⚽ **GOAL!** ({status}) **{home} {h_goals} - {a_goals} {away}**")
            state["active_matches"][fix_id] = {"score": current_score}

    if not has_live_or_new_ft:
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
    
