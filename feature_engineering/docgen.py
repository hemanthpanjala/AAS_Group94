
"""Generates the feature metadata table in the design doc from registry.yaml, so the documentation cannot drift from the code."""
import sys
from pathlib import Path

from feature_engineering.registry import load_registry


DOC_PATH = Path(__file__).resolve().parents[1]/ "documentation"/ "design"/ "feature_store.md"
START, END = "<!-- FEATURE TABLE START -->", "<!-- FEATURE TABLE END -->"
TITLES = {"fitment_gap": "Fitment and gap features","schedule_capacity": "Schedule and capacity features"}
FAIRNESS_TEXT = {"leave_blind": "Leave-blind: reads no leave, shift or calendar data",
                 "capacity_only": "Capacity-only: leave and shifts reduce capacity, never fitment"}


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def feature_table(registry):
    parts = []

    for group, title in TITLES.items():
        parts+=[f"#### {title}","",
            "| Feature | Applies to | Type | Sources | Formula | Fairness | Leakage safeguard | Version |",
            "|---|---|---|---|---|---|---|---|"]

        for f in registry.features:
            if f["group"] == group:
                parts.append("| " + " | ".join([
                        f"`{f['name']}`",", ".join(f["applies_to"]),f["dtype"],
                        ", ".join(f"`{s}`" for s in f["sources"]), _cell(f["formula"]),
                        FAIRNESS_TEXT[f["fairness"]], _cell(f["leakage"]), str(f["version"])]) + " |")

        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def render(doc_text, registry):
    head, rest = doc_text.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n\n{feature_table(registry)}\n{END}{tail}"


def update(path=DOC_PATH, registry=None):
    path = Path(path)
    new = render(path.read_text(encoding="utf-8"),registry or load_registry())
    path.write_text(new, encoding="utf-8")
    return path


if __name__ == "__main__":
    print(f"Updated {update(*sys.argv[1:2])}")
