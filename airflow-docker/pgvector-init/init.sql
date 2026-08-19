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

/* D3: Kullanıcı hesapları */
CREATE TABLE IF NOT EXISTS kullanicilar (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    sifre_hash TEXT,                     -- NULL olabilir (sadece Google ile kayıtlıysa)
    google_sub TEXT UNIQUE,              -- Google'ın kalıcı kullanıcı ID'si, NULL olabilir
    eposta_dogrulandi BOOLEAN NOT NULL DEFAULT FALSE,
    aktif BOOLEAN NOT NULL DEFAULT TRUE,  -- ileride hesap askıya alma (admin panelinden)
    created_at TIMESTAMP DEFAULT NOW()
);

/* D3: Oturum token'ları - admin'in RAM dict deseninin KALICI hali.
   RAM'de tutmuyoruz çünkü her docker build/restart'ta (bu projede sık
   oluyor) tüm kullanıcı oturumları düşerdi - admin için sorun değil
   (tek kişi, kendi restart ediyor), 3-4 kişilik kullanıcı grubu için
   can sıkıcı olurdu. */
CREATE TABLE IF NOT EXISTS kullanici_oturumlari (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    olusturulma_zamani TIMESTAMP DEFAULT NOW()
);

/* D3: E-posta doğrulama token'ları (Brevo ile gönderilecek link) */
CREATE TABLE IF NOT EXISTS eposta_dogrulama_token (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    son_kullanma TIMESTAMP NOT NULL,
    kullanildi BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

/* D3: Şifre sıfırlama token'ları */
CREATE TABLE IF NOT EXISTS sifre_sifirlama_token (
    token UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    son_kullanma TIMESTAMP NOT NULL,
    kullanildi BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

/* D3: Kullanıcı başına günlük soru kotası - global gunluk_kullanim'den AYRI */
CREATE TABLE IF NOT EXISTS kullanici_gunluk_kullanim (
    kullanici_id UUID NOT NULL REFERENCES kullanicilar(id) ON DELETE CASCADE,
    tarih DATE NOT NULL,
    istek_sayisi INT NOT NULL DEFAULT 0,
    PRIMARY KEY (kullanici_id, tarih)
);

/* D3: Login/kayıt rate limiting - IP bazlı deneme geçmişi */
CREATE TABLE IF NOT EXISTS giris_deneme_loglari (
    id SERIAL PRIMARY KEY,
    ip_adresi TEXT NOT NULL,
    endpoint TEXT NOT NULL,              -- 'giris' veya 'kayit'
    basarili BOOLEAN NOT NULL,
    zaman TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS giris_deneme_idx ON giris_deneme_loglari (ip_adresi, endpoint, zaman);

/* D3: conversations artık bir kullanıcıya ait. NULL = eski (D3 öncesi)
   kayıtlar, geriye dönük kırılma olmasın diye NOT NULL ZORLANMIYOR. */
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES kullanicilar(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS conversations_user_id_idx ON conversations (user_id);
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