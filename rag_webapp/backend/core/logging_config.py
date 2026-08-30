"""
Faz C-revize: yapılandırılmış loglama.

ESKİ DURUM: main.py'de HİÇBİR logging.basicConfig/handler yoktu, her yerde
çıplak print() kullanılıyordu ([MAKALE_ARA], [DOMAIN EŞİKLERİ], [RERANKER]
gibi elle eklenmiş etiketlerle). Bu ÇALIŞIYORDU ama üç şeyi eksikti: seviye
ayrımı (DEBUG/INFO/WARNING/ERROR hepsi aynı), tutarlı zaman damgası, ve log
seviyesini ortam değişkeniyle kontrol etme imkanı (production'da DEBUG
gürültüsünü susturmak gibi).

BİLİNÇLİ KARAR: mevcut print()'leri TOPLU taşımıyoruz - görülmemiş onlarca
dosyayı riske atan bir refactor olurdu. Bunun yerine (1) altyapı kuruluyor,
(2) en sık/değerli log noktası (chat/retrieval.py -> makale_ara) örnek
olarak taşınıyor, (3) geri kalanı her dosyaya dokunulduğunda AYNI DESENLE
taşınacak. print() kalan yerler ÇALIŞMAYA DEVAM EDER, hiçbir şey kırılmaz.
"""
import logging
import os
import sys


def loglamayi_kur():
    """
    main.py'nin router'ları import etmeden ÖNCE, BİR KEZ çağrılır - router'lar
    zincirleme import edilirken (chat.router -> chat.service -> ...) kendi
    logger'larını kurabilsinler diye.
    LOG_LEVEL ortam değişkeni yoksa INFO varsayılan.
    """
    seviye = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, seviye, logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,  # Docker/Airflow zaten stdout'u topluyor, ayrı dosya YOK
    )
    # sentence_transformers/httpx gibi kütüphaneler kendi INFO loglarını
    # basıyor, bizim domain log'larımızı boğuyor - WARNING'e kısıyoruz.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)


def logger_getir(modul_adi: str) -> logging.Logger:
    """
    Her modül kendi logger'ını bunun yerine `logging.getLogger(__name__)`
    ile de alabilir - aynı şey. Bu sarmalayıcı sadece tek bir çağrı deseni
    (`from core.logging_config import logger_getir`) oturtmak için var,
    ileride (ör. JSON formatter'a geçiş) tek noktadan değiştirilebilsin diye.
    """
    return logging.getLogger(modul_adi)