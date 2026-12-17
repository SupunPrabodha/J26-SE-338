"""
Validates and audits a multi-task downstream dataset (JSONL or CSV) for Component 3:
- Head 1: wellbeing_indicator (4 classes) -> review_priority mapping
- Head 2: emotional_tone (6 classes)
- Script composition (Sinhala Unicode + Latin English word ratios)
- Exact & normalized duplicate detection
- Optional CSV/JSONL conversion and audit report export
"""

import argparse
import csv
import json
import os
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List


WELLBEING_TO_PRIORITY = {
    "No concern": "Low",
    "Mild strain": "Medium-low",
    "Significant strain": "Medium-high",
    "Needs attention": "High",
}

VALID_EMOTIONS = {"Happy", "Calm", "Sad", "Anxious", "Angry", "Neutral"}

SINHALA_CHAR_RE = re.compile(r"[\u0D80-\u0DFF]")
LATIN_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z0-9'\-]*$")
WORD_SPLIT_RE = re.compile(r"[^\s,;:.!?()\"']+")


def compute_script_stats(text: str) -> Dict[str, Any]:
    tokens = WORD_SPLIT_RE.findall(text)
    if not tokens:
        return {"total_words": 0, "english_words": 0, "sinhala_words": 0, "english_ratio": 0.0}

    en_count = 0
    si_count = 0
    for tok in tokens:
        has_si = bool(SINHALA_CHAR_RE.search(tok))
        if has_si:
            si_count += 1
        elif LATIN_WORD_RE.match(tok):
            en_count += 1

    denom = max(1, en_count + si_count)
    return {
        "total_words": len(tokens),
        "english_words": en_count,
        "sinhala_words": si_count,
        "english_ratio": round(en_count / denom, 4),
    }


def load_jsonl(path: str) -> List[Dict[str, Any]]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            row["_line"] = idx
            rows.append(row)
    return rows


def export_csv(rows: List[Dict[str, Any]], csv_path: str) -> None:
    fieldnames = [
        "id",
        "text",
        "wellbeing_indicator",
        "emotional_tone",
        "review_priority",
        "script_type",
        "source",
        "synthetic",
    ]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def validate_dataset(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    errors = []
    seen_texts = {}
    wellbeing_counts = Counter()
    emotion_counts = Counter()
    joint_counts = defaultdict(Counter)
    en_ratios = []
    in_sweet_spot = 0
    script_errors = []
    script_counts = Counter()

    for row in rows:
        rid = row.get("id", f"line_{row.get('_line')}")
        text = str(row.get("text", "")).strip()
        wb = row.get("wellbeing_indicator")
        em = row.get("emotional_tone")
        rp = row.get("review_priority")

        if not text:
            errors.append(f"{rid}: empty text")
            continue

        if wb not in WELLBEING_TO_PRIORITY:
            errors.append(f"{rid}: invalid wellbeing_indicator '{wb}'")
        else:
            expected_rp = WELLBEING_TO_PRIORITY[wb]
            if rp != expected_rp:
                errors.append(f"{rid}: review_priority '{rp}' != expected '{expected_rp}'")

        if em not in VALID_EMOTIONS:
            errors.append(f"{rid}: invalid emotional_tone '{em}'")

        norm = re.sub(r"\s+", " ", text.lower())
        if norm in seen_texts:
            errors.append(f"{rid}: duplicate text of {seen_texts[norm]}")
        else:
            seen_texts[norm] = rid

        stats = compute_script_stats(text)
        script_type = row.get("script_type", "sinhala_code_mixed")
        script_counts[script_type] += 1

        if script_type == "romanized_singlish":
            if SINHALA_CHAR_RE.search(text):
                script_errors.append({"id": rid, "reason": "unexpected Sinhala Unicode in romanized_singlish", "text": text[:60]})
            elif stats["total_words"] < 5:
                script_errors.append({"id": rid, "reason": "too few words", "text": text[:60]})
        else:
            if stats["sinhala_words"] == 0 or stats["english_words"] == 0:
                script_errors.append({"id": rid, "reason": "missing Sinhala or English tokens", "stats": stats, "text": text[:60]})
            ratio = stats["english_ratio"]
            en_ratios.append(ratio)
            if 0.12 <= ratio <= 0.38:
                in_sweet_spot += 1

        wellbeing_counts[wb] += 1
        emotion_counts[em] += 1
        joint_counts[wb][em] += 1

    avg_ratio = round(sum(en_ratios) / max(1, len(en_ratios)), 4) if en_ratios else None
    min_ratio = round(min(en_ratios), 4) if en_ratios else None
    max_ratio = round(max(en_ratios), 4) if en_ratios else None

    return {
        "total_rows": len(rows),
        "error_count": len(errors),
        "errors": errors,
        "script_counts": dict(script_counts),
        "script_error_count": len(script_errors),
        "script_errors": script_errors[:5],
        "wellbeing_counts": dict(wellbeing_counts),
        "emotion_counts": dict(emotion_counts),
        "joint_matrix": {k: dict(v) for k, v in joint_counts.items()},
        "sinhala_codemixed_english_ratio_stats": {
            "count": len(en_ratios),
            "mean": avg_ratio,
            "min": min_ratio,
            "max": max_ratio,
            "pct_in_12_to_38_range": round(100.0 * in_sweet_spot / max(1, len(en_ratios)), 2) if en_ratios else None,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and audit C3 multi-task dataset.")
    parser.add_argument("--input", required=True, help="Path to input JSONL file.")
    parser.add_argument("--csv-out", default=None, help="Optional CSV output path.")
    parser.add_argument("--audit-out", default=None, help="Optional audit JSON output path.")
    args = parser.parse_args()

    rows = load_jsonl(args.input)
    report = validate_dataset(rows)

    if args.csv_out:
        os.makedirs(os.path.dirname(args.csv_out), exist_ok=True)
        export_csv(rows, args.csv_out)

    if args.audit_out:
        os.makedirs(os.path.dirname(args.audit_out), exist_ok=True)
        with open(args.audit_out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

    print(json.dumps(report, indent=2, ensure_ascii=False))
    if report["error_count"] > 0 or report["script_error_count"] > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
