import os
import secrets
from datetime import date, timedelta

from flask import Flask, abort, request, session

from . import db
from .analytics import month_label, shift_month
from .numbers import fmt, growth
from .sectors import SECTORS


def _load_env_file(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _secret_key(instance_path):
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(instance_path, "secret_key")
    if not os.path.exists(path):
        with open(path, "w") as fh:
            fh.write(secrets.token_hex(32))
    with open(path) as fh:
        return fh.read().strip()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    _load_env_file(os.path.join(app.root_path, "..", ".env"))
    app.config.update(
        SECRET_KEY=_secret_key(app.instance_path),
        DATABASE=os.path.join(app.instance_path, "biznes.db"),
        MAIL_SERVER=os.environ.get("MAIL_SERVER", "smtp.gmail.com"),
        MAIL_PORT=int(os.environ.get("MAIL_PORT", 587)),
        MAIL_USERNAME=os.environ.get("MAIL_USERNAME"),
        MAIL_PASSWORD=os.environ.get("MAIL_PASSWORD"),
        MAIL_FROM=os.environ.get("MAIL_FROM"),
        CODE_TTL_SECONDS=600,
        CODE_RESEND_SECONDS=60,
        CODE_MAX_ATTEMPTS=5,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    from .auth import bp as auth_bp
    from .main import bp as main_bp
    from .seed import seed_command

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.cli.add_command(seed_command)

    @app.before_request
    def csrf_protect():
        if request.method == "POST" and not app.config.get("TESTING_NO_CSRF"):
            token = session.get("csrf")
            if not token or token != request.form.get("csrf"):
                abort(400, "CSRF token noto'g'ri. Sahifani yangilab, qayta urinib ko'ring.")

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    app.jinja_env.globals.update(csrf_token=csrf_token, SECTORS=SECTORS, fmt=fmt, growth=growth, today=date.today,
                                  shift_month=shift_month, month_label=month_label)
    app.jinja_env.filters["fmt"] = fmt
    return app
