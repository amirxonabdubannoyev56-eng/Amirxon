"""Demo data generator: `flask --app run seed-demo` creates one verified demo business per sector."""
import random
from datetime import date, timedelta

import click
from werkzeug.security import generate_password_hash

from . import records
from .db import get_db
from .sectors import SECTORS

DEMO_PASSWORD = "Demo1234"


def _days(months=4, today=None):
    today = today or date.today()
    start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    for _ in range(months - 2):
        start = (start - timedelta(days=1)).replace(day=1)
    d = start
    while d <= today:
        yield d
        d += timedelta(days=1)


class Seeder:
    def __init__(self, biz_id, sector):
        self.biz_id, self.sector = biz_id, sector

    def add(self, module_key, **data):
        module = self.sector.module(module_key)
        for f in module.fields:
            data.setdefault(f.name, None)
        for target, (ref_field, src) in module.autofill.items():
            if data.get(target) is None and data.get(ref_field):
                data[target] = records.load(self.biz_id, module.field(ref_field).ref, data[ref_field]).get(src)
        for target, (ref_field, src) in module.snapshot.items():
            data[target] = records.load(self.biz_id, module.field(ref_field).ref, data[ref_field]).get(src) if data.get(ref_field) else None
        try:
            return records.create(self.biz_id, module, data)
        except records.EffectError:
            return None

    def expense(self, d, category, amount):
        get_db().execute("INSERT INTO transactions(business_id, kind, category, amount, date) VALUES (?,?,?,?,?)",
                         (self.biz_id, "expense", category, amount, d.isoformat()))


def _growth(d, days):
    """Slight upward trend so month-over-month comparison is visible."""
    idx = days.index(d) if d in days else 0
    return 0.8 + 0.4 * idx / max(len(days), 1)


