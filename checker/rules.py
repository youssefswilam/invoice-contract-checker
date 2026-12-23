"""Compare extracted fields with the contract. Plain code, so results are repeatable."""
from datetime import date
from decimal import Decimal, InvalidOperation

REQUIRED = ["vendor", "invoice_number", "invoice_date", "currency", "tax", "total"]


def _key(value):
    return " ".join(str(value).lower().split())


def _money(value):
    try:
        number = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def check(invoice, text, contracts, seen):
    """Return a list of (code, reason). `seen` holds invoices already processed."""
    issues = []

    def flag(code, reason):
        issues.append((code, reason))

    for name in REQUIRED:
        if not str(invoice.get(name) or "").strip():
            flag("missing_field", f"{name} is missing")
    items = invoice.get("items") or []
    if not items:
        flag("missing_field", "no line items found")

    # A value the model returned but the document does not contain may be invented.
    source = _key(text)
    values = [(name, invoice.get(name)) for name in REQUIRED]
    for item in items:
        values += [(f"item {name}", item.get(name)) for name in ("description", "quantity", "unit_price", "amount")]
    for name, value in values:
        if value and _key(value) not in source:
            flag("not_in_document", f"{name} '{value}' does not appear in the invoice text")

    identity = (_key(invoice.get("vendor") or ""), _key(invoice.get("invoice_number") or ""))
    if all(identity):
        if identity in seen:
            flag("duplicate", f"{invoice['invoice_number']} from this vendor was already processed")
        seen.add(identity)

    # Arithmetic
    subtotal = Decimal(0)
    readable = bool(items)
    for item in items:
        label = item.get("description") or "unnamed item"
        quantity, price, amount = (_money(item.get(n)) for n in ("quantity", "unit_price", "amount"))
        if None in (quantity, price, amount):
            flag("unreadable_number", f"{label}: quantity, price or amount is not a number")
            readable = False
            continue
        if min(quantity, price, amount) < 0:
            flag("negative_amount", f"{label}: negative value")
        if quantity * price != amount:
            flag("line_math", f"{label}: {quantity} x {price} is {quantity * price}, invoice says {amount}")
        subtotal += amount
    tax, total = _money(invoice.get("tax")), _money(invoice.get("total"))
    if tax is None or total is None:
        flag("unreadable_number", "tax or total is not a number")
    elif readable and subtotal + tax != total:
        flag("total_math", f"items plus tax are {subtotal + tax}, invoice says {total}")

    # Contract terms
    contract = next((c for c in contracts if _key(c["vendor"]) == identity[0]), None)
    if contract is None:
        flag("no_contract", f"no contract found for '{invoice.get('vendor')}'")
        return issues
    if _key(invoice.get("currency") or "") != _key(contract["currency"]):
        flag("currency", f"contract uses {contract['currency']}")
    try:
        issued = date.fromisoformat(str(invoice.get("invoice_date")))
        if not date.fromisoformat(contract["start"]) <= issued <= date.fromisoformat(contract["end"]):
            flag("outside_contract", f"{issued} is outside {contract['start']} to {contract['end']}")
    except ValueError:
        flag("unreadable_date", f"invoice date '{invoice.get('invoice_date')}' is not YYYY-MM-DD")
    rates = {_key(name): Decimal(rate) for name, rate in contract["rates"].items()}
    for item in items:
        name, price = item.get("description") or "", _money(item.get("unit_price"))
        rate = rates.get(_key(name))
        if rate is None:
            flag("not_in_contract", f"'{name}' is not a contracted service")
        elif price is not None and price != rate:
            flag("rate_mismatch", f"{name}: invoice {price}, contract {rate}")
    if total is not None and total > Decimal(contract["max_invoice_total"]):
        flag("over_limit", f"total {total} is above the limit {contract['max_invoice_total']}")
    return issues
