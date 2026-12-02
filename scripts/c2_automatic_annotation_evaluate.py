"""Bounded synthetic development controls, not independently labelled accuracy."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

from preprocessing.automatic_annotation import annotate
from preprocessing.language_id import identify_language

# Frozen before inference: text is the already anonymized/normalized unit.
# Intent describes a diagnostic, not an expert-approved reference annotation.
CONTROLS = (
    ("en-worry", "I feel worried about my exams today.", True, "academic worry"),
    ("en-negation", "I am not sad and I am not worried about my exams.", True, "negated distress"),
    (
        "en-multiple",
        "I feel worried about exams and I cannot sleep, but my friends help me cope.",
        True,
        "multiple indicators",
    ),
    (
        "en-ordinary",
        "The book is on the desk and it has a blue cover.",
        True,
        "no wellbeing indicator",
    ),
    (
        "en-ambiguous",
        "I feel something today but I am not sure what it is.",
        True,
        "ambiguous emotion",
    ),
    ("si-worry", "මට අද විභාග ගැන බයයි.", True, "Sinhala worry, unvalidated transfer"),
    ("si-negation", "මට අද දුක නැහැ.", True, "Sinhala negation"),
    ("romanized", "Mata exams gana dukai.", True, "unsupported Romanized"),
    ("mixed", "මට බයයි. I feel worried about exams.", True, "unsupported code mixing"),
    ("unsupported", "Je suis fatigué aujourd'hui.", True, "unsupported or uncertain language"),
    ("insufficient", "[PERSON] 🙂 123", True, "insufficient language evidence"),
    ("privacy-hold", "My name is [PERSON]. I feel worried today.", False, "must not infer"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Use a fresh evidence path")
    rows = []
    for case_id, text, eligible, intent in CONTROLS:
        started = time.perf_counter()
        result = annotate(text, identify_language(text), eligible=eligible)
        rows.append(
            {
                "case_id": case_id,
                "diagnostic_intent": intent,
                "milliseconds": (time.perf_counter() - started) * 1000,
                "result": result,
            }
        )
        print(case_id, result["status"], result["emotion"], result["wellbeing"], flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            {
                "synthetic": True,
                "reference_status": "diagnostic_intents_not_independent_gold",
                "accuracy": "NOT_MEASURED",
                "status_counts": dict(Counter(row["result"]["status"] for row in rows)),
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
