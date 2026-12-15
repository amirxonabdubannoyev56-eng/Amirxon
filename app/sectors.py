"""Business sector definitions: theme, modules (data sections), KPIs, charts, insights and strategies."""
from dataclasses import dataclass, field as dfield
from datetime import date, timedelta
from typing import Callable, Optional

from .numbers import money_mul, num


@dataclass
class Field:
    name: str
    label: str
    type: str = "text"  # text, textarea, phone, money, number, date, month, time, select, ref
    required: bool = True
    options: Optional[list] = None
    ref: Optional[str] = None
    default: object = None
    help: Optional[str] = None
    in_list: bool = True
    placeholder: Optional[str] = None


@dataclass
class Module:
    key: str
    title: str
    icon: str
    fields: list
    kind: str = "catalog"  # catalog: reference lists; journal: dated operations
    description: str = ""
    singular: str = "yozuv"
    date_field: Optional[str] = None
    label_field: str = "name"
    effects: list = dfield(default_factory=list)
    autofill: dict = dfield(default_factory=dict)
    snapshot: dict = dfield(default_factory=dict)
    computed: list = dfield(default_factory=list)  # (key, label, fmt, fn(data))
    validate: Optional[Callable] = None

    def field(self, name):
        return next((f for f in self.fields if f.name == name), None)


UNITS = ["dona", "kg", "tonna", "litr", "metr", "m²", "m³", "qop", "quti", "to'plam"]
PAYMENTS = ["Naqd", "Karta", "O'tkazma"]


def today_str():
    return date.today().isoformat()


def date_field(name="date", label="Sana"):
    return Field(name, label, "date", default=today_str)


def total_qty_price(d):
    return money_mul(d.get("qty"), d.get("price"))


TOTAL = ("total", "Jami summa", "money", total_qty_price)


def employees_module(key="employees", title="Xodimlar", position_label="Lavozimi"):
    return Module(
        key, title, "people", singular="xodim",
        description="Xodimlar ro'yxati va oylik maoshlari.",
        fields=[
            Field("name", "F.I.Sh."),
            Field("position", position_label),
            Field("phone", "Telefon", "phone", required=False, placeholder="+998 90 123 45 67"),
            Field("salary", "Oylik maosh", "money", required=False),
            Field("hired", "Ishga kirgan sana", "date", required=False),
        ],
    )


def salaries_module(ref="employees"):
    return Module(
        "salaries", "Ish haqi to'lovlari", "cash-coin", kind="journal", singular="to'lov", date_field="date",
        description="Berilgan ish haqi avtomatik ravishda xarajatlarga yoziladi.",
        fields=[
            date_field(),
            Field("employee", "Xodim", "ref", ref=ref),
            Field("month", "Qaysi oy uchun", "month", default=lambda: today_str()[:7]),
            Field("amount", "Summa", "money"),
        ],
        autofill={"amount": ("employee", "salary")},
        effects=[{"type": "ledger", "kind": "expense", "category": "Ish haqi", "amount": lambda d: d["amount"]}],
    )


def stock_out(ref, error="Omborda yetarli qoldiq yo'q"):
    return {"type": "adjust", "ref": ref, "target": "stock", "delta": lambda d: -num(d.get("qty")), "min": 0, "error": error}


def stock_in(ref, qty=lambda d: num(d.get("qty"))):
    return {"type": "adjust", "ref": ref, "target": "stock", "delta": qty, "min": 0,
            "error": "Bu amalni bekor qilib bo'lmaydi: ombordagi qoldiq manfiy bo'lib qoladi"}


def income(category, amount=total_qty_price, when=None):
    return {"type": "ledger", "kind": "income", "category": category, "amount": amount, "when": when}


def expense(category, amount=total_qty_price, when=None):
    return {"type": "ledger", "kind": "expense", "category": category, "amount": amount, "when": when}


# ----------------------------------------------------------------- metrics helpers

def M(key, label, fn, fmt="money", better="up", icon="graph-up"):
    return {"key": key, "label": label, "fn": fn, "fmt": fmt, "better": better, "icon": icon}


def ratio(a, b, pct=False):
    if not b:
        return 0
    return a / b * (100 if pct else 1)


REVENUE = M("revenue", "Daromad", lambda c: c.income(), icon="cash-stack")
EXPENSES = M("expenses", "Xarajatlar", lambda c: c.expense(), better="down", icon="wallet2")
PROFIT = M("profit", "Sof foyda", lambda c: c.income() - c.expense(), icon="piggy-bank")
MARGIN = M("margin", "Rentabellik", lambda c: ratio(c.income() - c.expense(), c.income(), True), fmt="percent", icon="percent")


def low_stock_info(module, title="Kam qolgan"):
    def fn(c):
        items = [r for r in c.catalog(module) if r.get("min_stock") is not None and num(r.get("stock")) <= num(r.get("min_stock"))]
        return {"value": len(items), "fmt": "int", "note": ", ".join(r["name"] for r in items[:3]) or "Hammasi yetarli",
                "level": "warn" if items else "ok", "link": module}
    return {"label": title, "icon": "exclamation-triangle", "fn": fn}


def stock_value_info(module, price_field, title="Ombor qiymati"):
    def fn(c):
        total = sum(money_mul(r.get("stock"), r.get(price_field)) for r in c.catalog(module))
        return {"value": total, "fmt": "money", "note": f"{len(c.catalog(module))} xil mahsulot", "level": "ok", "link": module}
    return {"label": title, "icon": "box-seam", "fn": fn}


def service_due_info(module="equipment"):
    def fn(c):
        limit = (c.today + timedelta(days=7)).isoformat()
        due = [r for r in c.catalog(module) if r.get("next_service") and r["next_service"] <= limit]
        broken = [r for r in c.catalog(module) if r.get("status") in ("Ta'mirda", "To'xtagan")]
        level = "danger" if broken else ("warn" if due else "ok")
        return {"value": len(due), "fmt": "int", "level": level, "link": module,
                "note": f"{len(broken)} ta ta'mirda/to'xtagan" if broken else "7 kun ichida texnik xizmat"}
    return {"label": "Texnik xizmat kerak", "icon": "tools", "fn": fn}


def top_chart(title, module, ref_field, value_fn, fmt="money", limit=7):
    def fn(c):
        totals = {}
        for r in c.records(module):
            key = r.get(ref_field)
            if key is None:
                continue
            totals[key] = totals.get(key, 0) + value_fn(r)
        top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        ref_module = c.sector.module(module).field(ref_field).ref
        return [c.label(ref_module, k) for k, _ in top], [round(v, 2) for _, v in top]
    return {"title": title, "fn": fn, "fmt": fmt}


# ----------------------------------------------------------------- insight helpers

