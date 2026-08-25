import requests
from core import config


def brevo_eposta_gonder(alici_email: str, konu: str, html_icerik: str) -> bool:
    """bkz. eski docstring — davranış hiç değişmedi."""
    try:
        response = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": config.BREVO_API_KEY,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "sender": {"email": config.BREVO_GONDEREN_EPOSTA, "name": "Makale Araştırma Asistanı"},
                "to": [{"email": alici_email}],
                "subject": konu,
                "htmlContent": html_icerik,
            },
            timeout=10,
        )
        print(f"[BREVO] Yanıt: status={response.status_code} body={response.text[:300]}")
        return response.ok
    except Exception as e:
        print(f"[BREVO] Hata: {e}")
        return False