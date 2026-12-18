"""Event review scores are independent of rolling behavior rules."""
from pathlib import Path

BASE = {"VERIFIED": 0, "CREATED": 10, "MODIFIED": 10, "MOVED": 15,
        "UNTRACKED": 25, "DELETED": 40, "ALERT": 60}
EXTRA = {".json": 10, ".py": 15, ".sh": 20, ".env": 25, ".pem": 30}


def level(score):
    if score >= 70:
        return "CRITICAL"
    if score >= 40:
        return "HIGH"
    if score >= 20:
        return "MEDIUM"
    return "LOW"


def calculate_risk(event_type, path):
    name = Path(path).name.casefold()
    extension = name if name in EXTRA else Path(name).suffix
    score = BASE[event_type]
    if event_type != "VERIFIED":
        score += EXTRA.get(extension, 0)
    return score, level(score)
