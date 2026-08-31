// ==================== PAYLAŞILAN DURUM + DOM REFERANSLARI ====================

let konusmaGecmisi = [];
let mesajGecmisi = [];
let mesajGecmisiIndex = -1;
let mesajTaslak = "";
let tumSohbetler = [];

const chatArea = document.getElementById("chat-area");
const input = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");
const emptyState = document.getElementById("empty-state");
const sohbetListesi = document.getElementById("sohbet-listesi");
const durumDuyuru = document.getElementById("durum-duyuru");

function duyuruYap(metin) {
  durumDuyuru.textContent = "";
  setTimeout(() => { durumDuyuru.textContent = metin; }, 50);
}

// input textarea davranışı - sayfa yüklenir yüklenmez kuruluyor (orijinalde de öyleydi)
input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = input.scrollHeight + "px";
});

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    soruGonder();
    return;
  }

  const imlecBasta = input.selectionStart === 0 && input.selectionEnd === 0;
  const imlecSonda = input.selectionStart === input.value.length && input.selectionEnd === input.value.length;

  if (e.key === "ArrowUp" && imlecBasta && mesajGecmisi.length > 0) {
    e.preventDefault();
    if (mesajGecmisiIndex === -1) {
      mesajTaslak = input.value;
      mesajGecmisiIndex = mesajGecmisi.length - 1;
    } else if (mesajGecmisiIndex > 0) {
      mesajGecmisiIndex--;
    }
    input.value = mesajGecmisi[mesajGecmisiIndex];
    input.dispatchEvent(new Event("input"));
    input.setSelectionRange(0, 0);
  } else if (e.key === "ArrowDown" && imlecSonda && mesajGecmisiIndex !== -1) {
    e.preventDefault();
    if (mesajGecmisiIndex < mesajGecmisi.length - 1) {
      mesajGecmisiIndex++;
      input.value = mesajGecmisi[mesajGecmisiIndex];
    } else {
      mesajGecmisiIndex = -1;
      input.value = mesajTaslak;
    }
    input.dispatchEvent(new Event("input"));
    const uzunluk = input.value.length;
    input.setSelectionRange(uzunluk, uzunluk);
  }
});

// ==================== GERİ BİLDİRİM ====================

let geriBildirimBekleyenMesajId = null;

function geriBildirimAlaniOlustur(mesajId, mevcutTip) {
  const div = document.createElement("div");
  div.style.cssText = "margin-top:10px; display:flex; gap:4px;";
  div.dataset.mesajId = mesajId;

  const begeniBtn = document.createElement("button");
  begeniBtn.className = "geri-bildirim-btn" + (mevcutTip === "begeni" ? " secili-begeni" : "");
  begeniBtn.textContent = "👍";
  begeniBtn.setAttribute("aria-label", "Bu cevabı beğendim");
  begeniBtn.onclick = () => geriBildirimGonder(mesajId, "begeni", div);

  const begenmemeBtn = document.createElement("button");
  begenmemeBtn.className = "geri-bildirim-btn" + (mevcutTip === "begenmeme" ? " secili-begenmeme" : "");
  begenmemeBtn.textContent = "👎";
  begenmemeBtn.setAttribute("aria-label", "Bu cevabı beğenmedim");
  begenmemeBtn.onclick = () => geriBildirimBaslat(mesajId, div);

  div.appendChild(begeniBtn);
  div.appendChild(begenmemeBtn);
  return div;
}

async function geriBildirimGonder(mesajId, tip, konteynerDiv, yorum) {
  try {
    await fetch(`${API_BASE}/mesaj/${mesajId}/geri-bildirim`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tip: tip, yorum: yorum || null }),
    });
    konteynerDiv.querySelectorAll(".geri-bildirim-btn").forEach(b => {
      b.classList.remove("secili-begeni", "secili-begenmeme");
    });
    const hedefBtn = konteynerDiv.querySelector(tip === "begeni" ? ".geri-bildirim-btn:first-child" : ".geri-bildirim-btn:last-child");
    if (hedefBtn) hedefBtn.classList.add(tip === "begeni" ? "secili-begeni" : "secili-begenmeme");
    duyuruYap(tip === "begeni" ? "Cevap beğenildi olarak işaretlendi" : "Cevap beğenilmedi olarak işaretlendi");
  } catch (err) {
    console.error("Geri bildirim gönderilemedi:", err);
  }
}

