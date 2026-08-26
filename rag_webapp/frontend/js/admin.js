// ==================== ADMIN GİRİŞ / ÇIKIŞ ====================

let adminToken = localStorage.getItem("adminToken") || null;
const _adminPanelBtn = document.getElementById("admin-panel-btn");
if (_adminPanelBtn) {
  _adminPanelBtn.style.display = adminToken ? "inline-block" : "none";
}

function adminModalAc() {
  if (adminToken) {
    document.getElementById("admin-giris-form").style.display = "none";
    document.getElementById("admin-panel-icerik").style.display = "block";
  } else {
    document.getElementById("admin-giris-form").style.display = "block";
    document.getElementById("admin-panel-icerik").style.display = "none";
  }
  modalAc("admin-overlay");
}

function adminModalKapat() {
  modalKapat("admin-overlay");
  document.getElementById("admin-hata").style.display = "none";
  document.getElementById("admin-sifre-input").value = "";
}

async function konumTahminiAl() {
  try {
    const response = await fetch("https://ipapi.co/json/");
    const data = await response.json();
    return `${data.city || "?"}, ${data.country_name || "?"}`;
  } catch (err) {
    return "Bilinmiyor";
  }
}

async function adminGirisYap() {
  const sifre = document.getElementById("admin-sifre-input").value;
  const cihaz = navigator.userAgent;
  const konum = await konumTahminiAl();
  try {
    const response = await fetch(`${API_BASE}/admin/giris`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sifre: sifre, cihaz: cihaz, konum: konum }),
    });
    const data = await response.json();
    if (data.basarili) {
      adminToken = data.token;
      localStorage.setItem("adminToken", adminToken);
      document.getElementById("admin-giris-form").style.display = "none";
      document.getElementById("admin-panel-icerik").style.display = "block";
      document.getElementById("admin-panel-btn").style.display = "inline-block";
    } else {
      document.getElementById("admin-hata").style.display = "block";
    }
  } catch (err) {
    console.error("Admin giriş hatası:", err);
  }
}

async function adminCikisYap() {
  try {
    await fetch(`${API_BASE}/admin/cikis`, {
      method: "POST",
      headers: { "Authorization": `Bearer ${adminToken}` },
    });
  } catch (err) {
    console.error("Çıkış hatası:", err);
  }
  adminToken = null;
  localStorage.removeItem("adminToken");
  document.getElementById("admin-panel-btn").style.display = "none";
  adminPaneliKapat();
  adminModalKapat();
}

function oturumSonaErdiKapat() {
  modalKapat("oturum-sona-erdi-overlay");
  adminModalAc();
}



  // ==================== BÜYÜK ADMIN PANELİ (sekmeli) ====================

function adminPaneliAc() {
  modalAc("admin-panel-buyuk-overlay");
  adminSekmeAc("general");
  genelAyarlariYukle();
}

function adminPaneliKapat() {
  modalKapat("admin-panel-buyuk-overlay");
}

function adminSekmeAc(sekme) {
  ["general", "account", "usage", "cache", "domains", "feedback"].forEach(s => {
    document.getElementById(`admin-sekme-${s}`).style.display = s === sekme ? "block" : "none";
  });
  document.querySelectorAll(".admin-nav-btn").forEach(b => {
    const aktif = b.dataset.sekme === sekme;
    b.classList.toggle("active", aktif);
    b.setAttribute("aria-current", aktif ? "true" : "false");
  });
  if (sekme === "account") hesapGirisleriniYukle();
  if (sekme === "usage") kullanimDetayiniYukle();
  if (sekme === "cache") cacheListesiniYukle();
  if (sekme === "domains") domainsYamlYenile();
  if (sekme === "feedback") feedbackListesiniYukle();
}

function domainsMesajGoster(metin, basarili) {
  const div = document.getElementById("domains-yaml-mesaj");
  div.textContent = metin;
  div.style.display = "block";
  div.style.background = basarili ? "#0d3b2e" : "#3b0d0d";
  div.style.color = basarili ? "#4ade80" : "#f87171";
}

async function domainsYamlYenile() {
  const textarea = document.getElementById("domains-yaml-textarea");
  textarea.value = "Yükleniyor...";
  try {
    const response = await adminFetch(`${API_BASE}/admin/domains-config`);
    if (!response.ok) throw new Error((await response.json()).detail || "Yüklenemedi");
    const data = await response.json();
    textarea.value = data.icerik;
    document.getElementById("domains-yaml-mesaj").style.display = "none";
  } catch (err) {
    textarea.value = "";
    domainsMesajGoster(`Yüklenemedi: ${err.message}`, false);
  }
}

