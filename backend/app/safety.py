from enum import Enum

from app.agent.visualizations import KINDS
from app.agent.heatmap_tools import TOOLS

class Safety(Enum):
    READ_ONLY = "safe read-only"
    REVERSIBLE = "safe reversible"
    APPROVAL = "approval required"
    PROHIBITED = "prohibited"

READ_ONLY = frozenset({
    "inspect_dataset", "execute_readonly_query", "compare_teams", "discover", "opposition",
    "prediction", "simulation", "trend", "similar", "gems", "lineup", "shots",
}) | frozenset(KINDS) | frozenset(TOOLS)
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
