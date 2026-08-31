// C-R3: Tıp domain'inde, birden fazla kaynak dönen cevaplarda her kaynağın
// cevaba göre duruşunu (destekliyor/çelişiyor/farklı bulgu/nötr) gösteren rozet.
// images.js ile AYNI desen: bubble'a eklenen bağımsız bir alt-bileşen,
// hem canlı akış (balonuTamamla) hem geçmiş yükleme (mesajEkle) tarafından çağrılır.

const KANIT_DURUS_ETIKETLERI = {
  destekliyor: { emoji: "✅", renk: "#1a7f4b", metin: "Destekliyor" },
  celisiyor: { emoji: "⚠️", renk: "#c0392b", metin: "Çelişiyor" },
  farkli_bulgu: { emoji: "🔀", renk: "#BA7517", metin: "Farklı bulgu" },
  notr: { emoji: "◽", renk: "#888", metin: "Nötr" },
};

function kanitSentezineOzetMetniUret(kanitSentezi) {
  const sayaclar = {};
  kanitSentezi.forEach(k => {
    sayaclar[k.durus] = (sayaclar[k.durus] || 0) + 1;
  });
  return Object.entries(sayaclar)
    .map(([durus, adet]) => {
      const etiket = KANIT_DURUS_ETIKETLERI[durus] || { emoji: "•", metin: durus };
      return `${etiket.emoji} ${adet} ${etiket.metin.toLowerCase()}`;
    })
    .join(" · ");
}

function kanitSentezineEkle(bubble, kanitSentezi, kaynaklar) {
  if (!kanitSentezi || kanitSentezi.length === 0) return;

  // link -> title haritası: kanit_sentezi sadece link taşıyor, başlığı
  // aynı cevabın kaynaklar listesinden eşliyoruz (ikinci bir sorgu gerekmez).
  const kaynakBaslikHaritasi = {};
  (kaynaklar || []).forEach(k => { kaynakBaslikHaritasi[k.link] = k.title; });

  const detay = document.createElement("details");
  detay.className = "kanit-sentezi";
  detay.style.cssText = "margin-top:10px; padding-top:10px; border-top:1px solid #eee;";

  const ozet = document.createElement("summary");
  ozet.style.cssText = "cursor:pointer; font-size:12px; color:#666; font-weight:500;";
  ozet.textContent = `🧪 Kanıt sentezi — ${kanitSentezineOzetMetniUret(kanitSentezi)}`;
  detay.appendChild(ozet);

  const liste = document.createElement("div");
  liste.style.cssText = "margin-top:8px; display:flex; flex-direction:column; gap:8px;";

  kanitSentezi.forEach(k => {
    const etiket = KANIT_DURUS_ETIKETLERI[k.durus] || { emoji: "•", renk: "#888", metin: k.durus };
    const satir = document.createElement("div");
    satir.style.cssText = "font-size:12px; line-height:1.5;";

    // innerHTML DEĞİL - k.gerekce ve başlık LLM/DB'den geliyor, textContent
    // ile kuruyoruz (documents.js/images.js'teki güvenli DOM inşa deseniyle aynı).
    const ustSatir = document.createElement("div");
    ustSatir.style.cssText = `font-weight:600; color:${etiket.renk};`;
    ustSatir.textContent = `${etiket.emoji} ${etiket.metin} — ${kaynakBaslikHaritasi[k.link] || k.link}`;
    satir.appendChild(ustSatir);

    if (k.gerekce) {
      const gerekceDiv = document.createElement("div");
      gerekceDiv.style.cssText = "color:#888; margin-top:2px;";
      gerekceDiv.textContent = k.gerekce;
      satir.appendChild(gerekceDiv);
    }

    liste.appendChild(satir);
  });

  detay.appendChild(liste);
  bubble.appendChild(detay);
}