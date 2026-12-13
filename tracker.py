import os
import json
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Newport"
STATE_FILE = "state.json"
BBC_SCORES_URL = "https://" + "BBC_SCORES_URL = "https://" + "www.bbc.co.uk/sport/football/league-two/scores-fixtures/2026-12-12"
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

def get_bbc_matches():
    res = requests.get(BBC_SCORES_URL, headers=HEADERS, timeout=15)
    soup = BeautifulSoup(res.text, "html.parser")
    matches = []

    for card in soup.select('[data-testid="fixture"], li[class*="Fixture"]'):
        teams = [t.get_text(strip=True) for t in card.select('[class*="TeamName"] span, [class*="TeamName"]')]
        # Deduplicate while preserving order
        seen = set()
        clean_teams = [x for x in teams if not (x in seen or seen.add(x))]

        scores = [s.get_text(strip=True) for s in card.select('[class*="HomeScore"], [class*="AwayScore"]')]
        status_el = card.select_one('[class*="MatchProgress"], [class*="Status"]')
        status_text = status_el.get_text(" ", strip=True) if status_el else ""

        if len(clean_teams) >= 2 and len(scores) >= 2 and scores[0].isdigit() and scores[1].isdigit():
            matches.append({
                "id": f"{clean_teams[0]}_vs_{clean_teams[1]}",
                "home": clean_teams[0],
                "away": clean_teams[1],
                "h_goals": int(scores[0]),
                "a_goals": int(scores[1]),
                "status": status_text
            })
    return matches

def main():
    state = load_state()
    alerts = []
    matches = get_bbc_matches()

    has_live_or_new_ft = False

    for m in matches:
        fix_id = m["id"]
        home, away = m["home"], m["away"]
        h_goals, a_goals = m["h_goals"], m["a_goals"]
        status = m["status"]
        current_score = f"{h_goals}-{a_goals}"
        is_ft = "FT" in status.upper() or "FULL TIME" in status.upper()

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
    
