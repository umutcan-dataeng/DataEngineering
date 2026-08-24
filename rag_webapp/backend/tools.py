import asyncio
import os
import psycopg2
import datetime
from zoneinfo import ZoneInfo
import requests
import yaml
import config

import contextvars

_aktif_conversation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aktif_conversation_id", default=None
)

_aktif_domain: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aktif_domain", default=None
)

_aktif_kullanici_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aktif_kullanici_id", default=None
)

# DÜZELTME: contextvar YERİNE conversation_id anahtarlı paylaşılan sözlük -
# sohbet_baglam_deposu/sohbet_cevap_deposu (main.py) ile AYNI desen.
# Sebep: agent_bu_istek.run() LlamaIndex tarafından AYRI bir asyncio Task'ı
# olarak çalıştırılıyor. Bu alt Task, üst Task'ın context'ini oluşturulduğu
# anda KOPYALAR (bu yüzden _aktif_conversation_id.get() alt Task'ta çalışıyor),
# ama alt Task'ın YAPTIĞI DEĞİŞİKLİKLER üst Task'a GERİ AKMAZ - contextvar'ın
# temel bir sınırlaması. Sözlük ise paylaşılan bir NESNE olduğu için Task
# sınırını tanımıyor, iki taraf da aynı nesneye bakıyor.
_gorsel_yuku_deposu: dict[str, dict] = {}


def son_gorsel_yukunu_al_ve_temizle(conversation_id: str | None) -> dict | None:
    """Okunduktan sonra sözlükten silinir - bir sonraki isteğe sızmasın diye."""
    if not conversation_id:
        return None
    return _gorsel_yuku_deposu.pop(conversation_id, None)


def aktif_kullaniciyi_ayarla(kullanici_id: str):
    """
    F1/Senaryo A: kisisel_belgede_ara'nın owner_user_id filtresi İÇİN.
    _aktif_domain ile AYNI ilke - LLM'e "kimin belgesi" diye sorulmaz,
    her istekte kimlik doğrulanmış oturumdan kod seviyesinde zorlanır.
    """
    _aktif_kullanici_id.set(kullanici_id)


def aktif_domaini_ayarla(domain: str | None):
    """
    D1: Kullanıcının frontend'de seçtiği domain'i bu context'e yazar.
    None ise ("Tüm Alanlar" seçiliyse) filtre uygulanmaz, mevcut davranış
    (agent'ın kendi kararı) korunur.

    ÖNEMLİ: Bu bir "ipucu" değil, ZORLAMA mekanizmasıdır. makale_ara/
    makaleleri_listele/makale_sayisi bu context'i, agent'ın kendi verdiği
    domain parametresinin ÜSTÜNE yazar. Araştırmada doğrulanan prensip:
    "Never rely on the LLM or system-prompt instructions to filter results" -
    filtreleme kararı asla agent'a bırakılmaz, kod seviyesinde garanti edilir.
    _aktif_conversation_id ile AYNI desen (contextvars, request-scoped).
    """
    _aktif_domain.set(domain)

def aktif_domaini_getir() -> str | None:
    """main.py'nin, agent kurulurken hangi domain'in seçili olduğunu görebilmesi için."""
    return _aktif_domain.get()


TIP_ANSWER_POLICY = (
    "TIP DOMAIN'İNE ÖZEL KURALLAR:\n"
    "- Bu bir literatür tarama asistanıdır, KLİNİK KARAR DESTEĞİ değildir - "
    "kullanıcı tedavi/tanı kararı ister gibi sorarsa bunu netleştir.\n"
    "- Her önemli tıbbi iddiayı, hangi kaynaktan geldiğini belirterek ver "
    "(iddia düzeyinde atıf - 'X makalesine göre...' gibi).\n"
    "- Birden fazla kaynak farklı/çelişen sonuçlar veriyorsa ORTALAMASINI ALMA "
    "veya tek bir sonuçmuş gibi birleştirme - her kaynağın ne dediğini AYRI AYRI belirt.\n"
    "- Kaynak metninde '[Kanıt türü: ...]' notu varsa dikkate al: 'vaka_raporu' tek "
    "hastaya dayanır ve genellenemez; 'preklinik' hayvan/hücre çalışmasıdır, doğrudan "
    "insana uygulanamaz; 'rct'/'meta_analiz' göreceli olarak daha güçlü kanıttır. "
    "Bu farkı cevabında belirt, farklı kanıt türlerini birbirine eşit ağırlıkta sunma."
)


def domain_answer_policy_getir(domain: str | None) -> str | None:
    """Domain'e özel ek answer policy metni. Şimdilik sadece tip, ileride
    genişleyebilir (ör. dict'e çevirmek), o zamana kadar basit if yeterli."""
    if domain == "tip":
        return TIP_ANSWER_POLICY
    return None

def domain_listesi_getir() -> list[dict]:
    """
    D1: Frontend'deki domain seçici için (name, display_name) listesi.
    domains.yml'deki iç kalibrasyon detaylarını (esik, hibrit_kullan,
    rerank_kullan) SIZDIRMAZ - kullanıcının bilmesi gereken bir şey değil.
    """
    try:
        icerik = domains_yaml_getir()
        veri = yaml.safe_load(icerik)
        from domain_schema import domains_yaml_dogrula
        config_obj = domains_yaml_dogrula(veri)
        return [{"name": d.name, "display_name": d.display_name} for d in config_obj.domains]
    except Exception as e:
        print(f"[DOMAIN LİSTESİ] Yüklenemedi: {e}")
        return []

def domain_baglam_metni_uret() -> str | None:
    """
    D2: Kullanıcı domain SEÇMEDİYSE ("Tüm Alanlar"), agent'a runtime'da hangi
    domain'lerin var olduğunu ve her birinin kaynak/konu profilini anlatan bir
    metin bloğu üretir - agent kendi kararıyla doğru domain'i seçebilsin diye.

    Kullanıcı domain SEÇTİYSE (_aktif_domain dolu), None döner - D1'in hard
    filter'ı zaten devrede, agent'a ekstra bilgi vermeye gerek yok (agent ne
    derse desin filtre zaten zorlanıyor).

    ÖNEMLİ: main.py'deki eski FunctionTool açıklamalarında hardcoded
    'techcrunch_ai'/'arstechnica_ai' örnekleri vardı - bunlar sadece ai_tech'e
    özgüydü, engineering eklenince yanıltıcı hale geldi. Bu fonksiyon o
    hardcoded örneklerin YERİNİ alıyor, domains.yml değiştikçe (yeni domain
    eklendiğinde) otomatik güncellenir, koda dokunmaya gerek kalmaz.
    """
    if _aktif_domain.get():
        return None
    return _domain_baglam_cache




GEMINI_ESZAMANLI_LIMIT = asyncio.Semaphore(4)

GEMINI_GUNLUK_LIMIT = config.GEMINI_GUNLUK_LIMIT  # gemini-3.1-flash-lite RPD

def _gemini_kota_tarihi() -> datetime.date:
    """Gemini RPD kotası Pasifik saatine göre gece yarısı sıfırlanır."""
    return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date()

PG_BAGLANTI = config.PG_BAGLANTI

SEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS genel_cache (
    anahtar TEXT PRIMARY KEY,
    deger TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    baslik TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS son_kaynaklar JSONB;

CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    rol TEXT NOT NULL,
    icerik TEXT NOT NULL,
    kaynaklar JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);
ALTER TABLE messages ADD COLUMN IF NOT EXISTS araclar JSONB;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS geri_bildirim TEXT;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS geri_bildirim_yorumu TEXT;

CREATE TABLE IF NOT EXISTS gunluk_kullanim (
    tarih DATE PRIMARY KEY,
    istek_sayisi INT NOT NULL DEFAULT 0
);
ALTER TABLE gunluk_kullanim ADD COLUMN IF NOT EXISTS token_toplam BIGINT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS istek_loglari (
    id SERIAL PRIMARY KEY,
    zaman TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS admin_giris_loglari (
    id SERIAL PRIMARY KEY,
    zaman TIMESTAMP DEFAULT NOW()
);
ALTER TABLE admin_giris_loglari ADD COLUMN IF NOT EXISTS cihaz TEXT;
ALTER TABLE admin_giris_loglari ADD COLUMN IF NOT EXISTS konum TEXT;

CREATE TABLE IF NOT EXISTS sistem_ayarlari (
    anahtar TEXT PRIMARY KEY,
    deger TEXT
);

-- C1: Hybrid search için BM25/tsvector desteği.
-- data_article_embeddings LlamaIndex tarafından oluşturuluyor (init.sql'de
-- değil), yani bu tablo migrasyon çalıştığı anda VAR OLMAYABİLİR (örn. ilk
-- kurulumda hiç embed DAG'ı çalışmamışsa). DO bloğu ile varlığını kontrol
-- ediyoruz - yoksa sessizce atlanır, sonraki migrasyon koşumunda (tablo
-- oluştuktan sonra) otomatik tamamlanır.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_name = 'data_article_embeddings'
    ) THEN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'data_article_embeddings' AND column_name = 'text_search'
        ) THEN
            -- GENERATED ALWAYS ... STORED: tsvector, text sütunu her
            -- değiştiğinde PostgreSQL tarafından OTOMATİK yeniden hesaplanır.
            -- Manuel UPDATE/trigger yazmaya gerek yok.
            -- 'english' konfigürasyonu: korpus (haberler + arXiv) İngilizce.
            -- Kullanıcı Türkçe soruyor ama sorgudaki ayırt edici kelimeler
            -- (özel isim, teknik terim: "OpenCodeReview", "N2NMatcher") zaten
            -- İngilizce/orijinal halinde geçiyor - stemmer bunları bozmuyor,
            -- sadece yaygın İngilizce kelimeleri (the, is, a...) filtreliyor.
            ALTER TABLE data_article_embeddings
                ADD COLUMN text_search tsvector
                GENERATED ALWAYS AS (to_tsvector('english', text)) STORED;
        END IF;

        CREATE INDEX IF NOT EXISTS data_article_embeddings_text_search_idx
            ON data_article_embeddings USING GIN (text_search);
    END IF;