function geriBildirimBaslat(mesajId, konteynerDiv) {
  geriBildirimBekleyenMesajId = { mesajId, konteynerDiv };
  document.getElementById("geri-bildirim-yorum-input").value = "";
  modalAc("geri-bildirim-yorum-overlay");
}

function geriBildirimYorumGonder() {
  if (!geriBildirimBekleyenMesajId) return;
  const yorum = document.getElementById("geri-bildirim-yorum-input").value.trim();
  const { mesajId, konteynerDiv } = geriBildirimBekleyenMesajId;
  geriBildirimGonder(mesajId, "begenmeme", konteynerDiv, yorum);
  modalKapat("geri-bildirim-yorum-overlay");
  geriBildirimBekleyenMesajId = null;
}

function geriBildirimYorumAtla() {
  if (!geriBildirimBekleyenMesajId) return;
  const { mesajId, konteynerDiv } = geriBildirimBekleyenMesajId;
  geriBildirimGonder(mesajId, "begenmeme", konteynerDiv);
  modalKapat("geri-bildirim-yorum-overlay");
  geriBildirimBekleyenMesajId = null;
}

function geriBildirimYorumIptal() {
  modalKapat("geri-bildirim-yorum-overlay");
  geriBildirimBekleyenMesajId = null;
}

// ==================== MESAJ DÜZENLEME ====================

let duzenlenecekMesajId = null;

function mesajDuzenlemeyeBaslat(mesajId, mevcutMetin) {
  duzenlenecekMesajId = mesajId;
  document.getElementById("mesaj-duzenle-input").value = mevcutMetin;
  modalAc("mesaj-duzenle-overlay");
}

function mesajDuzenleModaliKapat() {
  modalKapat("mesaj-duzenle-overlay");
  duzenlenecekMesajId = null;
}

async function mesajDuzenleGonder() {
  const yeniMetin = document.getElementById("mesaj-duzenle-input").value.trim();
  if (!yeniMetin || !duzenlenecekMesajId || !currentConversationId) return;

  const mesajId = duzenlenecekMesajId;
  mesajDuzenleModaliKapat();

  try {
    await fetch(`${API_BASE}/sohbet/${currentConversationId}/mesaj/${mesajId}/sonrasi`, {
      method: "DELETE",
    });
  } catch (err) {
    console.error("Mesaj silinemedi:", err);
    return;
  }

  await sohbetiAc(currentConversationId);
  input.value = yeniMetin;
  soruGonder();
}

function kullaniciMesajinaDuzenleEkle(msgDiv, mesajId, mesajMetni) {
  const bubble = msgDiv.querySelector(".bubble");
  if (!bubble || bubble.querySelector(".mesaj-duzenle-btn")) return;
  const duzenleBtn = document.createElement("button");
  duzenleBtn.className = "mesaj-duzenle-btn";
  duzenleBtn.textContent = "✎ Düzenle";
  duzenleBtn.setAttribute("aria-label", "Bu mesajı düzenle");
  duzenleBtn.style.cssText = "margin-top:6px; font-size:10.5px; padding:2px 8px; border-radius:6px; border:1px solid #555; background:transparent; color:#bbb; cursor:pointer; display:block;";
  duzenleBtn.onclick = () => mesajDuzenlemeyeBaslat(mesajId, mesajMetni);
  bubble.appendChild(duzenleBtn);
}

// ==================== MESAJ BALONU OLUŞTURMA ====================

