import requests
import math

BASE_URL = "https://www.fotmob.com/api"
LEAGUE_AVG_SHOTS_CONCEDED = 11.0
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}


# ─────────────────────────────────────────────
#  FOTMOB API
# ─────────────────────────────────────────────

def search_player(name: str) -> dict | None:
    url = f"{BASE_URL}/search?term={requests.utils.quote(name)}"
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json()
    players = data.get("squadMember", {}).get("items", [])
    if not players:
        print(f"  [!] No player found for '{name}'")
        return None
    player = players[0]
    print(f"  [✓] Found: {player.get('name')} (id={player.get('id')}, team={player.get('teamName')})")
    return player


def fetch_player_stats(player_id: int, team_id: int, season: int = 2024) -> dict:
    url = f"{BASE_URL}/playerStats?playerId={player_id}&seasonId={season}&teamId={team_id}"
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    return r.json()


def search_team(name: str) -> dict | None:
    url = f"{BASE_URL}/search?term={requests.utils.quote(name)}"
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json()
    teams = data.get("team", {}).get("items", [])
    if not teams:
        print(f"  [!] No team found for '{name}'")
        return None
    team = teams[0]
    print(f"  [✓] Found team: {team.get('name')} (id={team.get('id')})")
    return team


def fetch_team_stats(team_id: int, season: int = 2024) -> dict:
    url = f"{BASE_URL}/teams?id={team_id}&season={season}"
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    return r.json()


def extract_stat(stats_data: dict, *keywords) -> float:
    """Walk the fotmob stats tree and find the first matching stat value."""
    def walk(node):
        if isinstance(node, dict):
            title = node.get("title", "").lower()
            key = node.get("key", "").lower()
            if any(kw.lower() in title or kw.lower() in key for kw in keywords):
                raw = node.get("value") or node.get("stat", {}).get("value")
                if raw is not None:
                    try:
                        return float(str(raw).replace(",", ".").replace("%", ""))
                    except ValueError:
                        pass
            for v in node.values():
                result = walk(v)
                if result is not None:
                    return result
        elif isinstance(node, list):
            for item in node:
                result = walk(item)
                if result is not None:
                    return result
        return None

    return walk(stats_data) or 0.0


def get_shots_conceded(team_data: dict) -> float:
    """Extract shots conceded per match from team stats."""
    result = extract_stat(team_data, "shots conceded", "shotsConceded", "shots against")
    if result:
        return result
    # fallback: try goals conceded section
    result = extract_stat(team_data, "conceded", "against")
    return result or 0.0


# ─────────────────────────────────────────────
#  ALGORITHM 1 — FOUL PROBABILITY
# ─────────────────────────────────────────────

def calc_foul_probability(fouls_per_match_pct: float, touches_per_90: float) -> float:
    """
    P(foul) = (fouls per match %) × (touches / 100)
    fouls_per_match_pct : % of matches the defender commits a foul  (0–100)
    touches_per_90      : target player touches per 90 min
    """
    base = fouls_per_match_pct / 100.0
    touch_factor = min(touches_per_90 / 100.0, 1.0)
    return round(base * touch_factor * 100.0, 2)


# ─────────────────────────────────────────────
#  ALGORITHM 2 — SHOT PROBABILITY
# ─────────────────────────────────────────────

def calc_shot_probability(shots_per_90: float, opp_shots_conceded: float,
                          league_avg: float = LEAGUE_AVG_SHOTS_CONCEDED) -> float:
    """
    Poisson model: P(≥1 shot) = 1 − e^(−λ)
    λ = shots_per_90 × (opp_shots_conceded / league_avg)
    """
    defensive_factor = opp_shots_conceded / league_avg
    lam = shots_per_90 * defensive_factor
    return round((1 - math.exp(-lam)) * 100.0, 2)


# ─────────────────────────────────────────────
#  DISPLAY
# ─────────────────────────────────────────────

def print_foul_result(committer: str, fouls_pct: float,
                      target: str, touches: float, prob: float):
    print(f"""
{'═'*52}
  FOUL PROBABILITY
{'═'*52}
  Foul Committer   : {committer}
  Fouls/Match %    : {fouls_pct}%
  Target Player    : {target}
  Touches/90       : {touches}
{'─'*52}
  Probability      : {prob}%
{'═'*52}""")


def print_shot_result(player: str, shots: float,
                      opp: str, conceded: float, prob: float):
    print(f"""
{'═'*52}
  SHOT PROBABILITY
{'═'*52}
  Player           : {player}
  Shots/90         : {shots}
  Opposition       : {opp}
  Shots Conceded   : {conceded}/match
  League Avg       : {LEAGUE_AVG_SHOTS_CONCEDED}/match
{'─'*52}
  Probability      : {prob}%
{'═'*52}""")


