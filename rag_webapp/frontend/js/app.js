// ==================== MODAL YARDIMCILARI (odak yönetimi + odak tuzağı) ====================

let sonOdaklananEleman = null;

function modalAc(overlayId) {
  sonOdaklananEleman = document.activeElement;
  const overlay = document.getElementById(overlayId);
  overlay.style.display = "flex";
  const odaklanabilirler = overlay.querySelectorAll(
    'button, input, textarea, a[href], [tabindex]:not([tabindex="-1"])'
  );
  if (odaklanabilirler.length > 0) odaklanabilirler[0].focus();
}

function modalKapat(overlayId) {
  document.getElementById(overlayId).style.display = "none";
  if (sonOdaklananEleman) {
    sonOdaklananEleman.focus();
    sonOdaklananEleman = null;
  }
}

// ==================== TEMA ====================

function temaUygula(tema) {
  const gercekTema = tema === "system"
    ? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
    : tema;
  document.body.classList.toggle("dark", gercekTema === "dark");
}
temaUygula(localStorage.getItem("tema") || "system");

// ==================== KLAVYE KISAYOLLARI MODALI ====================

function klavyeKisayollariAc() {
  modalAc("klavye-kisayollari-overlay");
}

function klavyeKisayollariKapat() {
  modalKapat("klavye-kisayollari-overlay");
}

// ==================== AYARLAR MODALI (sekme orkestrasyonu) ====================

const AYARLAR_SEKMELERI_HERKES = [
  { id: "general", etiket: "General" },
  { id: "account", etiket: "Account" },
  { id: "usage", etiket: "Usage" },
];
const AYARLAR_SEKMELERI_ADMIN = [
  { id: "cache", etiket: "Cache" },
  { id: "domains", etiket: "Domains" },
  { id: "feedback", etiket: "Feedback" },
];

let aktifAyarSekmesi = "general";

function ayarlarModaliAc() {
  profilMenusunuAcKapat();
  aktifAyarSekmesi = "general";
  ayarlarSekmeListesiniCiz();
  ayarSekmesiniGoster("general");
  modalAc("ayarlar-overlay");
}

function ayarlarModaliKapat() {
  modalKapat("ayarlar-overlay");
}

function ayarlarSekmeListesiniCiz() {
  const liste = document.getElementById("ayarlar-sekme-listesi");
  liste.innerHTML = "";

  const hepsi = mevcutKullanici && mevcutKullanici.is_admin
    ? [...AYARLAR_SEKMELERI_HERKES, ...AYARLAR_SEKMELERI_ADMIN]
    : AYARLAR_SEKMELERI_HERKES;

  hepsi.forEach(sekme => {
    const btn = document.createElement("button");
    btn.textContent = sekme.etiket;
    btn.className = "ayarlar-sekme-btn" + (sekme.id === aktifAyarSekmesi ? " active" : "");
    btn.style.cssText = "text-align:left; padding:9px 10px; border:none; background:transparent; color:#ccc; cursor:pointer; font-size:13.5px; border-radius:8px;";
    btn.onclick = () => ayarSekmesiniGoster(sekme.id);
    liste.appendChild(btn);
  });
}

function ayarSekmesiniGoster(sekmeId) {
  aktifAyarSekmesi = sekmeId;
  ayarlarSekmeListesiniCiz();

  const icerik = document.getElementById("ayarlar-icerik");

  if (sekmeId === "general") {
    genelSekmesiniCiz(icerik);
  } else if (sekmeId === "account") {
    accountSekmesiniCiz(icerik);
  } else if (sekmeId === "usage") {
    usageSekmesiniCiz(icerik);
  } else if (sekmeId === "cache") {
    cacheSekmesiniCiz(icerik);
  } else if (sekmeId === "domains") {
    domainsSekmesiniCiz(icerik);
  } else if (sekmeId === "feedback") {
    feedbackSekmesiniCiz(icerik);
  } else {
    icerik.innerHTML = `<div style="color:#888; font-size:13px;">"${sekmeId}" sekmesi — içerik yakında eklenecek.</div>`;
  }
}