def low_stock_insight(module, what="mahsulot"):
    def fn(c, prev):
        items = [r for r in c.catalog(module) if r.get("min_stock") is not None and num(r.get("stock")) <= num(r.get("min_stock"))]
        if items:
            names = ", ".join(f"{r['name']} ({num(r['stock']):g})" for r in items[:5])
            return [("warn", f"{len(items)} ta {what} tugab qolmoqda",
                     f"Qoldig'i minimal darajadan past: {names}. Savdo to'xtab qolmasligi uchun buyurtma bering.")]
        return []
    return fn


def service_insight(c, prev):
    limit = (c.today + timedelta(days=7)).isoformat()
    out = []
    due = [r for r in c.catalog("equipment") if r.get("next_service") and r["next_service"] <= limit]
    broken = [r for r in c.catalog("equipment") if r.get("status") in ("Ta'mirda", "To'xtagan")]
    if broken:
        out.append(("danger", f"{len(broken)} ta uskuna ishlamayapti",
                    "To'xtab qolgan uskunalar: " + ", ".join(r["name"] for r in broken[:5]) + ". Bekor turish yo'qotishini hisoblang va ta'mirni tezlashtiring."))
    if due:
        out.append(("warn", f"{len(due)} ta uskunaga texnik xizmat vaqti keldi",
                    ", ".join(f"{r['name']} ({r['next_service']})" for r in due[:5]) + ". Rejali xizmat kutilmagan to'xtashlarning oldini oladi."))
    return out


# ----------------------------------------------------------------- sectors

@dataclass
class Sector:
    key: str
    title: str
    subtitle: str
    icon: str
    theme: str
    tagline: str
    features: list
    modules: list
    metrics: list
    infos: list
    charts: list
    insights: list
    playbook: list
    abc: Optional[tuple] = None  # (module, ref_field, amount_fn)

    def module(self, key):
        return next((m for m in self.modules if m.key == key), None)


def _production():
    defect = lambda d: num(d.get("defect"))
    modules = [
        Module("materials", "Xomashyo ombori", "boxes", singular="xomashyo",
               description="Xomashyo qoldig'i xarid va ishlab chiqarishda avtomatik o'zgaradi.",
               fields=[Field("name", "Nomi"), Field("unit", "O'lchov birligi", "select", options=UNITS),
                       Field("stock", "Qoldiq", "number", default=0), Field("unit_price", "Birlik narxi", "money", required=False),
                       Field("min_stock", "Minimal qoldiq", "number", required=False, help="Shundan kam qolsa ogohlantiriladi")]),
        Module("products", "Tayyor mahsulot", "box-seam", singular="mahsulot",
               description="Tayyor mahsulot ombori: ishlab chiqarishda ko'payadi, sotuvda kamayadi.",
               fields=[Field("name", "Nomi"), Field("unit", "O'lchov birligi", "select", options=UNITS),
                       Field("stock", "Qoldiq", "number", default=0), Field("cost_price", "Tannarx (1 birlik)", "money", required=False),
                       Field("sell_price", "Sotuv narxi", "money"), Field("min_stock", "Minimal qoldiq", "number", required=False)]),
        Module("material_purchases", "Xomashyo xaridi", "truck", kind="journal", singular="xarid", date_field="date",
               description="Xarid qilingan xomashyo omborga qo'shiladi va xarajatga yoziladi.",
               fields=[date_field(), Field("material", "Xomashyo", "ref", ref="materials"), Field("qty", "Miqdori", "number"),
                       Field("price", "Birlik narxi", "money", required=False, help="Bo'sh qoldirilsa xomashyo narxi olinadi"),
                       Field("supplier", "Yetkazib beruvchi", required=False)],
               autofill={"price": ("material", "unit_price")}, computed=[TOTAL],
               effects=[stock_in("material"), expense("Xomashyo xaridi")]),
        Module("production", "Ishlab chiqarish jurnali", "gear-wide-connected", kind="journal", singular="partiya", date_field="date",
               description="Ishlab chiqarilgan mahsulot omborga qo'shiladi, sarflangan xomashyo ayiriladi. Brak hisobga olinadi.",
               fields=[date_field(), Field("product", "Mahsulot", "ref", ref="products"), Field("qty", "Ishlab chiqarildi", "number"),
                       Field("defect", "Shundan brak", "number", required=False, default=0),
                       Field("material", "Sarflangan xomashyo", "ref", ref="materials", required=False),
                       Field("material_qty", "Xomashyo miqdori", "number", required=False),
                       Field("shift", "Smena", "select", options=["1-smena", "2-smena", "3-smena"], required=False)],
               computed=[("good", "Sifatli", "number", lambda d: num(d.get("qty")) - defect(d))],
               validate=lambda d: (["Brak miqdori ishlab chiqarilgan miqdordan oshmasligi kerak"] if defect(d) > num(d.get("qty")) else [])
               + (["Xomashyo miqdorini kiriting"] if d.get("material") and not d.get("material_qty") else []),
               effects=[stock_in("product", lambda d: num(d.get("qty")) - defect(d)),
                        {"type": "adjust", "ref": "material", "target": "stock", "delta": lambda d: -num(d.get("material_qty")),
                         "min": 0, "error": "Omborda yetarli xomashyo yo'q"}]),
        Module("sales", "Sotuvlar", "cart-check", kind="journal", singular="sotuv", date_field="date",
               description="Sotilgan mahsulot ombordan ayiriladi va daromadga yoziladi.",
               fields=[date_field(), Field("product", "Mahsulot", "ref", ref="products"), Field("qty", "Miqdori", "number"),
                       Field("price", "Narxi (1 birlik)", "money", required=False, help="Bo'sh qoldirilsa sotuv narxi olinadi"),
                       Field("customer", "Mijoz", required=False), Field("payment", "To'lov turi", "select", options=PAYMENTS)],
               autofill={"price": ("product", "sell_price")}, computed=[TOTAL],
               effects=[stock_out("product", "Omborda yetarli tayyor mahsulot yo'q"), income("Mahsulot sotuvi")]),
        Module("equipment", "Uskunalar", "tools", singular="uskuna",
               description="Stanok va uskunalar holati, texnik xizmat muddatlari.",
               fields=[Field("name", "Nomi"), Field("status", "Holati", "select", options=["Ishlayapti", "Ta'mirda", "To'xtagan"]),
                       Field("last_service", "Oxirgi texnik xizmat", "date", required=False),
                       Field("next_service", "Keyingi texnik xizmat", "date", required=False)]),
        employees_module(),
        salaries_module(),
    ]
    return Sector(
        "ishlab_chiqarish", "Ishlab chiqarish", "Zavod, sex, fabrika", "buildings", "production",
        "Xomashyodan tayyor mahsulotgacha bo'lgan butun jarayonni nazorat qiling.",
        ["Xomashyo va tayyor mahsulot ombori", "Ishlab chiqarish jurnali va brak nazorati", "Uskunalar texnik xizmati", "Tannarx va foyda tahlili"],
        modules,
        metrics=[REVENUE, EXPENSES, PROFIT,
                 M("produced", "Ishlab chiqarildi", lambda c: c.sum("production", lambda d: num(d.get("qty"))), fmt="number", icon="gear-wide-connected"),
                 M("defect_rate", "Brak darajasi", lambda c: ratio(c.sum("production", defect), c.sum("production", lambda d: num(d.get("qty"))), True),
                   fmt="percent", better="down", icon="x-octagon"),
                 M("sold", "Sotilgan miqdor", lambda c: c.sum("sales", lambda d: num(d.get("qty"))), fmt="number", icon="cart-check")],
        infos=[low_stock_info("materials", "Kam qolgan xomashyo"), stock_value_info("products", "sell_price", "Tayyor mahsulot qiymati"), service_due_info()],
        charts=[top_chart("Ishlab chiqarish (mahsulot bo'yicha)", "production", "product", lambda d: num(d.get("qty")), fmt="number"),
                top_chart("Sotuv (mahsulot bo'yicha)", "sales", "product", total_qty_price)],
        insights=[low_stock_insight("materials", "xomashyo"), service_insight, _defect_insight],
        playbook=[
            ("Brakni kamaytirish", "Brak darajasini har oy kuzating. 2% dan yuqori bo'lsa, sabablarini (xomashyo, uskuna, xodim) aniqlab, smena bo'yicha taqqoslang."),
            ("Xomashyo zaxirasini optimallashtirish", "Har bir xomashyo uchun minimal qoldiq belgilang. Ortiqcha zaxira pulni muzlatadi, kam zaxira esa ishlab chiqarishni to'xtatadi."),
            ("Rejali texnik xizmat", "Uskunalarga oldindan texnik xizmat jadvali tuzing. Kutilmagan to'xtash rejali xizmatdan 3-5 baravar qimmatga tushadi."),
            ("Tannarxni nazorat qilish", "Tannarx va sotuv narxini muntazam solishtiring. Xomashyo narxi oshsa, narx siyosatini yoki yetkazib beruvchini qayta ko'rib chiqing."),
            ("Smenalar samaradorligi", "Smenalar bo'yicha ishlab chiqarish va brakni taqqoslab, eng yaxshi tajribani boshqa smenalarga tarqating."),
            ("Yangi bozorlar", "Eng ko'p sotiladigan mahsulotlar uchun ulgurji xaridorlar va eksport imkoniyatlarini o'rganing."),
        ],
        abc=("sales", "product", total_qty_price),
    )


