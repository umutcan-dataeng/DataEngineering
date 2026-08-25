import contextvars

_aktif_conversation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aktif_conversation_id", default=None
)

_aktif_domain: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aktif_domain", default=None
)

_aktif_kullanici_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aktif_kullanici_id", default=None
)

# DÜZELTME: contextvar YERİNE conversation_id anahtarlı paylaşılan sözlük -
# sohbet_baglam_deposu/sohbet_cevap_deposu ile AYNI desen.
# Sebep: agent_bu_istek.run() LlamaIndex tarafından AYRI bir asyncio Task'ı
# olarak çalıştırılıyor. Bu alt Task, üst Task'ın context'ini oluşturulduğu
# anda KOPYALAR (bu yüzden _aktif_conversation_id.get() alt Task'ta çalışıyor),
# ama alt Task'ın YAPTIĞI DEĞİŞİKLİKLER üst Task'a GERİ AKMAZ - contextvar'ın
# temel bir sınırlaması. Sözlük ise paylaşılan bir NESNE olduğu için Task
# sınırını tanımıyor, iki taraf da aynı nesneye bakıyor.
_gorsel_yuku_deposu: dict[str, dict] = {}

# D2/agent akışı: bir isteğin bağlam parçaları ve nihai cevabı, "doğrula"
# komutuyla SONRAKİ istekte tekrar okunabilsin diye conversation_id anahtarıyla
# saklanır. main.py'de moduel seviyesindeydi.
sohbet_baglam_deposu: dict[str, list[str]] = {}
sohbet_cevap_deposu: dict[str, str] = {}


def son_gorsel_yukunu_al_ve_temizle(conversation_id: str | None) -> dict | None:
    """Okunduktan sonra sözlükten silinir - bir sonraki isteğe sızmasın diye."""
    if not conversation_id:
        return None
    return _gorsel_yuku_deposu.pop(conversation_id, None)


def aktif_kullaniciyi_ayarla(kullanici_id: str):
    """
    F1/Senaryo A: kisisel_belgede_ara'nın owner_user_id filtresi İÇİN.
    _aktif_domain ile AYNI ilke - LLM'e "kimin belgesi" diye sorulmaz,
    her istekte kimlik doğrulanmış oturumdan kod seviyesinde zorlanır.
    """
    _aktif_kullanici_id.set(kullanici_id)


def aktif_domaini_ayarla(domain: str | None):
    """
    D1: Kullanıcının frontend'de seçtiği domain'i bu context'e yazar.
    None ise ("Tüm Alanlar" seçiliyse) filtre uygulanmaz, mevcut davranış
    (agent'ın kendi kararı) korunur.

    ÖNEMLİ: Bu bir "ipucu" değil, ZORLAMA mekanizmasıdır. makale_ara/
    makaleleri_listele/makale_sayisi bu context'i, agent'ın kendi verdiği
    domain parametresinin ÜSTÜNE yazar. Araştırmada doğrulanan prensip:
    "Never rely on the LLM or system-prompt instructions to filter results" -
    filtreleme kararı asla agent'a bırakılmaz, kod seviyesinde garanti edilir.
    _aktif_conversation_id ile AYNI desen (contextvars, request-scoped).
    """
    _aktif_domain.set(domain)


def aktif_domaini_getir() -> str | None:
    """Agent kurulurken hangi domain'in seçili olduğunu görebilmek için."""
    return _aktif_domain.get()


def aktif_sohbeti_ayarla(conversation_id: str):
    _aktif_conversation_id.set(conversation_id)