function mesajEkle(rol, icerik, kaynaklar, kullanilanToollar, mesajId, mevcutGeriBildirim, gorseller, kanitSentezi) {
  const guncelEmptyState = document.getElementById("empty-state");
  if (guncelEmptyState) guncelEmptyState.remove();

  const msgDiv = document.createElement("div");
  msgDiv.className = "message " + rol;

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = rol === "user" ? "S" : "AI";

  const bubble = document.createElement("div");
  bubble.className = "bubble";

  if (rol === "user" && mesajId) {
    const duzenleBtn = document.createElement("button");
    duzenleBtn.className = "mesaj-duzenle-btn";
    duzenleBtn.textContent = "✎ Düzenle";
    duzenleBtn.setAttribute("aria-label", "Bu mesajı düzenle");
    duzenleBtn.style.cssText = "margin-top:6px; font-size:10.5px; padding:2px 8px; border-radius:6px; border:1px solid #555; background:transparent; color:#bbb; cursor:pointer; display:block;";
    duzenleBtn.onclick = () => mesajDuzenlemeyeBaslat(mesajId, icerik);
    bubble.appendChild(duzenleBtn);
  }

  if (rol === "assistant") {
    bubble.innerHTML = DOMPurify.sanitize(marked.parse(icerik));
  } else {
    bubble.textContent = icerik;
  }

  if (kaynaklar && kaynaklar.length > 0) {
    const srcDiv = document.createElement("div");
    srcDiv.className = "sources";
    const srcTitle = document.createElement("div");
    srcTitle.className = "sources-title";
    srcTitle.textContent = "Kaynaklar";
    srcDiv.appendChild(srcTitle);
    kaynaklar.forEach(k => {
      const a = document.createElement("a");
      a.className = "source-link";
      a.href = k.link;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "↗ " + k.title;
      a.setAttribute("aria-label", `${k.title} (yeni sekmede açılır)`);
      srcDiv.appendChild(a);
    });
    bubble.appendChild(srcDiv);
  }

  if (gorseller && gorseller.length > 0) {
    gorseller.forEach(g => gorseliBalonaEkle(bubble, g));
  }

  if (rol === "assistant" && kanitSentezi) {
    kanitSentezineEkle(bubble, kanitSentezi, kaynaklar);
  }

  if (rol === "assistant" && kullanilanToollar && kullanilanToollar.length > 0) {
    const detay = document.createElement("details");
    detay.style.marginTop = "10px";
    detay.style.fontSize = "12px";
    detay.style.color = "#888";

    const ozet = document.createElement("summary");
    ozet.style.cursor = "pointer";
    ozet.textContent = "🔍 Nasıl bulundu";
    detay.appendChild(ozet);

    const liste = document.createElement("div");
    liste.style.marginTop = "6px";
    liste.style.paddingLeft = "12px";
    kullanilanToollar.forEach(t => {
      const satir = document.createElement("div");
      satir.textContent = t;
      liste.appendChild(satir);
    });
    detay.appendChild(liste);
    bubble.appendChild(detay);
  }

  if (rol === "assistant") {
    if (mesajId) {
      bubble.appendChild(geriBildirimAlaniOlustur(mesajId, mevcutGeriBildirim));
    }
    const dogrulaBtn = document.createElement("button");
    dogrulaBtn.textContent = "✓ Doğrula";
    dogrulaBtn.style.cssText = "margin-top:10px; font-size:11px; padding:4px 10px; border-radius:6px; border:1px solid #ddd; background:white; color:#666; cursor:pointer; display:block;";
    dogrulaBtn.onclick = () => dogrulaTikla(dogrulaBtn);
    bubble.appendChild(dogrulaBtn);
  }

  msgDiv.appendChild(avatar);
  msgDiv.appendChild(bubble);
  chatArea.appendChild(msgDiv);
  chatArea.scrollTop = chatArea.scrollHeight;
  return msgDiv;
}

function yaziyorGoster() {
  const msgDiv = document.createElement("div");
  msgDiv.className = "message assistant";
  msgDiv.id = "typing-indicator";

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = "AI";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = '<div class="typing" role="status" aria-label="Yanıt hazırlanıyor"><span></span><span></span><span></span></div>';

  msgDiv.appendChild(avatar);
  msgDiv.appendChild(bubble);
  chatArea.appendChild(msgDiv);
  chatArea.scrollTop = chatArea.scrollHeight;
}

function yaziyorGizle() {
  const el = document.getElementById("typing-indicator");
  if (el) el.remove();
}

// ==================== SOHBET YÖNETİMİ ====================

async function sohbetleriYukle() {
  try {
    const response = await fetch(`${API_BASE}/sohbetler`);
    const data = await response.json();
    tumSohbetler = data.sohbetler;
    sohbetListesiniFiltreleVeCiz();
  } catch (err) {
    console.error("Sohbetler yüklenemedi:", err);
  }
}

