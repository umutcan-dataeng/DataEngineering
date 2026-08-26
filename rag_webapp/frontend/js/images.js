const GORSEL_TIP_ETIKETI = {
  tablo: "📊 Tablo",
  grafik_diyagram: "📈 Grafik/Diyagram",
  tibbi_gorsel: "🩺 Tıbbi Görsel (AI yorumu - tanı değildir)",
  diger: "🖼️ Görsel",
};

function gorselLightboxAc(src) {
  document.getElementById("gorsel-lightbox-img").src = src;
  document.getElementById("gorsel-lightbox").style.display = "flex";
}

function gorselLightboxKapat() {
  document.getElementById("gorsel-lightbox").style.display = "none";
  document.getElementById("gorsel-lightbox-img").src = "";
}

function gorseliBalonaEkle(bubble, olay) {
  const kapsayici = document.createElement("div");
  kapsayici.style.cssText = "margin-top:10px; padding:10px; background:#2a2a2a; border-radius:10px; max-width:420px;";

  const etiket = document.createElement("div");
  etiket.style.cssText = "font-size:11px; color:#999; margin-bottom:6px; font-weight:600;";
  etiket.textContent = GORSEL_TIP_ETIKETI[olay.gorsel_tipi] || GORSEL_TIP_ETIKETI.diger;
  kapsayici.appendChild(etiket);

  const img = document.createElement("img");
  img.src = `data:${olay.mime};base64,${olay.base64}`;
  img.style.cssText = "max-width:100%; border-radius:6px; display:block; cursor:zoom-in;";
  img.alt = olay.aciklama ? olay.aciklama.slice(0, 100) : "Belgeden görsel";
  img.onclick = () => gorselLightboxAc(img.src);
  kapsayici.appendChild(img);

  if (olay.aciklama) {
    const aciklamaDiv = document.createElement("div");
    aciklamaDiv.style.cssText = "margin-top:8px; font-size:12.5px; color:#ccc; line-height:1.5;";
    aciklamaDiv.textContent = olay.aciklama;
    kapsayici.appendChild(aciklamaDiv);

    if (olay.gorsel_tipi === "tibbi_gorsel") {
      const uyari = document.createElement("div");
      uyari.style.cssText = "margin-top:6px; font-size:11px; color:#e0a030;";
      uyari.textContent = "⚠️ Bu bir yapay zeka yorumudur, tıbbi teşhis değildir.";
      kapsayici.appendChild(uyari);
    }
  }

  bubble.appendChild(kapsayici);
}