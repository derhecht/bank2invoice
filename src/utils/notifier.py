import smtplib
from email.mime.text import MIMEText
import logging

logger = logging.getLogger(__name__)

def send_email(subject, body, to_email, smtp_config):
    """
    Versendet eine E-Mail zur Benachrichtigung.
    """
    msg = MIMEText(body)
    msg['Subject'] = subject
    msg['From'] = smtp_config['from_email']
    msg['To'] = to_email

    try:
        with smtplib.SMTP(smtp_config['host'], smtp_config['port']) as server:
            if smtp_config.get('use_tls'):
                server.starttls()
            server.login(smtp_config['user'], smtp_config['password'])
            server.send_message(msg)
            logger.info(f"E-Mail versendet an {to_email}")
            return True
    except Exception as e:
        logger.exception(f"Fehler beim E-Mail-Versand: {str(e)}")
        return False
