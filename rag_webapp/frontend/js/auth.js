    // ==================== OTURUM / PROFİL ====================

let mevcutKullanici = null;

function authHataGoster(mesaj) {
  const el = document.getElementById("auth-hata");
  el.textContent = mesaj;
  el.style.display = "block";
}

function authEkraniniGoster() {
  document.getElementById("auth-ekrani").style.display = "flex";
  document.getElementById("sidebar").style.display = "none";
  document.getElementById("main-chat").style.display = "none";
}

function authEkraniniGizle() {
  document.getElementById("auth-ekrani").style.display = "none";
  document.getElementById("sidebar").style.display = "flex";
  document.getElementById("main-chat").style.display = "flex";
}

async function oturumKontrolEt() {
  try {
    const response = await fetch(`${API_BASE}/ben`);
    if (response.ok) {
      mevcutKullanici = await response.json();
      profilBilgisiniDoldur();
      authEkraniniGizle();
      return true;
    }
  } catch (err) {
    console.error("Oturum kontrolü başarısız:", err);
  }
  authEkraniniGoster();
  return false;
}

function profilBilgisiniDoldur() {
  if (!mevcutKullanici) return;
  const adSoyad = [mevcutKullanici.ad, mevcutKullanici.soyad].filter(Boolean).join(" ") || mevcutKullanici.email;
  document.getElementById("profil-isim").textContent = adSoyad;
  const bas = (mevcutKullanici.ad || mevcutKullanici.email || "?")[0].toUpperCase();
  document.getElementById("profil-avatar").textContent = bas;

  const uyariDiv = document.getElementById("eposta-dogrulama-uyari");
  uyariDiv.style.display = mevcutKullanici.eposta_dogrulandi ? "none" : "flex";
}

async function dogrulamaEpostasiTekrarGonder() {
  const btn = event.target;
  btn.disabled = true;
  btn.textContent = "Gönderiliyor...";
  try {
    const response = await fetch(`${API_BASE}/eposta-dogrulama-gonder`, { method: "POST" });
    const data = await response.json();
    btn.textContent = data.basarili ? "Gönderildi ✓" : "Gönderilemedi";
  } catch (err) {
    btn.textContent = "Gönderilemedi";
  }
  setTimeout(() => { btn.disabled = false; btn.textContent = "Tekrar Gönder"; }, 4000);
}

function profilMenusunuAcKapat() {
  const menu = document.getElementById("profil-menu");
  menu.style.display = menu.style.display === "none" ? "block" : "none";
}

document.addEventListener("click", (e) => {
  const menu = document.getElementById("profil-menu");
  const btn = document.getElementById("profil-btn");
  if (menu.style.display === "block" && !menu.contains(e.target) && !btn.contains(e.target)) {
    menu.style.display = "none";
  }
});

// ==================== AYARLAR - ACCOUNT / USAGE SEKMELERİ ====================
// NOT: accountSekmesiniCiz admin ise adminKullanicilariYukle() (admin.js) çağırıyor,
// usageSekmesiniCiz admin ise genelKullanimiYukle() (admin.js) çağırıyor - dosyalar
// arası çağrı, ortak global scope sayesinde import gerektirmiyor.

function accountSekmesiniCiz(icerik) {
  if (mevcutKullanici && mevcutKullanici.is_admin) {
    icerik.innerHTML = `
      <h2 style="font-size:17px; margin-bottom:16px;">Account — Tüm Kullanıcılar</h2>
      <div id="admin-kullanicilar-listesi" style="font-size:13px; color:#ccc;">Yükleniyor...</div>
    `;
    adminKullanicilariYukle();
  } else {
    icerik.innerHTML = `
      <h2 style="font-size:17px; margin-bottom:16px;">Account</h2>
      <div style="font-size:12px; color:#999; text-transform:uppercase; margin-bottom:10px;">Son Girişler</div>
      <div id="kendi-giris-gecmisi" style="font-size:13px; color:#ccc;">Yükleniyor...</div>
    `;
    kendiGirisGecmisiniYukle();
  }
}

