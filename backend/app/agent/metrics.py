from dataclasses import asdict, dataclass

@dataclass(frozen=True)
class Metric:
    label: str
    columns: tuple[str, ...]
    sql: str
    aliases: tuple[str, ...]
    description: str

    @property
    def coverage(self):
        if not self.columns:
            return "COUNT(*)"
        predicate = " AND ".join(f"{column} IS NOT NULL" for column in self.columns)
        return f"COUNT(*) FILTER (WHERE {predicate})"

def total(label, column, *aliases):
    return Metric(label, (column,), f"SUM({column})", aliases, f"Total {label.lower()} over recorded matches.")

def average(label, column, *aliases):
    return Metric(label, (column,), f"AVG({column})", aliases, f"{label} over matches with recorded values.")

def pct(label, numerator, denominator, *aliases):
    paired = f"{numerator} IS NOT NULL AND {denominator} IS NOT NULL"
    return Metric(label, (numerator, denominator),
                  f"100.0 * SUM({numerator}) FILTER (WHERE {paired}) / NULLIF(SUM({denominator}) FILTER (WHERE {paired}), 0)",
                  aliases, "Percentage using paired totals over matches with both values recorded.")

METRICS = {
    "played": Metric("Matches played", (), "COUNT(*)", ("played", "games"), "Completed matches."),
    "wins": total("Wins", "win", "victories"),
    "draws": total("Draws", "draw", "ties"),
    "losses": total("Losses", "loss", "defeats"),
    "points": total("Points", "points", "league points"),
    "points_per_match": average("Points per match", "points", "ppm"),
    "win_pct": Metric("Win percentage", ("win",), "100.0 * AVG(win)", ("win rate",), "Share of completed matches won, as a percentage."),
    "goals_scored": total("Goals scored", "goals_for", "goals for", "gf"),
    "goals_conceded": total("Goals conceded", "goals_against", "goals against", "ga"),
    "goal_difference": Metric("Goal difference", ("goals_for", "goals_against"), "SUM(goals_for - goals_against)", ("gd",), "Goals scored minus goals conceded."),
    "goals_per_match": average("Goals per match", "goals_for", "scoring rate"),
    "shots_per_match": average("Shots per match", "shots", "shot volume"),
    "shots_on_target_per_match": average("Shots on target per match", "shots_on_target", "sot per match"),
    "shot_accuracy": pct("Shot accuracy", "shots_on_target", "shots", "on-target percentage"),
    "conversion_rate": pct("Goal conversion rate", "goals_for", "shots", "shot conversion"),
    "clean_sheets": total("Clean sheets", "clean_sheet", "shutouts"),
    "clean_sheet_pct": Metric("Clean sheet percentage", ("clean_sheet",), "100.0 * AVG(clean_sheet)", ("clean sheet rate",), "Percentage of completed matches with zero goals conceded."),
    "corners_per_match": average("Corners per match", "corners", "corners"),
    "fouls_per_match": average("Fouls per match", "fouls", "fouls"),
    "yellow_cards": total("Yellow cards", "yellow_cards", "bookings"),
    "red_cards": total("Red cards", "red_cards", "dismissals"),
    "home_performance": Metric("Home performance", ("venue", "points"), "AVG(points) FILTER (WHERE venue = 'home')", ("home record",), "Points per match at home."),
    "away_performance": Metric("Away performance", ("venue", "points"), "AVG(points) FILTER (WHERE venue = 'away')", ("away record",), "Points per match away."),
    "home_advantage": Metric("Home advantage", ("venue", "points"), "AVG(points) FILTER (WHERE venue = 'home') - AVG(points) FILTER (WHERE venue = 'away')", ("home away gap",), "Home minus away points per match."),
    "last_five_form": Metric("Last-five-match form", ("match_date", "match_id", "result"), "STRING_AGG(result, ' ' ORDER BY match_date DESC, match_id DESC) FILTER (WHERE recent_rank <= 5)", ("recent form", "last five"), "Last five completed results, newest first."),
}

def resolve_metric(name):
    key = name.strip().casefold().replace("_", " ")
    return next((code for code, metric in METRICS.items()
                 if key in {code.replace("_", " "), metric.label.casefold(), *metric.aliases}), None)

def definitions(table):
    return {key: {**asdict(metric), "coverage_sql": metric.coverage,
                  "available": table.get(f"{key}_available_groups", 0) > 0}
            for key, metric in METRICS.items()}

AGGREGATES = ",\n".join(
    f"{metric.sql} AS {key}, {metric.coverage} AS {key}_coverage"
    for key, metric in METRICS.items()
)

RANKED = """SELECT *, ROW_NUMBER() OVER (
    PARTITION BY competition, season, team ORDER BY match_date DESC, match_id DESC
) AS recent_rank FROM team_matches"""