async function domainsYamlKaydet() {
  const icerik = document.getElementById("domains-yaml-textarea").value;
  try {
    const response = await adminFetch(`${API_BASE}/admin/domains-config`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ icerik: icerik }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Kaydedilemedi");
    domainsMesajGoster("Kaydedildi ✓", true);
  } catch (err) {
    domainsMesajGoster(`Hata: ${err.message}`, false);
  }
}

async function feedbackListesiniYukle() {
  const uyariDiv = document.getElementById("admin-feedback-uyari");
  const istatistikDiv = document.getElementById("admin-feedback-istatistik");
  const div = document.getElementById("admin-feedback-listesi");
  div.textContent = "Yükleniyor...";
  uyariDiv.style.display = "none";
  istatistikDiv.innerHTML = "";

  try {
    const response = await adminFetch(`${API_BASE}/admin/geri-bildirimler`);
    const data = await response.json();

    if (data.uyari && data.uyari.asildi) {
      uyariDiv.style.display = "block";
      uyariDiv.textContent = `⚠ Son 24 saatte ${data.uyari.sayi} olumsuz geri bildirim geldi (eşik: ${data.uyari.esik}). İncelemen önerilir.`;
    }

    if (data.arac_istatistikleri && data.arac_istatistikleri.length > 0) {
      const baslik = document.createElement("div");
      baslik.style.cssText = "font-size:12px; color:#999; text-transform:uppercase; margin-bottom:10px;";
      baslik.textContent = "Araç Bazlı Olumsuz Oranı";
      istatistikDiv.appendChild(baslik);

      data.arac_istatistikleri.forEach(a => {
        const satir = document.createElement("div");
        satir.style.cssText = "display:flex; justify-content:space-between; padding:6px 0; border-bottom:1px solid #2a2a2a; font-size:12.5px;";
        const renk = a.oran >= 30 ? "#f87171" : (a.oran >= 10 ? "#facc15" : "#4ade80");
        satir.innerHTML = `
          <span style="color:#ccc;">${a.arac}</span>
          <span style="color:${renk};">${a.begenmeme} / ${a.toplam} · %${a.oran}</span>
        `;
        istatistikDiv.appendChild(satir);
      });

      const spacer = document.createElement("div");
      spacer.style.height = "20px";
      istatistikDiv.appendChild(spacer);
    }

    if (data.geri_bildirimler.length === 0) { div.textContent = "Henüz detaylı geri bildirim yok."; return; }
    div.innerHTML = "";
    data.geri_bildirimler.forEach(g => {
      const kart = document.createElement("div");
      kart.style.cssText = "padding:12px; border-radius:8px; background:#0f0f0f; border:1px solid #2a2a2a; margin-bottom:10px;";
      const etiket = g.tip === "begeni" ? "👍 Beğenildi" : "👎 Beğenilmedi";
      const renk = g.tip === "begeni" ? "#4ade80" : "#f87171";
      kart.innerHTML = `
        <div style="color:${renk}; font-size:12px; font-weight:600; margin-bottom:6px;">${etiket} · ${new Date(g.tarih).toLocaleString("tr-TR")}</div>
        ${g.soru ? `<div style="font-size:12px; color:#999; margin-bottom:4px;"><b>Soru:</b> ${g.soru}</div>` : ""}
        <div style="font-size:12px; color:#ccc; margin-bottom:${g.yorum ? "6px" : "0"};"><b>Cevap:</b> ${g.cevap.slice(0, 200)}${g.cevap.length > 200 ? "..." : ""}</div>
        ${g.yorum ? `<div style="font-size:12px; color:#f87171; background:#2a1515; padding:6px 8px; border-radius:6px;"><b>Yorum:</b> ${g.yorum}</div>` : ""}
      `;
      div.appendChild(kart);
    });
  } catch (err) {
    div.textContent = "Yüklenemedi.";
  }
}

async function genelAyarlariYukle() {
  try {
    const response = await fetch(`${API_BASE}/admin/ayarlar`, { headers: { "Authorization": `Bearer ${adminToken}` } });
    const data = await response.json();
    document.getElementById("ayar-isim-input").value = data.isim || "";
    temaSec(data.tema || "system", false);
  } catch (err) {
    console.error("Ayarlar yüklenemedi:", err);
  }
}