function usageSekmesiniCiz(icerik) {
  if (mevcutKullanici && mevcutKullanici.is_admin) {
    icerik.innerHTML = `
      <h2 style="font-size:17px; margin-bottom:16px;">Usage</h2>
      <div style="font-size:12px; color:#999; text-transform:uppercase; margin-bottom:10px;">Kendi Kullanımın</div>
      <div id="kisisel-kullanim-icerik" style="font-size:13px; color:#ccc; margin-bottom:28px;">Yükleniyor...</div>

      <div style="font-size:12px; color:#999; text-transform:uppercase; margin-bottom:10px; border-top:1px solid #2a2a2a; padding-top:20px;">Genel Sistem Kullanımı</div>
      <div id="genel-kullanim-icerik" style="font-size:13px; color:#ccc;">Yükleniyor...</div>
    `;
    kisiselKullanimiYukle();
    genelKullanimiYukle();
  } else {
    icerik.innerHTML = `
      <h2 style="font-size:17px; margin-bottom:16px;">Usage</h2>
      <div id="kisisel-kullanim-icerik" style="font-size:13px; color:#ccc;">Yükleniyor...</div>
    `;
    kisiselKullanimiYukle();
  }
}

async function kisiselKullanimiYukle() {
  const div = document.getElementById("kisisel-kullanim-icerik");
  try {
    const response = await fetch(`${API_BASE}/hesabim/kullanim`);
    const data = await response.json();
    const yuzde = data.limit > 0 ? Math.min(100, Math.round((data.kullanilan / data.limit) * 100)) : 0;

    let html = `
      <div style="font-size:22px; margin-bottom:6px;">${data.kullanilan} / ${data.limit}</div>
      <div style="background:#2a2a2a; border-radius:6px; height:8px; overflow:hidden; margin-bottom:8px; max-width:320px;">
        <div style="background:#10a37f; height:100%; width:${yuzde}%;"></div>
      </div>
      <div style="font-size:11.5px; color:#888; margin-bottom:20px;">Bugün kalan soru hakkın: ${data.kalan}</div>
      <div style="font-size:12px; color:#999; text-transform:uppercase; margin-bottom:10px;">Son 30 Gün</div>
    `;

    if (!data.son_30_gun || data.son_30_gun.length === 0) {
      html += `<div>Henüz veri yok.</div>`;
    } else {
      const maxIstek = Math.max(...data.son_30_gun.map(g => g.istek_sayisi), 1);
      data.son_30_gun.forEach(g => {
        const barGenislik = Math.round((g.istek_sayisi / maxIstek) * 200);
        html += `
          <div style="display:flex; align-items:center; gap:10px; padding:3px 0; font-size:12px;">
            <span style="width:80px; color:#999; flex-shrink:0;">${g.tarih}</span>
            <span style="background:#10a37f; height:8px; width:${barGenislik}px; border-radius:4px; flex-shrink:0;"></span>
            <span style="color:#ccc;">${g.istek_sayisi} istek</span>
          </div>
        `;
      });
    }
    div.innerHTML = html;
  } catch (err) {
    div.textContent = "Yüklenemedi.";
  }
}

async function kendiGirisGecmisiniYukle() {
  const div = document.getElementById("kendi-giris-gecmisi");
  try {
    const response = await fetch(`${API_BASE}/hesabim/giris-gecmisi`);
    const data = await response.json();
    if (data.gecmis.length === 0) {
      div.textContent = "Henüz giriş kaydı yok.";
      return;
    }
    div.innerHTML = "";
    data.gecmis.forEach(g => {
      const satir = document.createElement("div");
      satir.style.cssText = "display:flex; justify-content:space-between; padding:8px 0; border-bottom:1px solid #2a2a2a; gap:10px;";
      satir.innerHTML = `
        <span style="color:#ccc;">${new Date(g.zaman).toLocaleString("tr-TR")}</span>
        <span style="color:#888; font-size:11.5px; text-align:right; max-width:60%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${g.ip_adresi || "-"}</span>
      `;
      div.appendChild(satir);
    });
  } catch (err) {
    div.textContent = "Yüklenemedi.";
  }
}

