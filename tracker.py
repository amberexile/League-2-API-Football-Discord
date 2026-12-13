import os
import json
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Leeds"
COMPETITION = "premier-league"
STATE_FILE = "state.json"
BBC_TABLE_URL = "https://" + f"www.bbc.co.uk/sport/football/{COMPETITION}/table"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            data = json.load(f)
            data.setdefault("active_matches", {})
            data.setdefault("finished", [])
            data.setdefault("target_rank", None)
            return data
    return {"active_matches": {}, "finished": [], "target_rank": None}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def send_discord(content=None, embeds=None):
    payload = {}
    if content:
        payload["content"] = content
    if embeds:
        payload["embeds"] = embeds
    requests.post(WEBHOOK_URL, json=payload)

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

def extract_scorers(team_obj):
    scorers = []
    for action_group in team_obj.get("playerActions", []) or team_obj.get("actions", []):
        action_type = str(action_group.get("type", "")).lower()
        if "goal" not in action_type and action_type:
            continue
        name_obj = action_group.get("name", {})
        player = (
            name_obj.get("lastName")
            or name_obj.get("shortName")
            or name_obj.get("fullName")
            or action_group.get("playerName")
            or ""
        )
        for act in action_group.get("actions", [action_group]):
            if isinstance(act, dict):
                t_label = act.get("timeLabel", {})
                minute = t_label.get("value") if isinstance(t_label, dict) else act.get("minute")
                is_og = "own" in str(act.get("type", "")).lower()
                is_pen = "pen" in str(act.get("type", "")).lower()
                tag = " (OG)" if is_og else (" (pen)" if is_pen else "")
                if player:
                    scorers.append(f"{player}{tag} ({minute})" if minute else f"{player}{tag}")
    return scorers

def build_goal_embed(label, time_str, home, h_goals, away, a_goals, prev_h, prev_a, new_scorers):
    if h_goals > prev_h and a_goals == prev_a:
        scorer_team = home
    elif a_goals > prev_a and h_goals == prev_h:
        scorer_team = away
    else:
        scorer_team = f"{home} & {away}"

    home_fmt = f"🔴 **{home}**" if h_goals > prev_h else home
    away_fmt = f"🔴 **{away}**" if a_goals > prev_a else away
    scorer_txt = f"\n⚽ **Scorer:** **{', '.join(new_scorers)}**" if new_scorers else ""

    return {
        "title": f"🚨 {label} ({time_str}) — {scorer_team}",
        "description": f"{home_fmt} **{h_goals} - {a_goals}** {away_fmt}{scorer_txt}",
        "color": 15548997
    }

def get_bbc_matches(date_str):
    url = (
        "https://"
        + f"web-cdn.api.bbci.co.uk/wc-poll-data/container/sport-data-scores-fixtures"
        + f"?selectedEndDate={date_str}&selectedStartDate={date_str}"
        + "&todayDate=" + date_str
        + f"&urn=urn%3Abbc%3Asportsdata%3Afootball%3Atournament%3A{COMPETITION}&useSdApi=false"
    )
    res = requests.get(url, headers=HEADERS, timeout=15)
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
                    all_scorers = extract_scorers(home) + extract_scorers(away)
                    matches.append({
                        "id": str(ev.get("id") or f"{h_name}_vs_{a_name}"),
                        "home": h_name,
                        "away": a_name,
                        "h_goals": int(h_score),
                        "a_goals": int(a_score),
                        "status": f"{status} {period}".strip(),
                        "scorers": all_scorers
                    })
    return matches

def main():
    state = load_state()
    text_alerts = []
    goal_embeds = []
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    matches = get_bbc_matches(date_str)
    has_live_or_new_ft = False

    for m in matches:
        fix_id = m["id"]
        home, away = m["home"], m["away"]
        h_goals, a_goals = m["h_goals"], m["a_goals"]
        status = m["status"]
        scorers = m["scorers"]
        current_score = f"{h_goals}-{a_goals}"
        is_ft = "POST" in status.upper() or "FT" in status.upper() or "FULL" in status.upper()

        if is_ft:
            if fix_id not in state["finished"]:
                has_live_or_new_ft = True
                prev = state["active_matches"].get(fix_id)
                if prev and prev["score"] != current_score:
                    prev_h = prev.get("h_goals", h_goals)
                    prev_a = prev.get("a_goals", a_goals)
                    new_scorers = [s for s in scorers if s not in prev.get("scorers", [])]
                    goal_embeds.append(build_goal_embed("LATE GOAL!", "90+'", home, h_goals, away, a_goals, prev_h, prev_a, new_scorers))
                all_scorers_txt = f" ({', '.join(scorers)})" if scorers else ""
                text_alerts.append(f"🏁 **FULL TIME:** **{home} {h_goals} - {a_goals} {away}**{all_scorers_txt}")
                state["finished"].append(fix_id)
                state["active_matches"].pop(fix_id, None)
        else:
            has_live_or_new_ft = True
            prev = state["active_matches"].get(fix_id)
            if prev and prev["score"] != current_score:
                prev_h = prev.get("h_goals", h_goals)
                prev_a = prev.get("a_goals", a_goals)
                new_scorers = [s for s in scorers if s not in prev.get("scorers", [])]
                goal_embeds.append(build_goal_embed("GOAL!", status, home, h_goals, away, a_goals, prev_h, prev_a, new_scorers))
            state["active_matches"][fix_id] = {
                "score": current_score,
                "h_goals": h_goals,
                "a_goals": a_goals,
                "scorers": scorers
            }

    if not has_live_or_new_ft:
        print("No live or newly finished matches right now.")
        return

    rank, pts = get_bbc_team_rank(TARGET_TEAM)
    if rank is not None:
        prev_rank = state.get("target_rank")
        if prev_rank and rank != prev_rank:
            direction = "📈 UP" if rank < prev_rank else "📉 DOWN"
            text_alerts.append(
                f"{direction} **Live Table Shift:** **{TARGET_TEAM}** moved from **{prev_rank}th** to **{rank}th** ({pts} pts)."
            )
        state["target_rank"] = rank

    if text_alerts or goal_embeds:
        send_discord(
            content="\n".join(text_alerts) if text_alerts else None,
            embeds=goal_embeds[:10] if goal_embeds else None
        )
    else:
        send_discord(content="⏱️ **NO CHANGES**")

    save_state(state)

if __name__ == "__main__":
    main()
