/* UUID üretimi için gerekli eklenti */
CREATE EXTENSION IF NOT EXISTS pgcrypto;
/*Soruların cache'i*/
CREATE TABLE IF NOT EXISTS genel_cache (
    anahtar TEXT PRIMARY KEY,
    deger TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

/*Sohbet geçmişi*/
CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    baslik TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    rol TEXT NOT NULL,
    icerik TEXT NOT NULL,
    kaynaklar JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);

/*Günlük API kullanım sayacı*/
CREATE TABLE IF NOT EXISTS gunluk_kullanim (
    tarih DATE PRIMARY KEY,
    istek_sayisi INT NOT NULL DEFAULT 0
);
/*Araçlar kısmı*/
ALTER TABLE messages ADD COLUMN IF NOT EXISTS araclar JSONB;

/* Admin paneli özellikleri */
ALTER TABLE gunluk_kullanim ADD COLUMN IF NOT EXISTS token_toplam BIGINT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS istek_loglari (
    id SERIAL PRIMARY KEY,
    zaman TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS admin_giris_loglari (
    id SERIAL PRIMARY KEY,
    zaman TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sistem_ayarlari (
    anahtar TEXT PRIMARY KEY,
    deger TEXT
);
/* Admin giriş logları - cihaz ve konum bilgisi */
ALTER TABLE admin_giris_loglari ADD COLUMN IF NOT EXISTS cihaz TEXT;
ALTER TABLE admin_giris_loglari ADD COLUMN IF NOT EXISTS konum TEXT;
/*geri bildirim mekanizması */
ALTER TABLE messages ADD COLUMN IF NOT EXISTS geri_bildirim TEXT;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS geri_bildirim_yorumu TEXT;

/*Sohbet içerisindeki makaleyi özetleme */
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS son_kaynaklar JSONB;