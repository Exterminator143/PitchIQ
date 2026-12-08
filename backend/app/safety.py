from enum import Enum

class Safety(Enum):
    READ_ONLY = "safe read-only"
    REVERSIBLE = "safe reversible"
    APPROVAL = "approval required"
    PROHIBITED = "prohibited"

READ_ONLY = frozenset({
    "inspect_dataset", "execute_readonly_query", "compare_teams", "discover", "opposition",
    "prediction", "simulation", "trend", "similar", "gems", "lineup", "shots",
})
REVERSIBLE = frozenset({"save_analysis", "edit_dashboard", "export_csv", "generate_report"})
APPROVAL = frozenset({"delete_saved_analysis"})

def classify(action):
    if action in READ_ONLY:
        return Safety.READ_ONLY
    if action in REVERSIBLE:
        return Safety.REVERSIBLE
    if action in APPROVAL:
        return Safety.APPROVAL
    return Safety.PROHIBITED

