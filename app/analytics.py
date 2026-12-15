"""Period metrics, month-over-month growth, insights and strategy calculations."""
import calendar
import json
from datetime import date, timedelta

from .db import get_db
from .numbers import fmt, growth

MONTHS_UZ = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]


MONTHS_SHORT = ["Yan", "Fev", "Mar", "Apr", "May", "Iyn", "Iyl", "Avg", "Sen", "Okt", "Noy", "Dek"]


def month_short(ym):
    y, m = map(int, ym.split("-"))
    return f"{MONTHS_SHORT[m - 1]} {str(y)[2:]}"


def month_label(ym):
    y, m = map(int, ym.split("-"))
    return f"{MONTHS_UZ[m - 1]} {y}"


def month_bounds(ym):
    y, m = map(int, ym.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def shift_month(ym, delta):
    y, m = map(int, ym.split("-"))
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def valid_month(ym, default):
    try:
        month_bounds(ym)
        return ym
    except (ValueError, AttributeError, IndexError):
        return default


class Ctx:
    """Data access for one business and one period [start, end]."""

    def __init__(self, biz, sector, start, end, today=None):
        self.biz_id = biz["id"]
        self.sector = sector
        self.start, self.end = start, end
        self.today = today or date.today()
        self._records, self._catalog, self._ledger, self._labels = {}, {}, None, {}

    def _ledger_rows(self):
        if self._ledger is None:
            self._ledger = get_db().execute(
                "SELECT kind, category, amount, date FROM transactions WHERE business_id=? AND date BETWEEN ? AND ?",
                (self.biz_id, self.start.isoformat(), self.end.isoformat())).fetchall()
        return self._ledger

    def income(self, category=None):
        return sum(r["amount"] for r in self._ledger_rows() if r["kind"] == "income" and (category is None or r["category"] == category))

    def expense(self, category=None):
        return sum(r["amount"] for r in self._ledger_rows() if r["kind"] == "expense" and (category is None or r["category"] == category))

    def by_category(self, kind):
        out = {}
        for r in self._ledger_rows():
            if r["kind"] == kind:
                out[r["category"]] = out.get(r["category"], 0) + r["amount"]
        return out

    def records(self, module_key):
        """Records of a module whose date falls inside the period."""
        if module_key not in self._records:
            module = self.sector.module(module_key)
            if not module:
                self._records[module_key] = []
            elif not module.date_field:
                self._records[module_key] = self.catalog(module_key)
            else:
                s, e = self.start.isoformat(), self.end.isoformat()
                self._records[module_key] = [r for r in self.catalog(module_key) if s <= (r.get(module.date_field) or "") <= e]
        return self._records[module_key]

    def catalog(self, module_key):
        """All records of a module regardless of period."""
        if module_key not in self._catalog:
            rows = get_db().execute("SELECT id, data FROM records WHERE business_id=? AND module=? ORDER BY id",
                                    (self.biz_id, module_key))
            items = []
            for row in rows:
                d = json.loads(row["data"])
                d["_id"] = row["id"]
                items.append(d)
            self._catalog[module_key] = items
        return self._catalog[module_key]

    def get(self, module_key, rec_id):
        if rec_id is None:
            return None
        return next((r for r in self.catalog(module_key) if r["_id"] == rec_id), None)

    def label(self, module_key, rec_id):
        r = self.get(module_key, rec_id)
        if not r:
            return "—"
        module = self.sector.module(module_key)
        return r.get(module.label_field if module else "name") or f"#{rec_id}"

    def sum(self, module_key, fn, when=None):
        return sum(fn(r) for r in self.records(module_key) if when is None or when(r))

    def count(self, module_key, when=None):
        return sum(1 for r in self.records(module_key) if when is None or when(r))


def period_contexts(biz, sector, ym, today=None):
    today = today or date.today()
    start, end = month_bounds(ym)
    prev_ym = shift_month(ym, -1)
    pstart, pend = month_bounds(prev_ym)
    cur = Ctx(biz, sector, start, end, today)
    prev = Ctx(biz, sector, pstart, pend, today)
    same = None
    if start <= today <= end:
        # in-progress month: also compare with the same number of days of last month
        same_end = min(pstart + timedelta(days=today.day - 1), pend)
        same = (Ctx(biz, sector, start, today, today), Ctx(biz, sector, pstart, same_end, today), today.day)
    return cur, prev, same


def metric_cards(sector, cur, prev, same):
    cards = []
    for m in sector.metrics:
        c, p = m["fn"](cur), m["fn"](prev)
        card = {"label": m["label"], "icon": m["icon"], "fmt": m["fmt"], "better": m["better"],
                "value": c, "prev": p, "value_fmt": fmt(c, m["fmt"]), "prev_fmt": fmt(p, m["fmt"])}
        if m["fmt"] == "percent":
            card["growth"] = round(c - p, 1)  # percentage points
            card["growth_unit"] = "p.p."
        else:
            card["growth"] = growth(c, p)
            card["growth_unit"] = "%"
        if same:
            sc, sp = m["fn"](same[0]), m["fn"](same[1])
            card["same_growth"] = round(sc - sp, 1) if m["fmt"] == "percent" else growth(sc, sp)
            card["same_prev_fmt"] = fmt(sp, m["fmt"])
            card["same_trend"] = _trend(card["same_growth"], m["better"])
        card["trend"] = _trend(card["growth"], m["better"])
        cards.append(card)
    return cards


def _trend(g, better):
    if g is None:
        return "new"
    if g == 0:
        return "flat"
    up = g > 0
    return "good" if up == (better == "up") else "bad"


def monthly_series(biz_id, months=12, end_ym=None):
    end_ym = end_ym or date.today().strftime("%Y-%m")
    yms = [shift_month(end_ym, -i) for i in range(months - 1, -1, -1)]
    start, _ = month_bounds(yms[0])
    _, end = month_bounds(yms[-1])
    rows = get_db().execute(
        "SELECT substr(date, 1, 7) AS ym, kind, SUM(amount) AS total FROM transactions "
        "WHERE business_id=? AND date BETWEEN ? AND ? GROUP BY ym, kind",
        (biz_id, start.isoformat(), end.isoformat())).fetchall()
    data = {ym: {"income": 0, "expense": 0} for ym in yms}
    for r in rows:
        if r["ym"] in data:
            data[r["ym"]][r["kind"]] = r["total"]
    series = []
    prev = None
    # previous month before window for first growth value
    first_prev = get_db().execute(
        "SELECT kind, SUM(amount) AS total FROM transactions WHERE business_id=? AND substr(date,1,7)=? GROUP BY kind",
        (biz_id, shift_month(yms[0], -1))).fetchall()
    prev = {"income": 0, "expense": 0}
    for r in first_prev:
        prev[r["kind"]] = r["total"]
    prev["profit"] = prev["income"] - prev["expense"]
    for ym in yms:
        inc, exp = data[ym]["income"], data[ym]["expense"]
        row = {"ym": ym, "label": month_label(ym), "short": month_short(ym), "income": inc, "expense": exp, "profit": inc - exp,
               "margin": round((inc - exp) / inc * 100, 1) if inc else None,
               "income_growth": growth(inc, prev["income"]), "expense_growth": growth(exp, prev["expense"]),
               "profit_growth": growth(inc - exp, prev["profit"])}
        series.append(row)
        prev = row
    return series


def generic_insights(cur, prev, same):
    out = []
    base_cur, base_prev = (same[0], same[1]) if same else (cur, prev)
    note = f" (oyning birinchi {same[2]} kuni taqqoslanmoqda)" if same else ""
    inc, pinc = base_cur.income(), base_prev.income()
    exp, pexp = base_cur.expense(), base_prev.expense()
    gi, ge = growth(inc, pinc), growth(exp, pexp)
    if inc == 0 and exp == 0:
        out.append(("info", "Hali ma'lumot yetarli emas", "Sotuv, xarid va xarajatlarni kiritib boring — tizim tahlil va tavsiyalarni avtomatik tayyorlaydi."))
        return out
    if gi is not None and gi <= -10:
        out.append(("danger", f"Daromad o'tgan oyga nisbatan {abs(gi):.1f}% ga kamaydi{note}",
                    "Sabablarni aniqlang: mijozlar soni kamaydimi yoki o'rtacha chek? Faol mijozlarga aksiya taklif qiling va eng ko'p sotiladigan mahsulot/xizmatlar mavjudligini ta'minlang."))
    elif gi is not None and gi >= 10:
        out.append(("ok", f"Daromad {gi:.1f}% ga o'sdi{note}",
                    "Yaxshi natija! O'sishni nima ta'minlaganini aniqlab (kanal, mahsulot, xodim), shu yo'nalishga ko'proq resurs ajrating."))
    elif gi is None and inc > 0:
        out.append(("ok", "Birinchi daromadlar kiritildi", "Keyingi oyda o'sish foizi avtomatik hisoblanadi."))
    if gi is not None and ge is not None and exp > 0 and ge > max(gi, 0) + 5:
        out.append(("warn", f"Xarajatlar ({ge:+.1f}%) daromaddan ({gi:+.1f}%) tezroq o'smoqda{note}",
                    "Eng katta xarajat moddalarini ko'rib chiqing va har biri uchun oylik limit belgilang."))
    profit = cur.income() - cur.expense()
    if profit < 0:
        out.append(("danger", f"Joriy oy zarar bilan: {fmt(profit, 'money')}",
                    "Doimiy xarajatlarni qisqartiring, kam foyda keltiradigan yo'nalishlarni to'xtating va narx siyosatini qayta ko'rib chiqing."))
    elif cur.income():
        margin = profit / cur.income() * 100
        if margin < 10:
            out.append(("warn", f"Rentabellik past: {margin:.1f}%", "Sof foyda daromadning 10% idan kam. Narxlar va tannarxni qayta hisoblang."))
    cats = cur.by_category("expense")
    if cats and cur.expense():
        top, val = max(cats.items(), key=lambda kv: kv[1])
        share = val / cur.expense() * 100
        if share >= 40 and len(cats) > 1:
            out.append(("info", f"Xarajatlarning {share:.0f}% i — «{top}»", "Bu moddada tejash imkoniyatini izlang: muqobil yetkazib beruvchi, ulgurji xarid yoki shartnoma shartlari."))
    return out


def weekday_insight(biz_id, today):
    start = (today - timedelta(days=90)).isoformat()
    rows = get_db().execute("SELECT date, SUM(amount) AS total FROM transactions WHERE business_id=? AND kind='income' AND date>=? GROUP BY date",
                            (biz_id, start)).fetchall()
    if len(rows) < 14:
        return []
    names = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
    totals, counts = [0] * 7, [0] * 7
    for r in rows:
        wd = date.fromisoformat(r["date"]).weekday()
        totals[wd] += r["total"]
        counts[wd] += 1
    avgs = [totals[i] / counts[i] if counts[i] else 0 for i in range(7)]
    best = max(range(7), key=lambda i: avgs[i])
    worst = min((i for i in range(7) if counts[i]), key=lambda i: avgs[i])
    return [("info", f"Eng yaxshi kun — {names[best]}, eng sust kun — {names[worst]}",
             f"Oxirgi 90 kunda o'rtacha kunlik daromad: {names[best]} {fmt(avgs[best], 'money')}, {names[worst]} {fmt(avgs[worst], 'money')}. "
             f"Sust kunga aksiya qo'ying, eng yaxshi kunda xodimlar va zaxirani ko'paytiring.")]


def all_insights(sector, cur, prev, same):
    items = generic_insights(cur, prev, same)
    for fn in sector.insights:
        items.extend(fn(cur, prev))
    items.extend(weekday_insight(cur.biz_id, cur.today))
    order = {"danger": 0, "warn": 1, "info": 2, "ok": 3}
    return sorted(items, key=lambda x: order.get(x[0], 9))


def abc_analysis(biz, sector, today=None, days=90):
    if not sector.abc:
        return None
    module_key, ref_field, amount_fn = sector.abc
    today = today or date.today()
    ctx = Ctx(biz, sector, today - timedelta(days=days - 1), today, today)
    totals = {}
    for r in ctx.records(module_key):
        if r.get(ref_field) is not None:
            totals[r[ref_field]] = totals.get(r[ref_field], 0) + amount_fn(r)
    grand = sum(totals.values())
    if not grand:
        return {"rows": [], "days": days}
    rows, cum = [], 0
    ref_module = sector.module(module_key).field(ref_field).ref
    for key, val in sorted(totals.items(), key=lambda kv: -kv[1]):
        share = val / grand * 100
        group = "A" if cum < 80 else ("B" if cum < 95 else "C")
        cum += share
        rows.append({"name": ctx.label(ref_module, key), "value": val, "share": share, "cum": cum, "group": group})
    summary = {g: sum(1 for r in rows if r["group"] == g) for g in "ABC"}
    return {"rows": rows, "days": days, "summary": summary, "total": grand}


def goal_progress(biz, sector, ym, today=None):
    today = today or date.today()
    start, end = month_bounds(ym)
    ctx = Ctx(biz, sector, start, end, today)
    goals = {r["metric"]: r["target"] for r in get_db().execute(
        "SELECT metric, target FROM goals WHERE business_id=? AND month=?", (biz["id"], ym))}
    actual = {"revenue": ctx.income(), "profit": ctx.income() - ctx.expense()}
    days_total = (end - start).days + 1
    if today < start:
        elapsed = 0
    elif today > end:
        elapsed = days_total
    else:
        elapsed = (today - start).days + 1
    remaining = days_total - elapsed
    out = []
    for key, label in (("revenue", "Daromad maqsadi"), ("profit", "Sof foyda maqsadi")):
        target = goals.get(key)
        a = actual[key]
        item = {"key": key, "label": label, "target": target, "actual": a}
        if target:
            item["pct"] = max(0.0, min(a / target * 100, 999)) if target else 0
            item["left"] = max(target - a, 0)
            item["per_day"] = item["left"] / remaining if remaining > 0 else None
            item["forecast"] = a / elapsed * days_total if elapsed else None
            item["on_track"] = item["forecast"] is not None and item["forecast"] >= target
        out.append(item)
    return out, {"elapsed": elapsed, "remaining": remaining, "days_total": days_total}
