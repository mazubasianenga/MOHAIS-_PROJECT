"""Reads a whole folder of documents with the SAME code the website uses, and measures how well it did.
It does NOT write to the database and does NOT touch the audit log, so it is safe to run many times.

Usage (from the mohais-project folder, with venv active):
    python -m scripts.batch_process tests_data\\fictional
    python -m scripts.batch_process tests_data\\fictional --answers answers.csv --out results.csv

answers.csv needs these column names in the first row:  file,full_name,nrc_number,date,place
(one row per document; 'file' is the file name, for example doc_001.png)."""
import argparse
import csv
import sys
import time
from pathlib import Path
from app import create_app, ocr
from app.fields import extract_fields
from app.validation import find_review_items

EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".pdf"}


def tidy(value):
    return " ".join((value or "").split())                    # ignore extra spaces, but NOT capital letters


def classify(found, expected, flagged):
    """Say what happened to one field.
    correct          = right and not flagged       (best)
    correct_flagged  = right but flagged           (extra work for a person, but safe)
    wrong_flagged    = wrong and flagged           (the system asked a person to check: good)
    wrong_missed     = wrong and NOT flagged       (the dangerous case)"""
    right = tidy(found) == tidy(expected)
    if right:
        return "correct_flagged" if flagged else "correct"
    return "wrong_flagged" if flagged else "wrong_missed"


def read_answers(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:       # utf-8-sig copes with files saved by Excel
        return {row["file"].strip(): row for row in csv.DictReader(handle)}


def main():
    parser = argparse.ArgumentParser(description="Read a folder of documents and measure the results.")
    parser.add_argument("folder", help="folder with the fictional documents")
    parser.add_argument("--answers", help="CSV file with the correct answers")
    parser.add_argument("--out", default="batch_results.csv", help="where to save the detailed results")
    args = parser.parse_args()

    folder = Path(args.folder)
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in EXTENSIONS) if folder.is_dir() else []
    if not files:
        sys.exit(f"No documents found in {folder}")
    answers = read_answers(args.answers) if args.answers else {}

    app = create_app()
    rows, outcomes, seconds, failed = [], {}, [], 0
    with app.app_context():
        for path in files:
            started = time.perf_counter()
            try:
                result = ocr.extract(path)
            except ocr.OcrError as exc:
                failed += 1
                print(f"{path.name}: FAILED ({exc})")
                continue
            took = time.perf_counter() - started
            seconds.append(took)
            items = find_review_items(result["words"], app.config["CONFIDENCE_THRESHOLD"])
            fields = extract_fields(result["text"], result["words"], app.config)
            print(f"{path.name}: {took:.1f}s, words={len(result['words'])}, flagged words={len(items)}, "
                  f"fields needing check={sum(f['needs_review'] for f in fields)}")
            truth = answers.get(path.name)
            for f in fields:
                outcome = classify(f["value"], truth[f["field_name"]], f["needs_review"]) if truth else ""
                if outcome:
                    outcomes[outcome] = outcomes.get(outcome, 0) + 1
                rows.append({"file": path.name, "field": f["field_name"], "expected": truth[f["field_name"]] if truth else "",
                             "found": f["value"], "flagged": f["needs_review"], "reason": f["review_reason"] or "",
                             "outcome": outcome})

    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["file", "field", "expected", "found", "flagged", "reason", "outcome"])
        writer.writeheader()
        writer.writerows(rows)

    print("\n=== Summary ===")
    print(f"Documents read: {len(seconds)}   failed: {failed}")
    if seconds:
        print(f"Total time: {sum(seconds):.1f}s   average per document: {sum(seconds) / len(seconds):.2f}s")
    if outcomes:
        total = sum(outcomes.values())
        for name in ("correct", "correct_flagged", "wrong_flagged", "wrong_missed"):
            print(f"  {name:16} {outcomes.get(name, 0):4}  ({100 * outcomes.get(name, 0) / total:.0f}%)")
        print(f"Missed errors (wrong and NOT flagged): {outcomes.get('wrong_missed', 0)}  <- the dangerous case")
    elif args.answers:
        print("No document matched a row in the answers file. Check the 'file' column.")
    print(f"Details saved to {args.out}")


if __name__ == "__main__":
    main()