let seciliTema = "system";
function temaSec(tema, kaydetVeUygula = true) {
  seciliTema = tema;
  document.querySelectorAll(".tema-btn").forEach(b => {
    const aktif = b.dataset.tema === tema;
    b.classList.toggle("active", aktif);
    b.setAttribute("aria-pressed", aktif ? "true" : "false");
  });
  if (kaydetVeUygula) {
    localStorage.setItem("tema", tema);
    temaUygula(tema);
  }
}

async function genelAyarlariKaydet() {
  const ad = document.getElementById("genel-ad-input").value.trim();
  const soyad = document.getElementById("genel-soyad-input").value.trim();
  if (!ad || !soyad) {
    alert("Ad ve soyad zorunlu.");
    return;
  }
  try {
    const response = await fetch(`${API_BASE}/ben`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ad, soyad }),
    });
    if (!response.ok) throw new Error("Kaydedilemedi");

    mevcutKullanici.ad = ad;
    mevcutKullanici.soyad = soyad;
    profilBilgisiniDoldur();

    localStorage.setItem("tema", seciliTema);
    temaUygula(seciliTema);

    const mesaj = document.getElementById("ayar-kaydedildi-mesaj");
    mesaj.style.display = "block";
    setTimeout(() => mesaj.style.display = "none", 2000);
  } catch (err) {
    console.error("Ayarlar kaydedilemedi:", err);
  }
}

async function hesapGirisleriniYukle() {
  const div = document.getElementById("admin-giris-listesi");
  div.textContent = "Yükleniyor...";
  try {
    const response = await fetch(`${API_BASE}/admin/girisler`, { headers: { "Authorization": `Bearer ${adminToken}` } });
    const data = await response.json();
    if (data.girisler.length === 0) { div.textContent = "Henüz giriş kaydı yok."; return; }
    div.innerHTML = "";
    data.girisler.forEach(g => {
      const satir = document.createElement("div");
      satir.style.cssText = "padding:8px 0; border-bottom:1px solid #2a2a2a;";
      satir.innerHTML = `
        <div>${new Date(g.zaman).toLocaleString("tr-TR")}</div>
        <div style="font-size:11px; color:#888; margin-top:2px;">${g.konum || "Konum bilinmiyor"} · ${(g.cihaz || "Cihaz bilinmiyor").slice(0, 60)}</div>
      `;
      div.appendChild(satir);
    });
  } catch (err) {
    div.textContent = "Yüklenemedi.";
  }
}

async function kullanimDetayiniYukle() {
  const div = document.getElementById("admin-usage-icerik");
  div.textContent = "Yükleniyor...";
  try {
    const response = await fetch(`${API_BASE}/admin/kullanim-detay`, { headers: { "Authorization": `Bearer ${adminToken}` } });
    const data = await response.json();
    div.innerHTML = "";

    const ustBilgi = document.createElement("div");
    ustBilgi.style.marginBottom = "20px";
    ustBilgi.innerHTML = `
      <div style="display:flex; gap:24px; margin-bottom:8px;">
        <div><div style="font-size:11px; color:#999;">RPD (bugün)</div><div style="font-size:20px;">${data.kota.kullanilan} / ${data.kota.limit}</div></div>
        <div><div style="font-size:11px; color:#999;">RPM (şu an)</div><div style="font-size:20px;">${data.rpm}</div></div>
      </div>
      <div style="font-size:11px; color:#777;">Kalan: ${data.kota.kalan} istek</div>
    `;
    div.appendChild(ustBilgi);

    const baslik = document.createElement("div");
    baslik.style.cssText = "font-size:12px; color:#999; text-transform:uppercase; margin-bottom:10px;";
    baslik.textContent = "Son 30 Gün";
    div.appendChild(baslik);

    if (data.son_30_gun.length === 0) {
      div.appendChild(Object.assign(document.createElement("div"), { textContent: "Henüz veri yok." }));
    } else {
      const maxIstek = Math.max(...data.son_30_gun.map(g => g.istek_sayisi), 1);
      data.son_30_gun.forEach(g => {
        const satir = document.createElement("div");
        satir.style.cssText = "display:flex; align-items:center; gap:10px; padding:3px 0; font-size:12px;";
        const barGenislik = Math.round((g.istek_sayisi / maxIstek) * 200);
        satir.innerHTML = `
          <span style="width:80px; color:#999; flex-shrink:0;">${g.tarih}</span>
          <span style="background:#10a37f; height:8px; width:${barGenislik}px; border-radius:4px; flex-shrink:0;"></span>
          <span style="color:#ccc;">${g.istek_sayisi} istek · ${g.token_toplam} token</span>
        `;
        div.appendChild(satir);
      });
    }
  } catch (err) {
    div.textContent = "Yüklenemedi.";
  }
}

