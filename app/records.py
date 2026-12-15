"""Generic storage engine for sector modules: parsing, validation and side effects (stock, debt, ledger)."""
import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .db import get_db
from .numbers import money_mul, num


class EffectError(Exception):
    pass


def load(biz_id, module_key, rec_id):
    row = get_db().execute(
        "SELECT id, data FROM records WHERE id=? AND business_id=? AND module=?", (rec_id, biz_id, module_key)
    ).fetchone()
    if not row:
        return None
    data = json.loads(row["data"])
    data["_id"] = row["id"]
    return data


def list_records(biz_id, module, start=None, end=None, limit=None):
    sql = "SELECT id, data FROM records WHERE business_id=? AND module=?"
    params = [biz_id, module.key]
    if module.date_field and start and end:
        sql += f" AND json_extract(data, '$.{module.date_field}') BETWEEN ? AND ?"
        params += [start, end]
    if module.date_field:
        sql += f" ORDER BY json_extract(data, '$.{module.date_field}') DESC, id DESC"
    else:
        sql += " ORDER BY id DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    out = []
    for row in get_db().execute(sql, params):
        d = json.loads(row["data"])
        d["_id"] = row["id"]
        out.append(d)
    return out


def labels(biz_id, sector, module_key):
    module = sector.module(module_key)
    if not module:
        return {}
    rows = get_db().execute("SELECT id, data FROM records WHERE business_id=? AND module=?", (biz_id, module_key))
    return {r["id"]: (json.loads(r["data"]).get(module.label_field) or f"#{r['id']}") for r in rows}


def _parse_decimal(raw):
    cleaned = re.sub(r"[\s\u00a0']", "", raw).replace(",", ".")
    return Decimal(cleaned)


def parse_form(biz_id, sector, module, form, existing=None):
    data, errors = {}, []
    for f in module.fields:
        raw = (form.get(f.name) or "").strip()
        if raw == "":
            if f.required and f.name not in module.autofill:
                errors.append(f"«{f.label}» maydonini to'ldiring")
            data[f.name] = None
            continue
        try:
            if f.type == "money":
                value = _parse_decimal(raw)
                if value < 0 or value != value.to_integral_value():
                    raise ValueError
                data[f.name] = int(value)
            elif f.type == "number":
                value = _parse_decimal(raw)
                if value < 0:
                    raise ValueError
                data[f.name] = float(round(value, 3))
            elif f.type == "date":
                data[f.name] = datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
            elif f.type == "month":
                data[f.name] = datetime.strptime(raw, "%Y-%m").strftime("%Y-%m")
            elif f.type == "time":
                data[f.name] = datetime.strptime(raw, "%H:%M").strftime("%H:%M")
            elif f.type == "select":
                if raw not in f.options:
                    raise ValueError
                data[f.name] = raw
            elif f.type == "ref":
                ref_id = int(raw)
                if not load(biz_id, f.ref, ref_id):
                    raise ValueError
                data[f.name] = ref_id
            elif f.type == "phone":
                if not re.fullmatch(r"\+?[\d\s\-()]{7,20}", raw):
                    raise ValueError
                data[f.name] = raw
            else:
                data[f.name] = raw[:500]
        except (ValueError, InvalidOperation):
            errors.append(f"«{f.label}» noto'g'ri kiritildi")

    if errors:
        return data, errors

    for target, (ref_field, src) in module.autofill.items():
        if data.get(target) is None and data.get(ref_field):
            ref_mod = module.field(ref_field).ref
            value = (load(biz_id, ref_mod, data[ref_field]) or {}).get(src)
            data[target] = value
            if value is None and module.field(target).required:
                errors.append(f"«{module.field(target).label}» maydonini to'ldiring")

    for target, (ref_field, src) in module.snapshot.items():
        if existing and existing.get(ref_field) == data.get(ref_field) and target in existing:
            data[target] = existing[target]
        elif data.get(ref_field):
            data[target] = (load(biz_id, module.field(ref_field).ref, data[ref_field]) or {}).get(src)
        else:
            data[target] = None

    if module.validate and not errors:
        errors.extend(module.validate(data))
    return data, errors