END $$;
/* D3: Kullanıcı hesapları */
CREATE TABLE IF NOT EXISTS kullanicilar (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    sifre_hash TEXT,
    google_sub TEXT UNIQUE,
    eposta_dogrulandi BOOLEAN NOT NULL DEFAULT FALSE,
    aktif BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS kullanici_oturumlari (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    olusturulma_zamani TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS eposta_dogrulama_token (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    son_kullanma TIMESTAMP NOT NULL,
    kullanildi BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sifre_sifirlama_token (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    son_kullanma TIMESTAMP NOT NULL,
    kullanildi BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS kullanici_gunluk_kullanim (
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    tarih DATE NOT NULL,
    istek_sayisi INT NOT NULL DEFAULT 0,
    PRIMARY KEY (kullanici_id, tarih)
);

CREATE TABLE IF NOT EXISTS giris_deneme_loglari (
    id SERIAL PRIMARY KEY,
    ip_adresi TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    basarili BOOLEAN NOT NULL,
    zaman TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS giris_deneme_idx ON giris_deneme_loglari (ip_adresi, endpoint, zaman);

ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES kullanicilar(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS conversations_user_id_idx ON conversations (user_id);
/* D3 Ek: Kayıt formu genişletmesi - ad/soyad/doğum tarihi/ülke.
   Google OAuth ile kayıtta bunlar boş gelebilir (Google bazılarını verir,
   bazılarını vermez) - NOT NULL zorlanmıyor, backend seviyesinde e-posta+
   şifre kaydında zorunlu tutuluyor. */
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS ad TEXT;
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS soyad TEXT;
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS dogum_tarihi DATE;
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS ulke TEXT;
/* D3 Ek: Admin artık ayrı şifre değil, kullanıcı bayrağı. Eski
   ADMIN_PASSWORD akışı bir sonraki adımda tamamen kaldırılacak. */
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT FALSE;
/* D3: Kullanıcı giriş geçmişi - Account sekmesinde "kendi giriş takibi"
   (normal kullanıcı) ve "tüm hesapların girişi" (admin) için. */
CREATE TABLE IF NOT EXISTS kullanici_giris_gecmisi (
    id SERIAL PRIMARY KEY,
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    ip_adresi TEXT,
    cihaz TEXT,
    zaman TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS kullanici_giris_gecmisi_idx ON kullanici_giris_gecmisi (kullanici_id, zaman DESC);
/* F1: Kullanıcının yüklediği PDF'lerin çıkarılmış metni + LLM konu analizi.
   Ham PDF hiç saklanmıyor - sadece metin ve analiz kalıcı, dosyanın kendisi
   işlendikten sonra atılıyor. */
CREATE TABLE IF NOT EXISTS yuklenen_belgeler (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    conversation_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
    dosya_adi TEXT NOT NULL,
    tam_metin TEXT NOT NULL,
    konu_analizi JSONB,
    embed_edildi_mi BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS yuklenen_belgeler_kullanici_idx ON yuklenen_belgeler (kullanici_id, created_at DESC);

ALTER TABLE messages ADD COLUMN IF NOT EXISTS gorseller JSONB;
"""


def migrasyonlari_calistir():
    """
    Uygulama her başladığında çalışır. Tüm tabloları/sütunları idempotent
    şekilde (varsa dokunmadan, yoksa oluşturarak) günceller. Yeni bir sütun/tablo
    eklemek için sadece yukarıdaki SEMA_SQL'i güncelle - manuel psql komutuna
    gerek kalmaz.
    """
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(SEMA_SQL)
    conn.commit()
    cur.close()
    conn.close()
    print("[MIGRATION] Şema kontrol edildi, güncel.")

DATABRICKS_HOST = config.DATABRICKS_HOST
DATABRICKS_TOKEN_DOSYA = config.DATABRICKS_TOKEN
DOMAINS_YML_YOLU = config.DOMAINS_YML_YOLU

# --- A3: domain başına retrieval eşiği (uygulama başlangıcında BİR KEZ okunur) ---
_domain_esikleri_cache: dict[str, float] = {}
_domain_hibrit_cache: dict[str, bool] = {}
_domain_rerank_cache: dict[str, bool] = {}
_domain_baglam_cache: str | None = None  # D2: agent'a verilecek domain listesi metni
_VARSAYILAN_ESIK = 0.5
_VARSAYILAN_HIBRIT = False  # C1: bilinmeyen/yeni domain güvenli tarafa (dense-only) düşer
_VARSAYILAN_RERANK = False  # C2: aynı mantık


def domain_esiklerini_yukle():
    """
    domains.yml'daki her domain için 'esik', 'hibrit_kullan' VE 'rerank_kullan'
    alanlarını okuyup bellekte tutar. Uygulama başlarken BİR KEZ çağrılır.
    """
    global _domain_esikleri_cache, _domain_hibrit_cache, _domain_rerank_cache, _domain_baglam_cache
    try:
        icerik = domains_yaml_getir()
        veri = yaml.safe_load(icerik)
        from domain_schema import domains_yaml_dogrula
        config_obj = domains_yaml_dogrula(veri)
        _domain_esikleri_cache = {d.name: d.esik for d in config_obj.domains}
        _domain_hibrit_cache = {d.name: d.hibrit_kullan for d in config_obj.domains}
        _domain_rerank_cache = {d.name: d.rerank_kullan for d in config_obj.domains}

        # D2: agent'a verilecek domain bağlam metni de burada, AÇILIŞTA BİR KEZ
        # üretilip cache'leniyor - domain_baglam_metni_uret ARTIK Databricks'e
        # HTTP isteği atmıyor, bu cache'i okuyor. (Önceki hali her soruda
        # senkron requests.get yapıyordu, async endpoint içinde event loop'u
        # bloke ediyordu - düzeltildi.)
        satirlar = []
        for d in config_obj.domains:
            kaynak_isimleri = ", ".join(s.name for s in d.sources)
            satirlar.append(f"- \"{d.name}\" ({d.display_name}): kaynakları -> {kaynak_isimleri}")
        _domain_baglam_cache = (
            "MEVCUT DOMAIN'LER (kullanıcı belirli bir alan seçmedi, sen karar vereceksin):\n"
            + "\n".join(satirlar)
            + "\n\nKullanıcının sorusu belirli bir domain'e aitse, makale_ara/makaleleri_listele/"
              "makale_sayisi çağırırken domain parametresini o domain'in adıyla (yukarıdaki "
              "tırnak içindeki isimle, örn. \"engineering\") doldur. Soru birden fazla domain'i "
              "ilgilendiriyorsa ya da hangi domain olduğu belirsizse, domain parametresini BOŞ "
              "bırak (tüm domainlerde aransın)."
        )

        print(f"[DOMAIN EŞİKLERİ] Yüklendi: {_domain_esikleri_cache}")
        print(f"[DOMAIN HİBRİT] Yüklendi: {_domain_hibrit_cache}")
        print(f"[DOMAIN RERANK] Yüklendi: {_domain_rerank_cache}")
        print(f"[DOMAIN BAĞLAMI] Üretildi ({len(config_obj.domains)} domain).")
    except Exception as e:
        print(f"[DOMAIN EŞİKLERİ] Yüklenemedi, varsayılan ({_VARSAYILAN_ESIK}) kullanılacak: {e}")
        _domain_esikleri_cache = {}
        _domain_hibrit_cache = {}
        _domain_rerank_cache = {}
        _domain_baglam_cache = None
    
    


def domain_esigini_getir(domain: str = None) -> float:
    """
    Bir domain için kalibre edilmiş eşiği döndürür. domain None ise veya
    cache'te yoksa (henüz kalibre edilmemiş yeni domain) varsayılana düşer.
    """
    if not domain:
        return _VARSAYILAN_ESIK
    return _domain_esikleri_cache.get(domain, _VARSAYILAN_ESIK)


def domain_hibrit_ayarini_getir(domain: str = None) -> bool:
    """
    C1: Bir domain için hibrit arama (dense+BM25/RRF) kullanılıp
    kullanılmayacağını döndürür. Faz C1 ölçümü: engineering'de recall@5'i
    ~5 kat artırdı, ai_tech'te mrr'yi düşürdü (RRF beraberlik sorunu, kısa/
    yoğun-tekrarlı haber korpusunda). domain None ise ya da cache'te yoksa
    (yeni/kalibre edilmemiş domain) VARSAYILAN_HIBRIT (False, güvenli taraf).
    """
    if not domain:
        return _VARSAYILAN_HIBRIT
    return _domain_hibrit_cache.get(domain, _VARSAYILAN_HIBRIT)

def domain_rerank_ayarini_getir(domain: str = None) -> bool:
    """
    C2: Bir domain için cross-encoder reranking kullanılıp kullanılmayacağını
    döndürür. domain None ise ya da cache'te yoksa VARSAYILAN_RERANK (False).
    """
    if not domain:
        return _VARSAYILAN_RERANK
    return _domain_rerank_cache.get(domain, _VARSAYILAN_RERANK)


def databricks_dosya_oku(yol: str) -> str:
    url = f"https://{DATABRICKS_HOST}/api/2.0/fs/files{yol}"
    headers = {"Authorization": f"Bearer {DATABRICKS_TOKEN_DOSYA}"}
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    return response.content.decode("utf-8")


def databricks_dosya_yaz(yol: str, icerik: str):
    url = f"https://{DATABRICKS_HOST}/api/2.0/fs/files{yol}?overwrite=true"
    headers = {
        "Authorization": f"Bearer {DATABRICKS_TOKEN_DOSYA}",
        "Content-Type": "application/octet-stream",
    }
    response = requests.put(url, headers=headers, data=icerik.encode("utf-8"), timeout=15)
    response.raise_for_status()


def domains_yaml_getir() -> str:
    return databricks_dosya_oku(DOMAINS_YML_YOLU)


def domains_yaml_kaydet(icerik: str):
    try:
        veri = yaml.safe_load(icerik)
    except yaml.YAMLError as e:
        raise ValueError(f"Geçersiz YAML: {e}")

    if not isinstance(veri, dict):
        raise ValueError("domains.yml bir sözlük (dict) olmalı, kök seviyede liste veya düz metin olamaz.")

    # A2: sadece sözdizimi değil, ŞEMA da doğrulanıyor - yanlış type değeri,
    # eksik zorunlu alan veya bilinmeyen enum artık sessizce kaydedilmiyor.
    from domain_schema import domains_yaml_dogrula
    domains_yaml_dogrula(veri)

    databricks_dosya_yaz(DOMAINS_YML_YOLU, icerik)




def gunluk_kullanim_arttir(cagri_sayisi: int, token_sayisi: int = 0):
    tarih = _gemini_kota_tarihi()
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO gunluk_kullanim (tarih, istek_sayisi, token_toplam)
        VALUES (%s, %s, %s)
        ON CONFLICT (tarih) DO UPDATE SET
            istek_sayisi = gunluk_kullanim.istek_sayisi + %s,
            token_toplam = gunluk_kullanim.token_toplam + %s
        """,
        (tarih, cagri_sayisi, token_sayisi, cagri_sayisi, token_sayisi),
    )
    conn.commit()
    cur.close()
    conn.close()
    istek_logla()


def istek_logla():
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("INSERT INTO istek_loglari DEFAULT VALUES")
    conn.commit()
    cur.close()
    conn.close()


def anlik_rpm() -> int:
    satirlar = pgvector_sorgula(
        "SELECT COUNT(*) FROM istek_loglari WHERE zaman >= NOW() - INTERVAL '60 seconds'", ()
    )
    return satirlar[0][0] if satirlar else 0


def gunluk_kullanim_son_30_gun() -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT tarih, istek_sayisi, token_toplam FROM gunluk_kullanim ORDER BY tarih DESC LIMIT 30", ()
    )
    return [{"tarih": str(t), "istek_sayisi": i, "token_toplam": tok} for t, i, tok in satirlar]


def admin_giris_logla(cihaz: str = None, konum: str = None):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO admin_giris_loglari (cihaz, konum) VALUES (%s, %s)",
        (cihaz, konum),
    )
    conn.commit()
    cur.close()
    conn.close()

import bcrypt


# ============================================================
# D3: Kullanıcı Auth
# ============================================================

def sifre_hashle(sifre: str) -> str:
    """
    bcrypt otomatik salt üretir, hash'in içine gömer - ayrı salt saklamaya
    gerek yok. Dönen string zaten "$2b$..." formatında, DB'ye direkt yazılır.
    """
    return bcrypt.hashpw(sifre.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def sifre_dogrula(sifre: str, hash_degeri: str) -> bool:
    return bcrypt.checkpw(sifre.encode("utf-8"), hash_degeri.encode("utf-8"))


def kullanici_olustur(email: str, sifre_hash: str = None, google_sub: str = None,
                       eposta_dogrulandi: bool = False, ad: str = None, soyad: str = None,
                       dogum_tarihi: str = None, ulke: str = None) -> dict:
    """
    dogum_tarihi: 'YYYY-MM-DD' formatında string bekleniyor, psycopg2 bunu
    otomatik DATE'e çevirir. Google OAuth akışında (Adım sonrası) bu alanlar
    None kalabilir - NOT NULL zorlanmıyor.
    """
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanicilar (email, sifre_hash, google_sub, eposta_dogrulandi, "
        "ad, soyad, dogum_tarihi, ulke) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, email",
        (email.lower().strip(), sifre_hash, google_sub, eposta_dogrulandi,
         ad, soyad, dogum_tarihi, ulke),
    )
    satir = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return {"id": str(satir[0]), "email": satir[1]}

def kullanici_girisini_logla(kullanici_id: str, ip_adresi: str, cihaz: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanici_giris_gecmisi (kullanici_id, ip_adresi, cihaz) VALUES (%s, %s, %s)",
        (kullanici_id, ip_adresi, cihaz),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_giris_gecmisi_getir(kullanici_id: str, limit: int = 10) -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT ip_adresi, cihaz, zaman FROM kullanici_giris_gecmisi "
        "WHERE kullanici_id = %s ORDER BY zaman DESC LIMIT %s",
        (kullanici_id, limit),
    )
    return [{"ip_adresi": ip, "cihaz": cihaz, "zaman": str(zaman)} for ip, cihaz, zaman in satirlar]


def tum_kullanicilari_listele() -> list[dict]:
    """D3: Admin - tüm hesapları listeler (Account sekmesi, admin görünümü)."""
    satirlar = pgvector_sorgula(
        "SELECT id, email, ad, soyad, is_admin, aktif, eposta_dogrulandi, created_at "
        "FROM kullanicilar ORDER BY created_at DESC",
        (),
    )
    return [
        {
            "id": str(id_), "email": email, "ad": ad, "soyad": soyad,
            "is_admin": is_admin, "aktif": aktif, "eposta_dogrulandi": dogrulandi,
            "created_at": str(created_at),
        }
        for id_, email, ad, soyad, is_admin, aktif, dogrulandi, created_at in satirlar
    ]


def kullanici_aktifligini_ayarla(kullanici_id: str, aktif: bool):
    """D3: Admin - kullanıcıyı banlar (aktif=False) ya da geri açar (aktif=True).
    Ayrıca banlarken tüm oturumlarını da düşürür - anında etkili olsun diye."""
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("UPDATE kullanicilar SET aktif = %s WHERE id = %s", (aktif, kullanici_id))
    conn.commit()
    cur.close()
    conn.close()
    if not aktif:
        kullanicinin_tum_oturumlarini_sil(kullanici_id)


def kullanici_email_ile_getir(email: str) -> dict | None:
    satirlar = pgvector_sorgula(
        "SELECT id, email, sifre_hash, google_sub, eposta_dogrulandi, aktif, "
        "ad, soyad, is_admin "
        "FROM kullanicilar WHERE email = %s",
        (email.lower().strip(),),
    )
    if not satirlar:
        return None
    id_, email_, sifre_hash, google_sub, dogrulandi, aktif, ad, soyad, is_admin = satirlar[0]
    return {
        "id": str(id_), "email": email_, "sifre_hash": sifre_hash,
        "google_sub": google_sub, "eposta_dogrulandi": dogrulandi, "aktif": aktif,
        "ad": ad, "soyad": soyad, "is_admin": is_admin,
    }

def kullanici_id_ile_getir(kullanici_id: str) -> dict | None:
    satirlar = pgvector_sorgula(
        "SELECT id, email, ad, soyad, is_admin, eposta_dogrulandi, dogum_tarihi, ulke "
        "FROM kullanicilar WHERE id = %s",
        (kullanici_id,),
    )
    if not satirlar:
        return None
    id_, email, ad, soyad, is_admin, dogrulandi, dogum_tarihi, ulke = satirlar[0]
    return {
        "id": str(id_), "email": email, "ad": ad, "soyad": soyad,
        "is_admin": is_admin, "eposta_dogrulandi": dogrulandi,
        "dogum_tarihi": str(dogum_tarihi) if dogum_tarihi else None, "ulke": ulke,
    }


def kullanici_google_sub_ile_getir(google_sub: str) -> dict | None:
    satirlar = pgvector_sorgula(
        "SELECT id, email, sifre_hash, google_sub, eposta_dogrulandi, aktif "
        "FROM kullanicilar WHERE google_sub = %s",
        (google_sub,),
    )
    if not satirlar:
        return None
    id_, email_, sifre_hash, google_sub_, dogrulandi, aktif = satirlar[0]
    return {
        "id": str(id_), "email": email_, "sifre_hash": sifre_hash,
        "google_sub": google_sub_, "eposta_dogrulandi": dogrulandi, "aktif": aktif,
    }


def kullaniciya_google_sub_ekle(kullanici_id: str, google_sub: str):
    """
    D3 Ek-8: Hesap birleştirme. Kullanıcı önce e-posta+şifre ile kayıtlıysa,
    sonra aynı e-postayla Google girişi denerse, mevcut hesaba google_sub
    eklenir - yeni bir kullanıcı YARATILMAZ. Bu fonksiyon o birleştirmeyi yapar.
    """
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET google_sub = %s WHERE id = %s",
        (google_sub, kullanici_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_eposta_dogrula(kullanici_id: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET eposta_dogrulandi = TRUE WHERE id = %s",
        (kullanici_id,),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_sifre_guncelle(kullanici_id: str, yeni_sifre_hash: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET sifre_hash = %s WHERE id = %s",
        (yeni_sifre_hash, kullanici_id),
    )
    conn.commit()
    cur.close()
    conn.close()

def kullanici_bilgilerini_guncelle(kullanici_id: str, ad: str, soyad: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET ad = %s, soyad = %s WHERE id = %s",
        (ad, soyad, kullanici_id),
    )
    conn.commit()
    cur.close()
    conn.close()

def giris_denemesi_asiri_mi(ip_adresi: str, endpoint: str, limit: int = 5, pencere_dakika: int = 15) -> bool:
    """
    D3 Ek-2: Brute-force koruması. Son `pencere_dakika` içinde, bu IP'den bu
    endpoint'e (giris/kayit) `limit`'ten fazla BAŞARISIZ deneme varsa True
    döner - çağıran taraf bu durumda 429 döndürmeli.

    Sadece BAŞARISIZ denemeler sayılır - meşru bir kullanıcının birkaç kez
    doğru şifreyle giriş yapması (farklı cihazlar, sekmeler) limite dahil
    olmaz, sadece ardışık yanlış denemeler.
    """
    satirlar = pgvector_sorgula(
        "SELECT COUNT(*) FROM giris_deneme_loglari "
        "WHERE ip_adresi = %s AND endpoint = %s AND basarili = FALSE "
        "AND zaman > NOW() - INTERVAL '%s minutes'",
        (ip_adresi, endpoint, pencere_dakika),
    )
    return satirlar[0][0] >= limit


def giris_denemesi_logla(ip_adresi: str, endpoint: str, basarili: bool):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO giris_deneme_loglari (ip_adresi, endpoint, basarili) VALUES (%s, %s, %s)",
        (ip_adresi, endpoint, basarili),
    )
    conn.commit()
    cur.close()
    conn.close()


def oturum_olustur(kullanici_id: str) -> str:
    """
    Admin'in RAM dict deseninin KALICI hali - restart'tan etkilenmez.
    Dönüş: token (UUID string, DB tarafından üretiliyor).
    """
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanici_oturumlari (kullanici_id) VALUES (%s) RETURNING token",
        (kullanici_id,),
    )
    token = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(token)


def oturum_dogrula(token: str, sure_saniye: int) -> dict | None:

    

    """
    Token'ı doğrular, süresi dolmuşsa None döner (ve satırı DB'den siler -
    admin'in "del gecerli_admin_tokenlari[token]" davranışının DB karşılığı).

    Dönüş: {'kullanici_id':..., 'email':..., 'aktif':...} ya da None.
    """
    satirlar = pgvector_sorgula(
        "SELECT o.kullanici_id, o.olusturulma_zamani, k.email, k.aktif "
        "FROM kullanici_oturumlari o JOIN kullanicilar k ON k.id = o.kullanici_id "
        "WHERE o.token = %s",
        (token,),
    )
    if not satirlar:
        return None
    kullanici_id, olusturulma, email, aktif = satirlar[0]
    from datetime import datetime as _datetime
    if (_datetime.now() - olusturulma).total_seconds() > sure_saniye:
        oturum_sil(token)
        return None

    if not aktif:
        return None

    return {"kullanici_id": str(kullanici_id), "email": email}


def oturum_sil(token: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("DELETE FROM kullanici_oturumlari WHERE token = %s", (token,))
    conn.commit()
    cur.close()
    conn.close()


def kullanicinin_tum_oturumlarini_sil(kullanici_id: str):
    """
    Şifre değiştiğinde çağrılır - tüm cihazlardaki eski oturumlar geçersiz
    kılınır (güvenlik best-practice: şifre değişince her yerden çıkış).
    """
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("DELETE FROM kullanici_oturumlari WHERE kullanici_id = %s", (kullanici_id,))
    conn.commit()
    cur.close()
    conn.close()

def kullanici_kota_kontrol(user_id: str, gunluk_limit: int) -> bool:
    satirlar = pgvector_sorgula(
        "SELECT istek_sayisi FROM kullanici_gunluk_kullanim WHERE kullanici_id = %s AND tarih = CURRENT_DATE",
        (user_id,),
    )
    kullanilan = satirlar[0][0] if satirlar else 0
    return kullanilan < gunluk_limit

def sohbet_sahibi_mi(conversation_id: str, user_id: str) -> bool:
    satirlar = pgvector_sorgula(
        "SELECT 1 FROM conversations WHERE id = %s AND user_id = %s",
        (conversation_id, user_id),
    )
    return len(satirlar) > 0


def kullanici_kota_arttir(user_id: str, adet: int = 1):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanici_gunluk_kullanim (kullanici_id, tarih, istek_sayisi) "
        "VALUES (%s, CURRENT_DATE, %s) "
        "ON CONFLICT (kullanici_id, tarih) DO UPDATE SET istek_sayisi = kullanici_gunluk_kullanim.istek_sayisi + %s",
        (user_id, adet, adet),
    )
    conn.commit()
    cur.close()
    conn.close()

def kullanici_kota_durumu_getir(user_id: str, gunluk_limit: int) -> dict:
    satirlar = pgvector_sorgula(
        "SELECT istek_sayisi FROM kullanici_gunluk_kullanim WHERE kullanici_id = %s AND tarih = CURRENT_DATE",
        (user_id,),
    )
    kullanilan = satirlar[0][0] if satirlar else 0
    return {"kullanilan": kullanilan, "limit": gunluk_limit, "kalan": max(0, gunluk_limit - kullanilan)}

def kullanici_kullanim_son_30_gun(user_id: str) -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT tarih, istek_sayisi FROM kullanici_gunluk_kullanim "
        "WHERE kullanici_id = %s AND tarih >= CURRENT_DATE - INTERVAL '30 days' "
        "ORDER BY tarih DESC",
        (user_id,),
    )
    return [{"tarih": str(tarih), "istek_sayisi": istek} for tarih, istek in satirlar]


def admin_giris_loglarini_getir(n: int = 5) -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT zaman, cihaz, konum FROM admin_giris_loglari ORDER BY zaman DESC LIMIT %s", (n,)
    )
    return [{"zaman": str(z), "cihaz": c, "konum": k} for z, c, k in satirlar]


def sistem_ayari_getir(anahtar: str, varsayilan: str = None) -> str:
    satirlar = pgvector_sorgula("SELECT deger FROM sistem_ayarlari WHERE anahtar = %s", (anahtar,))
    return satirlar[0][0] if satirlar else varsayilan


def sistem_ayari_kaydet(anahtar: str, deger: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO sistem_ayarlari (anahtar, deger) VALUES (%s, %s) "
        "ON CONFLICT (anahtar) DO UPDATE SET deger = %s",
        (anahtar, deger, deger),
    )
    conn.commit()
    cur.close()
    conn.close()


def cache_listesi(n: int = 20) -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT anahtar, created_at FROM genel_cache ORDER BY created_at DESC LIMIT %s", (n,)
    )
    return [{"anahtar": a, "created_at": str(c)} for a, c in satirlar]


def cache_sil(anahtar: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("DELETE FROM genel_cache WHERE anahtar = %s", (anahtar,))
    conn.commit()
    cur.close()
    conn.close()


def cache_tumunu_sil():
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("DELETE FROM genel_cache")
    conn.commit()
    cur.close()
    conn.close()

def gunluk_kullanim_getir() -> dict:
    tarih = _gemini_kota_tarihi()
    satirlar = pgvector_sorgula(
        "SELECT istek_sayisi FROM gunluk_kullanim WHERE tarih = %s", (tarih,)
    )
    kullanilan = satirlar[0][0] if satirlar else 0

    yarin_pt = datetime.datetime.combine(
        tarih + datetime.timedelta(days=1),
        datetime.time(0, 0, 0),
        tzinfo=ZoneInfo("America/Los_Angeles"),
    )

    return {
        "kullanilan": kullanilan,
        "limit": GEMINI_GUNLUK_LIMIT,
        "kalan": max(GEMINI_GUNLUK_LIMIT - kullanilan, 0),
        "sifirlanma_zamani": yarin_pt.isoformat(),
    }

OZET_VERSIYON = "v1"

#boş bir conversations satırı açar, id'sini döner. baslik şimdilik NULL.
def yeni_sohbet_olustur(user_id: str) -> str:
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO conversations (baslik, user_id) VALUES (NULL, %s) RETURNING id",
        (user_id,),
    )
    yeni_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(yeni_id)

#her sohbetin ilk kullanıcı mesajını alt sorgu ile çekiyor, 
# baslik boşsa onu kısaltıp ([:50]) başlık olarak kullanıyor — 
# böylece sen elle başlık girmesen bile sol panelde anlamlı bir şey görünür.

def sohbetleri_listele(user_id: str) -> list[dict]:
    satirlar = pgvector_sorgula(
        """
        SELECT c.id, c.baslik, c.updated_at,
               (SELECT icerik FROM messages WHERE conversation_id = c.id AND rol = 'user' ORDER BY created_at ASC LIMIT 1)
        FROM conversations c
        WHERE c.user_id = %s
        ORDER BY c.updated_at DESC
        """,
        (user_id,),
    )
    return [
        {
            "id": str(id_),
            "baslik": baslik or (ilk_mesaj[:50] if ilk_mesaj else "Yeni sohbet"),
            "updated_at": str(updated_at),
        }
        for id_, baslik, updated_at, ilk_mesaj in satirlar
    ]


def sohbet_mesajlarini_getir(conversation_id: str, user_id: str) -> list[dict]:
    """
    D3: JOIN ile conversations.user_id kontrolü SQL seviyesinde yapılıyor -
    başka bir kullanıcının conversation_id'sini tahmin edip (UUID olduğu için
    zor ama imkansız değil) mesajlarını okumaya çalışırsa, WHERE koşulu hiç
    eşleşmez, boş liste döner. Uygulama katmanında "if sahibi değilse hata
    ver" yerine, SQL'in kendisi filtreliyor - unutulma riski yok.
    """
    satirlar = pgvector_sorgula(
        """
        SELECT m.id, m.rol, m.icerik, m.kaynaklar, m.araclar, m.geri_bildirim, m.created_at, m.gorseller
        FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        WHERE m.conversation_id = %s AND c.user_id = %s
        ORDER BY m.created_at ASC
        """,
        (conversation_id, user_id),
    )
    return [
        {
            "id": str(id_), "rol": rol, "icerik": icerik,
            "kaynaklar": kaynaklar or [], "araclar": araclar or [],
            "geri_bildirim": geri_bildirim, "gorseller": gorseller or [],
        }
        for id_, rol, icerik, kaynaklar, araclar, geri_bildirim, _, gorseller in satirlar
    ]

#her çağrıldığında hem yeni mesajı ekliyor hem de
def mesaj_kaydet(conversation_id: str, rol: str, icerik: str, kaynaklar: list = None,
                  araclar: list = None, gorseller: list = None) -> str:
    import json as json_lib
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO messages (conversation_id, rol, icerik, kaynaklar, araclar, gorseller) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (conversation_id, rol, icerik, json_lib.dumps(kaynaklar or []),
         json_lib.dumps(araclar or []), json_lib.dumps(gorseller or [])),
    )
    yeni_id = cur.fetchone()[0]

    if rol == "assistant" and kaynaklar:
        cur.execute(
            "UPDATE conversations SET updated_at = NOW(), son_kaynaklar = %s WHERE id = %s",
            (json_lib.dumps(kaynaklar), conversation_id),
        )
    else:
        cur.execute(
            "UPDATE conversations SET updated_at = NOW() WHERE id = %s",
            (conversation_id,),
        )

    conn.commit()
    cur.close()
    conn.close()
    return str(yeni_id)

def aktif_sohbeti_ayarla(conversation_id: str):
    _aktif_conversation_id.set(conversation_id)

def son_kaynaklari_getir(conversation_id: str) -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT son_kaynaklar FROM conversations WHERE id = %s", (conversation_id,)
    )
    if not satirlar or not satirlar[0][0]:
        return []
    veri = satirlar[0][0]
    if isinstance(veri, str):
        import json as json_lib
        veri = json_lib.loads(veri)
    return veri


def sohbetin_son_belgesini_getir(conversation_id: str) -> dict | None:
    """
    F1/Senaryo B: oncul_kaynagi_ozetle'nin 'son kaynak' desenine paralel -
    kullanıcı 'bu belgeye...' dediğinde hangi belgeden bahsettiğini kod
    seviyesinde çözer, LLM'e sormaya gerek bırakmaz. Bir sohbette birden
    fazla belge yüklenmişse EN SON yüklenen esas alınır.
    """
    satirlar = pgvector_sorgula(
        "SELECT id, dosya_adi, tam_metin, konu_analizi FROM yuklenen_belgeler "
        "WHERE conversation_id = %s ORDER BY created_at DESC LIMIT 1",
        (conversation_id,),
    )
    if not satirlar:
        return None
    belge_id, dosya_adi, tam_metin, konu_analizi = satirlar[0]
    return {
        "belge_id": str(belge_id), "dosya_adi": dosya_adi,
        "tam_metin": tam_metin, "konu_analizi": konu_analizi or {},
    }


async def oncul_kaynagi_ozetle_async(makale_ipuclari: list[str]) -> dict:
    """
    Konuşma geçmişinde EN SON gösterilen kaynak listesinden, her ipucuyla eşleşen
    makale(ler)i özetler. İpucu, agent'ın KENDİ ÖNCEKİ CEVABINDA o makaleye atıfta
    bulunurken kullandığı ayırt edici kelime/başlık parçasıdır (backend'in kaynak
    listesi SIRASI değil) - _en_yakin_kaynagi_bul ile eşleştirilir.
    """
    from main import Settings

    conversation_id = _aktif_conversation_id.get()
    if not conversation_id:
        return {"ozet": "Aktif sohbet bulunamadı.", "kaynaklar": []}

    kaynaklar = son_kaynaklari_getir(conversation_id)
    if not kaynaklar:
        return {"ozet": "Önceki bir kaynak listesi bulunamadı.", "kaynaklar": []}

    secilenler = []
    for ipucu in makale_ipuclari:
        hedef = _en_yakin_kaynagi_bul(kaynaklar, ipucu)
        if hedef and hedef not in secilenler:
            secilenler.append(hedef)

    if not secilenler:
        return {"ozet": "Belirtilen makaleler kaynaklar arasında bulunamadı.", "kaynaklar": []}

    gorevler = [_makale_ozetle(Settings.llm, m["title"], m["link"]) for m in secilenler[:20]]
    makale_ozetleri = await asyncio.gather(*gorevler)

    ozet_metni = "\n\n".join(f"**{mo['title']}**\n{mo['ozet']}" for mo in makale_ozetleri)

    return {
        "ozet": ozet_metni,
        "kaynaklar": [{"title": m["title"], "link": m["link"]} for m in secilenler],
    }

def sohbet_adini_guncelle(conversation_id: str, yeni_baslik: str, user_id: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE conversations SET baslik = %s, updated_at = NOW() WHERE id = %s AND user_id = %s",
        (yeni_baslik.strip()[:100], conversation_id, user_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def sohbet_sil(conversation_id: str, user_id: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("DELETE FROM conversations WHERE id = %s AND user_id = %s", (conversation_id, user_id))
    conn.commit()
    cur.close()
    conn.close()
    
def mesaj_ve_sonrasini_sil(conversation_id: str, message_id: str, user_id: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "SELECT m.created_at FROM messages m "
        "JOIN conversations c ON c.id = m.conversation_id "
        "WHERE m.id = %s AND m.conversation_id = %s AND c.user_id = %s",
        (message_id, conversation_id, user_id),
    )
    satir = cur.fetchone()
    if not satir:
        cur.close()
        conn.close()
        return
    zaman = satir[0]
    cur.execute(
        "DELETE FROM messages WHERE conversation_id = %s AND created_at >= %s",
        (conversation_id, zaman),
    )
    conn.commit()
    cur.close()
    conn.close()

def geri_bildirim_kaydet(message_id: str, tip: str, yorum: str = None):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE messages SET geri_bildirim = %s, geri_bildirim_yorumu = %s WHERE id = %s",
        (tip, yorum, message_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def geri_bildirim_listesi(n: int = 50) -> list[dict]:
    satirlar = pgvector_sorgula(
        """
        SELECT m.id, m.icerik, m.geri_bildirim, m.geri_bildirim_yorumu, m.created_at,
               (SELECT icerik FROM messages m2
                WHERE m2.conversation_id = m.conversation_id AND m2.rol = 'user'
                  AND m2.created_at < m.created_at
                ORDER BY m2.created_at DESC LIMIT 1) AS soru
        FROM messages m
        WHERE m.geri_bildirim IS NOT NULL
        ORDER BY m.created_at DESC
        LIMIT %s
        """,
        (n,),
    )
    return [
        {
            "id": str(id_), "cevap": cevap, "tip": tip, "yorum": yorum,
            "tarih": str(tarih), "soru": soru,
        }
        for id_, cevap, tip, yorum, tarih, soru in satirlar
    ]

BEGENMEME_ESIK = 3  # son 24 saatte bu sayıya ulaşınca uyarı göster


def begenmeme_uyarisi() -> dict:
    satirlar = pgvector_sorgula(
        "SELECT COUNT(*) FROM messages WHERE geri_bildirim = 'begenmeme' AND created_at >= NOW() - INTERVAL '24 hours'",
        (),
    )
    sayi = satirlar[0][0] if satirlar else 0
    return {"sayi": sayi, "esik": BEGENMEME_ESIK, "asildi": sayi >= BEGENMEME_ESIK}


def arac_bazli_begenmeme_orani() -> list[dict]:
    satirlar = pgvector_sorgula(
        """
        SELECT arac,
               COUNT(*) AS toplam,
               COUNT(*) FILTER (WHERE geri_bildirim = 'begenmeme') AS begenmeme
        FROM messages, jsonb_array_elements_text(COALESCE(araclar, '[]'::jsonb)) AS arac
        WHERE rol = 'assistant'
        GROUP BY arac
        ORDER BY toplam DESC
        """,
        (),
    )
    sonuc = []
    for arac, toplam, begenmeme in satirlar:
        oran = round((begenmeme / toplam) * 100, 1) if toplam else 0.0
        sonuc.append({"arac": arac, "toplam": toplam, "begenmeme": begenmeme, "oran": oran})
    return sonuc

async def sadakat_kontrolu(cevap: str, baglam: str, llm) -> str:
    """
    Son cevabın, kendisini üreten kaynak metinlere ne kadar sadık olduğunu değerlendirir.
    Manuel tetikleme ("doğrula" komutu) ile çalışır, otomatik akışın parçası DEĞİL.
    """
    if not baglam.strip():
        return "Doğrulama için kaynak bağlam bulunamadı (yapılandırılmış bir sorgu olabilir, örn. sayım)."

    prompt = (
        "Sen bir doğrulama uzmanısın. Aşağıda bir ASİSTAN CEVABI ve bu cevabın dayandığı "
        "KAYNAK METİNLER var. Cevaptaki her önemli iddiayı kaynak metinlerle karşılaştır.\n\n"
        "1) Cevapta kaynaklarda OLMAYAN veya kaynaklarla ÇELİŞEN bir bilgi var mı? Varsa açıkça belirt.\n"
        "2) Cevap genel olarak kaynaklara sadık mı?\n\n"
        f"KAYNAK METİNLER:\n{baglam[:30000]}\n\n"
        f"ASİSTAN CEVABI:\n{cevap}\n\n"
        "Değerlendirmen (kısa ve net):"
    )
    return await _guvenli_llm_cagrisi(llm, prompt)

async def cache_ile_calistir(anahtar: str, hesaplama_fn) -> str:
    """
    Genel amaçlı cache yardımcı fonksiyonu. Herhangi bir "varlık-bazlı, değişmez"
    hesaplamayı (özet, çeviri, analiz vb.) pgvector'da saklar.

    anahtar: benzersiz, deterministik bir anahtar (örn. "ozet:v1:{link}")
    hesaplama_fn: cache'de yoksa çalıştırılacak, parametre almayan async fonksiyon
    """
    mevcut = pgvector_sorgula(
        "SELECT deger FROM genel_cache WHERE anahtar = %s", (anahtar,)
    )
    if mevcut:
        print(f"[CACHE HIT] {anahtar}")
        return mevcut[0][0]

    print(f"[CACHE MISS] {anahtar} - hesaplanıyor")
    sonuc = await hesaplama_fn()

    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO genel_cache (anahtar, deger) VALUES (%s, %s) "
        "ON CONFLICT (anahtar) DO NOTHING",
        (anahtar, sonuc),
    )
    conn.commit()
    cur.close()
    conn.close()

    return sonuc


async def _guvenli_llm_cagrisi(llm, prompt: str) -> str:
    async with GEMINI_ESZAMANLI_LIMIT:
        yanit = await llm.acomplete(prompt)
        await asyncio.sleep(1.5)  # kota aşımını önlemek için nefes payı
        return str(yanit).strip()

def pgvector_sorgula(sql: str, params: tuple) -> list:
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(sql, params)
    sonuclar = cur.fetchall()
    cur.close()
    conn.close()
    return sonuclar


def makale_ara(sorgu: str, domain: str = None, source: str = None) -> list[dict]:
    """
    Kullanıcı bir KONU sorduğunda kullanılır ("X hakkında ne var", "Y ile ilgili haber var mı").
    Tarih veya sayı bazlı listeleme için DEĞİL, konu bazlı arama için kullanılır.

    C1: Artık HYBRID (dense + sparse/BM25, RRF ile birleştirilmiş). B4-4'te
    ölçüldü: dense-only, özel isim/nadir terim içeren sorularda (engineering
    domain) recall@5 ~0.067'ye düşüyordu - embedding "genel tema" yakalıyor
    ama "OpenCodeReview", "N2NMatcher" gibi tam terimleri ayırt edemiyordu.
    BM25/tsvector bu terimleri KESİN eşleştirir, RRF ikisini birleştirir.

    sorgu: aranacak konu/soru (Türkçe veya İngilizce olabilir)
    domain: opsiyonel, belirli bir alana filtrelemek için (örn. "ai_tech")
    source: opsiyonel, belirli bir kaynağa filtrelemek için (örn. "techcrunch", "arstechnica")
    """
    from main import index
    from llama_index.core.vector_stores.types import (
        MetadataFilters, MetadataFilter, FilterOperator, FilterCondition,
    )

    # D1: kullanıcının seçtiği domain, agent'ın verdiği domain parametresinin
    # ÜSTÜNE yazılır - agent'ın kararına güvenilmez, kod seviyesinde zorlanır.
    _zorlanan_domain = _aktif_domain.get()
    if _zorlanan_domain:
        domain = _zorlanan_domain

    filtreler = [
        # GÜVENLİK: kişisel belgeler makale_ara'ya (genel arama) HİÇBİR ZAMAN
        # girmez - domain seçili olsun olmasın koşulsuz uygulanır. D1'deki
        # "filtreleme LLM'e bırakılmaz, kod seviyesinde zorlanır" ilkesiyle
        # aynı - burada "kullanıcı" boyutunda uygulanıyor.
        MetadataFilter(key="domain", value=KISISEL_BELGE_DOMAIN_ISARETI, operator=FilterOperator.NE),
    ]
    if domain:
        filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.EQ))
    if source:
        filtreler.append(MetadataFilter(key="source", value=source, operator=FilterOperator.CONTAINS))

    metadata_filters = MetadataFilters(filters=filtreler, condition=FilterCondition.AND)

    TOP_K = 8
    RRF_ADAY_SAYISI = 20
    # DÜZELTME: sparse-only (dense'in top-20'sinde hiç yer almayan, sadece
    # BM25'in bulduğu) node'lar için minimum rerank skoru. Kalibre edilmemiş,
    # geçici güvenli bir başlangıç değeri - ileride golden set ile ölçülüp
    # ayarlanabilir.
    RERANK_ESIK = 0.3

    # C1 kalibrasyonu: hibrit HER domain'de iyileşme getirmiyor. engineering'de
    # (yoğun teknik terminoloji) recall@5'i ~5 kat artırdı; ai_tech'te (kısa/
    # yoğun-tekrarlı haber korpusu) RRF'nin beraberlik davranışı dense'in net
    # sıralamasını bulandırıp mrr'yi düşürdü. Karar artık domains.yml'deki
    # hibrit_kullan bayrağından okunuyor - domain verilmemişse (agent domain
    # seçmediyse, karma/filtresiz arama) GÜVENLİ tarafa (dense-only) düşülür,
    # çünkü karma korpusta hangi domain'in hibrit'ten fayda göreceği belirsiz.
    hibrit_uygula = domain_hibrit_ayarini_getir(domain) if domain else False

    retriever = index.as_retriever(similarity_top_k=RRF_ADAY_SAYISI, filters=metadata_filters)
    dense_nodes = retriever.retrieve(sorgu)
    dense_node_id_sirali = [n.node_id for n in dense_nodes]
    dense_node_haritasi = {n.node_id: n for n in dense_nodes}

    if not hibrit_uygula:
        # --- Dense-only yol (ai_tech, ya da domain belirsiz) ---
        rrf_skorlari = None
        rrf_sirali_id_ler = dense_node_id_sirali[:RRF_ADAY_SAYISI]
        ek_node_verileri = {}
        sparse_node_id_sirali = []
    else:
        # --- Hibrit yol (engineering) ---
        sparse_node_id_sirali = _sparse_ara(sorgu, top_k=RRF_ADAY_SAYISI, domain=domain, source=source)

        if not dense_node_id_sirali and not sparse_node_id_sirali:
            print(f"[MAKALE_ARA] sorgu={sorgu[:40]!r} | filtre_domain={domain} filtre_source={source} | "
              f"dense=0 sparse=0 | hiç sonuç yok")
            return []

        rrf_skorlari = _rrf_birlestir(dense_node_id_sirali, sparse_node_id_sirali)
        rrf_sirali_id_ler = sorted(rrf_skorlari, key=lambda nid: rrf_skorlari[nid], reverse=True)

        eksik_node_idler = [nid for nid in rrf_sirali_id_ler if nid not in dense_node_haritasi]
        ek_node_verileri = {}
        if eksik_node_idler:
            satirlar = pgvector_sorgula(
                "SELECT node_id, text, metadata_ FROM data_article_embeddings WHERE node_id = ANY(%s)",
                (eksik_node_idler,),
            )
            for node_id, text, metadata in satirlar:
                ek_node_verileri[node_id] = {"text": text, "metadata": metadata}

    if not dense_node_id_sirali and not sparse_node_id_sirali:
        print(f"[MAKALE_ARA] sorgu={sorgu[:40]!r} | filtre_domain={domain} filtre_source={source} | "
              f"dense=0 sparse=0 | hiç sonuç yok")
        return []

    # --- C2: Rerank (opsiyonel, domain bazlı) ---
    # C1'in bulduğu adayları (rrf_sirali_id_ler, henüz TOP_K'ya kırpılmamış)
    # cross-encoder ile yeniden sıralıyoruz. Bunu TOP_K'ya kırpmadan ÖNCE
    # yapıyoruz ki rerank'ın gerçek işi görünsün - adaylar arasında, dense/RRF
    # sıralamasının kaçırdığı bir "daha iyi" chunk'ı öne çıkarabilsin.
    rerank_uygula = domain_rerank_ayarini_getir(domain) if domain else False
    if rerank_uygula:
        aday_listesi = []
        for node_id in rrf_sirali_id_ler:
            if node_id in dense_node_haritasi:
                n = dense_node_haritasi[node_id]
                aday_listesi.append({"node_id": node_id, "text": n.text})
            elif node_id in ek_node_verileri:
                aday_listesi.append({"node_id": node_id, "text": ek_node_verileri[node_id]["text"]})
        siralanmis = _rerank_ile_sirala(sorgu, aday_listesi)
        rrf_sirali_id_ler = [a["node_id"] for a in siralanmis]

        # DÜZELTME: sparse-only node'ların rerank_skoru'nu ek_node_verileri'ne
        # geri yazıyoruz - aşağıdaki nihai döngüde eşik kontrolü için lazım.
        for a in siralanmis:
            if a["node_id"] in ek_node_verileri:
                ek_node_verileri[a["node_id"]]["rerank_skoru"] = a["rerank_skoru"]

    _esik_cache = {}
    sonuclar = []
    elenen = 0

    for node_id in rrf_sirali_id_ler[:TOP_K]:
        if node_id in dense_node_haritasi:
            node = dense_node_haritasi[node_id]
            meta = node.metadata
            node_domain = meta.get("domain") or domain
            if node_domain not in _esik_cache:
                _esik_cache[node_domain] = domain_esigini_getir(node_domain)
            esik = _esik_cache[node_domain]

            if node.score is None or node.score < esik:
                elenen += 1
                continue

            # E3: geri çekilmiş makale - kod seviyesinde zorlama, LLM'e hiç
            # gösterilmiyor. D1'deki "filtreleme kararı asla agent'a bırakılmaz"
            # ilkesiyle aynı desen.
            extra_verisi = _extra_ayristir(meta)
            if extra_verisi.get("geri_cekildi_mi") is True:
                elenen += 1
                continue

            kanit_notu = ""
            study_type = extra_verisi.get("study_type")
            if study_type and study_type != "bilinmiyor":
                kanit_notu = f"[Kanıt türü: {study_type}] "

            sonuclar.append({
                "title": meta.get("title"),
                "link": meta.get("link"),
                "published_at": meta.get("published_at"),
                "domain": meta.get("domain"),
                "source": meta.get("source"),
                "icerik_ozeti": kanit_notu + node.text[:1500],
            })
        else:
            veri = ek_node_verileri.get(node_id)
            if not veri:
                continue
            if rerank_uygula:
                rerank_skoru = veri.get("rerank_skoru")
                if rerank_skoru is None or rerank_skoru < RERANK_ESIK:
                    elenen += 1
                    continue
            else:
                elenen += 1
                continue

            meta = veri["metadata"] or {}

            # E3: aynı geri çekilme kontrolü, sparse-only yol için de.
            extra_verisi = _extra_ayristir(meta)
            if extra_verisi.get("geri_cekildi_mi") is True:
                elenen += 1
                continue

            kanit_notu = ""
            study_type = extra_verisi.get("study_type")
            if study_type and study_type != "bilinmiyor":
                kanit_notu = f"[Kanıt türü: {study_type}] "

            sonuclar.append({
                "title": meta.get("title"),
                "link": meta.get("link"),
                "published_at": meta.get("published_at"),
                "domain": meta.get("domain"),
                "source": meta.get("source"),
                "icerik_ozeti": kanit_notu + veri["text"][:1500],
            })

    rrf_toplam = len(rrf_skorlari) if rrf_skorlari is not None else len(dense_node_id_sirali)
    print(f"[MAKALE_ARA] sorgu={sorgu[:40]!r} | filtre_domain={domain} | "
          f"hibrit={hibrit_uygula} rerank={rerank_uygula} | "
          f"dense={len(dense_node_id_sirali)} sparse={len(sparse_node_id_sirali)} "
          f"rrf_toplam={rrf_toplam} geçen={len(sonuclar)} elenen={elenen} | "
          f"eşikler={_esik_cache}")
    return sonuclar


def makaleleri_listele(
    n: int = None,
    tarih_baslangic: str = None,
    tarih_bitis: str = None,
    domain: str = None,
    source: str = None,
) -> list[dict]:
    """
    Makaleleri kronolojik olarak listeler. "Son N makale", belirli tarih/tarih aralığı,
    veya belirli kaynak/domain filtresi için kullanılır. Konu bazlı arama için DEĞİL.

    GÜVENLİK SINIRI: n, tarih_baslangic ve tarih_bitis'in HİÇBİRİ verilmezse
    (agent belirsiz bir "son gelişmeler" tarzı soru için bu tool'u yanlışlıkla
    seçerse), sorgu tüm korpusu döndürebilir - bu hem token israfı hem de LLM'e
    alakasız bağlam yığar (canlıda gözlemlendi: "Anthropic'in son gelişmeleri
    neler" sorusunda 173 makale, ~115K token). Bu durumda n=20'ye zorlanır.
    """
    _zorlanan_domain = _aktif_domain.get()
    if _zorlanan_domain:
        domain = _zorlanan_domain

    if n is None and tarih_baslangic is None and tarih_bitis is None:
        n = 20

    sql = """
        SELECT DISTINCT ON (metadata_->>'link')
            metadata_->>'title', metadata_->>'link', metadata_->>'published_at',
            metadata_->>'domain', metadata_->>'source', text
        FROM data_article_embeddings
        WHERE 1=1
    """
    params = []

    if tarih_baslangic:
        sql += " AND (metadata_->>'published_at')::date >= %s"
        params.append(tarih_baslangic)
    if tarih_bitis:
        sql += " AND (metadata_->>'published_at')::date <= %s"
        params.append(tarih_bitis)
    if domain:
        sql += " AND metadata_->>'domain' ILIKE %s"
        params.append(domain)
    if source:
        sql += " AND metadata_->>'source' ILIKE %s"
        params.append(f"%{source}%")

    sql += " ORDER BY metadata_->>'link', metadata_->>'published_at' DESC"

    satirlar = pgvector_sorgula(sql, tuple(params))
    satirlar.sort(key=lambda r: r[2] or "", reverse=True)

    if n:
        satirlar = satirlar[:n]

    print(f"[MAKALELERİ_LİSTELE] filtre_domain={domain} filtre_source={source} n={n} sonuc_sayisi={len(satirlar)}")

    return [
        {
            "title": t, "link": l, "published_at": p,
            "domain": d, "source": s, "icerik": metin,
        }
        for t, l, p, d, s, metin in satirlar
    ]


def makale_sayisi(
    tarih_baslangic: str = None,
    tarih_bitis: str = None,
    domain: str = None,
    source: str = None,
    konu: str = None,
) -> int:
    """
    Belirtilen kriterlere uyan makale SAYISINI döndürür (liste değil, tek bir sayı).
    Kullanıcı "kaç makale", "kaç tane haber" gibi sayım soruları sorduğunda kullanılır.
    """

    _zorlanan_domain = _aktif_domain.get()
    if _zorlanan_domain:
        domain = _zorlanan_domain

    sql = """
        SELECT COUNT(DISTINCT metadata_->>'link')
        FROM data_article_embeddings
        WHERE 1=1
    """
    params = []

    if tarih_baslangic:
        sql += " AND (metadata_->>'published_at')::date >= %s"
        params.append(tarih_baslangic)
    if tarih_bitis:
        sql += " AND (metadata_->>'published_at')::date <= %s"
        params.append(tarih_bitis)
    if domain:
        sql += " AND metadata_->>'domain' ILIKE %s"
        params.append(domain)
    if source:
        sql += " AND metadata_->>'source' ILIKE %s"
        params.append(f"%{source}%")
    if konu:
        sql += " AND metadata_->>'title' ILIKE %s"
        params.append(f"%{konu}%")

    sonuc = pgvector_sorgula(sql, tuple(params))
    return sonuc[0][0] if sonuc else 0


def makale_chunklarini_getir(link: str) -> list[str]:
    """
    Bir makalenin TÜM chunk'larını, doğru sırada (chunk_index'e göre) döndürür.
    Doğrudan agent tarafından çağrılan bir tool DEĞİL - makaleleri_ozetle
    fonksiyonu tarafından kullanılan bir yardımcı fonksiyon.
    """
    sql = """
        SELECT text, metadata_->>'chunk_index', id
        FROM data_article_embeddings
        WHERE metadata_->>'link' = %s
    """
    satirlar = pgvector_sorgula(sql, (link,))

    def sira_anahtari(satir):
        _, chunk_index, id_ = satir
        if chunk_index is not None:
            return (0, int(chunk_index))
        return (1, id_)

    satirlar.sort(key=sira_anahtari)
    return [text for text, _, _ in satirlar]


async def _chunk_ozetle(llm, chunk_metni: str, sira: int, toplam: int) -> str:
    konum = "giriş" if sira == 0 else ("sonuç" if sira == toplam - 1 else "gelişme")
    prompt = (
        f"Bu bir makalenin {konum} bölümü ({sira + 1}/{toplam}. parça). "
        "SADECE bu parçadaki bilgileri 2-3 cümlede özetle:\n\n"
        f"{chunk_metni}"
    )
    return await _guvenli_llm_cagrisi(llm, prompt)



async def _makale_ozetle(llm, title: str, link: str) -> dict:
    async def hesapla():
        chunklar = makale_chunklarini_getir(link)
        if not chunklar:
            return "İçerik bulunamadı."

        toplam = len(chunklar)
        print(f"[ÖZETLEME] '{title[:50]}...' -> {toplam} chunk işleniyor")
        gorevler = [_chunk_ozetle(llm, c, i, toplam) for i, c in enumerate(chunklar)]
        parca_ozetleri = await asyncio.gather(*gorevler)

        if toplam == 1:
            return parca_ozetleri[0]

        birlesik = "\n".join(f"({i+1}) {o}" for i, o in enumerate(parca_ozetleri))
        reduce_prompt = (
            f"'{title}' başlıklı makalenin parça parça özetleri aşağıda, sırasıyla "
            f"giriş-gelişme-sonuç şeklinde. Bunları TEK, akıcı bir paragrafta birleştir:\n\n"
            f"{birlesik}"
        )
        return await _guvenli_llm_cagrisi(llm, reduce_prompt)

    ozet = await cache_ile_calistir(f"ozet:{OZET_VERSIYON}:{link}", hesapla)
    return {"title": title, "link": link, "ozet": ozet}

async def _hafif_makale_ozetle(llm, title: str, icerik_ilk_chunk: str) -> dict:
    prompt = f"Şu makaleyi 2-3 cümlede özetle:\n\n{title}\n{icerik_ilk_chunk}"
    ozet = await _guvenli_llm_cagrisi(llm, prompt)
    return {"title": title, "ozet": ozet}

async def makaleleri_ozetle_async(
    n: int = None,
    tarih_baslangic: str = None,
    tarih_bitis: str = None,
    domain: str = None,
    source: str = None,
) -> dict:
    from main import Settings

    makaleler = makaleleri_listele(n, tarih_baslangic, tarih_bitis, domain, source)

    if not makaleler:
        return {"ozet": "Özetlenecek makale bulunamadı.", "kaynaklar": []}

    if len(makaleler) <= 20:
        print(f"[ÖZETLEME] {len(makaleler)} makale TAM GÜÇ modunda (hiyerarşik, tüm chunk'lar)")
        gorevler = [_makale_ozetle(Settings.llm, m["title"], m["link"]) for m in makaleler]
    else:
        print(f"[ÖZETLEME] {len(makaleler)} makale HAFİF modda (sadece ilk chunk)")
        gorevler = [_hafif_makale_ozetle(Settings.llm, m["title"], m["icerik"]) for m in makaleler]

    makale_ozetleri = await asyncio.gather(*gorevler)

    # Nihai "birleştirme" LLM çağrısı KALDIRILDI - artık deterministik, Python'da formatlanıyor
    ozet_metni = "\n\n".join(
        f"**{mo['title']}**\n{mo['ozet']}" for mo in makale_ozetleri
    )

    return {
        "ozet": ozet_metni,
        "kaynaklar": [
            {"title": m["title"], "link": m["link"]} for m in makaleler
        ],
    }

async def belirli_makaleleri_ozetle_async(linkler: list[str]) -> dict:
    """
    Konuşma geçmişinde daha önce bahsedilmiş, KULLANICININ VERDİĞİ TAM LİNKLERİ
    özetler. Yeni bir listeleme/arama yapmaz - sadece verilen linkleri işler.
    """
    from main import Settings

    if not linkler:
        return {"ozet": "Özetlenecek makale linki belirtilmedi.", "kaynaklar": []}

    bulunanlar = []
    for link in linkler:
        satirlar = pgvector_sorgula(
            "SELECT DISTINCT metadata_->>'title' FROM data_article_embeddings WHERE metadata_->>'link' = %s LIMIT 1",
            (link,),
        )
        if satirlar and satirlar[0][0]:
            bulunanlar.append({"title": satirlar[0][0], "link": link})

    if not bulunanlar:
        return {"ozet": "Belirtilen linklere ait makale veritabanında bulunamadı.", "kaynaklar": []}

    gorevler = [_makale_ozetle(Settings.llm, m["title"], m["link"]) for m in bulunanlar[:20]]
    makale_ozetleri = await asyncio.gather(*gorevler)

    ozet_metni = "\n\n".join(f"**{mo['title']}**\n{mo['ozet']}" for mo in makale_ozetleri)

    return {
        "ozet": ozet_metni,
        "kaynaklar": [{"title": m["title"], "link": m["link"]} for m in bulunanlar],
    }


def gunluk_kullanim_son_7_gun() -> list[dict]:
    satirlar = pgvector_sorgula(
        "SELECT tarih, istek_sayisi FROM gunluk_kullanim ORDER BY tarih DESC LIMIT 7", ()
    )
    return [{"tarih": str(t), "istek_sayisi": i} for t, i in satirlar]


def cache_istatistikleri() -> dict:
    satirlar = pgvector_sorgula(
        "SELECT COUNT(*), MIN(created_at), MAX(created_at) FROM genel_cache", ()
    )
    sayi, en_eski, en_yeni = satirlar[0]
    return {
        "toplam_kayit": sayi or 0,
        "en_eski": str(en_eski) if en_eski else None,
        "en_yeni": str(en_yeni) if en_yeni else None,
    }

import re

def _tsquery_or_olustur(sorgu: str) -> str | None:
    """
    C1 canlı testinde bulundu: plainto_tsquery TÜM kelimeleri AND ile
    birleştirir. Sistem Türkçe sorgu + İngilizce korpus (to_tsvector('english',
    ...)) kombinasyonu kullanıyor - sorgudaki HERHANGİ bir Türkçe kelime
    ("davranış", "yöntem") korpusta hiç geçmediği için AND koşulu SESSİZCE
    sıfır sonuç döndürüyordu (canlıda doğrulandı: "OpenCodeReview deterministik
    davranış yö..." sorgusunda sparse=0, oysa "opencodereview" tek başına
    kesin eşleşirdi).

    Çözüm: kelimeleri OR (|) ile birleştiriyoruz. Sadece gerçekten eşleşen
    kelimeler (teknik terim, İngilizce) katkı sağlıyor; eşleşmeyen Türkçe
    kelimeler sorguyu bozmadan sessizce yok sayılıyor. ts_rank_cd zaten daha
    fazla kelime eşleşen dokümanı daha yüksek puanlıyor, OR'a geçmek ayrım
    gücünü kaybettirmiyor.

    \\w+ ile YALNIZCA alfanümerik kelimeler çıkarılıyor - tsquery özel
    operatör karakterleri (&, |, !, (, ), :, *) kullanıcı girdisinden asla
    sızmaz, syntax hatası riski yok.
    """
    kelimeler = re.findall(r"\w+", sorgu, flags=re.UNICODE)
    if not kelimeler:
        return None
    return " | ".join(kelimeler)

_reranker = None


def _reranker_yukle():
    """
    C2: bge-reranker-v2-m3'ü İLK kullanımda yükler (lazy), sonra bellekte
    tutar - tıpkı Settings.embed_model gibi tekrar tekrar yüklenmesin diye.
    Modül import edilir edilmez yüklenmiyor: pytest gibi context'lerde
    tools.py import edilince gereksiz 1.1GB model yüklenmesin.
    """
    global _reranker
    if _reranker is None:
        from sentence_transformers import CrossEncoder
        print("[RERANKER] bge-reranker-v2-m3 yükleniyor...")
        _reranker = CrossEncoder("BAAI/bge-reranker-v2-m3", max_length=512)
        print("[RERANKER] Yüklendi.")
    return _reranker


def _rerank_ile_sirala(sorgu: str, adaylar: list[dict]) -> list[dict]:
    """
    C2: adaylar listesini ([{'node_id':..., 'text':...}, ...]) cross-encoder
    skoruna göre yeniden sıralar. compute_score, (soru, metin) çiftleri alır,
    normalize=True ile 0-1 aralığında sigmoid skoru döner - RRF/cosine
    skorlarıyla KARIŞTIRILMAZ, sadece bu fonksiyonun kendi içinde sıralamak
    için kullanılır.

    max_length=512 (token): chunk metni bundan uzunsa CrossEncoder kendi
    içinde kırpar - B4'te full_paper chunk_size=1024 idi, bu üstünde bir
    miktar bilgi kaybı olabilir ama reranking için genelde ilk birkaç
    cümle yeterli sinyal verir (literatürdeki genel gözlem).
    """
    if not adaylar:
        return adaylar
    reranker = _reranker_yukle()
    ciftler = [[sorgu, a["text"][:2000]] for a in adaylar]
    skorlar = reranker.predict(ciftler)
    for aday, skor in zip(adaylar, skorlar):
        aday["rerank_skoru"] = float(skor)
    return sorted(adaylar, key=lambda a: a["rerank_skoru"], reverse=True)


def _extra_ayristir(meta: dict) -> dict:
    """
    Node metadata'sındaki 'extra' JSON string'ini güvenle sözlüğe çevirir -
    RSS/arXiv kaynaklı satırlarda extra farklı alanlar taşıyabilir ya da hiç
    yoktur, bozuk/eksik veri sessizce boş sözlük döner, hata fırlatmaz.
    """
    import json as json_lib
    ham = meta.get("extra")
    if not ham:
        return {}
    try:
        return json_lib.loads(ham)
    except (json_lib.JSONDecodeError, TypeError):
        return {}

def _sparse_ara(sorgu: str, top_k: int, domain: str = None, source: str = None) -> list:
    """
    C1: BM25 tabanlı (tsvector) arama. Dense (embedding) aramanın kaçırdığı
    özel isim/nadir terim eşleşmelerini yakalamak için var.
    """
    tsquery_str = _tsquery_or_olustur(sorgu)
    if not tsquery_str:
        return []

    sql = """
        SELECT id, node_id, ts_rank_cd(text_search, to_tsquery('english', %s)) AS skor
        FROM data_article_embeddings
        WHERE text_search @@ to_tsquery('english', %s)
    """
    params = [tsquery_str, tsquery_str]

    if domain:
        sql += " AND metadata_->>'domain' = %s"
        params.append(domain)
    if source:
        sql += " AND metadata_->>'source' ILIKE %s"
        params.append(f"%{source}%")

    sql += " ORDER BY skor DESC LIMIT %s"
    params.append(top_k)

    satirlar = pgvector_sorgula(sql, tuple(params))
    # RRF birleştirmesi node_id (UUID string) üzerinden yapılacak - dense
    # tarafın (LlamaIndex retriever) NodeWithScore.node_id ile aynı anahtar
    # uzayında olması gerekiyor. bigint id sadece SQL sorgusu içinde ara
    # değer, dışarıya sızmıyor.
    return [node_id for _, node_id, _ in satirlar]


def _rrf_birlestir(
    dense_id_sirali: list,
    sparse_id_sirali: list,
    k: int = 60,
) -> dict:
    """
    C1: Reciprocal Rank Fusion. İki ayrı SIRALI id listesini (dense'in
    node.id'leri, sparse'ın id'leri) tek bir RRF skoruna indirger.

    k=60: araştırma literatüründe standartlaşmış sabit (RRF orijinal makalesi,
    ayrıca roadmap C1'de zaten bu değer planlanmıştı). Skorları DEĞİL,
    SIRALARI kullanıyoruz - dense'in cosine skoru (0-1) ile sparse'ın
    ts_rank_cd skoru (farklı, sınırsız ölçek) doğrudan toplanamaz.

    Dönüş: {id: rrf_skoru} - id bazında toplam RRF puanı, DESC sıralı değil
    (çağıran taraf sort eder).
    """
    rrf_skorlari: dict = {}

    for sira, item_id in enumerate(dense_id_sirali, start=1):
        rrf_skorlari[item_id] = rrf_skorlari.get(item_id, 0.0) + 1.0 / (k + sira)

    for sira, item_id in enumerate(sparse_id_sirali, start=1):
        rrf_skorlari[item_id] = rrf_skorlari.get(item_id, 0.0) + 1.0 / (k + sira)

    return rrf_skorlari



import io

PDF_MAX_BOYUT_MB = 20
PDF_MAX_SAYFA = 200


def belge_metin_cikar(pdf_bytes: bytes) -> str:
    """
    F1: pdfplumber ile PDF'ten düz metin çıkarır - 03_arxiv_pdf_parse.py'deki
    ile AYNI kütüphane/yaklaşım (x_tolerance=1, LaTeX/PDF üretimi metinlerde
    kelime yapışmasını önlüyor). Boyut/sayfa sınırı burada, gerçek parse
    işleminden ÖNCE kontrol edilir - kötü niyetli/aşırı büyük dosyalar
    işlenmeden reddedilir.
    """
    import pdfplumber

    boyut_mb = len(pdf_bytes) / (1024 * 1024)
    if boyut_mb > PDF_MAX_BOYUT_MB:
        raise ValueError(f"Dosya çok büyük ({boyut_mb:.1f}MB). Sınır: {PDF_MAX_BOYUT_MB}MB.")

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        if len(pdf.pages) > PDF_MAX_SAYFA:
            raise ValueError(f"Dosya çok uzun ({len(pdf.pages)} sayfa). Sınır: {PDF_MAX_SAYFA} sayfa.")
        sayfalar = [sayfa.extract_text(x_tolerance=1) or "" for sayfa in pdf.pages]

    tam_metin = "\n".join(sayfalar).strip().replace("\x00", "")
    if not tam_metin:
        raise ValueError("PDF'ten metin çıkarılamadı (taranmış görüntü/boş dosya olabilir).")
    return tam_metin


def belge_kaydet(kullanici_id: str, conversation_id: str | None, dosya_adi: str, tam_metin: str) -> str:
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO yuklenen_belgeler (kullanici_id, conversation_id, dosya_adi, tam_metin) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (kullanici_id, conversation_id, dosya_adi, tam_metin),
    )
    yeni_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(yeni_id)


def belge_getir(belge_id: str, kullanici_id: str) -> dict | None:
    """Sahiplik kontrolü SQL seviyesinde - sohbet_mesajlarini_getir ile AYNI desen."""
    satirlar = pgvector_sorgula(
        "SELECT dosya_adi, tam_metin, konu_analizi, embed_edildi_mi "
        "FROM yuklenen_belgeler WHERE id = %s AND kullanici_id = %s",
        (belge_id, kullanici_id),
    )
    if not satirlar:
        return None
    dosya_adi, tam_metin, konu_analizi, embed_edildi_mi = satirlar[0]
    return {
        "dosya_adi": dosya_adi, "tam_metin": tam_metin,
        "konu_analizi": konu_analizi, "embed_edildi_mi": embed_edildi_mi,
    }


KONU_ANALIZI_PROMPT = """Aşağıda bir kullanıcının yüklediği belgenin metni var. Bu belgeyi analiz et.

GÖREV:
1. Belgenin ne tür bir belge olduğunu belirle (akademik makale/tez, dava dosyası, rapor, vb.)
2. Belgenin ele aldığı 3-6 ana konuyu/iddiayı/soruyu çıkar - her biri, ilgili literatür/emsal
   aramasında kullanılabilecek KISA, ARAMA SORGUSU gibi bir ifade olsun (tam cümle değil,
   spesifik terim/kavram içersin).
3. Belgenin kısa (2-3 cümle) bir özetini çıkar.

SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:
{{"belge_turu": "...", "ozet": "...", "alt_konular": ["...", "...", ...]}}

BELGE METNİ (ilk kısım):
{metin}"""


async def belge_konu_analizi_yap(tam_metin: str, llm) -> dict:
    """
    F1: Senaryo B'nin (literatür/emsal karşılaştırma) arama sorgularını
    besleyecek yapılandırılmış analiz. Metnin tamamı değil ilk ~8000 karakteri
    veriliyor - çoğu akademik/hukuki belgede konu/amaç/iddia girişte netleşir,
    tamamını göndermek hem token maliyetini hem gecikmeyi gereksiz artırır.
    """
    import json as json_lib
    prompt = KONU_ANALIZI_PROMPT.format(metin=tam_metin[:8000])
    yanit = await _guvenli_llm_cagrisi(llm, prompt)
    temiz = yanit.strip().replace("```json", "").replace("```", "").strip()
    try:
        return json_lib.loads(temiz)
    except json_lib.JSONDecodeError:
        return {"belge_turu": "bilinmiyor", "ozet": "", "alt_konular": []}


def belge_konu_analizini_guncelle(belge_id: str, konu_analizi: dict):
    import json as json_lib
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "UPDATE yuklenen_belgeler SET konu_analizi = %s WHERE id = %s",
        (json_lib.dumps(konu_analizi), belge_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def belge_embed_edildi_isaretle(belge_id: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("UPDATE yuklenen_belgeler SET embed_edildi_mi = TRUE WHERE id = %s", (belge_id,))
    conn.commit()
    cur.close()
    conn.close()

KARSILASTIRMA_PROMPT = """Aşağıda kullanıcının yüklediği bir belgeden alıntı ve, belgenin
"{tetikleyen_konu}" konusuyla eşleştiği için bulunmuş bir kaynağın (makale/karar) metni var.
Bu kaynağın kullanıcının belgesiyle NASIL ilişkili olduğunu değerlendir.

GÖREV: Şunlardan hangisi olduğuna karar ver ve açıkla:
- "destekliyor": Kaynak, kullanıcının belgesindeki bir iddiayı/yaklaşımı destekliyor veya güçlendiriyor
- "celisiyor": Kaynak, kullanıcının belgesiyle çelişen veya farklı bir sonuca varan bir bulgu içeriyor
- "ilgili_ek_bilgi": Kaynak doğrudan destekleme/çelişme değil ama konuya dair faydalı ek bağlam sunuyor
- "alakasiz": Kaynak, ilk bakışta ilgili görünse de gerçekte kullanıcının belgesiyle anlamlı bir bağlantısı yok

GEREKÇE KURALI (ÖNEMLİ): Gerekçende kaynağın SOMUT bir bulgusuna, yöntemine, sayısal
sonucuna veya spesifik bir tekniğine değin - kendi cümlelerinle özetle, aynen kopyalama.
"Bağlam sunuyor", "ilgili bir perspektif sağlıyor", "teorik bir çerçeve oluşturuyor" gibi
GENEL/SOYUT ifadelerden KAÇIN - kullanıcı gerekçeyi okuyunca kaynağın içeriğine dair somut
bir fikir edinebilmeli, sadece "alakalı" olduğunu değil.

SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:
{{"iliski": "...", "gerekce": "..."}}

KULLANICININ BELGESİNDEN ALINTI:
{belge_ozet}

BU KAYNAK "{tetikleyen_konu}" ARAMASIYLA BULUNDU. DEĞERLENDİRİLECEK KAYNAK:
Başlık: {kaynak_baslik}
İçerik: {kaynak_icerik}"""


async def _kaynak_degerlendir(llm, belge_ozet: str, kaynak: dict) -> dict:
    import json as json_lib
    prompt = KARSILASTIRMA_PROMPT.format(
        belge_ozet=belge_ozet[:3000],
        tetikleyen_konu=kaynak.get("_tetikleyen_konu", "genel konu"),
        kaynak_baslik=kaynak.get("title", ""),
        kaynak_icerik=kaynak.get("icerik_ozeti", "")[:2000],
    )
    yanit = await _guvenli_llm_cagrisi(llm, prompt)
    temiz = yanit.strip().replace("```json", "").replace("```", "").strip()
    try:
        degerlendirme = json_lib.loads(temiz)
    except json_lib.JSONDecodeError:
        degerlendirme = {"iliski": "ilgili_ek_bilgi", "gerekce": ""}
    return {**kaynak, **degerlendirme}


async def belgeyi_literatur_ile_karsilastir_async(domain: str = None, source: str = None) -> dict:
    """
    F1/Senaryo B: Sohbette en son yüklenen belgenin alt konularının her biri
    için AYRI ARAMA yapar (cekirdek_kurallar'daki 'çok konulu sorguları ayır'
    ilkesinin belgeden türetilmiş hâli), her bulunan kaynağı belgeyle
    KARŞILAŞTIRMALI olarak değerlendirir - tek bir özet blob değil, her
    kaynak için ayrı gerekçe (Novelty-Aware Agentic Retrieval deseni: her
    kaynağı ayrı birim olarak tut, aralarında/belgeyle akıl yürüt).
    """
    from main import Settings

    conversation_id = _aktif_conversation_id.get()
    if not conversation_id:
        return {"hata": "Aktif sohbet bulunamadı."}

    belge = sohbetin_son_belgesini_getir(conversation_id)
    if not belge:
        return {"hata": "Bu sohbette henüz yüklenmiş bir belge yok."}

    alt_konular = (belge["konu_analizi"] or {}).get("alt_konular", [])
    if not alt_konular:
        return {"hata": "Belgeden aranabilir alt konu çıkarılamadı."}

    belge_ozet = (belge["konu_analizi"] or {}).get("ozet", "") or belge["tam_metin"][:2000]

        # Free tier RPM sınırı (15/dk) çok dar - agent'ın kendi ReAct döngüsü
    # (her tool çağrısı arası da LLM harcıyor) zaten bu kotayı paylaşıyor.
    # alt_konuları en fazla 3'e indiriyoruz (agent'ın 5 ayrı makale_ara
    # çağırması yerine 3), aday sayısını da 6'ya sınırlıyoruz.
    MAX_KONU = 3
    MAX_ADAY = 6

    tum_adaylar = {}
    for konu in alt_konular[:MAX_KONU]:
        sonuclar = makale_ara(konu, domain=domain, source=source)
        for s in sonuclar:
            if s.get("link") and s["link"] not in tum_adaylar:
                s["_tetikleyen_konu"] = konu  # hangi alt konu bu adayı bulduysa - LLM'in odaklanması için
                tum_adaylar[s["link"]] = s

    if not tum_adaylar:
        return {
            "belge_adi": belge["dosya_adi"],
            "degerlendirmeler": [],
            "mesaj": "Belgenin konularıyla eşleşen kaynak bulunamadı.",
        }

    adaylar_siniirli = list(tum_adaylar.values())[:MAX_ADAY]

    # SIRAYLA değerlendiriyoruz (gather DEĞİL) - eşzamanlı patlama yerine
    # her çağrı arası _guvenli_llm_cagrisi'nin zaten koyduğu 1.5sn bekleme
    # payını gerçekten işlevsel kılıyoruz, RPM'i yumuşak dağıtıyoruz.
    degerlendirmeler = []
    for aday in adaylar_siniirli:
        sonuc = await _kaynak_degerlendir(Settings.llm, belge_ozet, aday)
        degerlendirmeler.append(sonuc)

    # alakasiz olanları eleyelim - kullanıcıya gürültü göstermeyelim
    anlamli = [d for d in degerlendirmeler if d.get("iliski") != "alakasiz"]

    return {
        "belge_adi": belge["dosya_adi"],
        "aranan_konular": alt_konular,
        "degerlendirmeler": anlamli,
    }

# F1 güvenlik: kişisel belgeler bu ayırt edici domain değerini taşır -
# makale_ara'nın domain seçili OLSA DA OLMASA DA bunu daima dışlaması için.
# None kullanmıyoruz çünkü "domain=None" zaten "filtre yok" anlamına geliyor,
# ayrı bir sentinel değer gerekiyordu.
KISISEL_BELGE_DOMAIN_ISARETI = "__kisisel__"

def _kisisel_belgeyi_embed_et(belge_id: str, dosya_adi: str, tam_metin: str, kullanici_id: str):
    """
    F1/Senaryo A: Belge ilk kez sorgulandığında (yükleme anında DEĞİL - kullanıcı
    sadece Senaryo B için yükleyip hiç sohbet etmeyebilir, gereksiz embed/RPD
    harcamayalım) chunk'layıp mevcut article_embeddings tablosuna yazar.
    owner_user_id VE kisisel_belge_id metadata'sı - izolasyonun iki katmanı:
    biri "kime ait", diğeri "hangi belgeye ait" (aynı kullanıcının birden
    fazla belgesi karışmasın diye).
    """
    from main import vector_store
    from llama_index.core import Document, VectorStoreIndex, StorageContext
    from llama_index.core.node_parser import SentenceSplitter

    splitter = SentenceSplitter(chunk_size=1024, chunk_overlap=200)
    doc = Document(
        text=tam_metin,
        metadata={
            "title": dosya_adi,
            "link": f"kisisel:{belge_id}",
            "domain": KISISEL_BELGE_DOMAIN_ISARETI,
            "source": "kullanici_yuklemesi",
            "owner_user_id": kullanici_id,
            "kisisel_belge_id": belge_id,
        },
        doc_id=f"kisisel:{belge_id}",
    )
    nodes = splitter.get_nodes_from_documents([doc])
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex(nodes=nodes, storage_context=storage_context)
    belge_embed_edildi_isaretle(belge_id)


async def kisisel_belgede_ara_async(sorgu: str) -> list[dict]:
    """
    F1/Senaryo A: Kullanıcının sohbette EN SON YÜKLEDİĞİ belgenin içeriğinde
    anlam bazlı arama yapar. owner_user_id filtresi _aktif_kullanici_id'den
    ZORLANIR (LLM'in verebileceği hiçbir parametre bunu değiştiremez) -
    makale_ara'daki domain zorlamasıyla BİREBİR aynı güvenlik deseni.

    Dönüş formatı makale_ara ile AYNI (list[dict], link/title/icerik_ozeti) -
    endpoint'lerin mevcut "isinstance(tool_output, list)" işleme mantığı
    ekstra kod gerekmeden bunu da kapsıyor.
    """
    from main import index
    from llama_index.core.vector_stores.types import (
        MetadataFilters, MetadataFilter, FilterOperator, FilterCondition,
    )

    kullanici_id = _aktif_kullanici_id.get()
    conversation_id = _aktif_conversation_id.get()
    if not kullanici_id or not conversation_id:
        return []

    belge = sohbetin_son_belgesini_getir(conversation_id)
    if not belge:
        return []

    if not pgvector_sorgula(
        "SELECT embed_edildi_mi FROM yuklenen_belgeler WHERE id = %s", (belge["belge_id"],)
    )[0][0]:
        _kisisel_belgeyi_embed_et(belge["belge_id"], belge["dosya_adi"], belge["tam_metin"], kullanici_id)

    filtreler = [
        MetadataFilter(key="owner_user_id", value=kullanici_id, operator=FilterOperator.EQ),
        MetadataFilter(key="kisisel_belge_id", value=belge["belge_id"], operator=FilterOperator.EQ),
    ]
    metadata_filters = MetadataFilters(filters=filtreler, condition=FilterCondition.AND)

    retriever = index.as_retriever(similarity_top_k=8, filters=metadata_filters)
    nodes = retriever.retrieve(sorgu)

    return [
        {
            "title": belge["dosya_adi"],
            "link": f"kisisel:{belge['belge_id']}",
            "icerik_ozeti": n.text[:1500],
        }
        for n in nodes
    ]


def brevo_eposta_gonder(alici_email: str, konu: str, html_icerik: str) -> bool:
    """
    Brevo REST API ile e-posta gönderir. Başarısızsa False döner ve loglar -
    e-posta gönderimi kritik bir işlemi bloke etmemeli (örn. kayıt akışı
    Brevo çökse bile devam edebilmeli, kullanıcı sonra "tekrar gönder"
    diyebilir).
    """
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


def eposta_dogrulama_tokeni_olustur(kullanici_id: str) -> str:
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO eposta_dogrulama_token (kullanici_id, son_kullanma) "
        "VALUES (%s, NOW() + INTERVAL '24 hours') RETURNING token",
        (kullanici_id,),
    )
    token = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(token)


def eposta_dogrulama_tokenini_kullan(token: str) -> str | None:
    satirlar = pgvector_sorgula(
        "SELECT kullanici_id, son_kullanma, kullanildi FROM eposta_dogrulama_token WHERE token = %s",
        (token,),
    )
    if not satirlar:
        return None
    kullanici_id, son_kullanma, kullanildi = satirlar[0]

    from datetime import datetime as _datetime
    if kullanildi or _datetime.now() > son_kullanma:
        return None

    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("UPDATE eposta_dogrulama_token SET kullanildi = TRUE WHERE token = %s", (token,))
    cur.execute("UPDATE kullanicilar SET eposta_dogrulandi = TRUE WHERE id = %s", (kullanici_id,))
    conn.commit()
    cur.close()
    conn.close()
    return str(kullanici_id)


def sifre_sifirlama_tokeni_olustur(kullanici_id: str) -> str:
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO sifre_sifirlama_token (kullanici_id, son_kullanma) "
        "VALUES (%s, NOW() + INTERVAL '1 hour') RETURNING token",
        (kullanici_id,),
    )
    token = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(token)


def sifre_sifirlama_tokenini_dogrula(token: str) -> str | None:
    """Sadece kontrol eder, KULLANILDI işaretlemez - şifre değiştirme
    endpoint'i başarılı olunca ayrıca sifre_sifirlama_tokenini_kullan çağrılır."""
    satirlar = pgvector_sorgula(
        "SELECT kullanici_id, son_kullanma, kullanildi FROM sifre_sifirlama_token WHERE token = %s",
        (token,),
    )
    if not satirlar:
        return None
    kullanici_id, son_kullanma, kullanildi = satirlar[0]

    from datetime import datetime as _datetime
    if kullanildi or _datetime.now() > son_kullanma:
        return None
    return str(kullanici_id)


def sifre_sifirlama_tokenini_kullan(token: str):
    conn = psycopg2.connect(**PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("UPDATE sifre_sifirlama_token SET kullanildi = TRUE WHERE token = %s", (token,))
    conn.commit()
    cur.close()
    conn.close()


import base64

def _makale_kaynak_bilgisini_getir(link: str) -> dict | None:
    """Bir makalenin source_type/extra'sını pgvector'daki (embed edilmiş)
    metadata'dan çeker - Databricks'e ayrıca gitmeye gerek yok, zaten yazılmıştı."""
    satirlar = pgvector_sorgula(
        "SELECT DISTINCT metadata_->>'source_type', metadata_->>'extra' "
        "FROM data_article_embeddings WHERE metadata_->>'link' = %s LIMIT 1",
        (link,),
    )
    if not satirlar:
        return None
    import json as json_lib
    source_type, extra_ham = satirlar[0]
    extra = json_lib.loads(extra_ham) if extra_ham else {}
    return {"source_type": source_type, "extra": extra}


def _arxiv_gorselleri_cikar(pdf_url: str) -> list[dict]:
    """
    pdfplumber ile PDF'i indirip her sayfadaki görselleri kırpar. Caption
    (figür başlığı) TAM doğru tespit edilemiyor - MVP olarak o sayfanın
    tüm metnini bağlam olarak veriyoruz (Gemini Vision zaten caption'ı
    kendi bulup ayıklayabilir, tam hassas bounding box'a gerek yok).
    """
    import pdfplumber, io, requests

    response = requests.get(pdf_url, timeout=30)
    response.raise_for_status()

    gorseller = []
    with pdfplumber.open(io.BytesIO(response.content)) as pdf:
        for sayfa_no, sayfa in enumerate(pdf.pages):
            if not sayfa.images:
                continue
            for i, img in enumerate(sayfa.images):
                try:
                    kirpilan = sayfa.crop((img["x0"], img["top"], img["x1"], img["bottom"]))
                    resim = kirpilan.to_image(resolution=300)
                    buf = io.BytesIO()
                    resim.original.save(buf, format="PNG")

                    # DÜZELTME: bağlam metni artık SAYFANIN TAMAMI değil,
                    # görselin HEMEN ALTINDAKİ dar bant (figür başlıkları
                    # genelde görselin altında kısa bir satırda olur - "Fig.
                    # 6: ..." gibi). Aynı sayfadaki her görsel artık FARKLI
                    # bağlam taşıyor, önceki hâlde hepsi aynı sayfa metnini
                    # paylaştığı için embedding eşleştirmesi ayırt edemiyordu.
                    baslik_bandi_alt = min(img["bottom"] + 40, sayfa.height)
                    try:
                        baglam = sayfa.crop((0, img["bottom"], sayfa.width, baslik_bandi_alt)).extract_text() or ""
                    except Exception:
                        baglam = ""
                    if not baglam.strip():
                        # altında bir şey bulunamadıysa (bazı düzenlerde başlık
                        # üstte olur) üst bandı da dene
                        baslik_bandi_ust = max(img["top"] - 40, 0)
                        try:
                            baglam = sayfa.crop((0, baslik_bandi_ust, sayfa.width, img["top"])).extract_text() or ""
                        except Exception:
                            baglam = ""

                    gorseller.append({
                        "index": len(gorseller),
                        "sayfa": sayfa_no + 1,
                        "baglam_metni": baglam[:500] or f"Sayfa {sayfa_no + 1}'deki görsel",
                        "base64": base64.b64encode(buf.getvalue()).decode(),
                        "mime": "image/png",
                    })
                except Exception as e:
                    print(f"  Görsel kırpma hatası (sayfa {sayfa_no+1}, görsel {i}): {e}")
    return gorseller


def _pubmed_gorselleri_cikar(pmcid: str) -> list[dict]:
    """
    Europe PMC'nin fullTextXML'inden <fig> elemanlarını çıkarır. Görsel
    binary'sine erişim NCBI'nin bilinen 'bin' deseniyle deneniyor - bu
    desen CANLI DOĞRULANMADI, ilk kullanımda ayarlama gerekebilir.
    """
    import requests, xml.etree.ElementTree as ET

    HEADERS = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}
    ham = requests.get(
        f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
        headers=HEADERS, timeout=30,
    ).text
    kok = ET.fromstring(ham)

    gorseller = []
    for fig in kok.findall(".//fig"):
        label = fig.findtext("label") or ""
        caption_el = fig.find("caption")
        caption = "".join(caption_el.itertext()).strip() if caption_el is not None else ""
        graphic = fig.find("graphic")
        if graphic is None:
            continue
        href = graphic.get("{http://www.w3.org/1999/xlink}href") or graphic.get("href")
        if not href:
            continue
        if not href.lower().endswith((".jpg", ".png", ".jpeg", ".gif")):
            href_dosya = f"{href}.jpg"
        else:
            href_dosya = href

        gorsel_url = f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/bin/{href_dosya}"
        try:
            resim_yaniti = requests.get(gorsel_url, headers=HEADERS, timeout=20)
            if resim_yaniti.status_code != 200 or not resim_yaniti.content:
                print(f"  [PubMed görsel] Bulunamadı: {gorsel_url}")
                continue
            gorseller.append({
                "index": len(gorseller),
                "baglam_metni": f"{label}: {caption}"[:1000],
                "base64": base64.b64encode(resim_yaniti.content).decode(),
                "mime": "image/jpeg",
            })
        except Exception as e:
            print(f"  [PubMed görsel] Hata ({gorsel_url}): {e}")
    return gorseller


def _en_yakin_kaynagi_bul(kaynaklar: list[dict], ipucu: str) -> dict | None:
    """
    Kaynaklar listesindeki başlıklar arasından ipucuyla en çok örtüşeni bulur.
    Önce basit alt-dize eşleşmesi (hızlı, deterministik - "Cypress" gibi bir
    ipucu başlıkta direkt geçiyorsa anında bulunur), bulunamazsa embedding
    benzerliği (agent farklı kelimelerle parafraz ettiyse yine de eşleşsin).
    """
    ipucu_lower = ipucu.lower()
    for k in kaynaklar:
        if k.get("title") and ipucu_lower in k["title"].lower():
            return k
    for k in kaynaklar:
        baslik = k.get("title") or ""
        if any(kelime in ipucu_lower for kelime in baslik.lower().split() if len(kelime) > 4):
            return k

    if not kaynaklar:
        return None
    from main import Settings
    ipucu_vektor = Settings.embed_model.get_query_embedding(ipucu)
    en_iyi, en_iyi_skor = None, -1
    for k in kaynaklar:
        if not k.get("title"):
            continue
        baslik_vektor = Settings.embed_model.get_text_embedding(k["title"])
        skor = sum(a * b for a, b in zip(ipucu_vektor, baslik_vektor))
        if skor > en_iyi_skor:
            en_iyi_skor, en_iyi = skor, k
    return en_iyi


async def _gorselleri_getir_ve_cachele(link: str, source_type: str, extra: dict) -> list[dict]:
    import json as json_lib
    anahtar = f"gorsel_liste:v1:{link}"

    async def hesapla():
        if source_type == "arxiv_api":
            pdf_url = extra.get("pdf_url")
            if not pdf_url:
                return json_lib.dumps([])
            return json_lib.dumps(_arxiv_gorselleri_cikar(pdf_url))
        elif source_type == "pubmed_api":
            pmcid = extra.get("pmcid")
            if not pmcid:
                return json_lib.dumps([])
            return json_lib.dumps(_pubmed_gorselleri_cikar(pmcid))
        else:
            return json_lib.dumps([])

    sonuc = await cache_ile_calistir(anahtar, hesapla)
    return json_lib.loads(sonuc)


def _en_iyi_gorseli_bul(gorseller: list[dict], sorgu: str) -> dict | None:
    """Sorgu ile her görselin bağlam metni arasında embedding benzerliği -
    figür başlığı en çok örtüşen görsel seçilir."""
    if not gorseller:
        return None
    from main import Settings
    sorgu_vektor = Settings.embed_model.get_query_embedding(sorgu)
    en_iyi, en_iyi_skor = None, -1
    for g in gorseller:
        baglam_vektor = Settings.embed_model.get_text_embedding(g["baglam_metni"] or "görsel")
        skor = sum(a * b for a, b in zip(sorgu_vektor, baglam_vektor))
        if skor > en_iyi_skor:
            en_iyi_skor, en_iyi = skor, g
    return en_iyi


GORSEL_ANALIZ_PROMPT = """Bu görüntüyü incele. Görüntünün makaledeki bağlamı (varsa figür
başlığı) şudur: "{baglam}"

Önce TÜRÜNÜ belirle:
- "tablo": satır/sütun yapılı veri tablosu
- "grafik_diyagram": çizgi/çubuk grafik, akış şeması, mimari diyagram
- "tibbi_gorsel": histoloji/mikroskopi kesiti, radyografi/MR/BT görüntüsü, klinik fotoğraf
- "diger": yukarıdakilere girmeyen herhangi bir görsel

SONRA türüne göre açıklama üret:
- tablo ise: hücre değerlerini BİREBİR markdown tabloya dök, yorum katma.
- grafik_diyagram ise: eksenleri, trendi, ana bulguyu betimle.
- tibbi_gorsel ise: SADECE GÖRÜNÜR özellikleri nötr, tanımlayıcı dille anlat. KESİN TANI
  KOYMA, "bu kanserdir/normaldir" gibi ifadeler KULLANMA - bağlam metninde (figür başlığı)
  açıkça yazan bir tanı/yapı varsa onu aktarabilirsin, ama kendi başına yorum katma.
- diger ise: genel, nötr bir açıklama yap.

SADECE aşağıdaki JSON'u döndür:
{{"tip": "tablo|grafik_diyagram|tibbi_gorsel|diger", "aciklama": "..."}}"""


async def _gorsel_analizini_getir_ve_cachele(link: str, gorsel: dict, llm) -> dict:
    import json as json_lib
    anahtar = f"gorsel_analiz:v1:{link}:{gorsel['index']}"

    async def hesapla():
        from llama_index.core.llms import ChatMessage, TextBlock, ImageBlock

        gorsel_bytes = base64.b64decode(gorsel["base64"])
        prompt = GORSEL_ANALIZ_PROMPT.format(baglam=gorsel["baglam_metni"][:500])

        # DÜZELTME: acomplete()'in image_documents parametresi standart LLM
        # sınıfında (bizim kullandığımız GoogleGenAI) YOK SAYILIYORDU - eski
        # MultiModalLLM sınıflarına (Reka/HuggingFace vb.) özgü bir parametreydi.
        # Görsel girişi artık ChatMessage + ImageBlock ile, achat() üzerinden -
        # bu, modern LlamaIndex'in tüm sağlayıcılarda (OpenAI/Anthropic/Gemini)
        # ortak multimodal giriş yolu.
        mesaj = ChatMessage(
            role="user",
            blocks=[
                TextBlock(text=prompt),
                ImageBlock(image=gorsel_bytes, image_mimetype=gorsel["mime"]),
            ],
        )
        async with GEMINI_ESZAMANLI_LIMIT:
            yanit = await llm.achat([mesaj])

        temiz = str(yanit.message.content).strip().replace("```json", "").replace("```", "").strip()
        try:
            return json_lib.dumps(json_lib.loads(temiz))
        except json_lib.JSONDecodeError:
            print(f"  [GÖRSEL ANALİZ] JSON parse hatası, ham yanıt: {temiz[:300]!r}")
            return json_lib.dumps({"tip": "diger", "aciklama": "Görsel analiz edilemedi."})

    sonuc = await cache_ile_calistir(anahtar, hesapla)
    return json_lib.loads(sonuc)


async def gorseli_getir_async(sorgu: str, makale_ipucu: str) -> dict:
    """
    Sohbette EN SON gösterilen kaynaklardan, makale_ipucu ile eşleşenin
    içindeki sorguya en yakın görseli bulur, analiz eder, base64 + açıklama
    döndürür. main.py'de /sor-stream ayrı bir SSE event'i olarak işler.
    """
    conversation_id = _aktif_conversation_id.get()
    if not conversation_id:
        return {"hata": "Aktif sohbet bulunamadı."}

    kaynaklar = son_kaynaklari_getir(conversation_id)
    if not kaynaklar:
        return {"hata": "Bu sohbette henüz gösterilmiş bir kaynak yok."}

    hedef = _en_yakin_kaynagi_bul(kaynaklar, makale_ipucu)
    if not hedef:
        return {"hata": "Belirtilen makale kaynaklar arasında bulunamadı."}

    link = hedef.get("link")
    bilgi = _makale_kaynak_bilgisini_getir(link)
    if not bilgi:
        return {"hata": "Bu kaynağın kaynak bilgisi bulunamadı."}

    if bilgi["source_type"] not in ("arxiv_api", "pubmed_api"):
        return {"hata": "Bu kaynak türü için görsel çıkarma henüz desteklenmiyor."}

    gorseller = await _gorselleri_getir_ve_cachele(link, bilgi["source_type"], bilgi["extra"])
    if not gorseller:
        return {"hata": "Bu makalede çıkarılabilen görsel bulunamadı."}

    en_iyi = _en_iyi_gorseli_bul(gorseller, sorgu)
    if not en_iyi:
        return {"hata": "Sorguyla eşleşen bir görsel bulunamadı."}

    from main import Settings
    analiz = await _gorsel_analizini_getir_ve_cachele(link, en_iyi, Settings.llm)

        # DÜZELTME: base64 artık LLM'e DÖNMÜYOR (agent'ın bağlamına otomatik
    # eklenip token patlamasına ve LLM'in base64'ü kendi cevabında yazmaya
    # çalışmasına yol açıyordu). Ağır veri paylaşılan sözlüğe konuyor
    # (contextvar DEĞİL - Task sınırını aşamıyordu), LLM'e sadece hafif
    # açıklama dönüyor.
    _gorsel_yuku_deposu[conversation_id] = {"base64": en_iyi["base64"], "mime": en_iyi["mime"]}

    return {
        "gorsel_bulundu": True,
        "gorsel_tipi": analiz["tip"],
        "aciklama": analiz["aciklama"],
        "makale_baslik": hedef.get("title"),
    }
