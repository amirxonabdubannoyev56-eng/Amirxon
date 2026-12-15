import logging
import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger(__name__)

PURPOSE_TEXT = {
    "register": "ro'yxatdan o'tishni tasdiqlash",
    "login": "tizimga kirish",
    "reset": "parolni tiklash",
}


def mail_configured():
    cfg = current_app.config
    return bool(cfg.get("MAIL_USERNAME") and cfg.get("MAIL_PASSWORD"))


def send_code(to_email, code, purpose, business_name):
    """Send a verification code. Returns True when delivered via SMTP, False in test mode."""
    action = PURPOSE_TEXT.get(purpose, "tasdiqlash")
    minutes = current_app.config["CODE_TTL_SECONDS"] // 60
    if not mail_configured():
        log.warning("EMAIL SOZLANMAGAN (test rejimi): %s uchun %s kodi: %s", to_email, purpose, code)
        return False

    cfg = current_app.config
    msg = EmailMessage()
    msg["Subject"] = f"BiznesPro: {action} kodi {code}"
    msg["From"] = cfg.get("MAIL_FROM") or cfg["MAIL_USERNAME"]
    msg["To"] = to_email
    msg.set_content(
        f"Assalomu alaykum, {business_name}!\n\n"
        f"Sizning {action} kodingiz: {code}\n"
        f"Kod {minutes} daqiqa amal qiladi.\n\n"
        "Agar bu so'rovni siz yubormagan bo'lsangiz, ushbu xabarni e'tiborsiz qoldiring."
    )
    msg.add_alternative(
        f"""<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;padding:24px;border:1px solid #e5e7eb;border-radius:12px">
<h2 style="margin:0 0 8px;color:#111827">BiznesPro</h2>
<p style="color:#374151">Assalomu alaykum, <b>{business_name}</b>!</p>
<p style="color:#374151">Sizning {action} kodingiz:</p>
<div style="font-size:32px;letter-spacing:8px;font-weight:bold;background:#f3f4f6;padding:16px;text-align:center;border-radius:8px">{code}</div>
<p style="color:#6b7280;font-size:13px">Kod {minutes} daqiqa amal qiladi. Agar bu so'rovni siz yubormagan bo'lsangiz, xabarni e'tiborsiz qoldiring.</p>
</div>""",
        subtype="html",
    )
    with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
        smtp.send_message(msg)
    return True