def _defect_insight(c, prev):
    qty = c.sum("production", lambda d: num(d.get("qty")))
    if not qty:
        return []
    rate = c.sum("production", lambda d: num(d.get("defect"))) / qty * 100
    prev_qty = prev.sum("production", lambda d: num(d.get("qty")))
    prev_rate = prev.sum("production", lambda d: num(d.get("defect"))) / prev_qty * 100 if prev_qty else None
    trend = f" (o'tgan oy: {prev_rate:.1f}%)" if prev_rate is not None else ""
    if rate > 3:
        return [("danger", f"Brak darajasi yuqori: {rate:.1f}%{trend}",
                 "Sifat nazoratini kuchaytiring: xomashyo sifatini, uskuna sozlamalarini va smenalar bo'yicha brakni tekshiring.")]
    if rate > 0:
        return [("ok", f"Brak darajasi me'yorda: {rate:.1f}%{trend}", "Sifat ko'rsatkichini shu darajada saqlang.")]
    return []


def _trade():
    def margin(d):
        return money_mul(d.get("qty"), d.get("price")) - money_mul(d.get("qty"), d.get("cost"))

    def validate_sale(d):
        return ["Qarzga sotuvda mijozni tanlang"] if d.get("payment") == "Qarzga" and not d.get("customer") else []

    modules = [
        Module("products", "Mahsulotlar", "box-seam", singular="mahsulot",
               description="Tovarlar ro'yxati. Qoldiq sotuv va kirimda avtomatik o'zgaradi.",
               fields=[Field("name", "Nomi"), Field("barcode", "Shtrix-kod / artikul", required=False),
                       Field("category", "Kategoriya", required=False), Field("unit", "O'lchov birligi", "select", options=UNITS),
                       Field("buy_price", "Kelish narxi", "money"), Field("sell_price", "Sotuv narxi", "money"),
                       Field("stock", "Qoldiq", "number", default=0), Field("min_stock", "Minimal qoldiq", "number", required=False)],
               computed=[("markup", "Ustama", "percent", lambda d: ratio(num(d.get("sell_price")) - num(d.get("buy_price")), num(d.get("buy_price")), True))]),
        Module("sales", "Sotuvlar", "cart-check", kind="journal", singular="sotuv", date_field="date",
               description="Sotuv ombordan ayiriladi, daromad va yalpi foyda avtomatik hisoblanadi. Qarzga sotuv mijoz qarziga yoziladi.",
               fields=[date_field(), Field("product", "Mahsulot", "ref", ref="products"), Field("qty", "Miqdori", "number"),
                       Field("price", "Narxi (1 birlik)", "money", required=False, help="Bo'sh qoldirilsa sotuv narxi olinadi"),
                       Field("payment", "To'lov turi", "select", options=["Naqd", "Karta", "O'tkazma", "Qarzga"]),
                       Field("customer", "Mijoz", "ref", ref="customers", required=False)],
               autofill={"price": ("product", "sell_price")}, snapshot={"cost": ("product", "buy_price")},
               computed=[TOTAL, ("profit", "Yalpi foyda", "money", margin)], validate=validate_sale,
               effects=[stock_out("product"), income("Tovar sotuvi"),
                        {"type": "adjust", "ref": "customer", "target": "debt", "delta": total_qty_price, "min": 0,
                         "when": lambda d: d.get("payment") == "Qarzga", "error": "Mijoz qarzi manfiy bo'lib qoladi"}]),
        Module("purchases", "Tovar kirimi", "truck", kind="journal", singular="kirim", date_field="date",
               description="Kelgan tovar omborga qo'shiladi va xarajatga yoziladi.",
               fields=[date_field(), Field("product", "Mahsulot", "ref", ref="products"), Field("qty", "Miqdori", "number"),
                       Field("price", "Kelish narxi (1 birlik)", "money", required=False, help="Bo'sh qoldirilsa mahsulotning kelish narxi olinadi"),
                       Field("supplier", "Yetkazib beruvchi", "ref", ref="suppliers", required=False)],
               autofill={"price": ("product", "buy_price")}, computed=[TOTAL],
               effects=[stock_in("product"), expense("Tovar xaridi")]),
        Module("customers", "Mijozlar va qarzlar", "person-vcard", singular="mijoz",
               description="Doimiy mijozlar va ularning qarzlari.",
               fields=[Field("name", "Ismi"), Field("phone", "Telefon", "phone", required=False),
                       Field("debt", "Qarzi", "money", required=False, default=0)]),
        Module("debt_payments", "Qarz to'lovlari", "cash", kind="journal", singular="to'lov", date_field="date",
               description="Mijoz qarzini kamaytiradi. Daromad sotuv paytida hisoblangani uchun qayta qo'shilmaydi.",
               fields=[date_field(), Field("customer", "Mijoz", "ref", ref="customers"), Field("amount", "Summa", "money")],
               effects=[{"type": "adjust", "ref": "customer", "target": "debt", "delta": lambda d: -d["amount"], "min": 0,
                         "error": "To'lov summasi mijoz qarzidan oshib ketdi"}]),
        Module("suppliers", "Yetkazib beruvchilar", "building", singular="yetkazib beruvchi",
               fields=[Field("name", "Nomi"), Field("phone", "Telefon", "phone", required=False),
                       Field("note", "Qaysi tovarlar", required=False)]),
        employees_module(),
        salaries_module(),
    ]
    return Sector(
        "savdo", "Savdo / Do'kon", "Do'kon, supermarket, ulgurji savdo", "shop", "trade",
        "Ombor, sotuv va qarzlarni bir joyda yuriting, yalpi foydani aniq biling.",
        ["Tovar qoldig'i avtomatik hisobi", "Sotuv va yalpi foyda", "Mijozlar qarzi daftari", "ABC tahlil va kam qolgan tovarlar"],
        modules,
        metrics=[REVENUE, EXPENSES, PROFIT,
                 M("gross", "Yalpi foyda (savdo)", lambda c: c.sum("sales", margin), icon="graph-up-arrow"),
                 M("sales_count", "Sotuvlar soni", lambda c: c.count("sales"), fmt="int", icon="receipt"),
                 M("avg_check", "O'rtacha chek", lambda c: ratio(c.sum("sales", total_qty_price), c.count("sales")), icon="basket")],
        infos=[low_stock_info("products", "Kam qolgan tovar"), stock_value_info("products", "buy_price", "Ombor qiymati (kelish narxida)"),
               {"label": "Mijozlar qarzi", "icon": "journal-text",
                "fn": lambda c: {"value": sum(num(r.get("debt")) for r in c.catalog("customers")), "fmt": "money",
                                 "note": f"{sum(1 for r in c.catalog('customers') if num(r.get('debt')) > 0)} ta qarzdor",
                                 "level": "warn" if any(num(r.get("debt")) > 0 for r in c.catalog("customers")) else "ok", "link": "customers"}}],
        charts=[top_chart("Eng ko'p sotilgan tovarlar (summa)", "sales", "product", total_qty_price),
                top_chart("Eng foydali tovarlar (yalpi foyda)", "sales", "product", margin)],
        insights=[low_stock_insight("products", "tovar"), _debt_insight, _dead_stock_insight],
        playbook=[
            ("ABC tahlil", "Daromadning 80% ini beradigan A-guruh tovarlari hech qachon tugamasligi kerak. C-guruh tovarlarini qisqartirib, pulni aylanmaga qaytaring."),
            ("Minimal qoldiq tizimi", "Har bir tovar uchun minimal qoldiq kiriting — tizim tugayotgan tovarlarni o'zi ko'rsatadi va bo'sh peshtaxta tufayli yo'qotish kamayadi."),
            ("Ustamani boshqarish", "Kam foyda beradigan tovarlarda narxni qayta ko'rib chiqing, mashhur tovarlarga qo'shimcha (cross-sell) mahsulot taklif qiling."),
            ("Qarzni nazorat qilish", "Qarzga savdo limitini belgilang va qarzdorlar bilan har hafta bog'laning. Uzoq qarz — muzlatilgan aylanma mablag'."),
            ("O'rtacha chekni oshirish", "Kassa yonida tez sotiladigan mayda tovarlar, 'ikkitasini olsangiz chegirma' kabi aksiyalar o'rtacha chekni oshiradi."),
            ("Sodiqlik dasturi", "Doimiy mijozlarga bonus yoki chegirma kartasi bering — yangi mijoz jalb qilish eskisini saqlashdan 5 baravar qimmat."),
        ],
        abc=("sales", "product", total_qty_price),
    )