# ─────────────────────────────────────────────
#  MODES
# ─────────────────────────────────────────────

def run_foul_live():
    print("\n[FOUL PROBABILITY — live fotmob data]")
    committer_name = input("  Foul committer (e.g. Jonathan Tah): ").strip()
    target_name = input("  Target player  (e.g. Vinicius Jr): ").strip()

    print("\n  Searching fotmob...")
    committer = search_player(committer_name)
    target = search_player(target_name)
    if not committer or not target:
        return

    print("\n  Fetching stats...")
    c_stats = fetch_player_stats(committer["id"], committer.get("teamId", 0))
    t_stats = fetch_player_stats(target["id"], target.get("teamId", 0))

    fouls_per_90 = extract_stat(c_stats, "fouls committed", "foulCommitted", "fouls")
    touches = extract_stat(t_stats, "touches", "touchesPerGame", "touches per")

    if fouls_per_90 == 0:
        fouls_per_90 = float(input(f"\n  Could not find fouls/90 for {committer_name}. Enter manually: "))
    if touches == 0:
        touches = float(input(f"  Could not find touches/90 for {target_name}. Enter manually: "))

    # convert fouls/90 to a per-match percentage (scale: 3 fouls/90 = 100%)
    fouls_pct = min(fouls_per_90 / 3.0, 1.0) * 100.0

    prob = calc_foul_probability(fouls_pct, touches)
    print_foul_result(committer_name, round(fouls_pct, 1), target_name, touches, prob)


def run_shot_live():
    print("\n[SHOT PROBABILITY — live fotmob data]")
    player_name = input("  Player name      (e.g. Vinicius Jr): ").strip()
    opp_name = input("  Opposition team  (e.g. Bayern Munich): ").strip()

    print("\n  Searching fotmob...")
    player = search_player(player_name)
    opp_team = search_team(opp_name)
    if not player or not opp_team:
        return

    print("\n  Fetching stats...")
    p_stats = fetch_player_stats(player["id"], player.get("teamId", 0))
    t_stats = fetch_team_stats(opp_team["id"])

    shots = extract_stat(p_stats, "shots per game", "shotsPerGame", "shots per 90", "shots")
    conceded = get_shots_conceded(t_stats)

    if shots == 0:
        shots = float(input(f"\n  Could not find shots/90 for {player_name}. Enter manually: "))
    if conceded == 0:
        conceded = float(input(f"  Could not find shots conceded for {opp_name}. Enter manually: "))

    prob = calc_shot_probability(shots, conceded)
    print_shot_result(player_name, shots, opp_name, conceded, prob)


def run_foul_manual():
    print("\n[FOUL PROBABILITY — manual input]")
    committer = input("  Foul committer name: ").strip()
    fouls_pct = float(input("  Fouls committed per match % (e.g. 68): "))
    target = input("  Target player name: ").strip()
    touches = float(input("  Target touches per 90 (e.g. 70): "))
    prob = calc_foul_probability(fouls_pct, touches)
    print_foul_result(committer, fouls_pct, target, touches, prob)


def run_shot_manual():
    print("\n[SHOT PROBABILITY — manual input]")
    player = input("  Player name: ").strip()
    shots = float(input("  Shots per 90 (e.g. 3.2): "))
    opp = input("  Opposition team: ").strip()
    conceded = float(input("  Opposition shots conceded per match (e.g. 14): "))
    prob = calc_shot_probability(shots, conceded)
    print_shot_result(player, shots, opp, conceded, prob)


# ─────────────────────────────────────────────
#  MAIN MENU
# ─────────────────────────────────────────────

def main():
    print("╔══════════════════════════════════════════╗")
    print("║   FOOTBALL PLAYER PROBABILITY PREDICTOR  ║")
    print("║   Data source: FotMob                    ║")
    print("╚══════════════════════════════════════════╝")

    while True:
        print("""
  Select mode:
  1. Foul Probability    (live fotmob)
  2. Shot Probability    (live fotmob)
  3. Both                (live fotmob)
  4. Foul Probability    (manual input)
  5. Shot Probability    (manual input)
  6. Both                (manual input)
  0. Exit
""")
        choice = input("  Choice: ").strip()

        if choice == "0":
            break
        elif choice == "1":
            run_foul_live()
        elif choice == "2":
            run_shot_live()
        elif choice == "3":
            run_foul_live()
            run_shot_live()
        elif choice == "4":
            run_foul_manual()
        elif choice == "5":
            run_shot_manual()
        elif choice == "6":
            run_foul_manual()
            run_shot_manual()
        else:
            print("  Invalid choice.")

        input("\n  Press Enter to continue...")


if __name__ == "__main__":
    main()
