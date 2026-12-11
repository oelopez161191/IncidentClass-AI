from src.tickets import PRIORITIES

SIGNALS = {
    1: ("red", "🔴"),
    2: ("orange", "🟠"),
    3: ("yellow", "🟡"),
    4: ("green", "🟢"),
}


def priority_label(level: int) -> str:
    return f"{SIGNALS[level][1]} {PRIORITIES[level].label}"


def priority_badge(level: int) -> str:
    color, _ = SIGNALS[level]
    return f":{color}-badge[{priority_label(level)}]"