def _apply_effects(db, biz_id, module, rec_id, data, sign):
    if sign < 0:
        db.execute("DELETE FROM transactions WHERE business_id=? AND source_module=? AND source_id=?", (biz_id, module.key, rec_id))
    for e in module.effects:
        if e.get("when") and not e["when"](data):
            continue
        if e["type"] == "adjust":
            ref_id = data.get(e["ref"])
            if not ref_id:
                continue
            ref_mod = module.field(e["ref"]).ref
            target = load(biz_id, ref_mod, ref_id)
            if target is None:
                raise EffectError("Bog'langan yozuv topilmadi")
            delta = Decimal(str(e["delta"](data))) * sign
            if delta == 0:
                continue
            new = Decimal(str(num(target.get(e["target"])))) + delta
            if e.get("min") is not None and new < e["min"]:
                raise EffectError(f"{e['error']}: «{target.get('name', '')}» (mavjud: {num(target.get(e['target'])):g})")
            target[e["target"]] = int(new) if new == new.to_integral_value() else float(round(new, 3))
            target.pop("_id", None)
            db.execute("UPDATE records SET data=?, updated_at=datetime('now') WHERE id=?", (json.dumps(target, ensure_ascii=False), ref_id))
        elif e["type"] == "ledger" and sign > 0:
            amount = int(e["amount"](data) or 0)
            if amount <= 0:
                continue
            category = e["category"](data) if callable(e["category"]) else e["category"]
            db.execute(
                "INSERT INTO transactions(business_id, kind, category, amount, date, note, source_module, source_id) VALUES (?,?,?,?,?,?,?,?)",
                (biz_id, e["kind"], category, amount, data.get(module.date_field) or date.today().isoformat(),
                 f"{module.title} #{rec_id}", module.key, rec_id),
            )


def create(biz_id, module, data):
    db = get_db()
    db.execute("BEGIN")
    try:
        cur = db.execute("INSERT INTO records(business_id, module, data) VALUES (?,?,?)",
                         (biz_id, module.key, json.dumps(data, ensure_ascii=False)))
        rec_id = cur.lastrowid
        _apply_effects(db, biz_id, module, rec_id, data, +1)
        db.execute("COMMIT")
        return rec_id
    except Exception:
        db.execute("ROLLBACK")
        raise


def update(biz_id, module, rec_id, old, data):
    db = get_db()
    db.execute("BEGIN")
    try:
        _apply_effects(db, biz_id, module, rec_id, old, -1)
        db.execute("UPDATE records SET data=?, updated_at=datetime('now') WHERE id=? AND business_id=?",
                   (json.dumps(data, ensure_ascii=False), rec_id, biz_id))
        _apply_effects(db, biz_id, module, rec_id, data, +1)
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise


def references(biz_id, sector, module_key, rec_id):
    found = []
    for m in sector.modules:
        for f in m.fields:
            if f.type == "ref" and f.ref == module_key:
                n = get_db().execute(
                    f"SELECT COUNT(*) FROM records WHERE business_id=? AND module=? AND json_extract(data, '$.{f.name}')=?",
                    (biz_id, m.key, rec_id)).fetchone()[0]
                if n:
                    found.append((m.title, n))
    return found


def delete(biz_id, module, rec_id, old):
    db = get_db()
    db.execute("BEGIN")
    try:
        _apply_effects(db, biz_id, module, rec_id, old, -1)
        db.execute("DELETE FROM records WHERE id=? AND business_id=?", (rec_id, biz_id))
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise



__all__ = ["EffectError", "load", "list_records", "labels", "parse_form", "create", "update", "delete", "references", "money_mul"]