// ==================== GİRİŞ / KAYIT / ÇIKIŞ ====================

async function girisYap() {
  const email = document.getElementById("auth-email-input").value.trim();
  const sifre = document.getElementById("auth-sifre-input").value;
  document.getElementById("auth-hata").style.display = "none";

  try {
    const response = await fetch(`${API_BASE}/giris`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, sifre }),
    });
    const data = await response.json();
    if (!response.ok) {
      authHataGoster(data.detail || "Giriş başarısız.");
      return;
    }
    const benResponse = await fetch(`${API_BASE}/ben`);
    mevcutKullanici = await benResponse.json();
    profilBilgisiniDoldur();

    authEkraniniGizle();
    baslangicVerileriniYukle();
  } catch (err) {
    authHataGoster("Bağlantı hatası, tekrar deneyin.");
  }
}

let authModu = "giris"; // "giris" | "kayit"

function authModDegistir() {
  authModu = authModu === "giris" ? "kayit" : "giris";
  const kayitModuMu = authModu === "kayit";

  document.getElementById("auth-kayit-alanlari").style.display = kayitModuMu ? "block" : "none";
  document.getElementById("auth-alt-baslik").textContent = kayitModuMu
    ? "Yeni hesap oluşturmak için bilgilerini gir."
    : "Devam etmek için giriş yap.";
  document.getElementById("auth-ana-btn").textContent = kayitModuMu ? "Hesap Oluştur" : "Giriş Yap";
  document.getElementById("auth-mod-degistir-btn").textContent = kayitModuMu
    ? "Zaten hesabın var mı? Giriş yap"
    : "Hesabın yok mu? Kayıt ol";
  document.getElementById("sifremi-unuttum-btn").style.display = kayitModuMu ? "none" : "block";
  document.getElementById("auth-hata").style.display = "none";

  const sifreInput = document.getElementById("auth-sifre-input");
  sifreInput.autocomplete = kayitModuMu ? "new-password" : "current-password";
  sifreInput.value = "";
  document.getElementById("auth-email-input").value = "";
  if (kayitModuMu) {
    document.getElementById("auth-ad-input").value = "";
    document.getElementById("auth-soyad-input").value = "";
    document.getElementById("auth-dogum-input").value = "";
    document.getElementById("auth-ulke-input").value = "";
  }
}

function authAnaButonaTikla() {
  if (authModu === "giris") {
    girisYap();
  } else {
    kayitOl();
  }
}

