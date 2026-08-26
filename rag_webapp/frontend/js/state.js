// Sadece birden fazla dosyanın (chat.js + documents.js) ortaklaşa kullandığı
// durum burada yaşıyor - domain'e özel durumlar kendi dosyasında (bkz.
// MODULERLESTIRME_PLANI.md frontend bölümü, state eşleştirme tablosu).
let currentConversationId = null;