def _debt_insight(c, prev):
    debtors = sorted([r for r in c.catalog("customers") if num(r.get("debt")) > 0], key=lambda r: -num(r.get("debt")))
    if not debtors:
        return []
    total = sum(num(r["debt"]) for r in debtors)
    names = ", ".join(f"{r['name']}" for r in debtors[:5])
    return [("warn", f"Mijozlar qarzi: {total:,.0f} so'm".replace(",", " "),
             f"{len(debtors)} ta qarzdor, eng kattalari: {names}. Qarzni undirish rejasini tuzing.")]


def _dead_stock_insight(c, prev):
    sold = {r.get("product") for r in c.records("sales")}
    dead = [r for r in c.catalog("products") if num(r.get("stock")) > 0 and r["_id"] not in sold]
    if dead and c.records("sales"):
        value = sum(money_mul(r.get("stock"), r.get("buy_price")) for r in dead)
        return [("info", f"{len(dead)} ta tovar shu oyda umuman sotilmadi",
                 f"Ularda {value:,.0f} so'm pul muzlab turibdi: ".replace(",", " ") + ", ".join(r["name"] for r in dead[:5])
                 + ". Chegirma yoki aksiya orqali sotishni ko'rib chiqing.")]
    return []


def _education():
    def course_of_student(c, student):
        group = c.get("groups", student.get("group"))
        return c.get("courses", group.get("course")) if group else None

    modules = [
        Module("courses", "Kurslar", "journal-bookmark", singular="kurs",
               fields=[Field("name", "Kurs nomi"), Field("price", "Oylik to'lov", "money"),
                       Field("duration", "Davomiyligi", required=False, placeholder="Masalan: 6 oy")]),
        Module("teachers", "O'qituvchilar", "person-badge", singular="o'qituvchi",
               fields=[Field("name", "F.I.Sh."), Field("subject", "Fani"), Field("phone", "Telefon", "phone", required=False),
                       Field("salary", "Oylik maosh", "money", required=False)]),
        Module("groups", "Guruhlar", "people", singular="guruh",
               fields=[Field("name", "Guruh nomi"), Field("course", "Kurs", "ref", ref="courses"),
                       Field("teacher", "O'qituvchi", "ref", ref="teachers", required=False),
                       Field("schedule", "Dars jadvali", required=False, placeholder="Du-Chor-Ju 14:00"),
                       Field("capacity", "Sig'imi (o'rin)", "number", required=False)]),
        Module("students", "O'quvchilar", "mortarboard", singular="o'quvchi", date_field="joined",
               fields=[Field("name", "F.I.Sh."), Field("phone", "Telefon", "phone", required=False),
                       Field("group", "Guruh", "ref", ref="groups"), Field("joined", "Qo'shilgan sana", "date", default=today_str),
                       Field("status", "Holati", "select", options=["Faol", "Muzlatilgan", "Ketgan"])]),
        Module("payments", "To'lovlar", "credit-card", kind="journal", singular="to'lov", date_field="date",
               description="O'quvchi to'lovlari daromadga yoziladi. Qarzdorlar avtomatik aniqlanadi.",
               fields=[date_field(), Field("student", "O'quvchi", "ref", ref="students"),
                       Field("month", "Qaysi oy uchun", "month", default=lambda: today_str()[:7]),
                       Field("amount", "Summa", "money"), Field("method", "To'lov turi", "select", options=PAYMENTS)],
               effects=[income("O'quv to'lovi", lambda d: d["amount"])]),
        Module("leads", "Yangi murojaatlar", "telephone-inbound", kind="journal", singular="murojaat", date_field="date",
               description="Qiziqish bildirganlar. Konversiya (o'quvchiga aylanish) foizi hisoblanadi.",
               fields=[date_field(), Field("name", "Ismi"), Field("phone", "Telefon", "phone"),
                       Field("course", "Qiziqqan kurs", "ref", ref="courses", required=False),
                       Field("source", "Qayerdan bildi", "select", options=["Instagram", "Telegram", "Tanish orqali", "Reklama", "Boshqa"]),
                       Field("status", "Holati", "select", options=["Yangi", "Bog'lanildi", "Sinov darsida", "O'quvchi bo'ldi", "Rad etdi"])]),
        salaries_module("teachers"),
    ]

    def debtors(c):
        ym = c.today.strftime("%Y-%m")
        paid = {}
        for p in c.catalog("payments"):
            if p.get("month") == ym:
                paid[p.get("student")] = paid.get(p.get("student"), 0) + num(p.get("amount"))
        out = []
        for s in c.catalog("students"):
            if s.get("status") != "Faol":
                continue
            course = course_of_student(c, s)
            due = num(course.get("price")) if course else 0
            if due - paid.get(s["_id"], 0) > 0:
                out.append((s, due - paid.get(s["_id"], 0)))
        return out

    def debtors_info(c):
        d = debtors(c)
        return {"value": len(d), "fmt": "int", "level": "warn" if d else "ok", "link": "payments",
                "note": f"Jami {sum(x for _, x in d):,.0f} so'm (shu oy)".replace(",", " ") if d else "Hamma to'lagan"}

    def debtors_insight(c, prev):
        d = debtors(c)
        if not d:
            return []
        return [("warn", f"Shu oy uchun {len(d)} ta o'quvchi to'lov qilmagan",
                 "Qarzdorlar: " + ", ".join(f"{s['name']} ({x:,.0f})".replace(",", " ") for s, x in d[:6])
                 + ". Ota-onalarga eslatma yuboring.")]

    def conversion_insight(c, prev):
        leads = c.records("leads")
        if len(leads) < 3:
            return []
        conv = sum(1 for r in leads if r.get("status") == "O'quvchi bo'ldi") / len(leads) * 100
        sources = {}
        for r in leads:
            s = sources.setdefault(r.get("source"), [0, 0])
            s[0] += 1
            s[1] += r.get("status") == "O'quvchi bo'ldi"
        best = max(sources.items(), key=lambda kv: (kv[1][1] / kv[1][0], kv[1][0]))
        level = "warn" if conv < 25 else "ok"
        return [(level, f"Murojaatlar konversiyasi: {conv:.0f}%",
                 f"Eng samarali manba: {best[0]} ({best[1][1]}/{best[1][0]}). Reklama byudjetini shu kanalga ko'proq yo'naltiring."
                 + (" Sinov darsini taklif qilish konversiyani oshiradi." if conv < 25 else ""))]

    def churn_insight(c, prev):
        left = [s for s in c.catalog("students") if s.get("status") == "Ketgan"]
        active = [s for s in c.catalog("students") if s.get("status") == "Faol"]
        if left and active and len(left) / (len(left) + len(active)) > 0.15:
            return [("warn", f"Ketgan o'quvchilar ulushi {len(left) / (len(left) + len(active)) * 100:.0f}%",
                     "Ketish sabablarini so'rang, o'qituvchilar sifatini va natijalarni ota-onalarga ko'rsatishni yo'lga qo'ying.")]
        return []

    def fill_info(c):
        groups = c.catalog("groups")
        cap = sum(num(g.get("capacity")) for g in groups)
        active = [s for s in c.catalog("students") if s.get("status") == "Faol"]
        return {"value": len(active), "fmt": "int", "level": "ok", "link": "students",
                "note": f"Guruhlar to'liqligi {ratio(len(active), cap, True):.0f}%" if cap else f"{len(groups)} ta guruh"}

    return Sector(
        "talim", "Ta'lim", "O'quv markazi, kurslar, xususiy maktab", "mortarboard", "education",
        "O'quvchilar, guruhlar, to'lovlar va qarzdorlarni avtomatik nazorat qiling.",
        ["O'quvchilar va guruhlar", "Oylik to'lovlar va qarzdorlar", "Murojaatlar konversiyasi", "O'qituvchilar ish haqi"],
        modules,
        metrics=[REVENUE, EXPENSES, PROFIT,
                 M("new_students", "Yangi o'quvchilar", lambda c: c.count("students"), fmt="int", icon="person-plus"),
                 M("leads", "Murojaatlar", lambda c: c.count("leads"), fmt="int", icon="telephone-inbound"),
                 M("conversion", "Konversiya", lambda c: ratio(c.count("leads", lambda d: d.get("status") == "O'quvchi bo'ldi"), c.count("leads"), True),
                   fmt="percent", icon="funnel")],
        infos=[{"label": "Faol o'quvchilar", "icon": "mortarboard", "fn": fill_info},
               {"label": "To'lamaganlar (shu oy)", "icon": "exclamation-circle", "fn": debtors_info},
               {"label": "Kurslar", "icon": "journal-bookmark",
                "fn": lambda c: {"value": len(c.catalog("courses")), "fmt": "int", "level": "ok", "link": "courses",
                                 "note": f"{len(c.catalog('teachers'))} ta o'qituvchi"}}],
        charts=[{"title": "O'quvchilar soni (kurs bo'yicha)", "fmt": "int", "fn": lambda c: _students_by_course(c, course_of_student)},
                top_chart("To'lovlar (o'quvchi bo'yicha)", "payments", "student", lambda d: num(d.get("amount")))],
        insights=[debtors_insight, conversion_insight, churn_insight],
        playbook=[
            ("O'quvchilarni saqlab qolish", "Har oy ota-onalarga natija hisobotini yuboring. O'quvchini saqlab qolish yangisini jalb qilishdan arzon."),
            ("Bepul sinov darsi", "Murojaat qilganlarga bepul sinov darsini taklif qiling — konversiya odatda 2 baravar oshadi."),
            ("Tavsiya dasturi", "Do'stini olib kelgan o'quvchiga chegirma bering. 'Tanish orqali' kelganlar eng sodiq mijozlar."),
            ("Guruhlarni to'ldirish", "Kam to'lgan guruhlarni birlashtiring, to'lgan kurslar uchun yangi guruh oching. Bo'sh o'rin — yo'qotilgan daromad."),
            ("To'lov intizomi", "Oyning 1-5 kunlari to'lov muddatini belgilang va qarzdorlarga avtomatik eslatma yuboring."),
            ("Reklama kanallarini o'lchash", "Har bir murojaat manbasini yozib boring va eng ko'p o'quvchi keltirgan kanalga byudjetni ko'paytiring."),
        ],
    )


