"""Usage: python -m checker [--offline]"""
import argparse
import csv
import json
import logging
from pathlib import Path

from .extract import ExtractionError, extract_offline, extract_with_gemini
from .rules import check

log = logging.getLogger("checker")


def process(invoice_dir, contracts, extract):
    seen, rows = set(), []
    for path in sorted(Path(invoice_dir).glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        try:
            invoice = extract(text)
            issues = check(invoice, text, contracts, seen)
        except Exception as error:  # one bad file must not stop the batch or disappear
            if not isinstance(error, ExtractionError):
                log.exception("Unexpected error in %s", path.name)
            invoice, issues = {}, [("processing_failed", str(error))]
        status = "needs_review" if issues else "ready_for_approval"
        log.info("%s -> %s", path.name, status)
        rows.append({
            "file": path.name,
            "vendor": invoice.get("vendor", ""),
            "invoice_number": invoice.get("invoice_number", ""),
            "total": invoice.get("total", ""),
            "status": status,
            "reasons": "; ".join(f"[{code}] {reason}" for code, reason in issues),
            "reviewer_decision": "",
        })
    return rows


def main():
    parser = argparse.ArgumentParser(prog="python -m checker")
    parser.add_argument("--invoices", default="data/invoices")
    parser.add_argument("--contracts", default="data/contracts.json")
    parser.add_argument("--out", default="output/review.csv")
    parser.add_argument("--offline", action="store_true", help="use the simple sample parser instead of Gemini")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    contracts = json.loads(Path(args.contracts).read_text(encoding="utf-8"))
    rows = process(args.invoices, contracts, extract_offline if args.offline else extract_with_gemini)
    if not rows:
        parser.error(f"no .txt invoices in {args.invoices}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    flagged = sum(row["status"] == "needs_review" for row in rows)
    print(f"\n{len(rows)} invoices: {len(rows) - flagged} ready for approval, {flagged} need review -> {out}")
    for row in rows:
        if row["reasons"]:
            print(f"  {row['file']}: {row['reasons']}")


if __name__ == "__main__":
    main()