function sohbetListesiniFiltreleVeCiz() {
  const arama = document.getElementById("sohbet-arama-input").value.trim().toLowerCase();
  const filtrelenmis = arama
    ? tumSohbetler.filter(s => (s.baslik || "").toLowerCase().includes(arama))
    : tumSohbetler;
  sohbetListesiniCiz(filtrelenmis);

  if (arama && filtrelenmis.length === 0) {
    sohbetListesi.innerHTML = '<div style="padding:12px; font-size:12.5px; color:#777; text-align:center;">Eşleşen sohbet bulunamadı.</div>';
  }
}

function sohbetListesiniCiz(sohbetler) {
  sohbetListesi.innerHTML = "";
  sohbetler.forEach(s => {
    const item = document.createElement("div");
    item.className = "sohbet-item" + (s.id === currentConversationId ? " active" : "");

    const baslikSpan = document.createElement("span");
    baslikSpan.className = "sohbet-baslik";
    baslikSpan.textContent = s.baslik || "Yeni sohbet";
    baslikSpan.setAttribute("role", "button");
    baslikSpan.setAttribute("tabindex", "0");
    baslikSpan.setAttribute("aria-label", `Sohbeti aç: ${s.baslik || "Yeni sohbet"}`);
    if (s.id === currentConversationId) baslikSpan.setAttribute("aria-current", "true");
    baslikSpan.onclick = () => sohbetiAc(s.id);
    baslikSpan.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        sohbetiAc(s.id);
      }
    };

    const aksiyonlar = document.createElement("div");
    aksiyonlar.className = "sohbet-aksiyonlar";

    const duzenleBtn = document.createElement("button");
    duzenleBtn.className = "sohbet-aksiyon-btn";
    duzenleBtn.textContent = "✎";
    duzenleBtn.title = "Adını değiştir";
    duzenleBtn.setAttribute("aria-label", `${s.baslik || "Sohbet"} adını değiştir`);
    duzenleBtn.onclick = (e) => { e.stopPropagation(); sohbetAdiniDuzenle(s.id, s.baslik || ""); };

    const silBtn = document.createElement("button");
    silBtn.className = "sohbet-aksiyon-btn";
    silBtn.textContent = "🗑";
    silBtn.title = "Sohbeti sil";
    silBtn.setAttribute("aria-label", `${s.baslik || "Sohbet"} sohbetini sil`);
    silBtn.onclick = (e) => { e.stopPropagation(); sohbetiSil(s.id); };

    aksiyonlar.appendChild(duzenleBtn);
    aksiyonlar.appendChild(silBtn);
    item.appendChild(baslikSpan);
    item.appendChild(aksiyonlar);
    sohbetListesi.appendChild(item);
  });
}

let duzenlenecekSohbetId = null;
let silinecekSohbetId = null;

function sohbetAdiniDuzenle(conversationId, mevcutBaslik) {
  duzenlenecekSohbetId = conversationId;
  document.getElementById("sohbet-adi-input").value = mevcutBaslik;
  modalAc("sohbet-adi-overlay");
}

function sohbetAdiModaliKapat() {
  modalKapat("sohbet-adi-overlay");
  duzenlenecekSohbetId = null;
}

async function sohbetAdiniKaydet() {
  const yeniBaslik = document.getElementById("sohbet-adi-input").value.trim();
  if (!yeniBaslik || !duzenlenecekSohbetId) return;
  try {
    await fetch(`${API_BASE}/sohbet/${duzenlenecekSohbetId}/baslik`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ baslik: yeniBaslik }),
    });
    sohbetAdiModaliKapat();
    sohbetleriYukle();
  } catch (err) {
    console.error("Sohbet adı güncellenemedi:", err);
  }
}

function sohbetiSil(conversationId) {
  silinecekSohbetId = conversationId;
  modalAc("sohbet-sil-overlay");
}

function sohbetSilModaliKapat() {
  modalKapat("sohbet-sil-overlay");
  silinecekSohbetId = null;
}

async function sohbetSilOnayla() {
  if (!silinecekSohbetId) return;
  const id = silinecekSohbetId;
  try {
    await fetch(`${API_BASE}/sohbet/${id}`, { method: "DELETE" });
    sohbetSilModaliKapat();
    if (id === currentConversationId) {
      yeniSohbetBaslat();
    } else {
      sohbetleriYukle();
    }
  } catch (err) {
    console.error("Sohbet silinemedi:", err);
  }
}

