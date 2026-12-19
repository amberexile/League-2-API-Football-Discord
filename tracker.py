import os
import json
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"].strip()
TARGET_TEAM = "Newport"
COMPETITION = "league-two"
STATE_FILE = "state.json"
SKY_TABLE_URL = "https://" + "www.skysports.com/league-2-table"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

def load_state(today_str):
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            data = json.load(f)
            if data.get("date") == today_str:
                return {
                    "date": today_str,
                    "active_matches": data.get("active_matches", {}),
                    "finished": data.get("finished", []),
                    "target_rank": data.get("target_rank"),
                    "daily_summary_sent": data.get("daily_summary_sent", False)
                }
            # New matchday: keep target_rank, reset matches & summary flag automatically
            return {
                "date": today_str,
                "active_matches": {},
                "finished": [],
                "target_rank": data.get("target_rank"),
                "daily_summary_sent": False
            }
    return {
        "date": today_str,
        "active_matches": {},
        "finished": [],
        "target_rank": None,
        "daily_summary_sent": False
    }

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def send_discord(message):
    requests.post(WEBHOOK_URL, json={"content": message})

def ordinal(n):
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"

def get_live_team_rank(team_name):
    res = requests.get(SKY_TABLE_URL, headers=HEADERS, timeout=15)
    soup = BeautifulSoup(res.text, "html.parser")
    for row in soup.select("table tbody tr"):
        cols = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        if len(cols) >= 10 and any(team_name in col for col in cols):
            rank_digits = "".join(ch for ch in cols[0] if ch.isdigit())
            pts_digits = "".join(ch for ch in cols[-1] if ch.isdigit())
            if rank_digits and pts_digits:
                return int(rank_digits), pts_digits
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

def format_goal_text(label, time_str, home, h_goals, away, a_goals, prev_h, prev_a, new_scorers):
    home_fmt = f"🔴 **{home}**" if h_goals > prev_h else home
    away_fmt = f"🔴 **{away}**" if a_goals > prev_a else away
    scorer_txt = f" — 🔴 *{', '.join(new_scorers)}*" if new_scorers else ""
    return f"⚽ **{label}** ({time_str}) {home_fmt} **{h_goals} - {a_goals}** {away_fmt}{scorer_txt}"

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
                raw_status = str(ev.get("status", ""))
                period = ev.get("periodLabel", {}).get("value", "") if isinstance(ev.get("periodLabel"), dict) else ""

                if h_name and a_name:
                    all_scorers = extract_scorers(home) + extract_scorers(away)
                    matches.append({
                        "id": f"{h_name}_vs_{a_name}",
                        "home": h_name,
                        "away": a_name,
                        "h_goals": int(h_score) if h_score is not None else 0,
                        "a_goals": int(a_score) if a_score is not None else 0,
                        "raw_status": raw_status,
                        "display_time": period or raw_status,
                        "scorers": all_scorers
                    })
    return matches

def main():
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    state = load_state(today_str)
    alerts = []

    matches = get_bbc_matches(today_str)
    if not matches:
        print("No matches scheduled today.")
        return

    has_live_or_new_ft = False
    all_finished_today = True

    for m in matches:
        fix_id = m["id"]
        home, away = m["home"], m["away"]
        h_goals, a_goals = m["h_goals"], m["a_goals"]
        raw_status = m["raw_status"].upper()
        display_time = m["display_time"]
        scorers = m["scorers"]
        current_score = f"{h_goals}-{a_goals}"

        # Ignore postponed/cancelled games when checking if matchday is complete
        if "POSTPONED" in raw_status or "CANCELLED" in raw_status or "ABANDONED" in raw_status:
            continue

        # Skip unstarted matches (PreEvent), but mark matchday as not yet finished
        if "PRE" in raw_status:
            all_finished_today = False
            continue

        is_ft = "POST" in raw_status or "FT" in display_time.upper() or "FULL" in display_time.upper()

        if is_ft:
            if fix_id not in state["finished"]:
                has_live_or_new_ft = True
                prev = state["active_matches"].get(fix_id)
                if prev and prev["score"] != current_score:
                    prev_h = prev.get("h_goals", h_goals)
                    prev_a = prev.get("a_goals", a_goals)
                    new_scorers = [s for s in scorers if s not in prev.get("scorers", [])]
                    alerts.append(format_goal_text("LATE GOAL!", "90+'", home, h_goals, away, a_goals, prev_h, prev_a, new_scorers))
                all_scorers_txt = f" ({', '.join(scorers)})" if scorers else ""
                alerts.append(f"🏁 **FULL TIME:** **{home} {h_goals} - {a_goals} {away}**{all_scorers_txt}")
                state["finished"].append(fix_id)
                state["active_matches"].pop(fix_id, None)
        else:
            all_finished_today = False
            has_live_or_new_ft = True
            prev = state["active_matches"].get(fix_id)
            if prev and prev["score"] != current_score:
                prev_h = prev.get("h_goals", h_goals)
                prev_a = prev.get("a_goals", a_goals)
                new_scorers = [s for s in scorers if s not in prev.get("scorers", [])]
                alerts.append(format_goal_text("GOAL!", display_time, home, h_goals, away, a_goals, prev_h, prev_a, new_scorers))
            state["active_matches"][fix_id] = {
                "score": current_score,
                "h_goals": h_goals,
                "a_goals": a_goals,
                "scorers": scorers
            }

    send_daily_summary = all_finished_today and not state.get("daily_summary_sent", False)

    if not has_live_or_new_ft and not send_daily_summary:
        print("No live matches, newly finished games, or pending daily summary.")
        return

    rank, pts = get_live_team_rank(TARGET_TEAM)
    if rank is not None:
        prev_rank = state.get("target_rank")
        if prev_rank and rank != prev_rank:
            direction = "📈 UP" if rank < prev_rank else "📉 DOWN"
            alerts.append(
                f"{direction} **Live Table Shift:** **{TARGET_TEAM}** moved from **{ordinal(prev_rank)}** to **{ordinal(rank)}** ({pts} pts)."
            )
        state["target_rank"] = rank

        if send_daily_summary:
            alerts.append(
                f"📊 **All Full-Time Results In:** **{TARGET_TEAM}** sit **{ordinal(rank)}** in the table (**{pts} pts**)."
            )
            state["daily_summary_sent"] = True
    elif send_daily_summary:
        state["daily_summary_sent"] = True

    if alerts:
        send_discord("\n".join(alerts))
    else:
        send_discord("⏱️ **NO CHANGES**")

    save_state(state)

if __name__ == "__main__":
    main()