async function cacheListesiniYukle() {
  const ozetDiv = document.getElementById("admin-cache-ozet");
  const listeDiv = document.getElementById("admin-cache-listesi");
  listeDiv.textContent = "Yükleniyor...";
  try {
    const response = await fetch(`${API_BASE}/admin/cache-listesi`);
    const data = await response.json();
    ozetDiv.textContent = `Toplam ${data.istatistik.toplam_kayit} cache kaydı`;

    listeDiv.innerHTML = "";
    if (data.cache.length === 0) { listeDiv.textContent = "Henüz cache yok."; return; }
    data.cache.forEach(c => {
      const satir = document.createElement("div");
      satir.style.cssText = "display:flex; justify-content:space-between; align-items:center; padding:8px 0; border-bottom:1px solid #2a2a2a; gap:10px;";
      const solTaraf = document.createElement("div");
      solTaraf.style.cssText = "flex:1; min-width:0;";
      solTaraf.innerHTML = `<div style="font-size:12.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${c.anahtar}</div><div style="font-size:10.5px; color:#777;">${new Date(c.created_at).toLocaleString("tr-TR")}</div>`;
      const silBtn = document.createElement("button");
      silBtn.textContent = "Sil";
      silBtn.setAttribute("aria-label", `${c.anahtar} cache kaydını sil`);
      silBtn.style.cssText = "padding:4px 10px; border-radius:6px; border:1px solid #444; background:transparent; color:#e07a6b; cursor:pointer; font-size:11px; flex-shrink:0;";
      silBtn.onclick = () => tekCacheSil(c.anahtar);
      satir.appendChild(solTaraf);
      satir.appendChild(silBtn);
      listeDiv.appendChild(satir);
    });
  } catch (err) {
    listeDiv.textContent = "Yüklenemedi.";
  }
}

let silinecekCacheAnahtari = null;

function tekCacheSil(anahtar) {
  silinecekCacheAnahtari = anahtar;
  modalAc("cache-tek-sil-overlay");
}

function cacheTekSilModaliKapat() {
  modalKapat("cache-tek-sil-overlay");
  silinecekCacheAnahtari = null;
}

async function cacheTekSilOnayla() {
  if (!silinecekCacheAnahtari) return;
  try {
    await fetch(`${API_BASE}/admin/cache/sil`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ anahtar: silinecekCacheAnahtari }),
    });
    cacheTekSilModaliKapat();
    cacheListesiniYukle();
  } catch (err) {
    console.error("Cache silinemedi:", err);
  }
}

function cacheTumunuSilOnayla() {
  modalAc("cache-tumunu-sil-overlay");
}

function cacheTumunuSilModaliKapat() {
  modalKapat("cache-tumunu-sil-overlay");
}

async function cacheTumunuSilKesin() {
  try {
    await fetch(`${API_BASE}/admin/cache/tumunu-sil`, {
      method: "POST",
    });
    cacheTumunuSilModaliKapat();
    cacheListesiniYukle();
  } catch (err) {
    console.error("Cache temizlenemedi:", err);
  }
}

// ==================== AYARLAR MODALI SEKME İÇERİKLERİ (cache/domains/feedback/general) ====================
// Bunlar ayarlarModaliAc (app.js) tarafından yönetilen sekme grubunun içerik
// çizicileri - admin.js'de duruyorlar çünkü hepsi admin-only veriye erişiyor.

function cacheSekmesiniCiz(icerik) {
  icerik.innerHTML = `
    <h2 style="font-size:17px; margin-bottom:16px;">Cache</h2>
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
      <div id="admin-cache-ozet" style="font-size:13px; color:#ccc;"></div>
      <button onclick="cacheTumunuSilOnayla()" style="padding:6px 14px; border-radius:8px; border:1px solid #c0392b; background:transparent; color:#e07a6b; cursor:pointer; font-size:12px;">Tümünü Sil</button>
    </div>
    <div id="admin-cache-listesi" style="font-size:13px; color:#ccc;"></div>
  `;
  cacheListesiniYukle();
}

