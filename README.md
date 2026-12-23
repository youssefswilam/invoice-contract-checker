# Invoice vs. Contract Checker

A small demo that reads invoices with the Gemini API, compares them with contract terms, and flags anything a person should look at.

**This is a demo project. All vendors, contracts and invoices are made up. It was built with the help of AI coding tools.**

## How it works

1. **Extract:** Gemini turns the invoice text into structured fields. It makes no decisions.
2. **Check:** plain Python rules compare the fields with the contract.
3. **Review:** every invoice goes into a CSV as `ready_for_approval` or `needs_review`, with the reasons. Nothing is approved automatically; a person fills in `reviewer_decision`.

## What it flags

- Wrong rate, service not in the contract, wrong currency, date outside the contract, total above the limit
- Line or total arithmetic that does not add up
- Duplicate invoices, missing fields, unreadable numbers or dates
- Values the model returned that do not appear in the invoice text

## Reliability

- Temporary API errors are retried with growing delays, then a second model is tried.
- If extraction fails, the invoice is kept in the review list with the error.
- Text inside an invoice cannot approve it, because the status comes only from the rules. Sample 06 contains such an instruction.

## Run it

Needs Python 3.9 or later and no extra packages.

```
python -m checker --offline      # simple parser for the sample layout, no API key
python -m checker                # uses Gemini; set GEMINI_API_KEY first
python -m unittest               # tests (API calls are simulated)
```

Optional settings: `GEMINI_MODEL` and `GEMINI_FALLBACK_MODEL`.

## Limits

- Reads text files only, not PDFs or scans.
- Service names must match the contract wording, apart from capitals and spacing.
- Duplicates are detected within one run, because there is no database.
- The Gemini step has been tested with simulated replies only, not yet against the live API. The sample results come from the offline parser.
