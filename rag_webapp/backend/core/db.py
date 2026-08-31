import logging

import psycopg2
from core import config

PG_BAGLANTI = config.PG_BAGLANTI
_logger = logging.getLogger(__name__)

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
/* D3 Ek: Kayıt formu genişletmesi - ad/soyad/doğum tarihi/ülke. */
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS ad TEXT;
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS soyad TEXT;
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS dogum_tarihi DATE;
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS ulke TEXT;
/* D3 Ek: Admin artık ayrı şifre değil, kullanıcı bayrağı. */
ALTER TABLE kullanicilar ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT FALSE;
/* D3: Kullanıcı giriş geçmişi. */
CREATE TABLE IF NOT EXISTS kullanici_giris_gecmisi (
    id SERIAL PRIMARY KEY,
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    ip_adresi TEXT,
    cihaz TEXT,
    zaman TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS kullanici_giris_gecmisi_idx ON kullanici_giris_gecmisi (kullanici_id, zaman DESC);
/* F1: Kullanıcının yüklediği PDF'lerin çıkarılmış metni + LLM konu analizi. */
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

-- C-R3: Kanıt sentezi (yalnızca tip domain, 2+ kaynak) - her kaynağın
-- cevaba göre duruşu (destekliyor/celisiyor/farkli_bulgu/notr).
ALTER TABLE messages ADD COLUMN IF NOT EXISTS kanit_sentezi JSONB;
"""


def baglanti_ac():
    """
    YENİ fonksiyon (R1 çözümü). Tüm modüller artık psycopg2.connect(**PG_BAGLANTI)
    yerine bunu çağıracak. Sebep: fonksiyonlar 8 ayrı dosyaya dağılınca
    'from core.db import PG_BAGLANTI' yapan her modül kendi KOPYASINI alır -
    testlerin core.db.PG_BAGLANTI'yi patch'lemesi o kopyaları etkilemez.
    baglanti_ac() ise PG_BAGLANTI'yı ÇAĞRILDIĞI ANDA (import anında değil)
    modül seviyesinden okur, bu yüzden patch her zaman işler.
    """
    return psycopg2.connect(**PG_BAGLANTI)


def migrasyonlari_calistir():
    """Uygulama her başladığında çalışır. bkz. eski docstring, değişmedi."""
    conn = baglanti_ac()
    cur = conn.cursor()
    cur.execute(SEMA_SQL)
    conn.commit()
    cur.close()
    conn.close()
    _logger.info("şema kontrol edildi, güncel")


def pgvector_sorgula(sql: str, params: tuple) -> list:
    conn = baglanti_ac()
    cur = conn.cursor()
    cur.execute(sql, params)
    sonuclar = cur.fetchall()
    cur.close()
    conn.close()
    return sonuclar