function domainsSekmesiniCiz(icerik) {
  icerik.innerHTML = `
    <h2 style="font-size:17px; margin-bottom:8px;">Domains Config</h2>
    <p style="font-size:12px; color:#888; margin-bottom:14px;">
      Databricks Volume'deki <code>config/domains.yml</code> dosyasını doğrudan düzenler. Kaydetmeden önce YAML sözdizimi doğrulanır.
    </p>
    <label for="domains-yaml-textarea" class="gorsel-gizli">Domains YAML içeriği</label>
    <textarea id="domains-yaml-textarea" style="width:100%; height:400px; padding:12px; border-radius:8px; border:1px solid #333; background:#0f0f0f; color:#eee; font-family:'Courier New', monospace; font-size:12.5px; resize:vertical; white-space:pre;"></textarea>
    <div style="display:flex; gap:8px; margin-top:12px;">
      <button onclick="domainsYamlKaydet()" style="padding:8px 20px; border-radius:8px; border:none; background:#10a37f; color:white; cursor:pointer; font-size:13px;">Kaydet</button>
      <button onclick="domainsYamlYenile()" style="padding:8px 20px; border-radius:8px; border:1px solid #444; background:transparent; color:#ccc; cursor:pointer; font-size:13px;">Yenile</button>
    </div>
    <div id="domains-yaml-mesaj" style="display:none; font-size:12px; margin-top:10px; padding:8px 10px; border-radius:6px;" role="status"></div>
  `;
  domainsYamlYenile();
}

function feedbackSekmesiniCiz(icerik) {
  icerik.innerHTML = `
    <h2 style="font-size:17px; margin-bottom:16px;">Feedback</h2>
    <div id="admin-feedback-uyari" style="display:none; background:#3b1f0d; border:1px solid #c07a1a; color:#facc15; font-size:12.5px; padding:10px 12px; border-radius:8px; margin-bottom:16px;" role="alert"></div>
    <div id="admin-feedback-istatistik"></div>
    <div id="admin-feedback-listesi" style="font-size:13px; color:#ccc;">Yükleniyor...</div>
  `;
  feedbackListesiniYukle();
}

function genelSekmesiniCiz(icerik) {
  icerik.innerHTML = `
    <h2 style="font-size:17px; margin-bottom:20px;">General</h2>
    <div style="margin-bottom:20px; display:flex; gap:10px;">
      <div>
        <label for="genel-ad-input" style="font-size:12px; color:#999; display:block; margin-bottom:6px;">Ad</label>
        <input id="genel-ad-input" type="text" maxlength="100" style="width:160px; padding:8px 10px; border-radius:8px; border:1px solid #333; background:#0f0f0f; color:#eee; font-size:13px;">
      </div>
      <div>
        <label for="genel-soyad-input" style="font-size:12px; color:#999; display:block; margin-bottom:6px;">Soyad</label>
        <input id="genel-soyad-input" type="text" maxlength="100" style="width:160px; padding:8px 10px; border-radius:8px; border:1px solid #333; background:#0f0f0f; color:#eee; font-size:13px;">
      </div>
    </div>
    <div style="margin-bottom:20px;">
      <div style="font-size:12px; color:#999; display:block; margin-bottom:8px;">Görünüm</div>
      <div style="display:flex; gap:8px;" role="group" aria-label="Tema seçimi">
        <button class="tema-btn" data-tema="light" onclick="temaSec('light')" style="padding:8px 16px; border-radius:8px; border:1px solid #333; background:#0f0f0f; color:#ccc; cursor:pointer; font-size:12px;">☀ Light</button>
        <button class="tema-btn" data-tema="dark" onclick="temaSec('dark')" style="padding:8px 16px; border-radius:8px; border:1px solid #333; background:#0f0f0f; color:#ccc; cursor:pointer; font-size:12px;">🌙 Dark</button>
        <button class="tema-btn" data-tema="system" onclick="temaSec('system')" style="padding:8px 16px; border-radius:8px; border:1px solid #333; background:#0f0f0f; color:#ccc; cursor:pointer; font-size:12px;">🖥 System</button>
      </div>
      <div style="font-size:11px; color:#777; margin-top:8px;">System, şu an OS temanı yansıtır.</div>
    </div>
    <button onclick="genelAyarlariKaydet()" style="padding:8px 20px; border-radius:8px; border:none; background:#10a37f; color:white; cursor:pointer; font-size:13px;">Kaydet</button>
    <div id="ayar-kaydedildi-mesaj" style="display:none; color:#10a37f; font-size:12px; margin-top:8px;" role="status">Kaydedildi.</div>
  `;

  document.getElementById("genel-ad-input").value = (mevcutKullanici && mevcutKullanici.ad) || "";
  document.getElementById("genel-soyad-input").value = (mevcutKullanici && mevcutKullanici.soyad) || "";
  seciliTema = localStorage.getItem("tema") || "system";
  document.querySelectorAll(".tema-btn").forEach(b => {
    b.classList.toggle("active", b.dataset.tema === seciliTema);
  });
}

