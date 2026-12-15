import csv
import io
from datetime import date, datetime

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import records
from .analytics import (abc_analysis, all_insights, metric_cards, month_label, monthly_series, period_contexts, shift_month,
                        valid_month, goal_progress, Ctx, month_bounds)
from .auth import login_required, password_problems
from .db import get_db
from .numbers import fmt, num

bp = Blueprint("main", __name__, url_prefix="/panel")

INCOME_CATEGORIES = ["Sotuv", "Xizmat", "Investitsiya", "Qarz olindi", "Boshqa daromad"]
EXPENSE_CATEGORIES = ["Ijara", "Kommunal to'lovlar", "Soliq", "Reklama", "Transport", "Ish haqi", "Xomashyo / tovar",
                      "Ta'mirlash", "Aloqa va internet", "Bank xizmati", "Boshqa xarajat"]


def current_month():
    return date.today().strftime("%Y-%m")


def selected_month():
    return valid_month(request.args.get("oy", ""), current_month())


def get_module(key):
    module = g.sector.module(key)
    if not module:
        abort(404)
    return module


def ref_labels(module):
    return {f.name: records.labels(g.biz["id"], g.sector, f.ref) for f in module.fields if f.type == "ref"}


def display_value(f, value, refs):
    if value is None or value == "":
        return ""
    if f.type == "ref":
        return refs.get(f.name, {}).get(value, "—")
    if f.type in ("money", "number"):
        return fmt(value, f.type)
    return value


@bp.app_context_processor
def inject():
    return {"month_label": month_label, "shift_month": shift_month}


@bp.route("/")
@login_required
def dashboard():
    ym = selected_month()
    cur, prev, same = period_contexts(g.biz, g.sector, ym)
    cards = metric_cards(g.sector, cur, prev, same)
    now_ctx = Ctx(g.biz, g.sector, *month_bounds(current_month()))
    infos = [dict(i["fn"](now_ctx), label=i["label"], icon=i["icon"]) for i in g.sector.infos]
    charts = []
    for ch in g.sector.charts:
        labels, values = ch["fn"](cur)
        charts.append({"title": ch["title"], "labels": labels, "values": values, "fmt": ch["fmt"]})
    series = monthly_series(g.biz["id"], 12, ym)
    insights = all_insights(g.sector, cur, prev, same)[:4]
    goals, days = goal_progress(g.biz, g.sector, ym)
    recent = get_db().execute("SELECT * FROM transactions WHERE business_id=? ORDER BY date DESC, id DESC LIMIT 6",
                              (g.biz["id"],)).fetchall()
    return render_template("app/dashboard.html", ym=ym, prev_ym=shift_month(ym, -1), cards=cards, infos=infos, charts=charts,
                           series=series, insights=insights, goals=goals, days=days, same=same, recent=recent)


@bp.route("/m/<key>")
@login_required
def module_list(key):
    module = get_module(key)
    ym = selected_month() if module.kind == "journal" else None
    all_time = module.kind == "journal" and request.args.get("oy") == "hammasi"
    if module.kind == "journal" and not all_time:
        start, end = month_bounds(ym)
        rows = records.list_records(g.biz["id"], module, start.isoformat(), end.isoformat())
    else:
        rows = records.list_records(g.biz["id"], module)
    refs = ref_labels(module)
    columns = [f for f in module.fields if f.in_list]
    table = []
    for r in rows:
        cells = [display_value(f, r.get(f.name), refs) for f in columns]
        cells += [fmt(fn(r), kind) for _, _, kind, fn in module.computed]
        warn = r.get("min_stock") is not None and num(r.get("stock")) <= num(r.get("min_stock"))
        table.append({"id": r["_id"], "cells": cells, "warn": warn})
    totals = []
    if module.kind == "journal":
        for f in columns:
            totals.append(fmt(sum(num(r.get(f.name)) for r in rows), "money") if f.type == "money" else "")
        for _, _, kind, fn in module.computed:
            totals.append(fmt(sum(fn(r) for r in rows), kind) if kind == "money" else "")
    headers = [f.label for f in columns] + [c[1] for c in module.computed]
    return render_template("app/module_list.html", module=module, headers=headers, table=table, totals=totals,
                           ym=ym, all_time=all_time)