async function sohbetiAc(conversationId) {
  currentConversationId = conversationId;

  chatArea.innerHTML = "";
  konusmaGecmisi = [];

  try {
    const response = await fetch(`${API_BASE}/sohbet/${conversationId}`);
    const data = await response.json();

    if (data.mesajlar.length === 0) {
      chatArea.innerHTML = bosDurumHtmlUret();
    } else {
      data.mesajlar.forEach(m => {
        mesajEkle(m.rol, m.icerik, m.kaynaklar, m.araclar, m.id, m.geri_bildirim, m.gorseller, m.kanit_sentezi);
        konusmaGecmisi.push({ rol: m.rol, icerik: m.icerik });
      });
    }
  } catch (err) {
    console.error("Sohbet yüklenemedi:", err);
  }

  sohbetleriYukle();
}

function bosDurumHtmlUret() {
  return `
    <div class="empty-state" id="empty-state">
      <h2>Bugün ne araştırmak istersin?</h2>
      <p>Toplanan makaleler arasında arama yapıp sana özetleyeyim.</p>
      <div style="display:flex; flex-wrap:wrap; gap:8px; justify-content:center; margin-top:20px; max-width:520px; margin-left:auto; margin-right:auto;">
        <button class="ornek-soru-btn" onclick="ornekSoruSec('AI agent hakkında ne var')">AI agent hakkında ne var</button>
        <button class="ornek-soru-btn" onclick="ornekSoruSec('Son 5 makaleyi özetle')">Son 5 makaleyi özetle</button>
        <button class="ornek-soru-btn" onclick="ornekSoruSec('Bu hafta kaç makale eklendi')">Bu hafta kaç makale eklendi</button>
        <button class="ornek-soru-btn" onclick="ornekSoruSec('TechCrunch\\'ta neler var')">TechCrunch'ta neler var</button>
      </div>
    </div>
  `;
}

function ornekSoruSec(soru) {
  input.value = soru;
  input.dispatchEvent(new Event("input"));
  input.focus();
}

function yeniSohbetBaslat() {
  currentConversationId = null;
  konusmaGecmisi = [];
  chatArea.innerHTML = bosDurumHtmlUret();
  sohbetleriYukle();
}

document.getElementById("sohbet-arama-input").addEventListener("input", () => {
  sohbetListesiniFiltreleVeCiz();
});

// ==================== KULLANIM BARI ====================

