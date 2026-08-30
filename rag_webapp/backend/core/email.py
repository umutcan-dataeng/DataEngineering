import logging

import requests
from core import config

_logger = logging.getLogger(__name__)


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
        _logger.info("brevo yanıt: status=%s body=%s", response.status_code, response.text[:300])
        return response.ok
    except Exception as e:
        # ERROR: e-posta gönderimi başarısız olması (parola sıfırlama,
        # doğrulama gibi kritik akışları etkiler) INFO'da kaybolmamalı.
        _logger.error("brevo hata: %s", e)
        return False