// ==================== KULLANICI YÖNETİMİ (Account sekmesi - admin görünümü) ====================

async function adminKullanicilariYukle() {
  const div = document.getElementById("admin-kullanicilar-listesi");
  try {
    const response = await fetch(`${API_BASE}/admin/kullanicilar`);
    const data = await response.json();
    div.innerHTML = "";
    data.kullanicilar.forEach(k => {
      const satir = document.createElement("div");
      satir.style.cssText = "display:flex; justify-content:space-between; align-items:center; padding:10px 0; border-bottom:1px solid #2a2a2a; gap:10px;";

      const adSoyad = [k.ad, k.soyad].filter(Boolean).join(" ") || "(isim yok)";
      const rozetler = [
        k.is_admin ? '<span style="background:#10a37f; color:white; font-size:10px; padding:2px 6px; border-radius:4px;">Admin</span>' : "",
        !k.aktif ? '<span style="background:#c0392b; color:white; font-size:10px; padding:2px 6px; border-radius:4px;">Banlı</span>' : "",
      ].filter(Boolean).join(" ");

      const solTaraf = document.createElement("div");
      solTaraf.style.cssText = "flex:1; min-width:0;";
      solTaraf.innerHTML = `
        <div style="font-size:13px; color:#eee;">${adSoyad} ${rozetler}</div>
        <div style="font-size:11.5px; color:#888;">${k.email} · kayıt: ${new Date(k.created_at).toLocaleDateString("tr-TR")}</div>
      `;

      const sagTaraf = document.createElement("div");
      if (!k.is_admin) {
        const btn = document.createElement("button");
        btn.textContent = k.aktif ? "Banla" : "Aktifleştir";
        btn.style.cssText = `padding:5px 12px; border-radius:6px; border:1px solid ${k.aktif ? '#c0392b' : '#10a37f'}; background:transparent; color:${k.aktif ? '#e07a6b' : '#10a37f'}; cursor:pointer; font-size:11.5px; flex-shrink:0;`;
        btn.onclick = () => kullaniciAktiflikDegistir(k.id, !k.aktif);
        sagTaraf.appendChild(btn);
      }

      satir.appendChild(solTaraf);
      satir.appendChild(sagTaraf);
      div.appendChild(satir);
    });
  } catch (err) {
    div.textContent = "Yüklenemedi.";
  }
}

let _banlanacakKullaniciId = null;
let _banlanacakYeniDurum = null;

function kullaniciAktiflikDegistir(kullaniciId, yeniDurum) {
  _banlanacakKullaniciId = kullaniciId;
  _banlanacakYeniDurum = yeniDurum;
  document.getElementById("kullanici-banla-mesaj").textContent = yeniDurum
    ? "Bu kullanıcıyı tekrar aktifleştirmek istediğine emin misin?"
    : "Bu kullanıcıyı banlamak istediğine emin misin? Tüm oturumları sonlandırılacak.";
  document.getElementById("kullanici-banla-onay-btn").textContent = yeniDurum ? "Aktifleştir" : "Banla";
  document.getElementById("kullanici-banla-onay-btn").style.background = yeniDurum ? "#10a37f" : "#c0392b";
  modalAc("kullanici-banla-overlay");
}

function kullaniciBanlaModaliKapat() {
  modalKapat("kullanici-banla-overlay");
  _banlanacakKullaniciId = null;
  _banlanacakYeniDurum = null;
}

async function kullaniciAktiflikOnayla() {
  if (!_banlanacakKullaniciId) return;
  try {
    await fetch(`${API_BASE}/admin/kullanicilar/${_banlanacakKullaniciId}/aktiflik`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ aktif: _banlanacakYeniDurum }),
    });
    kullaniciBanlaModaliKapat();
    adminKullanicilariYukle();
  } catch (err) {
    console.error("İşlem başarısız:", err);
  }
}