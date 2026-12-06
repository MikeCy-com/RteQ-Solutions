"""Server-side SMTP relay for transactional account messages."""

import asyncio
import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import parseaddr
from html import escape
from urllib.parse import urlsplit


class EmailDeliveryError(Exception):
    pass


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    security: str
    sender: str
    username: str = ""
    password: str = ""


def smtp_settings(environ=None):
    env = os.environ if environ is None else environ
    host = env.get("SMTP_HOST", "").strip()
    sender = env.get("SMTP_FROM", "").strip()
    username = env.get("SMTP_USER", "").strip()
    password = env.get("SMTP_PASSWORD", "")
    security = env.get("SMTP_SECURITY", "starttls").strip().lower()
    try:
        port = int(env.get("SMTP_PORT", "587"))
    except (TypeError, ValueError):
        return None
    sender_address = parseaddr(sender)[1]
    if not host or not sender_address or "@" not in sender_address:
        return None
    if not 1 <= port <= 65535 or security not in {"starttls", "ssl"}:
        return None
    if bool(username) != bool(password):
        return None
    return SMTPSettings(host, port, security, sender, username, password)


def smtp_configured(environ=None):
    return smtp_settings(environ) is not None and bool(public_app_url(environ))


def public_app_url(environ=None):
    env = os.environ if environ is None else environ
    value = env.get("PUBLIC_APP_URL", env.get("APP_ORIGIN", "")).strip().rstrip("/")
    try:
        parts = urlsplit(value)
        hostname = (parts.hostname or "").lower()
    except ValueError:
        return ""
    if parts.scheme not in {"https", "http"} or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment:
        return ""
    if parts.scheme != "https" and hostname not in {"localhost", "127.0.0.1", "::1"}:
        return ""
    return value


def account_action_link(path, token, environ=None):
    base = public_app_url(environ)
    if not base:
        raise EmailDeliveryError("Public application URL is not configured")
    return f"{base}{path}#token={token}"


def _send(settings, recipient, subject, text_body, html_body, attachment=None):
    message = EmailMessage()
    message["From"] = settings.sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    if attachment is not None:
        data, filename = attachment
        message.add_attachment(data, maintype="application", subtype="pdf", filename=filename)
    context = ssl.create_default_context()
    try:
        if settings.security == "ssl":
            client = smtplib.SMTP_SSL(settings.host, settings.port, timeout=12, context=context)
        else:
            client = smtplib.SMTP(settings.host, settings.port, timeout=12)
        with client:
            client.ehlo()
            if settings.security == "starttls":
                client.starttls(context=context)
                client.ehlo()
            if settings.username:
                client.login(settings.username, settings.password)
            client.send_message(message)
    except Exception as exc:
        logging.warning("smtp_delivery_failed error_type=%s", type(exc).__name__)
        raise EmailDeliveryError(type(exc).__name__) from None


async def send_account_email(recipient, subject, text_body, html_body, environ=None, *, attachment=None):
    if environ is None:
        from delivery_settings import managed_smtp_settings
        settings = await managed_smtp_settings()
    else:
        settings = smtp_settings(environ)
    if settings is None or not public_app_url(environ):
        raise EmailDeliveryError("SMTP relay is not configured")
    if attachment is None:
        await asyncio.to_thread(_send, settings, recipient, subject, text_body, html_body)
    else:
        await asyncio.to_thread(_send, settings, recipient, subject, text_body, html_body, attachment)


async def send_invoice_email(recipient, subject, text_body, html_body, pdf, filename):
    await send_account_email(recipient, subject, text_body, html_body, attachment=(pdf, filename))