def seed_production(s, rnd, days):
    mats = [s.add("materials", name=n, unit="kg", stock=500, unit_price=p, min_stock=200) for n, p in
            (("Un", 6500), ("Shakar", 12000), ("O'simlik yog'i", 18000))]
    prods = [s.add("products", name=n, unit="dona", stock=0, cost_price=c, sell_price=p, min_stock=50) for n, c, p in
             (("Non", 2200, 4000), ("Pechenye (qadoq)", 9000, 16000), ("Tort", 60000, 110000))]
    s.add("equipment", name="Xamir qorish mashinasi", status="Ishlayapti", last_service=(days[0]).isoformat(),
          next_service=(date.today() + timedelta(days=5)).isoformat())
    s.add("equipment", name="Pech #2", status="Ta'mirda")
    emps = [s.add("employees", name=n, position=p, salary=sal) for n, p, sal in
            (("Akmal Karimov", "Texnolog", 6000000), ("Dilshod Rahimov", "Novvoy", 4500000), ("Zarina Usmonova", "Qadoqlovchi", 3500000))]
    for d in days:
        k = _growth(d, days)
        if d.weekday() == 0:
            for m in mats:
                s.add("material_purchases", date=d.isoformat(), material=m, qty=rnd.randint(150, 260), supplier="Agro Trade")
        for p, (lo, hi), mat in zip(prods, ((250, 400), (60, 110), (4, 9)), mats):
            q = int(rnd.randint(lo, hi) * k)
            s.add("production", date=d.isoformat(), product=p, qty=q, defect=round(q * rnd.uniform(0, .04)), material=mat,
                  material_qty=round(q * 0.08, 1), shift=rnd.choice(["1-smena", "2-smena"]))
            s.add("sales", date=d.isoformat(), product=p, qty=int(q * rnd.uniform(.8, .95)), customer="Do'konlar", payment=rnd.choice(["Naqd", "O'tkazma"]))
        if d.day == 5:
            s.expense(d, "Ijara", 8000000)
            s.expense(d, "Kommunal to'lovlar", rnd.randint(3000000, 4500000))
            for e in emps:
                s.add("salaries", date=d.isoformat(), employee=e, month=(d.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"))


def seed_trade(s, rnd, days):
    items = (("Coca-Cola 1.5L", 9500, 13000), ("Non", 3000, 4000), ("Sut 1L", 9000, 11500), ("Guruch 1kg", 14000, 18000),
             ("Shakar 1kg", 11000, 13500), ("Choy 100g", 15000, 21000), ("Tuxum (10 dona)", 14000, 17000), ("Sovun", 5000, 8000))
    prods = [s.add("products", name=n, unit="dona", buy_price=b, sell_price=p, stock=120, min_stock=25, category="Oziq-ovqat") for n, b, p in items]
    sup = s.add("suppliers", name="Ulgurji baza №1", phone="+998 90 111 22 33")
    custs = [s.add("customers", name=n, phone="+998 93 555 44 33", debt=0) for n in ("Olim aka", "Malika opa", "Sardor")]
    emps = [s.add("employees", name="Nodira Yusupova", position="Kassir", salary=3500000)]
    weights = [8, 10, 6, 4, 4, 3, 5, 1]
    for d in days:
        k = _growth(d, days)
        if d.weekday() in (0, 3):
            for p, w in zip(prods, weights):
                s.add("purchases", date=d.isoformat(), product=p, qty=w * rnd.randint(10, 13), supplier=sup)
        for _ in range(int(rnd.randint(60, 85) * k)):
            p = rnd.choices(prods, weights)[0]
            pay = rnd.choices(["Naqd", "Karta", "Qarzga"], [6, 4, 0.4])[0]
            s.add("sales", date=d.isoformat(), product=p, qty=rnd.randint(1, 3), payment=pay,
                  customer=rnd.choice(custs) if pay == "Qarzga" else None)
        if d.weekday() == 5:
            c = rnd.choice(custs)
            debt = records.load(s.biz_id, "customers", c).get("debt") or 0
            if debt > 20000:
                s.add("debt_payments", date=d.isoformat(), customer=c, amount=int(debt // 2))
        if d.day == 3:
            s.expense(d, "Ijara", 5000000)
            s.expense(d, "Kommunal to'lovlar", rnd.randint(800000, 1200000))
            for e in emps:
                s.add("salaries", date=d.isoformat(), employee=e, month=(d.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"))


def seed_education(s, rnd, days):
    courses = [s.add("courses", name=n, price=p, duration="6 oy") for n, p in (("Ingliz tili", 450000), ("Matematika", 400000), ("IT: Python", 600000))]
    teachers = [s.add("teachers", name=n, subject=sub, salary=sal) for n, sub, sal in
                (("Gulnora Aliyeva", "Ingliz tili", 5000000), ("Bekzod Tursunov", "Matematika", 4500000), ("Jasur Qodirov", "Dasturlash", 7000000))]
    groups = [s.add("groups", name=f"{n}-{i}", course=c, teacher=t, schedule="Du-Chor-Ju 15:00", capacity=12)
              for (n, c, t) in (("ENG", courses[0], teachers[0]), ("MATH", courses[1], teachers[1]), ("PY", courses[2], teachers[2])) for i in (1, 2)]
    first = ["Ali", "Vali", "Madina", "Shahzod", "Laylo", "Sevara", "Bobur", "Kamola", "Javohir", "Diyora", "Otabek", "Nigora"]
    students = [s.add("students", name=f"{rnd.choice(first)} {rnd.choice(['Karimov', 'Aliyeva', 'Rasulov', 'Saidova'])}",
                      phone="+998 90 000 00 00", group=groups[i % len(groups)], joined=days[0].isoformat(), status="Faol")
                for i in range(70)]
    for d in days:
        k = _growth(d, days)
        if rnd.random() < 0.8 * k:
            src = rnd.choice(["Instagram", "Telegram", "Tanish orqali", "Reklama"])
            became = rnd.random() < (0.55 if src == "Tanish orqali" else 0.3)
            course = rnd.choice(courses)
            s.add("leads", date=d.isoformat(), name=rnd.choice(first), phone="+998 99 123 45 67", course=course, source=src,
                  status="O'quvchi bo'ldi" if became else rnd.choice(["Yangi", "Bog'lanildi", "Rad etdi"]))
            if became:
                students.append(s.add("students", name=f"{rnd.choice(first)} {rnd.choice(['Karimov', 'Aliyeva', 'Rasulov', 'Saidova'])}",
                                      phone="+998 90 000 00 00", group=rnd.choice(groups), joined=d.isoformat(),
                                      status=rnd.choices(["Faol", "Ketgan"], [9, 1])[0]))
        if d.day in (2, 4, 6, 8):
            ym = d.strftime("%Y-%m")
            for st in students:
                rec = records.load(s.biz_id, "students", st)
                if rec["status"] == "Faol" and rec["joined"] <= d.isoformat() and rnd.random() < 0.45 and d.day <= 8:
                    paid = [p for p in records.list_records(s.biz_id, s.sector.module("payments")) if p["student"] == st and p["month"] == ym]
                    if not paid:
                        g = records.load(s.biz_id, "groups", rec["group"])
                        price = records.load(s.biz_id, "courses", g["course"])["price"]
                        s.add("payments", date=d.isoformat(), student=st, month=ym, amount=price, method=rnd.choice(["Naqd", "Karta"]))
        if d.day == 10:
            s.expense(d, "Ijara", 6000000)
            s.expense(d, "Reklama", rnd.randint(1000000, 2000000))
            for t in teachers:
                s.add("salaries", date=d.isoformat(), employee=t, month=(d.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"))


def seed_services(s, rnd, days):
    services = [s.add("services", name=n, price=p, duration=m) for n, p, m in
                (("Soch olish", 60000, 40), ("Soqol olish", 30000, 20), ("Soch bo'yash", 250000, 120), ("Manikyur", 120000, 60))]
    emps = [s.add("employees", name=n, position=p, salary=sal) for n, p, sal in
            (("Rustam", "Sartarosh", 3000000), ("Shoira", "Stilist", 3500000), ("Feruza", "Manikyur ustasi", 3000000))]
    custs = [s.add("customers", name=n, phone="+998 97 777 11 22") for n in
             ("Aziz", "Bahrom", "Gulshan", "Doniyor", "Elyor", "Farida", "Hilola", " Islom", "Jamshid", "Komil")]
    s.add("supplies", name="Soch bo'yog'i", unit="dona", stock=6, min_stock=10)
    s.add("supplies", name="Shampun", unit="litr", stock=20, min_stock=5)
    for d in days:
        k = _growth(d, days)
        for _ in range(int(rnd.randint(6, 12) * k)):
            status = "Rejalashtirilgan" if d > date.today() - timedelta(days=0) and d == date.today() else rnd.choices(["Bajarildi", "Bekor qilindi"], [9, 1])[0]
            s.add("orders", date=d.isoformat(), time=f"{rnd.randint(9, 19):02d}:00", customer=rnd.choice(custs),
                  service=rnd.choices(services, [6, 3, 1, 2])[0], employee=rnd.choice(emps), status=status)
        if d.day == 1:
            s.expense(d, "Ijara", 4000000)
            for e in emps:
                s.add("salaries", date=d.isoformat(), employee=e, month=(d - timedelta(days=1)).strftime("%Y-%m"))


def seed_food(s, rnd, days):
    menu = [s.add("menu", name=n, category=c, price=p, cost=co) for n, c, p, co in
            (("Osh", "Taomlar", 35000, 12000), ("Lag'mon", "Taomlar", 30000, 9000), ("Manti", "Taomlar", 28000, 9500),
             ("Achchiq-chuchuk", "Salatlar", 12000, 3500), ("Choy", "Ichimliklar", 5000, 800), ("Kola 0.5", "Ichimliklar", 9000, 6000),
             ("Shashlik", "Taomlar", 22000, 11000), ("Napoleon", "Shirinliklar", 18000, 6000))]
    ing_spec = (("Go'sht", 95000, (8, 12), (1, 2)), ("Guruch", 16000, (12, 18), (2, 3)), ("Sabzi", 5000, (12, 18), (2, 3)),
                ("Un", 6500, (12, 18), (2, 3)))
    ings = [s.add("ingredients", name=n, unit="kg", stock=30, unit_price=p, min_stock=10) for n, p, _, _ in ing_spec]
    emps = [s.add("employees", name=n, position=p, salary=sal) for n, p, sal in
            (("Hasan oshpaz", "Oshpaz", 6000000), ("Lola", "Ofitsiant", 3000000), ("Murod", "Ofitsiant", 3000000))]
    for d in days:
        k = _growth(d, days)
        if d.weekday() in (0, 4):
            for i, spec in zip(ings, ing_spec):
                s.add("ingredient_purchases", date=d.isoformat(), ingredient=i, qty=rnd.randint(*spec[2]), supplier="Bozor")
        for i, spec in zip(ings, ing_spec):
            s.add("ingredient_usage", date=d.isoformat(), ingredient=i, qty=rnd.randint(*spec[3]))
        for _ in range(int(rnd.randint(30, 50) * k)):
            s.add("orders", date=d.isoformat(), item=rnd.choices(menu, [8, 5, 4, 4, 10, 4, 5, 2])[0], qty=rnd.randint(1, 3),
                  table=f"{rnd.randint(1, 15)}-stol", payment=rnd.choice(["Naqd", "Karta"]))
        if d.day == 1:
            s.expense(d, "Ijara", 12000000)
            s.expense(d, "Kommunal to'lovlar", rnd.randint(2500000, 3500000))
            for e in emps:
                s.add("salaries", date=d.isoformat(), employee=e, month=(d - timedelta(days=1)).strftime("%Y-%m"))


def seed_agro(s, rnd, days):
    fields = [s.add("fields", name=n, area=a, crop=c) for n, a, c in (("1-kontur", 12, "Pomidor"), ("2-kontur", 8, "Bodring"), ("Bog'", 5, "Olma"))]
    prods = [s.add("products", name=n, unit="kg", stock=0, sell_price=p) for n, p in (("Pomidor", 7000), ("Bodring", 6000), ("Olma", 9000))]
    s.add("livestock", name="Qoramol", count=25)
    s.add("livestock", name="Qo'y", count=60)
    s.add("equipment", name="Traktor MTZ-82", status="Ishlayapti", next_service=(date.today() + timedelta(days=3)).isoformat())
    emps = [s.add("employees", name=n, position="Ishchi", salary=3000000) for n in ("Anvar", "Sherzod")]
    for d in days:
        k = _growth(d, days)
        if d.weekday() == 2:
            for f in fields:
                s.add("farm_expenses", date=d.isoformat(), field=f, category=rnd.choice(["O'g'it", "Yoqilg'i", "Suv", "Kimyoviy ishlov"]),
                      amount=rnd.randint(500, 1500) * 1000)
        for f, p in zip(fields, prods):
            q = int(rnd.randint(150, 350) * k)
            s.add("harvest", date=d.isoformat(), field=f, product=p, qty=q)
            s.add("sales", date=d.isoformat(), product=p, qty=int(q * rnd.uniform(.75, .95)), buyer="Ulgurji xaridor",
                  payment=rnd.choice(["Naqd", "O'tkazma"]))
        if d.day == 1:
            for e in emps:
                s.add("salaries", date=d.isoformat(), employee=e, month=(d - timedelta(days=1)).strftime("%Y-%m"))


SEEDERS = {"ishlab_chiqarish": seed_production, "savdo": seed_trade, "talim": seed_education, "xizmat": seed_services,
           "ovqatlanish": seed_food, "qishloq": seed_agro}
NAMES = {"ishlab_chiqarish": "Baraka Non Zavodi", "savdo": "Oila Market", "talim": "Bilim O'quv Markazi", "xizmat": "Style Barbershop",
         "ovqatlanish": "Milliy Taomlar Kafesi", "qishloq": "Yashil Vodiy Fermer Xo'jaligi"}


@click.command("seed-demo")
def seed_command():
    db = get_db()
    days = list(_days())
    for key, sector in SECTORS.items():
        email = f"demo.{key}@biznespro.uz"
        old = db.execute("SELECT id FROM businesses WHERE email=?", (email,)).fetchone()
        if old:
            db.execute("DELETE FROM businesses WHERE id=?", (old["id"],))
        biz_id = db.execute("INSERT INTO businesses(name, sector, email, password_hash, verified) VALUES (?,?,?,?,1)",
                            (NAMES[key], key, email, generate_password_hash(DEMO_PASSWORD))).lastrowid
        SEEDERS[key](Seeder(biz_id, sector), random.Random(42), days)
        click.echo(f"{sector.title}: {email} / {DEMO_PASSWORD}")