def _students_by_course(c, course_of_student):
    counts = {}
    for s in c.catalog("students"):
        if s.get("status") != "Faol":
            continue
        course = course_of_student(c, s)
        name = course["name"] if course else "—"
        counts[name] = counts.get(name, 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])
    return [k for k, _ in top], [v for _, v in top]


def _services():
    done = lambda d: d.get("status") == "Bajarildi"
    modules = [
        Module("services", "Xizmatlar", "list-check", singular="xizmat",
               fields=[Field("name", "Xizmat nomi"), Field("price", "Narxi", "money"),
                       Field("duration", "Davomiyligi (daqiqa)", "number", required=False)]),
        Module("orders", "Buyurtmalar / Navbat", "calendar-check", kind="journal", singular="buyurtma", date_field="date",
               description="Navbat va buyurtmalar. 'Bajarildi' holatidagi buyurtmalar daromadga yoziladi.",
               fields=[date_field(), Field("time", "Vaqti", "time", required=False), Field("customer", "Mijoz", "ref", ref="customers"),
                       Field("service", "Xizmat", "ref", ref="services"), Field("employee", "Usta / xodim", "ref", ref="employees", required=False),
                       Field("price", "Narxi", "money", required=False, help="Bo'sh qoldirilsa xizmat narxi olinadi"),
                       Field("status", "Holati", "select", options=["Rejalashtirilgan", "Bajarildi", "Bekor qilindi"])],
               autofill={"price": ("service", "price")},
               effects=[income("Xizmat ko'rsatish", lambda d: d["price"], when=done)]),
        Module("customers", "Mijozlar", "person-vcard", singular="mijoz",
               fields=[Field("name", "Ismi"), Field("phone", "Telefon", "phone", required=False), Field("note", "Izoh", required=False)]),
        Module("supplies", "Sarf materiallari", "box2", singular="material",
               description="Xizmat uchun ishlatiladigan materiallar qoldig'i.",
               fields=[Field("name", "Nomi"), Field("unit", "O'lchov birligi", "select", options=UNITS),
                       Field("stock", "Qoldiq", "number", default=0), Field("min_stock", "Minimal qoldiq", "number", required=False)]),
        employees_module(position_label="Mutaxassisligi"),
        salaries_module(),
    ]

    def today_info(c):
        t = c.today.isoformat()
        items = [r for r in c.catalog("orders") if r.get("date") == t and r.get("status") == "Rejalashtirilgan"]
        return {"value": len(items), "fmt": "int", "level": "ok", "link": "orders",
                "note": ", ".join(f"{r.get('time') or ''} {c.label('customers', r.get('customer'))}".strip() for r in items[:3]) or "Bugun navbat yo'q"}

    def repeat_info(c):
        counts = {}
        for r in c.catalog("orders"):
            if done(r):
                counts[r.get("customer")] = counts.get(r.get("customer"), 0) + 1
        rep = sum(1 for v in counts.values() if v > 1)
        return {"value": ratio(rep, len(counts), True), "fmt": "percent", "level": "ok", "link": "customers",
                "note": f"{len(c.catalog('customers'))} ta mijoz bazada"}

    def cancel_insight(c, prev):
        total = c.count("orders")
        if total < 3:
            return []
        rate = c.count("orders", lambda d: d.get("status") == "Bekor qilindi") / total * 100
        if rate > 10:
            return [("warn", f"Bekor qilingan buyurtmalar: {rate:.0f}%",
                     "Mijozlarga navbatdan 1 kun oldin eslatma yuboring va oldindan to'lov (zaklad) joriy qiling.")]
        return []

    def employee_insight(c, prev):
        totals = {}
        for r in c.records("orders"):
            if done(r) and r.get("employee"):
                totals[r["employee"]] = totals.get(r["employee"], 0) + num(r.get("price"))
        if len(totals) < 2:
            return []
        best = max(totals.items(), key=lambda kv: kv[1])
        return [("ok", f"Eng ko'p daromad keltirgan xodim: {c.label('employees', best[0])}",
                 f"Shu oyda {best[1]:,.0f} so'mlik xizmat ko'rsatdi. Rag'batlantirish tizimini (KPI bonus) joriy qiling.".replace(",", " "))]

    return Sector(
        "xizmat", "Xizmat ko'rsatish", "Salon, ta'mirlash, klinika, avtoservis", "briefcase", "services",
        "Navbat, mijozlar va xodimlar ishini tartibga soling, daromadni oshiring.",
        ["Navbat va buyurtmalar jurnali", "Mijozlar bazasi va qayta kelish", "Xodimlar samaradorligi", "Bekor qilishlar tahlili"],
        modules,
        metrics=[REVENUE, EXPENSES, PROFIT,
                 M("done", "Bajarilgan buyurtmalar", lambda c: c.count("orders", done), fmt="int", icon="check2-circle"),
                 M("avg_check", "O'rtacha chek", lambda c: ratio(c.sum("orders", lambda d: num(d.get("price")), done), c.count("orders", done)), icon="basket"),
                 M("cancel_rate", "Bekor qilish", lambda c: ratio(c.count("orders", lambda d: d.get("status") == "Bekor qilindi"), c.count("orders"), True),
                   fmt="percent", better="down", icon="x-circle")],
        infos=[{"label": "Bugungi navbat", "icon": "calendar-day", "fn": today_info},
               {"label": "Qayta keluvchi mijozlar", "icon": "arrow-repeat", "fn": repeat_info},
               low_stock_info("supplies", "Kam qolgan material")],
        charts=[top_chart("Daromad (xizmat bo'yicha)", "orders", "service", lambda d: num(d.get("price")) if done(d) else 0),
                top_chart("Daromad (xodim bo'yicha)", "orders", "employee", lambda d: num(d.get("price")) if done(d) else 0)],
        insights=[cancel_insight, employee_insight, low_stock_insight("supplies", "material")],
        playbook=[
            ("Eslatma tizimi", "Navbatdan 1 kun va 2 soat oldin SMS/Telegram eslatma yuboring — kelmay qolishlar 30-50% ga kamayadi."),
            ("Qayta kelishni rag'batlantirish", "Har 5-tashrifdan keyin chegirma yoki bepul xizmat bering. Qayta keluvchi mijoz ulushini 40% dan oshirishni maqsad qiling."),
            ("Qo'shimcha xizmat (upsell)", "Asosiy xizmatga mos qo'shimcha xizmat taklif qiling — o'rtacha chek oshadi."),
            ("Xodimlarga KPI", "Ish haqining bir qismini bajarilgan buyurtmalar summasiga bog'lang."),
            ("Bo'sh vaqtlarni to'ldirish", "Kam band soatlarga chegirma bering, band vaqtlarda narxni optimallashtiring."),
            ("Onlayn sharhlar", "Mamnun mijozlardan Google/Yandex xaritada sharh qoldirishni so'rang — yangi mijozlarning asosiy manbasi."),
        ],
    )


