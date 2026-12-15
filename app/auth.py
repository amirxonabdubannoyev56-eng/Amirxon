import hashlib
import hmac
import re
import secrets
import time
from functools import wraps

from flask import (Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .mailer import mail_configured, send_code
from .sectors import SECTORS, get_sector

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_failed_logins = {}


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("biz") is None:
            return redirect(url_for("auth.landing"))
        return view(*args, **kwargs)
    return wrapped


@bp.before_app_request
def load_business():
    g.biz = None
    g.sector = None
    biz_id = session.get("biz_id")
    if biz_id:
        biz = get_db().execute("SELECT * FROM businesses WHERE id=? AND verified=1", (biz_id,)).fetchone()
        if biz:
            g.biz = biz
            g.sector = get_sector(biz["sector"])
        else:
            session.pop("biz_id", None)


def _hash_code(code):
    return hmac.new(current_app.config["SECRET_KEY"].encode(), code.encode(), hashlib.sha256).hexdigest()


def password_problems(pw, pw2):
    errors = []
    if len(pw) < 8:
        errors.append("Parol kamida 8 belgidan iborat bo'lsin")
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        errors.append("Parolda kamida bitta harf va bitta raqam bo'lsin")
    if pw != pw2:
        errors.append("Parollar bir xil emas")
    return errors


def issue_code(biz, purpose):
    """Create and send a 6-digit code. Returns True if sent, None if an earlier code is still fresh, False on error."""
    db = get_db()
    now = time.time()
    last = db.execute("SELECT created_at FROM email_codes WHERE business_id=? AND purpose=? ORDER BY id DESC LIMIT 1",
                      (biz["id"], purpose)).fetchone()
    wait = current_app.config["CODE_RESEND_SECONDS"]
    if last and now - last["created_at"] < wait:
        flash(f"Kod yaqinda yuborilgan. Yangi kodni {int(wait - (now - last['created_at'])) + 1} soniyadan keyin so'rashingiz mumkin.", "warn")
        session["pending"] = {"id": biz["id"], "purpose": purpose}
        return None
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.execute("UPDATE email_codes SET used=1 WHERE business_id=? AND purpose=? AND used=0", (biz["id"], purpose))
    db.execute("INSERT INTO email_codes(business_id, purpose, code_hash, expires_at, created_at) VALUES (?,?,?,?,?)",
               (biz["id"], purpose, _hash_code(code), now + current_app.config["CODE_TTL_SECONDS"], now))
    try:
        sent = send_code(biz["email"], code, purpose, biz["name"])
    except Exception:  # noqa: BLE001 - SMTP failures are reported to the user
        current_app.logger.exception("Email yuborilmadi")
        flash("Gmail'ga kod yuborishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.", "danger")
        return False
    if sent:
        flash(f"Tasdiqlash kodi {mask_email(biz['email'])} manziliga yuborildi.", "ok")
    else:
        flash(f"Test rejimi: email sozlanmagan, shuning uchun kod shu yerda ko'rsatilmoqda: {code}", "dev")
    session["pending"] = {"id": biz["id"], "purpose": purpose}
    return True


def check_code(biz_id, purpose, code):
    db = get_db()
    row = db.execute("SELECT * FROM email_codes WHERE business_id=? AND purpose=? AND used=0 ORDER BY id DESC LIMIT 1",
                     (biz_id, purpose)).fetchone()
    if not row:
        return "Kod topilmadi. Yangi kod so'rang."
    if time.time() > row["expires_at"]:
        return "Kodning amal qilish muddati tugagan. Yangi kod so'rang."
    if row["attempts"] >= current_app.config["CODE_MAX_ATTEMPTS"]:
        return "Juda ko'p noto'g'ri urinish. Yangi kod so'rang."
    if not hmac.compare_digest(row["code_hash"], _hash_code(code)):
        db.execute("UPDATE email_codes SET attempts=attempts+1 WHERE id=?", (row["id"],))
        left = current_app.config["CODE_MAX_ATTEMPTS"] - row["attempts"] - 1
        return f"Kod noto'g'ri. Qolgan urinishlar: {left}."
    db.execute("UPDATE email_codes SET used=1 WHERE id=?", (row["id"],))
    return None


def mask_email(email):
    name, _, domain = email.partition("@")
    return (name[:2] + "***" + name[-1:] if len(name) > 3 else name[:1] + "***") + "@" + domain


def _start_session(biz):
    session.clear()
    session.permanent = True
    session["biz_id"] = biz["id"]


@bp.route("/")
def landing():
    if g.biz:
        return redirect(url_for("main.dashboard"))
    return render_template("landing.html", sectors=SECTORS.values())


@bp.route("/kirish/<sector>", methods=["GET", "POST"])
def login(sector):
    sec = get_sector(sector)
    if not sec:
        return redirect(url_for("auth.landing"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        fails = [t for t in _failed_logins.get(email, []) if time.time() - t < 900]
        _failed_logins[email] = fails
        if len(fails) >= 5:
            flash("Juda ko'p noto'g'ri urinish. 15 daqiqadan so'ng qayta urinib ko'ring yoki parolni tiklang.", "danger")
            return render_template("auth/login.html", sector=sec, email=email)
        biz = get_db().execute("SELECT * FROM businesses WHERE email=?", (email,)).fetchone()
        if not biz or not check_password_hash(biz["password_hash"], password):
            fails.append(time.time())
            flash("Gmail yoki parol noto'g'ri.", "danger")
            return render_template("auth/login.html", sector=sec, email=email)
        if biz["sector"] != sec.key:
            other = get_sector(biz["sector"])
            flash(f"Bu hisob «{other.title}» sohasida ro'yxatdan o'tgan. O'sha bo'lim orqali kiring.", "warn")
            return redirect(url_for("auth.login", sector=other.key))
        _failed_logins.pop(email, None)
        purpose = "login" if biz["verified"] else "register"
        if issue_code(biz, purpose) is not False:
            return redirect(url_for("auth.verify"))
    return render_template("auth/login.html", sector=sec, email="")


@bp.route("/royxatdan-otish/<sector>", methods=["GET", "POST"])
def register(sector):
    sec = get_sector(sector)
    if not sec:
        return redirect(url_for("auth.landing"))
    form = {"name": "", "email": "", "sector": sec.key}
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in ("name", "email", "sector")}
        form["email"] = form["email"].lower()
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        errors = []
        if len(form["name"]) < 2:
            errors.append("Biznes nomini kiriting")
        if form["sector"] not in SECTORS:
            errors.append("Biznes turini tanlang")
        if not EMAIL_RE.match(form["email"]):
            errors.append("Gmail manzili noto'g'ri")
        errors += password_problems(pw, pw2)
        db = get_db()
        existing = db.execute("SELECT * FROM businesses WHERE email=?", (form["email"],)).fetchone()
        if existing and existing["verified"]:
            errors.append("Bu Gmail allaqachon ro'yxatdan o'tgan. Kirish bo'limidan foydalaning.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", sector=get_sector(form["sector"]) or sec, form=form)
        pw_hash = generate_password_hash(pw)
        if existing:
            db.execute("UPDATE businesses SET name=?, sector=?, password_hash=? WHERE id=?",
                       (form["name"], form["sector"], pw_hash, existing["id"]))
            biz_id = existing["id"]
        else:
            biz_id = db.execute("INSERT INTO businesses(name, sector, email, password_hash) VALUES (?,?,?,?)",
                                (form["name"], form["sector"], form["email"], pw_hash)).lastrowid
        biz = db.execute("SELECT * FROM businesses WHERE id=?", (biz_id,)).fetchone()
        if issue_code(biz, "register") is not False:
            return redirect(url_for("auth.verify"))
        return render_template("auth/register.html", sector=get_sector(form["sector"]) or sec, form=form)
    return render_template("auth/register.html", sector=sec, form=form)


def _pending_business():
    pending = session.get("pending")
    if not pending:
        return None, None
    biz = get_db().execute("SELECT * FROM businesses WHERE id=?", (pending["id"],)).fetchone()
    return biz, pending["purpose"]


@bp.route("/tasdiqlash", methods=["GET", "POST"])
def verify():
    biz, purpose = _pending_business()
    if not biz:
        return redirect(url_for("auth.landing"))
    sec = get_sector(biz["sector"])
    if request.method == "POST":
        code = re.sub(r"\D", "", request.form.get("code", ""))
        error = check_code(biz["id"], purpose, code) if len(code) == 6 else "6 xonali kodni kiriting."
        if error:
            flash(error, "danger")
        elif purpose == "reset":
            session["reset_ok"] = biz["id"]
            session.pop("pending", None)
            return redirect(url_for("auth.reset"))
        else:
            if purpose == "register":
                get_db().execute("UPDATE businesses SET verified=1 WHERE id=?", (biz["id"],))
            _start_session(biz)
            flash(f"Xush kelibsiz, {biz['name']}!", "ok")
            return redirect(url_for("main.dashboard"))
    return render_template("auth/verify.html", sector=sec, email=mask_email(biz["email"]), purpose=purpose,
                           mail_ok=mail_configured())


@bp.post("/kodni-qayta-yuborish")
def resend():
    biz, purpose = _pending_business()
    if not biz:
        return redirect(url_for("auth.landing"))
    issue_code(biz, purpose)
    return redirect(url_for("auth.verify"))


@bp.route("/parolni-tiklash/<sector>", methods=["GET", "POST"])
def forgot(sector):
    sec = get_sector(sector) or next(iter(SECTORS.values()))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        biz = get_db().execute("SELECT * FROM businesses WHERE email=?", (email,)).fetchone()
        if not biz:
            flash("Bu Gmail bilan ro'yxatdan o'tilmagan.", "danger")
        elif issue_code(biz, "reset") is not False:
            return redirect(url_for("auth.verify"))
    return render_template("auth/forgot.html", sector=sec)


@bp.route("/yangi-parol", methods=["GET", "POST"])
def reset():
    biz_id = session.get("reset_ok")
    biz = get_db().execute("SELECT * FROM businesses WHERE id=?", (biz_id,)).fetchone() if biz_id else None
    if not biz:
        return redirect(url_for("auth.landing"))
    sec = get_sector(biz["sector"])
    if request.method == "POST":
        errors = password_problems(request.form.get("password", ""), request.form.get("password2", ""))
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            get_db().execute("UPDATE businesses SET password_hash=?, verified=1 WHERE id=?",
                             (generate_password_hash(request.form["password"]), biz["id"]))
            session.pop("reset_ok", None)
            _failed_logins.pop(biz["email"], None)
            flash("Parol yangilandi. Endi yangi parol bilan kiring.", "ok")
            return redirect(url_for("auth.login", sector=sec.key))
    return render_template("auth/reset.html", sector=sec)


@bp.post("/chiqish")
def logout():
    sector = g.biz["sector"] if g.biz else None
    session.clear()
    return redirect(url_for("auth.login", sector=sector) if sector else url_for("auth.landing"))
