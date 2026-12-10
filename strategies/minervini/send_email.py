"""Send screener results by Gmail SMTP.

Credentials are never stored in code. They are read from Streamlit secrets
(`.streamlit/secrets.toml` locally, or the app's Secrets on Streamlit Cloud):

    [email]
    sender = "you@gmail.com"
    app_password = "xxxx xxxx xxxx xxxx"   # Gmail app password, not your normal password
    recipients = ["a@example.com", "b@example.com"]

Outside Streamlit, set EMAIL_SENDER, EMAIL_APP_PASSWORD and EMAIL_RECIPIENTS
(comma-separated) as environment variables instead.
"""
import os
import smtplib
from email.message import EmailMessage


def _email_settings():
    try:
        import streamlit as st
        cfg = st.secrets.get("email")
    except Exception:
        cfg = None

    if cfg:
        recipients = cfg.get("recipients", [])
        if isinstance(recipients, str):
            recipients = recipients.split(",")
        return cfg.get("sender"), cfg.get("app_password"), recipients

    return (
        os.environ.get("EMAIL_SENDER"),
        os.environ.get("EMAIL_APP_PASSWORD"),
        os.environ.get("EMAIL_RECIPIENTS", "").split(","),
    )


def send_mail(subject, html_body):
    sender, password, recipients = _email_settings()
    recipients = [r.strip() for r in recipients if r and r.strip()]

    if not (sender and password and recipients):
        raise RuntimeError(
            "Email is not configured: add an [email] section to .streamlit/secrets.toml "
            "(see strategies/minervini/send_email.py) or set EMAIL_SENDER, "
            "EMAIL_APP_PASSWORD and EMAIL_RECIPIENTS."
        )

    html_body = "<p>" + html_body + "</p>"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.set_content(html_body, subtype="html")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender, password)
        smtp.send_message(msg)

    print("Email sent!")