def _food():
    def food_cost(d):
        return money_mul(d.get("qty"), d.get("cost"))

    modules = [
        Module("menu", "Menyu", "card-list", singular="taom",
               fields=[Field("name", "Nomi"), Field("category", "Kategoriya", "select",
                                                    options=["Taomlar", "Salatlar", "Ichimliklar", "Shirinliklar", "Fast-food", "Boshqa"]),
                       Field("price", "Narxi", "money"), Field("cost", "Tannarxi", "money", required=False)],
               computed=[("fc", "Food cost", "percent", lambda d: ratio(num(d.get("cost")), num(d.get("price")), True))]),
        Module("orders", "Sotuvlar", "receipt", kind="journal", singular="sotuv", date_field="date",
               description="Sotilgan taomlar daromadga yoziladi, tannarx (food cost) avtomatik hisoblanadi.",
               fields=[date_field(), Field("item", "Taom", "ref", ref="menu"), Field("qty", "Soni", "number"),
                       Field("price", "Narxi", "money", required=False, help="Bo'sh qoldirilsa menyu narxi olinadi"),
                       Field("table", "Stol / yetkazib berish", required=False), Field("payment", "To'lov turi", "select", options=PAYMENTS)],
               autofill={"price": ("item", "price")}, snapshot={"cost": ("item", "cost")}, computed=[TOTAL],
               effects=[income("Taom sotuvi")]),
        Module("ingredients", "Ombor (masalliqlar)", "basket", singular="masalliq",
               fields=[Field("name", "Nomi"), Field("unit", "O'lchov birligi", "select", options=UNITS),
                       Field("stock", "Qoldiq", "number", default=0), Field("unit_price", "Birlik narxi", "money", required=False),
                       Field("min_stock", "Minimal qoldiq", "number", required=False)]),
        Module("ingredient_purchases", "Masalliq xaridi", "truck", kind="journal", singular="xarid", date_field="date",
               fields=[date_field(), Field("ingredient", "Masalliq", "ref", ref="ingredients"), Field("qty", "Miqdori", "number"),
                       Field("price", "Birlik narxi", "money", required=False), Field("supplier", "Yetkazib beruvchi", required=False)],
               autofill={"price": ("ingredient", "unit_price")}, computed=[TOTAL],
               effects=[stock_in("ingredient"), expense("Masalliq xaridi")]),
        Module("ingredient_usage", "Masalliq sarfi", "fire", kind="journal", singular="sarf", date_field="date",
               description="Oshxonada ishlatilgan masalliq ombordan ayiriladi.",
               fields=[date_field(), Field("ingredient", "Masalliq", "ref", ref="ingredients"), Field("qty", "Miqdori", "number"),
                       Field("note", "Izoh", required=False)],
               effects=[stock_out("ingredient", "Omborda yetarli masalliq yo'q")]),
        employees_module(),
        salaries_module(),
    ]

    def fc_insight(c, prev):
        rev = c.sum("orders", total_qty_price)
        if not rev:
            return []
        fc = c.sum("orders", food_cost) / rev * 100
        if fc > 35:
            return [("danger", f"Food cost yuqori: {fc:.1f}%", "Me'yor 28-35%. Porsiyalarni standartlashtiring, qimmat masalliqlarni almashtiring yoki narxni qayta ko'rib chiqing.")]
        if fc > 0:
            return [("ok", f"Food cost me'yorda: {fc:.1f}%", "Me'yor 28-35%. Shu darajani saqlang.")]
        return []

    return Sector(
        "ovqatlanish", "Umumiy ovqatlanish", "Restoran, kafe, fast-food", "cup-hot", "food",
        "Menyu, sotuv, masalliqlar va food cost'ni nazorat qiling.",
        ["Menyu va tannarx (food cost)", "Kunlik sotuvlar", "Masalliqlar ombori", "Eng foydali taomlar tahlili"],
        modules,
        metrics=[REVENUE, EXPENSES, PROFIT,
                 M("portions", "Sotilgan porsiyalar", lambda c: c.sum("orders", lambda d: num(d.get("qty"))), fmt="number", icon="egg-fried"),
                 M("avg_check", "O'rtacha chek", lambda c: ratio(c.sum("orders", total_qty_price), c.count("orders")), icon="basket"),
                 M("food_cost", "Food cost", lambda c: ratio(c.sum("orders", food_cost), c.sum("orders", total_qty_price), True),
                   fmt="percent", better="down", icon="pie-chart")],
        infos=[low_stock_info("ingredients", "Kam qolgan masalliq"), stock_value_info("ingredients", "unit_price", "Ombor qiymati"),
               {"label": "Menyudagi taomlar", "icon": "card-list",
                "fn": lambda c: {"value": len(c.catalog("menu")), "fmt": "int", "level": "ok", "link": "menu", "note": "Menyu pozitsiyalari"}}],
        charts=[top_chart("Eng ko'p sotilgan taomlar (summa)", "orders", "item", total_qty_price),
                top_chart("Eng ko'p sotilgan taomlar (soni)", "orders", "item", lambda d: num(d.get("qty")), fmt="number")],
        insights=[fc_insight, low_stock_insight("ingredients", "masalliq")],
        playbook=[
            ("Menyu injiniringi", "Taomlarni ommaboplik va foydalilik bo'yicha 4 guruhga ajrating: 'Yulduzlar'ni ko'zga tashlanadigan joyga qo'ying, 'Itlar'ni menyudan olib tashlang."),
            ("Food cost nazorati", "Har bir taom uchun texnologik karta (retsept) tuzing va food cost'ni 28-35% oralig'ida saqlang."),
            ("Isrofni kamaytirish", "Masalliq sarfini kunlik yozib boring va sotuv bilan solishtiring — farq isrof yoki o'g'irlikni ko'rsatadi."),
            ("O'rtacha chekni oshirish", "Ofitsiantlarga ichimlik va desert taklif qilishni o'rgating, kombo-setlar yarating."),
            ("Yetkazib berish", "Yetkazib berish xizmatlari orqali qo'shimcha savdo kanali oching."),
            ("Bo'sh soatlar", "Tushlikdan keyingi kam band soatlarga 'happy hour' yoki biznes-lanch aksiyasini qo'llang."),
        ],
        abc=("orders", "item", total_qty_price),
    )


