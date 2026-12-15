from datetime import date

from app import records
from app.analytics import Ctx, goal_progress, metric_cards, period_contexts
from app.db import get_db
from app.numbers import growth, money_mul
from app.sectors import SECTORS


def _biz(app):
    with app.app_context():
        return dict(get_db().execute("SELECT * FROM businesses").fetchone())


def test_money_and_growth():
    assert money_mul("0.1", 3) == 0
    assert money_mul(3, 13000) == 39000
    assert money_mul("2.5", 1999) == 4998
    assert growth(120, 100) == 20.0
    assert growth(80, 100) == -20.0
    assert growth(0, 0) == 0.0
    assert growth(50, 0) is None


def test_trade_sale_stock_ledger_and_debt(app, logged_in):
    c = logged_in("savdo")
    today = date.today().isoformat()
    c.post("/panel/m/products/yangi", data={"name": "Sut", "unit": "dona", "buy_price": "9000", "sell_price": "11 500", "stock": "10"})
    c.post("/panel/m/customers/yangi", data={"name": "Olim aka"})
    biz = _biz(app)
    with app.app_context():
        prod = get_db().execute("SELECT id FROM records WHERE module='products'").fetchone()["id"]
        cust = get_db().execute("SELECT id FROM records WHERE module='customers'").fetchone()["id"]

    c.post("/panel/m/sales/yangi", data={"date": today, "product": prod, "qty": "3", "payment": "Qarzga", "customer": cust})
    with app.app_context():
        assert records.load(biz["id"], "products", prod)["stock"] == 7
        assert records.load(biz["id"], "customers", cust)["debt"] == 34500
        tx = get_db().execute("SELECT * FROM transactions WHERE source_module='sales'").fetchone()
        assert (tx["kind"], tx["amount"]) == ("income", 34500)

    # overselling is rejected and changes nothing
    r = c.post("/panel/m/sales/yangi", data={"date": today, "product": prod, "qty": "8", "payment": "Naqd"}, follow_redirects=True)
    assert "yetarli" in r.get_data(as_text=True)
    with app.app_context():
        assert records.load(biz["id"], "products", prod)["stock"] == 7

    c.post("/panel/m/debt_payments/yangi", data={"date": today, "customer": cust, "amount": "20000"})
    with app.app_context():
        assert records.load(biz["id"], "customers", cust)["debt"] == 14500

    with app.app_context():
        sale = get_db().execute("SELECT id FROM records WHERE module='sales'").fetchone()["id"]
        pay = get_db().execute("SELECT id FROM records WHERE module='debt_payments'").fetchone()["id"]
    # deleting the sale would make the debt negative while the payment exists -> refused
    c.post(f"/panel/m/sales/{sale}/ochirish")
    with app.app_context():
        assert records.load(biz["id"], "products", prod)["stock"] == 7
    # deleting payment then sale reverts every effect
    c.post(f"/panel/m/debt_payments/{pay}/ochirish")
    c.post(f"/panel/m/sales/{sale}/ochirish")
    with app.app_context():
        assert records.load(biz["id"], "products", prod)["stock"] == 10
        assert records.load(biz["id"], "customers", cust)["debt"] == 0
        assert get_db().execute("SELECT COUNT(*) FROM transactions WHERE source_module='sales'").fetchone()[0] == 0


def test_referenced_record_cannot_be_deleted(app, logged_in):
    c = logged_in("savdo")
    c.post("/panel/m/products/yangi", data={"name": "Non", "unit": "dona", "buy_price": "3000", "sell_price": "4000", "stock": "5"})
    with app.app_context():
        prod = get_db().execute("SELECT id FROM records WHERE module='products'").fetchone()["id"]
    c.post("/panel/m/sales/yangi", data={"date": date.today().isoformat(), "product": prod, "qty": "1", "payment": "Naqd"})
    c.post(f"/panel/m/products/{prod}/ochirish")
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM records WHERE id=?", (prod,)).fetchone()[0] == 1


def _tx(biz_id, kind, amount, d):
    get_db().execute("INSERT INTO transactions(business_id, kind, category, amount, date) VALUES (?,?,?,?,?)",
                     (biz_id, kind, "Test", amount, d))


def test_month_over_month(app, logged_in):
    logged_in("savdo")
    biz = _biz(app)
    sector = SECTORS["savdo"]
    with app.app_context():
        _tx(biz["id"], "income", 1_000_000, "2026-10-05")
        _tx(biz["id"], "income", 500_000, "2026-10-20")
        _tx(biz["id"], "expense", 600_000, "2026-10-10")
        _tx(biz["id"], "income", 1_800_000, "2026-11-03")
        _tx(biz["id"], "expense", 900_000, "2026-11-30")
        cur, prev, same = period_contexts(biz, sector, "2026-11", today=date(2026, 12, 15))
        assert same is None
        assert (cur.income(), prev.income()) == (1_800_000, 1_500_000)
        cards = {c["label"]: c for c in metric_cards(sector, cur, prev, same)}
        rev = next(c for c in cards.values() if c["value"] == 1_800_000)
        assert rev["growth"] == 20.0

        # in-progress month compares against the same days of the previous month
        _tx(biz["id"], "income", 700_000, "2026-12-02")
        cur, prev, same = period_contexts(biz, sector, "2026-12", today=date(2026, 12, 3))
        assert same[2] == 3
        assert same[0].income() == 700_000 and same[1].income() == 1_800_000


def test_goal_forecast(app, logged_in):
    logged_in("savdo")
    biz = _biz(app)
    with app.app_context():
        get_db().execute("INSERT INTO goals(business_id, month, metric, target) VALUES (?,?,?,?)", (biz["id"], "2026-11", "revenue", 3_000_000))
        _tx(biz["id"], "income", 1_000_000, "2026-11-05")
        goals, days = goal_progress(biz, SECTORS["savdo"], "2026-11", today=date(2026, 11, 10))
        g = goals[0]
        assert days == {"elapsed": 10, "remaining": 20, "days_total": 30}
        assert g["left"] == 2_000_000 and g["per_day"] == 100_000
        assert g["forecast"] == 3_000_000 and g["on_track"]


def test_all_sector_pages_render(app, client):
    for i, key in enumerate(SECTORS):
        with app.app_context():
            from werkzeug.security import generate_password_hash
            bid = get_db().execute("INSERT INTO businesses(name, sector, email, password_hash, verified) VALUES (?,?,?,?,1)",
                                   (key, key, f"s{i}@gmail.com", generate_password_hash("x"))).lastrowid
        with client.session_transaction() as s:
            s.clear()
            s["biz_id"] = bid
        paths = ["/panel/", "/panel/moliya", "/panel/hisobotlar", "/panel/strategiya", "/panel/sozlamalar"]
        for m in SECTORS[key].modules:
            paths += [f"/panel/m/{m.key}", f"/panel/m/{m.key}/yangi"]
        for p in paths:
            assert client.get(p).status_code == 200, (key, p)


def test_ctx_counts_only_own_business(app, logged_in):
    logged_in("savdo")
    biz = _biz(app)
    with app.app_context():
        _tx(biz["id"], "income", 100, "2026-11-01")
        other = get_db().execute("INSERT INTO businesses(name, sector, email, password_hash) VALUES ('B','savdo','b@gmail.com','x')").lastrowid
        _tx(other, "income", 999, "2026-11-01")
        assert Ctx(biz, SECTORS["savdo"], date(2026, 11, 1), date(2026, 11, 30)).income() == 100
