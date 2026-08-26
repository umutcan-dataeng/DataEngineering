async function belgeYukle(dosya) {
  if (!dosya) return;
  document.getElementById("pdf-dosya-input").value = "";  // aynı dosyayı tekrar seçebilmek için

  if (dosya.type !== "application/pdf") {
    mesajEkle("assistant", "⚠️ Sadece PDF dosyaları kabul ediliyor.", null, null, null, null);
    return;
  }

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

  const onizleme = document.getElementById("pdf-onizleme");
  document.getElementById("pdf-onizleme-ad").textContent = dosya.name;
  document.getElementById("pdf-onizleme-durum").textContent = "⏳";
  onizleme.style.display = "flex";

  const formData = new FormData();
  formData.append("dosya", dosya);
  formData.append("conversation_id", currentConversationId);

  try {
    const response = await fetch(`${API_BASE}/belge-yukle`, {
      method: "POST",
      credentials: "include",
      body: formData,
    });
    if (!response.ok) {
      const hata = await response.json().catch(() => ({}));
      throw new Error(hata.detail || String(response.status));
    }
    const veri = await response.json();

    const konular = (veri.alt_konular || []).map(k => `- ${k}`).join("\n");
    const onayMetni =
      `📎 **${veri.dosya_adi}** yüklendi (${veri.belge_turu || "belge"}).\n\n` +
      `**Özet:** ${veri.ozet || "—"}\n\n` +
      (konular ? `**Öne çıkan konular:**\n${konular}\n\n` : "") +
      `Artık bu belge hakkında soru sorabilir veya literatürle/emsallerle karşılaştırmasını isteyebilirsin.`;

    mesajEkle("assistant", onayMetni, null, null, null, null);
  } catch (err) {
    console.error("Belge yüklenemedi:", err);
    mesajEkle("assistant", `⚠️ Belge yüklenemedi: ${err.message}`, null, null, null, null);
  } finally {
    onizleme.style.display = "none";
  }
}

function surukleBirakKur() {
  const alan = document.getElementById("main-chat");
  let surukleSayaci = 0;

  alan.addEventListener("dragenter", (e) => {
    e.preventDefault();
    surukleSayaci++;
    alan.style.outline = "2px dashed #1a7f4b";
    alan.style.outlineOffset = "-4px";
  });
  alan.addEventListener("dragleave", (e) => {
    e.preventDefault();
    surukleSayaci--;
    if (surukleSayaci <= 0) {
      alan.style.outline = "none";
      surukleSayaci = 0;
    }
  });
  alan.addEventListener("dragover", (e) => e.preventDefault());
  alan.addEventListener("drop", (e) => {
    e.preventDefault();
    surukleSayaci = 0;
    alan.style.outline = "none";
    const dosya = e.dataTransfer.files[0];
    if (dosya) belgeYukle(dosya);
  });
}
surukleBirakKur();