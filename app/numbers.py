from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def num(value):
    if value is None or value == "":
        return 0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


def money_mul(qty, price):
    """qty * price rounded to whole so'm without float drift."""
    try:
        q = Decimal(str(qty if qty not in (None, "") else 0))
        p = Decimal(str(price if price not in (None, "") else 0))
    except InvalidOperation:
        return 0
    return int((q * p).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def growth(cur, prev):
    """Percent change vs previous period. None when previous is zero and current is not."""
    cur = cur or 0
    prev = prev or 0
    if prev == 0:
        return 0.0 if cur == 0 else None
    return round((cur - prev) / abs(prev) * 100, 1)


def fmt_int(value):
    return f"{int(round(num(value))):,}".replace(",", " ")


def fmt_money(value):
    return f"{fmt_int(value)} so'm"


def fmt_number(value):
    v = round(num(value), 3)
    if v == int(v):
        return fmt_int(v)
    return f"{v:,.3f}".rstrip("0").rstrip(".").replace(",", " ")


def fmt_percent(value):
    return f"{num(value):.1f}%"


FORMATTERS = {"money": fmt_money, "int": fmt_int, "number": fmt_number, "percent": fmt_percent}


def fmt(value, kind="number"):
    if value is None:
        return "—"
    return FORMATTERS.get(kind, str)(value)