def _form_view(module, existing=None):
    if request.method == "POST":
        data, errors = records.parse_form(g.biz["id"], g.sector, module, request.form, existing)
        if not errors:
            try:
                if existing:
                    records.update(g.biz["id"], module, existing["_id"], {k: v for k, v in existing.items() if k != "_id"}, data)
                    flash(f"{module.singular.capitalize()} yangilandi.", "ok")
                else:
                    records.create(g.biz["id"], module, data)
                    flash(f"{module.singular.capitalize()} qo'shildi.", "ok")
                if request.form.get("again"):
                    return redirect(url_for("main.module_new", key=module.key))
                back = data.get(module.date_field, "")[:7] if module.date_field and data.get(module.date_field) else None
                return redirect(url_for("main.module_list", key=module.key, oy=back) if back and module.kind == "journal"
                                else url_for("main.module_list", key=module.key))
            except records.EffectError as e:
                errors = [str(e)]
        for e in errors:
            flash(e, "danger")
        values = request.form
    else:
        values = {}
        if existing:
            values = {k: ("" if v is None else (int(v) if isinstance(v, float) and v == int(v) else v)) for k, v in existing.items()}
        else:
            for f in module.fields:
                if f.default is not None:
                    values[f.name] = f.default() if callable(f.default) else f.default
    options = {}
    for f in module.fields:
        if f.type == "ref":
            ref_mod = g.sector.module(f.ref)
            options[f.name] = {"items": sorted(records.labels(g.biz["id"], g.sector, f.ref).items(), key=lambda kv: kv[1].lower()),
                               "module": ref_mod}
    hints = {}
    for target, (ref_field, src) in module.autofill.items():
        ref_mod = module.field(ref_field).ref
        hints[target] = {"ref": ref_field,
                         "values": {r["_id"]: r.get(src) for r in records.list_records(g.biz["id"], g.sector.module(ref_mod))}}
    return render_template("app/module_form.html", module=module, values=values, options=options, existing=existing, hints=hints)


@bp.route("/m/<key>/yangi", methods=["GET", "POST"])
@login_required
def module_new(key):
    return _form_view(get_module(key))


@bp.route("/m/<key>/<int:rec_id>", methods=["GET", "POST"])
@login_required
def module_edit(key, rec_id):
    module = get_module(key)
    existing = records.load(g.biz["id"], key, rec_id)
    if not existing:
        abort(404)
    return _form_view(module, existing)


@bp.post("/m/<key>/<int:rec_id>/ochirish")
@login_required
def module_delete(key, rec_id):
    module = get_module(key)
    existing = records.load(g.biz["id"], key, rec_id)
    if not existing:
        abort(404)
    refs = records.references(g.biz["id"], g.sector, key, rec_id)
    if refs:
        flash("O'chirib bo'lmaydi: bu yozuv ishlatilgan — " + ", ".join(f"{t} ({n} ta)" for t, n in refs), "danger")
    else:
        try:
            records.delete(g.biz["id"], module, rec_id, {k: v for k, v in existing.items() if k != "_id"})
            flash("O'chirildi.", "ok")
        except records.EffectError as e:
            flash(str(e), "danger")
    return redirect(request.referrer or url_for("main.module_list", key=key))


def csv_response(filename, header, rows):
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf, delimiter=";")
    w.writerow(header)
    w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.route("/m/<key>/csv")
@login_required
def module_csv(key):
    module = get_module(key)
    rows = records.list_records(g.biz["id"], module)
    if module.kind == "journal" and request.args.get("oy") not in (None, "", "hammasi"):
        start, end = month_bounds(selected_month())
        rows = records.list_records(g.biz["id"], module, start.isoformat(), end.isoformat())
    refs = ref_labels(module)
    out = []
    for r in rows:
        line = []
        for f in module.fields:
            v = r.get(f.name)
            line.append(refs.get(f.name, {}).get(v, "") if f.type == "ref" else ("" if v is None else v))
        line += [fn(r) for _, _, _, fn in module.computed]
        out.append(line)
    return csv_response(f"{module.key}.csv", [f.label for f in module.fields] + [c[1] for c in module.computed], out)


@bp.route("/moliya", methods=["GET", "POST"])
@login_required
def finance():
    db = get_db()
    if request.method == "POST":
        kind = request.form.get("kind")
        category = (request.form.get("category") or "").strip()
        note = (request.form.get("note") or "").strip()[:300]
        errors = []
        if kind not in ("income", "expense"):
            errors.append("Turini tanlang")
        if not category:
            errors.append("Kategoriyani kiriting")
        try:
            amount = int(request.form.get("amount", "").replace(" ", "").replace(",", ""))
            if amount <= 0:
                raise ValueError
        except ValueError:
            errors.append("Summani to'g'ri kiriting")
            amount = 0
        try:
            d = datetime.strptime(request.form.get("date", ""), "%Y-%m-%d").date().isoformat()
        except ValueError:
            errors.append("Sanani to'g'ri kiriting")
            d = None
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            db.execute("INSERT INTO transactions(business_id, kind, category, amount, date, note) VALUES (?,?,?,?,?,?)",
                       (g.biz["id"], kind, category[:80], amount, d, note))
            flash("Saqlandi.", "ok")
            return redirect(url_for("main.finance", oy=d[:7]))
    ym = selected_month()
    start, end = month_bounds(ym)
    kind = request.args.get("tur")
    sql = "SELECT * FROM transactions WHERE business_id=? AND date BETWEEN ? AND ?"
    params = [g.biz["id"], start.isoformat(), end.isoformat()]
    if kind in ("income", "expense"):
        sql += " AND kind=?"
        params.append(kind)
    rows = db.execute(sql + " ORDER BY date DESC, id DESC", params).fetchall()
    ctx, pctx = Ctx(g.biz, g.sector, start, end), Ctx(g.biz, g.sector, *month_bounds(shift_month(ym, -1)))
    return render_template("app/finance.html", rows=rows, ym=ym, kind=kind, ctx=ctx, pctx=pctx,
                           income_categories=INCOME_CATEGORIES, expense_categories=EXPENSE_CATEGORIES)