def _agro():
    modules = [
        Module("fields", "Yer maydonlari", "map", singular="maydon",
               fields=[Field("name", "Nomi / kontur"), Field("area", "Maydoni (gektar)", "number"),
                       Field("crop", "Ekin turi", required=False)]),
        Module("products", "Mahsulot ombori", "box-seam", singular="mahsulot",
               fields=[Field("name", "Nomi"), Field("unit", "O'lchov birligi", "select", options=UNITS),
                       Field("stock", "Qoldiq", "number", default=0), Field("sell_price", "Sotuv narxi", "money", required=False)]),
        Module("harvest", "Hosil yig'ish", "basket2", kind="journal", singular="hosil", date_field="date",
               description="Yig'ilgan hosil omborga qo'shiladi.",
               fields=[date_field(), Field("field", "Maydon", "ref", ref="fields", required=False),
                       Field("product", "Mahsulot", "ref", ref="products"), Field("qty", "Miqdori", "number")],
               effects=[stock_in("product")]),
        Module("sales", "Sotuvlar", "cart-check", kind="journal", singular="sotuv", date_field="date",
               fields=[date_field(), Field("product", "Mahsulot", "ref", ref="products"), Field("qty", "Miqdori", "number"),
                       Field("price", "Narxi (1 birlik)", "money", required=False), Field("buyer", "Xaridor", required=False),
                       Field("payment", "To'lov turi", "select", options=PAYMENTS)],
               autofill={"price": ("product", "sell_price")}, computed=[TOTAL],
               effects=[stock_out("product"), income("Mahsulot sotuvi")]),
        Module("farm_expenses", "Agro xarajatlar", "droplet", kind="journal", singular="xarajat", date_field="date",
               description="Urug', o'g'it, yoqilg'i va boshqa xarajatlar maydon bo'yicha hisoblanadi.",
               fields=[date_field(), Field("field", "Maydon", "ref", ref="fields", required=False),
                       Field("category", "Turi", "select", options=["Urug' / ko'chat", "O'g'it", "Kimyoviy ishlov", "Yoqilg'i", "Suv", "Texnika ijarasi", "Boshqa"]),
                       Field("amount", "Summa", "money"), Field("note", "Izoh", required=False)],
               effects=[{"type": "ledger", "kind": "expense", "category": lambda d: d["category"], "amount": lambda d: d["amount"]}]),
        Module("livestock", "Chorva", "piggy-bank", singular="chorva turi",
               fields=[Field("name", "Turi"), Field("count", "Soni (bosh)", "number"), Field("note", "Izoh", required=False)]),
        Module("equipment", "Texnika", "truck-front", singular="texnika",
               fields=[Field("name", "Nomi"), Field("status", "Holati", "select", options=["Ishlayapti", "Ta'mirda", "To'xtagan"]),
                       Field("next_service", "Keyingi texnik xizmat", "date", required=False)]),
        employees_module(),
        salaries_module(),
    ]

    def yield_info(c):
        area = sum(num(f.get("area")) for f in c.catalog("fields"))
        year = str(c.today.year)
        harvested = sum(num(h.get("qty")) for h in c.catalog("harvest") if (h.get("date") or "").startswith(year))
        return {"value": area, "fmt": "number", "level": "ok", "link": "fields",
                "note": f"Hosildorlik ({year}): {ratio(harvested, area):,.0f} / ga".replace(",", " ") if area else "Maydon kiritilmagan"}

    def field_cost_insight(c, prev):
        out = []
        cost = {}
        for e in c.catalog("farm_expenses"):
            if e.get("field") and (e.get("date") or "").startswith(str(c.today.year)):
                cost[e["field"]] = cost.get(e["field"], 0) + num(e.get("amount"))
        fields = {f["_id"]: f for f in c.catalog("fields")}
        per_ha = [(fields[k], v / num(fields[k].get("area"))) for k, v in cost.items() if k in fields and num(fields[k].get("area"))]
        if len(per_ha) >= 2:
            per_ha.sort(key=lambda x: -x[1])
            f, v = per_ha[0]
            out.append(("info", f"Eng qimmat maydon: {f['name']}",
                        f"Gektariga {v:,.0f} so'm xarajat (shu yil). Xarajat tarkibini boshqa maydonlar bilan solishtiring.".replace(",", " ")))
        return out

    return Sector(
        "qishloq", "Qishloq xo'jaligi", "Fermer xo'jaligi, issiqxona, chorvachilik", "tree", "agro",
        "Maydonlar, hosil, xarajat va sotuvni gektar bo'yicha aniq hisoblang.",
        ["Yer maydonlari va hosildorlik", "Hosil va mahsulot ombori", "Maydon bo'yicha xarajatlar", "Chorva va texnika"],
        modules,
        metrics=[REVENUE, EXPENSES, PROFIT,
                 M("harvest", "Yig'ilgan hosil", lambda c: c.sum("harvest", lambda d: num(d.get("qty"))), fmt="number", icon="basket2"),
                 M("sold", "Sotilgan miqdor", lambda c: c.sum("sales", lambda d: num(d.get("qty"))), fmt="number", icon="cart-check"),
                 MARGIN],
        infos=[{"label": "Jami maydon (ga)", "icon": "map", "fn": yield_info}, stock_value_info("products", "sell_price", "Ombordagi mahsulot qiymati"),
               service_due_info()],
        charts=[top_chart("Hosil (maydon bo'yicha)", "harvest", "field", lambda d: num(d.get("qty")), fmt="number"),
                top_chart("Sotuv (mahsulot bo'yicha)", "sales", "product", total_qty_price)],
        insights=[field_cost_insight, service_insight],
        playbook=[
            ("Gektar bo'yicha hisob", "Har bir maydon xarajati va hosilini alohida yozing — qaysi ekin eng foydali ekanini aniq bilasiz."),
            ("Tomchilatib sug'orish", "Suv va o'g'it xarajatini 30-50% ga kamaytiradi, hosildorlikni oshiradi; davlat subsidiyalarini o'rganing."),
            ("Saqlash va qayta ishlash", "Hosilni mavsumda arzon sotish o'rniga sovutgichda saqlab, narx oshganda soting yoki qayta ishlang."),
            ("To'g'ridan-to'g'ri sotuv", "Vositachisiz do'kon, bozor va eksportchilar bilan shartnoma tuzing."),
            ("Texnika xizmati", "Mavsum oldidan texnikani to'liq tekshiruvdan o'tkazing — mavsum o'rtasidagi buzilish eng qimmat."),
            ("Ekinlar almashinuvi", "Tuproq unumdorligini saqlash uchun almashlab ekish rejasini tuzing."),
        ],
        abc=("sales", "product", total_qty_price),
    )


SECTORS = {s.key: s for s in (_production(), _trade(), _education(), _services(), _food(), _agro())}


def get_sector(key):
    return SECTORS.get(key)