function kullanimBarGuncelle(data) {
  const yuzde = Math.min(100, Math.round((data.kullanilan / data.limit) * 100));
  const bar = document.getElementById("kullanim-bar");
  bar.style.width = yuzde + "%";
  bar.style.background = yuzde > 90 ? "#c0392b" : (yuzde > 70 ? "#BA7517" : "#10a37f");
  document.getElementById("kullanim-metin").textContent = `${data.kullanilan} / ${data.limit} istek`;
  const progressbar = document.getElementById("kullanim-progressbar");
  progressbar.setAttribute("aria-valuenow", String(yuzde));
  progressbar.setAttribute("aria-valuemin", "0");
  progressbar.setAttribute("aria-valuemax", "100");
  progressbar.setAttribute("aria-valuetext", `${data.kullanilan} / ${data.limit} istek kullanıldı`);

  if (data.sifirlanma_zamani) {
    const sifirlanma = new Date(data.sifirlanma_zamani);
    const saat = sifirlanma.toLocaleString("tr-TR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    document.getElementById("kullanim-sifirlanma").textContent = `Sıfırlanma: ${saat}`;
  }
}

async function kullanimLimitiYukle() {
  try {
    const response = await fetch(`${API_BASE}/kullanim-limiti`);
    const data = await response.json();
    kullanimBarGuncelle(data);
  } catch (err) {
    console.error("Kullanım limiti yüklenemedi:", err);
  }
}

function canliBalonOlustur() {
  const guncelEmptyState = document.getElementById("empty-state");
  if (guncelEmptyState) guncelEmptyState.remove();
  const msgDiv = document.createElement("div");
  msgDiv.className = "message assistant";
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = "AI";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = '<div class="arac-rozeti" style="font-size:11px; color:#888; margin-bottom:6px;" role="status"></div><div class="canli-metin"></div>';
  msgDiv.appendChild(avatar);
  msgDiv.appendChild(bubble);
  chatArea.appendChild(msgDiv);
  chatArea.scrollTop = chatArea.scrollHeight;
  return { msgDiv, bubble };
}

function aracRozetiGuncelle(bubble, metin) {
  const rozet = bubble.querySelector(".arac-rozeti");
  if (rozet) rozet.textContent = metin;
}

function balonuTamamla(bubble, olay) {
  const rozet = bubble.querySelector(".arac-rozeti");
  if (rozet) rozet.remove();
  bubble.querySelector(".canli-metin").innerHTML = DOMPurify.sanitize(marked.parse(olay.cevap));

  if (olay.kaynaklar && olay.kaynaklar.length > 0) {
    const srcDiv = document.createElement("div");
    srcDiv.className = "sources";
    const srcTitle = document.createElement("div");
    srcTitle.className = "sources-title";
    srcTitle.textContent = "Kaynaklar";
    srcDiv.appendChild(srcTitle);
    olay.kaynaklar.forEach(k => {
      const a = document.createElement("a");
      a.className = "source-link";
      a.href = k.link;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "↗ " + k.title;
      a.setAttribute("aria-label", `${k.title} (yeni sekmede açılır)`);
      srcDiv.appendChild(a);
    });
    bubble.appendChild(srcDiv);
  }

  if (olay.kanit_sentezi) {
    kanitSentezineEkle(bubble, olay.kanit_sentezi, olay.kaynaklar);
  }

  if (olay.kullanilan_toollar && olay.kullanilan_toollar.length > 0) {
    const detay = document.createElement("details");
    detay.style.cssText = "margin-top:10px; font-size:12px; color:#888;";
    const ozet = document.createElement("summary");
    ozet.style.cursor = "pointer";
    ozet.textContent = "🔍 Nasıl bulundu";
    detay.appendChild(ozet);
    const liste = document.createElement("div");
    liste.style.cssText = "margin-top:6px; padding-left:12px;";
    olay.kullanilan_toollar.forEach(t => {
      const satir = document.createElement("div");
      satir.textContent = t;
      liste.appendChild(satir);
    });
    detay.appendChild(liste);
    bubble.appendChild(detay);
  }

  if (olay.token_kullanimi) {
    const tokenDiv = document.createElement("div");
    tokenDiv.style.cssText = "margin-top:8px; font-size:10.5px; color:#aaa; cursor:help;";
    tokenDiv.title = "Bu sayı, cevabı üretirken modelin yaptığı LLM isteklerinin toplamıdır (ör. hangi aracı kullanacağına karar verme + nihai cevabı yazma adımları).";
    tokenDiv.textContent = `~${olay.token_kullanimi.toplam} token · ${olay.token_kullanimi.cagri_sayisi} model isteği`;
    bubble.appendChild(tokenDiv);
  }

  if (olay.mesaj_id) {
    bubble.appendChild(geriBildirimAlaniOlustur(olay.mesaj_id, null));
  }

  const dogrulaBtn = document.createElement("button");
  dogrulaBtn.textContent = "✓ Doğrula";
  dogrulaBtn.style.cssText = "margin-top:10px; font-size:11px; padding:4px 10px; border-radius:6px; border:1px solid #ddd; background:white; color:#666; cursor:pointer; display:block;";
  dogrulaBtn.onclick = () => dogrulaTikla(dogrulaBtn);
  bubble.appendChild(dogrulaBtn);

  duyuruYap("Yeni cevap geldi.");
}

function ekleMenusuAcKapat(event) {
  if (event) event.stopPropagation();
  const menu = document.getElementById("ekle-menusu");
  menu.style.display = menu.style.display === "block" ? "none" : "block";
}
document.addEventListener("click", () => {
  document.getElementById("ekle-menusu").style.display = "none";
});

// ==================== SORU GÖNDERME ====================

async function soruGonder() {
  const soru = input.value.trim();
  if (!soru) return;

  if (mesajGecmisi[mesajGecmisi.length - 1] !== soru) {
    mesajGecmisi.push(soru);
  }
  mesajGecmisiIndex = -1;
  mesajTaslak = "";

  if (!currentConversationId) {
    try {
      const yeniResponse = await fetch(`${API_BASE}/sohbet`, { method: "POST" });
      const yeniData = await yeniResponse.json();
      currentConversationId = yeniData.conversation_id;
    } catch (err) {
      console.error("Yeni sohbet oluşturulamadı:", err);
      return;
    }
  }

  const kullaniciMsgDiv = mesajEkle("user", soru);
  konusmaGecmisi.push({ rol: "user", icerik: soru });

  input.value = "";
  input.style.height = "auto";
  sendBtn.disabled = true;

  let bubble;
  let biriktirilenMetin = "";

  try {
    // Bug düzeltme: canliBalonOlustur() önceden try/catch DIŞINDAYDI - hata
    // fırlatırsa sendBtn.disabled=true olarak SONSUZA KADAR kilitli kalıyordu
    // (finally'ye hiç ulaşılmıyordu). "Gönder bazen çalışmıyor" şikayetinin
    // en olası kaynağı buydu.
    ({ bubble } = canliBalonOlustur());

    const response = await fetch(`${API_BASE}/sor-stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        soru: soru,
        gecmis: konusmaGecmisi,
        conversation_id: currentConversationId,
        kullanici_talimati: kullaniciTalimati || null,
        aktif_domain: seciliDomain || null,
      }),
    });
    if (!response.ok) {
      throw new Error(String(response.status));
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let tampon = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      tampon += decoder.decode(value, { stream: true });

      const parcalar = tampon.split("\n\n");
      tampon = parcalar.pop();

      for (const parca of parcalar) {
        if (!parca.startsWith("data: ")) continue;
        const olay = JSON.parse(parca.slice(6));
        if (olay.tip === "user_mesaj_id") {
          kullaniciMesajinaDuzenleEkle(kullaniciMsgDiv, olay.mesaj_id, soru);
        } else if (olay.tip === "tool_start") {
          aracRozetiGuncelle(bubble, `🔎 ${olay.tool} çalışıyor...`);
        } else if (olay.tip === "token") {
          biriktirilenMetin += olay.metin;
          bubble.querySelector(".canli-metin").innerHTML = DOMPurify.sanitize(marked.parse(biriktirilenMetin));
          chatArea.scrollTop = chatArea.scrollHeight;
        } else if (olay.tip === "gorsel") {
          gorseliBalonaEkle(bubble, olay);
          chatArea.scrollTop = chatArea.scrollHeight;
        } else if (olay.tip === "final") {
          balonuTamamla(bubble, olay);
          konusmaGecmisi.push({ rol: "assistant", icerik: olay.cevap });
          sohbetleriYukle();
          kullanimLimitiYukle();
        }
      }
    }
  } catch (err) {
    console.error(err);
    let hataMetni = "Bir hata oluştu, sunucuya ulaşılamıyor.";
    if (err instanceof TypeError) {
      hataMetni = "⚠ Sunucuya bağlanılamıyor. İnternet bağlantını veya backend'in çalışıp çalışmadığını kontrol et.";
    } else if (err.message === "403") {
      hataMetni = "⚠ Soru sorabilmek için e-postanı doğrulaman gerekiyor. Gelen kutunu kontrol et.";
    } else if (err.message === "401") {
      hataMetni = "⚠ Oturumun sona ermiş olabilir. Sayfayı yenileyip tekrar giriş yap.";
    } else if (err.message && err.message.includes("429")) {
      hataMetni = "⚠ Günlük kullanım kotası dolmuş olabilir. Sol alttaki Kullanım Limiti'ni kontrol et.";
    } else if (err.message && err.message.startsWith("5")) {
      hataMetni = "⚠ Sunucuda bir hata oluştu. Birkaç saniye sonra tekrar dene.";
    }
    if (bubble) {
      bubble.querySelector(".canli-metin").textContent = hataMetni;
    }
    duyuruYap(hataMetni);
  } finally {
    sendBtn.disabled = false;
  }
}

// ==================== KULLANICI TALİMATI ====================

let kullaniciTalimati = localStorage.getItem("kullaniciTalimati") || "";

function talimatModalAc() {
  document.getElementById("talimat-input").value = kullaniciTalimati;
  modalAc("talimat-overlay");
}

function talimatOverlayKapat() {
  modalKapat("talimat-overlay");
}

function talimatKaydet() {
  kullaniciTalimati = document.getElementById("talimat-input").value.trim();
  localStorage.setItem("kullaniciTalimati", kullaniciTalimati);
  modalKapat("talimat-overlay");
}

function talimatTemizle() {
  kullaniciTalimati = "";
  localStorage.setItem("kullaniciTalimati", "");
  document.getElementById("talimat-input").value = "";
  modalKapat("talimat-overlay");
}

async function dogrulaTikla(btn) {
  btn.disabled = true;
  btn.textContent = "Doğrulanıyor...";

  try {
    const response = await fetch(API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ soru: "doğrula", gecmis: [], conversation_id: currentConversationId }),
    });
    const data = await response.json();

    const sonucDiv = document.createElement("div");
    sonucDiv.style.cssText = "margin-top:8px; padding:10px; background:#f7f7f8; border-radius:8px; font-size:12px; color:#444; white-space:pre-wrap;";
    sonucDiv.setAttribute("role", "status");
    sonucDiv.textContent = data.cevap;
    btn.parentElement.appendChild(sonucDiv);
    btn.remove();
    kullanimLimitiYukle();
  } catch (err) {
    btn.textContent = "Hata oluştu";
  }
}

// ==================== BAŞLANGIÇ (yeniden deneme mantıklı yükleyiciler) ====================

function sohbetListesiIskeletGoster() {
  sohbetListesi.innerHTML = Array(4).fill('<div class="skeleton-item"></div>').join("");
}

async function sohbetleriDeneyerekYukle(deneme = 0) {
  if (deneme === 0) sohbetListesiIskeletGoster();
  try {
    const response = await fetch(`${API_BASE}/sohbetler`);
    if (!response.ok) throw new Error("yanıt başarısız");
    const data = await response.json();
    tumSohbetler = data.sohbetler;
    sohbetListesiniFiltreleVeCiz();
  } catch (err) {
    if (deneme < 5) {
      setTimeout(() => sohbetleriDeneyerekYukle(deneme + 1), 1000);
    } else {
      sohbetListesi.innerHTML = '<div style="padding:12px; font-size:12px; color:#e07a6b; text-align:center;">Sohbetler yüklenemedi. Sayfayı yenile.</div>';
      console.error("Sohbetler birkaç denemeden sonra yüklenemedi:", err);
    }
  }
}

async function kotaDeneyerekYukle(deneme = 0) {
  try {
    const response = await fetch(`${API_BASE}/hesabim/kullanim`);
    if (!response.ok) throw new Error("yanıt başarısız");
    const data = await response.json();
    kullanimBarGuncelle(data);
  } catch (err) {
    if (deneme < 5) {
      setTimeout(() => kotaDeneyerekYukle(deneme + 1), 1000);
    } else {
      console.error("Kullanım limiti birkaç denemeden sonra yüklenemedi:", err);
    }
  }
}

// ==================== DOMAIN SEÇİCİ ====================

let seciliDomain = localStorage.getItem("seciliDomain") || "";

async function domainleriYukle() {
  try {
    const response = await fetch(`${API_BASE}/domainler`);
    const data = await response.json();
    const secici = document.getElementById("domain-secici");
    // Bug düzeltme: bu fonksiyon birden fazla kez çağrılabiliyor (her giriş/
    // kayıt sonrası), eski seçenekleri temizlemeden ekliyordu - liste
    // katlanarak büyüyordu. "Tüm Alanlar" varsayılanı DIŞINDA her şeyi silip
    // yeniden dolduruyoruz.
    secici.innerHTML = '<option value="">Tüm Alanlar</option>';
    data.domainler.forEach(d => {
      const opt = document.createElement("option");
      opt.value = d.name;
      opt.textContent = d.display_name;
      secici.appendChild(opt);
    });
    secici.value = seciliDomain;
  } catch (err) {
    console.error("Domainler yüklenemedi:", err);
  }
}

function domainSecildi() {
  seciliDomain = document.getElementById("domain-secici").value;
  localStorage.setItem("seciliDomain", seciliDomain);
}