def account_email_content(kind, name, link, language="en"):
    safe_name = escape(name or "")
    safe_link = escape(link, quote=True)
    if kind == "verify" and language == "el":
        subject = "Επιβεβαιώστε τη διεύθυνση email σας"
        title = "Επιβεβαίωση email"
        description = "Επιλέξτε τον σύνδεσμο για να επιβεβαιώσετε τη διεύθυνση email του λογαριασμού σας στο RTEQ OS."
        action = "Επιβεβαίωση email"
        text = f"Γεια σας {name},\n\n{description}\n\n{link}\n\nΟ σύνδεσμος λήγει σε 30 λεπτά. Αν δεν ζητήσατε αυτή την ενέργεια, αγνοήστε το μήνυμα."
    elif kind == "reset" and language == "el":
        subject = "Επαναφορά κωδικού πρόσβασης RTEQ OS"
        title = "Επαναφορά κωδικού πρόσβασης"
        description = "Επιλέξτε τον σύνδεσμο για να ορίσετε νέο κωδικό πρόσβασης."
        action = "Ορισμός νέου κωδικού"
        text = f"Γεια σας {name},\n\n{description}\n\n{link}\n\nΟ σύνδεσμος λήγει σε 30 λεπτά. Αν δεν ζητήσατε επαναφορά, αγνοήστε το μήνυμα. Ο κωδικός σας δεν θα αλλάξει."
    elif kind == "customer_invite" and language == "el":
        subject = "Πρόσκληση ενεργοποίησης λογαριασμού RTEQ"
        title = "Ενεργοποίηση πρόσβασης πελάτη"
        description = "Η RTEQ σάς προσκάλεσε να ενεργοποιήσετε την πρόσβαση στο ήδη υπάρχον προφίλ πελάτη σας. Μην δημιουργήσετε νέο προφίλ πελάτη."
        action = "Ενεργοποίηση λογαριασμού"
        text = f"Γεια σας {name},\n\n{description}\n\n{link}\n\nΟ σύνδεσμος χρησιμοποιείται μία φορά και λήγει σε 48 ώρες. Αν δεν αναγνωρίζετε την πρόσκληση, αγνοήστε την."
    elif kind == "customer_invite":
        subject = "Activate access to your existing RTEQ customer profile"
        title = "Your customer portal invitation"
        description = "RTEQ invited you to activate access to your existing customer profile. You do not need to create a second customer account."
        action = "Activate portal access"
        text = f"Hello {name},\n\n{description}\n\n{link}\n\nThis one-time link expires in 48 hours. If you do not recognize this invitation, ignore it."
    elif kind == "staff_event" and language == "el":
        subject = "Ειδοποίηση εργασίας RTEQ OS"
        title = "Νέα ενημέρωση εργασίας"
        description = "Έχετε νέα ενημέρωση στην εργασία σας. Συνδεθείτε στον λογαριασμό σας για να δείτε μόνο όσα επιτρέπουν τα τρέχοντα δικαιώματά σας."
        action = "Άνοιγμα RTEQ OS"
        text = f"Γεια σας {name},\n\n{description}\n\n{link}\n\nΟι προαιρετικές ειδοποιήσεις email διαχειρίζονται από το Προφίλ σας."
    elif kind == "staff_event":
        subject = "RTEQ OS work notification"
        title = "A new work update is available"
        description = "There is a new update relevant to your RTEQ OS work. Sign in to see only information permitted by your current access."
        action = "Open RTEQ OS"
        text = f"Hello {name},\n\n{description}\n\n{link}\n\nManage optional email alerts in your profile settings."
    elif kind == "notification" and language == "el":
        subject = "Νέα ειδοποίηση στο RTEQ OS"
        title = "Νέα ειδοποίηση"
        description = "Υπάρχει νέα ενημέρωση στον λογαριασμό σας. Συνδεθείτε στην πύλη RTEQ για να τη δείτε."
        action = "Άνοιγμα πύλης RTEQ"
        text = f"Γεια σας {name},\n\n{description}\n\n{link}\n\nΜπορείτε να αλλάξετε την προτίμηση ειδοποιήσεων email από τις Προτιμήσεις του προφίλ σας."
    elif kind == "notification":
        subject = "A new RTEQ OS notification is available"
        title = "New account notification"
        description = "There is a new update in your account. Sign in to the RTEQ portal to view it."
        action = "Open RTEQ portal"
        text = f"Hello {name},\n\n{description}\n\n{link}\n\nYou can change your email notification preference in your profile settings."
    elif kind == "sales_quote" and language == "el":
        subject = "Η προσφορά RTEQ είναι έτοιμη για έλεγχο"
        title = "Προσφορά προς έλεγχο"
        description = "Η RTEQ σας έστειλε μια εμπορική πρόταση. Τα ποσά εμφανίζονται πριν από τον ΦΠΑ και η φορολογική μεταχείριση εκκρεμεί."
        action = "Προβολή προσφοράς"
        text = f"Γεια σας {name},\n\n{description}\nΗ απάντησή σας καταγράφει την πρόταση και δεν δημιουργεί παραγγελία, πληρωμή ή τιμολόγιο.\n\n{link}"
    elif kind == "sales_quote":
        subject = "Your RTEQ quote is ready to review"
        title = "Quote for your review"
        description = "RTEQ sent you a commercial proposal. Amounts are shown before VAT and tax treatment is still under review."
        action = "View quote"
        text = f"Hello {name},\n\n{description}\nYour response records your position on the proposal and does not create an order, payment, or invoice.\n\n{link}"
    elif kind == "marketing_opt_in" and language == "el":
        subject = "Επιβεβαιώστε αν θέλετε ενημερώσεις από την RTEQ"
        title = "Επιβεβαίωση προαιρετικών ενημερώσεων"
        description = "Επιλέξτε τον σύνδεσμο μόνο εάν ζητήσατε να λαμβάνετε εμπορικές ενημερώσεις από την RTEQ. Δεν θα λάβετε διαφημιστικά μηνύματα χωρίς τη δική σας επιβεβαίωση."
        action = "Επιβεβαίωση επιλογής"
        text = f"Γεια σας {name},\n\n{description}\n\n{link}\n\nΟ σύνδεσμος λήγει σε 48 ώρες. Αν δεν ζητήσατε αυτή την ενέργεια, αγνοήστε αυτό το μήνυμα."
    elif kind == "marketing_opt_in":
        subject = "Confirm whether you want RTEQ updates"
        title = "Confirm your optional email updates"
        description = "Use this link only if you asked to receive RTEQ promotional updates. We will not treat the event registration alone as verified marketing consent."
        action = "Confirm my choice"
        text = f"Hello {name},\n\n{description}\n\n{link}\n\nThis link expires in 48 hours. If you did not request this, ignore the message."
    elif kind == "verify":
        subject = "Verify your RTEQ OS email address"
        title = "Verify your email"
        description = "Use this link to verify the email address on your RTEQ OS account."
        action = "Verify email address"
        text = f"Hello {name},\n\n{description}\n\n{link}\n\nThis link expires in 30 minutes. If you did not request this, ignore this message."
    else:
        subject = "Reset your RTEQ OS password"
        title = "Reset your password"
        description = "Use this link to choose a new password for your account."
        action = "Choose a new password"
        text = f"Hello {name},\n\n{description}\n\n{link}\n\nThis link expires in 30 minutes. If you did not request a reset, ignore this message. Your password will not change."
    expiry_copy = ""
    if kind in {"marketing_opt_in", "customer_invite"}:
        expiry_copy = "Ο σύνδεσμος λήγει σε 48 ώρες." if language == "el" else "This link expires in 48 hours."
    if kind in {"verify", "reset"}:
        expiry_copy = "Ο σύνδεσμος λήγει σε 30 λεπτά." if language == "el" else "This link expires in 30 minutes."
    expiry_html = f"<p style='font-size:13px;color:#67717e'>{expiry_copy}</p>" if expiry_copy else ""
    quote_notice = ""
    if kind == "sales_quote":
        quote_notice = (
            "<p style='font-size:13px;color:#67717e'>Η απάντηση δεν δημιουργεί παραγγελία, πληρωμή ή τιμολόγιο.</p>"
            if language == "el" else
            "<p style='font-size:13px;color:#67717e'>Your response does not create an order, payment, or invoice.</p>"
        )
    consent_notice = ""
    if kind == "marketing_opt_in":
        unsubscribe_link = link.replace("/marketing/consent", "/marketing/unsubscribe")
        text += ("\n\nΑν δεν επιθυμείτε πλέον ενημερώσεις: " if language == "el" else "\n\nTo withdraw this choice at any time: ") + unsubscribe_link
        consent_notice = (
            "<p style='font-size:13px;color:#67717e'>"
            + ("Διακοπή προωθητικών ενημερώσεων: " if language == "el" else "Unsubscribe: ")
            + f'<a href="{escape(unsubscribe_link, quote=True)}">{escape(unsubscribe_link)}</a></p>'
        )
    html = (
        "<main style='font:16px/1.6 Arial,sans-serif;color:#202833;max-width:560px;margin:32px auto'>"
        f"<h1 style='font-size:24px'>{title}</h1><p>{'Γεια σας' if language == 'el' else 'Hello'} {safe_name},</p>"
        f"<p>{description}</p><p><a href=\"{safe_link}\" style='display:inline-block;padding:12px 18px;background:#c65b18;color:#fff;text-decoration:none'>{action}</a></p>"
        f"{expiry_html}{quote_notice}{consent_notice}"
        "<p style='font-size:12px;color:#87909a'>RTEQ Solutions</p></main>"
    )
    return subject, text, html