async function kayitOl() {
  const email = document.getElementById("auth-email-input").value.trim();
  const sifre = document.getElementById("auth-sifre-input").value;
  const ad = document.getElementById("auth-ad-input").value.trim();
  const soyad = document.getElementById("auth-soyad-input").value.trim();
  const dogum_tarihi = document.getElementById("auth-dogum-input").value;
  const ulke = document.getElementById("auth-ulke-input").value.trim();
  document.getElementById("auth-hata").style.display = "none";

  if (!ad || !soyad || !dogum_tarihi || !ulke) {
    authHataGoster("Tüm alanları doldurman gerekiyor.");
    return;
  }

  try {
    const response = await fetch(`${API_BASE}/kayit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, sifre, ad, soyad, dogum_tarihi, ulke }),
    });
    const data = await response.json();
    if (!response.ok) {
      authHataGoster(data.detail || "Kayıt başarısız.");
      return;
    }
    const benResponse = await fetch(`${API_BASE}/ben`);
    mevcutKullanici = await benResponse.json();
    profilBilgisiniDoldur();

    authEkraniniGizle();
    baslangicVerileriniYukle();
  } catch (err) {
    authHataGoster("Bağlantı hatası, tekrar deneyin.");
  }
}

async function kullaniciCikisYap() {
  try {
    await fetch(`${API_BASE}/cikis`, { method: "POST" });
  } catch (err) {
    console.error("Çıkış hatası:", err);
  }
  // D3: hesap değiştiğinde eski kullanıcının state'i temizlenmiyordu -
  // F5 olmadan yeni kullanıcının verisiyle karışabiliyordu. Tam sıfırlama.
  mevcutKullanici = null;
  tumSohbetler = [];
  currentConversationId = null;
  konusmaGecmisi = [];
  document.getElementById("sohbet-listesi").innerHTML = "";
  chatArea.innerHTML = "";
  authEkraniniGoster();
}

function googleIleDevamEt() {
  window.location.href = `${API_BASE}/google-giris`;
}

// ==================== ŞİFRE SIFIRLAMA ====================

function sifreSifirlamaEkraniniAc() {
  document.getElementById("auth-normal-form").style.display = "none";
  document.getElementById("sifre-sifirlama-formu").style.display = "block";
  document.getElementById("auth-hata").style.display = "none";
}

function sifreSifirlamaEkraniniKapat() {
  document.getElementById("sifre-sifirlama-formu").style.display = "none";
  document.getElementById("sifre-yeni-belirle-formu").style.display = "none";
  document.getElementById("auth-normal-form").style.display = "block";
}

async function sifreSifirlamaIste() {
  const email = document.getElementById("sifirlama-email-input").value.trim();
  const mesajDiv = document.getElementById("sifirlama-mesaj");
  try {
    const response = await fetch(`${API_BASE}/sifre-sifirlama-iste`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    const data = await response.json();
    mesajDiv.textContent = data.mesaj || "İstek gönderildi.";
    mesajDiv.style.color = "#10a37f";
    mesajDiv.style.display = "block";
  } catch (err) {
    mesajDiv.textContent = "Bağlantı hatası, tekrar deneyin.";
    mesajDiv.style.color = "#c0392b";
    mesajDiv.style.display = "block";
  }
}

let _sifirlamaTokeni = null;

async function urlSifirlamaTokeniniKontrolEt() {
  const params = new URLSearchParams(window.location.search);
  const token = params.get("sifre_sifirla");
  if (!token) return;

  try {
    const response = await fetch(`${API_BASE}/sifre-sifirlama-dogrula?token=${encodeURIComponent(token)}`);
    const data = await response.json();
    if (data.gecerli) {
      _sifirlamaTokeni = token;
      document.getElementById("auth-normal-form").style.display = "none";
      document.getElementById("sifre-sifirlama-formu").style.display = "none";
      document.getElementById("sifre-yeni-belirle-formu").style.display = "block";
      authEkraniniGoster();
    } else {
      alert("Şifre sıfırlama linki geçersiz ya da süresi dolmuş.");
    }
  } catch (err) {
    console.error("Token doğrulanamadı:", err);
  }
  window.history.replaceState({}, "", window.location.pathname);
}

async function sifreYenidenBelirle() {
  const yeniSifre = document.getElementById("yeni-sifre-input").value;
  const yeniSifreTekrar = document.getElementById("yeni-sifre-tekrar-input").value;

  if (yeniSifre.length < 8) {
    bilgiGoster("Şifre en az 8 karakter olmalı.");
    return;
  }
  if (yeniSifre !== yeniSifreTekrar) {
    bilgiGoster("Girdiğin şifreler eşleşmiyor.");
    return;
  }

  try {
    const response = await fetch(`${API_BASE}/sifre-sifirlama-onayla`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: _sifirlamaTokeni, yeni_sifre: yeniSifre }),
    });
    const data = await response.json();
    if (!response.ok) {
      bilgiGoster(data.detail || "Şifre güncellenemedi.");
      return;
    }
    bilgiGoster("Şifren güncellendi, şimdi giriş yapabilirsin.");
    document.getElementById("sifre-yeni-belirle-formu").style.display = "none";
    document.getElementById("auth-normal-form").style.display = "block";
  } catch (err) {
    bilgiGoster("Bağlantı hatası, tekrar deneyin.");
  }
}