@bp.post("/moliya/<int:tx_id>/ochirish")
@login_required
def finance_delete(tx_id):
    row = get_db().execute("SELECT * FROM transactions WHERE id=? AND business_id=?", (tx_id, g.biz["id"])).fetchone()
    if not row:
        abort(404)
    if row["source_module"]:
        flash("Bu yozuv avtomatik yaratilgan. Uni o'chirish uchun manba yozuvni o'chiring yoki tahrirlang.", "warn")
    else:
        get_db().execute("DELETE FROM transactions WHERE id=?", (tx_id,))
        flash("O'chirildi.", "ok")
    return redirect(request.referrer or url_for("main.finance"))


@bp.route("/hisobotlar")
@login_required
def reports():
    ym = selected_month()
    series = monthly_series(g.biz["id"], 12, ym)
    cur, prev, same = period_contexts(g.biz, g.sector, ym)
    cards = metric_cards(g.sector, cur, prev, same)
    cats = {}
    for kind in ("income", "expense"):
        c, p = cur.by_category(kind), prev.by_category(kind)
        cats[kind] = sorted(({"name": k, "cur": c.get(k, 0), "prev": p.get(k, 0)} for k in set(c) | set(p)),
                            key=lambda x: -x["cur"])
    if request.args.get("csv"):
        return csv_response("hisobot.csv", ["Oy", "Daromad", "Xarajat", "Sof foyda", "Rentabellik %", "Daromad o'sishi %", "Foyda o'sishi %"],
                            [[s["label"], s["income"], s["expense"], s["profit"], s["margin"] if s["margin"] is not None else "",
                              s["income_growth"] if s["income_growth"] is not None else "",
                              s["profit_growth"] if s["profit_growth"] is not None else ""] for s in series])
    first = next((i for i, s in enumerate(series) if s["income"] or s["expense"]), len(series))
    history = series[first:]
    return render_template("app/reports.html", ym=ym, series=series, history=history, cards=cards, cats=cats,
                           prev_ym=shift_month(ym, -1), same=same)


@bp.route("/strategiya", methods=["GET", "POST"])
@login_required
def strategy():
    ym = selected_month()
    if request.method == "POST":
        ok = True
        for key in ("revenue", "profit"):
            raw = (request.form.get(key) or "").replace(" ", "").replace(",", "")
            if raw == "":
                get_db().execute("DELETE FROM goals WHERE business_id=? AND month=? AND metric=?", (g.biz["id"], ym, key))
            elif raw.isdigit():
                get_db().execute("INSERT INTO goals(business_id, month, metric, target) VALUES (?,?,?,?) "
                                 "ON CONFLICT(business_id, month, metric) DO UPDATE SET target=excluded.target",
                                 (g.biz["id"], ym, key, int(raw)))
            else:
                ok = False
        if ok:
            flash("Maqsadlar saqlandi.", "ok")
        else:
            flash("Maqsad summasini faqat raqamda kiriting.", "danger")
        return redirect(url_for("main.strategy", oy=ym))
    cur, prev, same = period_contexts(g.biz, g.sector, ym)
    insights = all_insights(g.sector, cur, prev, same)
    goals, days = goal_progress(g.biz, g.sector, ym)
    abc = abc_analysis(g.biz, g.sector)
    prev_income = prev.income()
    suggestion = int(round(prev_income * 1.1, -3)) if prev_income else None
    return render_template("app/strategy.html", ym=ym, insights=insights, goals=goals, days=days, abc=abc, suggestion=suggestion)


@bp.route("/sozlamalar", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "profile":
            name = request.form.get("name", "").strip()
            if len(name) < 2:
                flash("Biznes nomini kiriting.", "danger")
            else:
                get_db().execute("UPDATE businesses SET name=? WHERE id=?", (name[:120], g.biz["id"]))
                flash("Saqlandi.", "ok")
        elif action == "password":
            if not check_password_hash(g.biz["password_hash"], request.form.get("old", "")):
                flash("Joriy parol noto'g'ri.", "danger")
            else:
                errors = password_problems(request.form.get("password", ""), request.form.get("password2", ""))
                for e in errors:
                    flash(e, "danger")
                if not errors:
                    get_db().execute("UPDATE businesses SET password_hash=? WHERE id=?",
                                     (generate_password_hash(request.form["password"]), g.biz["id"]))
                    flash("Parol yangilandi.", "ok")
        return redirect(url_for("main.settings"))
    return render_template("app/settings.html")