// ==================== ESC İLE KAPATMA + TAB ODAK TUZAĞI + GENEL KISAYOLLAR ====================
// NOT: Bu blok, chat/admin/auth dosyalarındaki modal kapatma fonksiyonlarına
// referans veriyor - app.js'nin index.html'de EN SON yüklenmesi ZORUNLU,
// aksi halde bu fonksiyonlar henüz tanımlanmamış olur (ReferenceError).

const ESC_KAPATMA_SIRASI = [
  { id: "kullanici-banla-overlay", kapat: kullaniciBanlaModaliKapat },
  { id: "ayarlar-overlay", kapat: ayarlarModaliKapat },
  { id: "oturum-sona-erdi-overlay", kapat: oturumSonaErdiKapat },
  { id: "geri-bildirim-yorum-overlay", kapat: geriBildirimYorumIptal },
  { id: "mesaj-duzenle-overlay", kapat: mesajDuzenleModaliKapat },
  { id: "klavye-kisayollari-overlay", kapat: klavyeKisayollariKapat },
  { id: "cache-tek-sil-overlay", kapat: cacheTekSilModaliKapat },
  { id: "cache-tumunu-sil-overlay", kapat: cacheTumunuSilModaliKapat },
  { id: "admin-panel-buyuk-overlay", kapat: adminPaneliKapat },
  { id: "admin-overlay", kapat: adminModalKapat },
  { id: "talimat-overlay", kapat: talimatOverlayKapat },
  { id: "sohbet-adi-overlay", kapat: sohbetAdiModaliKapat },
  { id: "sohbet-sil-overlay", kapat: sohbetSilModaliKapat },
];

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    for (const { id, kapat } of ESC_KAPATMA_SIRASI) {
      const el = document.getElementById(id);
      if (el && el.style.display === "flex") {
        kapat();
        return;
      }
    }
    return;
  }

  if (e.key === "Tab") {
    const acikOverlay = [...document.querySelectorAll('[role="dialog"]')]
      .find(el => el.style.display === "flex");
    if (!acikOverlay) return;

    const odaklanabilirler = [...acikOverlay.querySelectorAll(
      'button, input, textarea, a[href], [tabindex]:not([tabindex="-1"])'
    )].filter(el => !el.disabled && el.offsetParent !== null);
    if (odaklanabilirler.length === 0) return;

    const ilk = odaklanabilirler[0];
    const son = odaklanabilirler[odaklanabilirler.length - 1];

    if (e.shiftKey && document.activeElement === ilk) {
      e.preventDefault();
      son.focus();
    } else if (!e.shiftKey && document.activeElement === son) {
      e.preventDefault();
      ilk.focus();
    }
    return;
  }

  if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "k") {
    e.preventDefault();
    document.getElementById("sohbet-arama-input").focus();
    return;
  }

  if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "o") {
    e.preventDefault();
    yeniSohbetBaslat();
    input.focus();
    return;
  }

  const yaziYazmaAlaninda = document.activeElement && (
    document.activeElement.tagName === "INPUT" ||
    document.activeElement.tagName === "TEXTAREA"
  );

  if (e.key === "?" && !yaziYazmaAlaninda) {
    e.preventDefault();
    klavyeKisayollariAc();
    return;
  }
});

// ==================== BİLGİ MODALI ====================

function bilgiGoster(mesaj) {
  document.getElementById("bilgi-modal-mesaj").textContent = mesaj;
  document.getElementById("bilgi-modal-overlay").style.display = "flex";
}

function bilgiModalKapat() {
  document.getElementById("bilgi-modal-overlay").style.display = "none";
}

// ==================== UYGULAMA GİRİŞ NOKTASI ====================

function baslangicVerileriniYukle() {
  sohbetleriDeneyerekYukle();
  kotaDeneyerekYukle();
  domainleriYukle();
}

async function uygulamayiBaslat() {
  await urlSifirlamaTokeniniKontrolEt();
  if (_sifirlamaTokeni) return;

  const girisliMi = await oturumKontrolEt();
  if (girisliMi) {
    baslangicVerileriniYukle();
  }
}

uygulamayiBaslat();