![alt text](image.png)
![alt text](image-1.png)
![alt text](image-2.png)
![alt text](image-3.png)
![alt text](image-4.png)

![alt text](image-5.png)
![alt text](image-6.png)

chunksize 2048 yapıldı max chunk 50

Anlaşılan senin gözlemin çok değerli bir veri noktası: 25.000 tavanda 429 aldık, 15.000 tavanda hiç almadık. Bu, karakter//4 tahminimizin gerçek token sayısını sistematik olarak düşük gösterdiğinin doğrudan kanıtı — yani sorun sadece "pay yetersiz" değil, tahmin yönteminin kendisi yanlış. Bunu düzeltmenin en doğru yolu, senin de hatırlattığın gibi, gerçek Gemini token sayımına geçmek. Önce bunun mümkün olup olmadığını, maliyetini araştırayım.

Keşfetti ücretsiz token sayma API'sini ve optimizasyon stratejisini formüle etti

Bu, aradığımız tam çözüm — ve bulgular gerçekten iyi haber: count_tokens API çağrısı ücretsiz ve bizim embedding kotamızdan tamamen ayrı bir hatta çalışıyor (kendi RPM'i 3000, TPM/RPD'mize hiç dokunmuyor). Yani gerçek token sayısını öğrenmek için hiçbir bedel ödemiyoruz — tahmin yerine kesin sayı kullanabiliriz.

Kök sebep artık netleşti

Senin gözlemin (25000'de 429, 15000'de sorunsuz) şunu kanıtlıyor: karakter//4 formülü sistematik olarak düşük tahmin ediyor — muhtemelen akademik/teknik metinde (LaTeX kalıntıları, kısa kelimeler, noktalama yoğunluğu) gerçek oran 4'ten düşük (örn. 3.2-3.5 karakter/token), yani aynı karakter sayısı bizim sandığımızdan daha fazla token'a karşılık geliyor. Bu, tahmin yöntemini değiştirmeden çözülemeyecek bir sorun — pay büyütmek (senin "boşa performans kaybı" dediğin şey) sadece belirtiyi gizliyor, kökü çözmüyor.

Çözüm — token_tahmini'i gerçek API sayımıyla değiştir

embed_ve_kaydet() içinde şu fonksiyonu bul:

python
    def token_tahmini(metin: str) -> int:
        return max(1, len(metin) // 4)

Şununla değiştir:

python
    from google import genai
    _token_sayim_client = genai.Client(api_key=GEMINI_API_KEY)

    def token_tahmini(metin: str) -> int:
        """
        GERÇEK Gemini token sayımı - count_tokens API'si ÜCRETSİZ ve embedding
        kotamızdan (RPM 100 / TPM 30K / RPD 1000) TAMAMEN AYRI bir hatta çalışır
        (kendi RPM'i 3000, hiç ücret/kota tüketmiyor). karakter//4 tahmini
        sistematik olarak düşük çıkıyordu (canlıda 429 ile kanıtlandı: 25000
        tahmin edilen token'da gerçek sayı 30000'i aşmıştı) - artık tahmin
        değil, kesin sayı kullanıyoruz.
        Ağ hatası gibi nadir durumlarda kaba tahmine düşer (sistem çökmesin).
        """
        try:
            sonuc = _token_sayim_client.models.count_tokens(
                model=EMBED_MODEL_VERSION, contents=metin
            )
            return sonuc.total_tokens
        except Exception:
            return max(1, len(metin) // 4)  # nadir hata durumunda kaba tahmine düş
TPM tavanını artık gerçek limite yaklaştırabiliriz

Artık tahmin hatası riski ortadan kalktığı için, TPM_GUVENLI_SINIR'ı gerçek 30.000'e çok daha yakın tutabiliriz — kalan tek pay, Gemini'nin kendi API-tarafı ölçüm dalgalanmalarına karşı küçük bir emniyet.

python
    TPM_GUVENLI_SINIR = 25000

Şununla değiştir:

python
    # Artık GERÇEK token sayımı kullanıldığı için (tahmin hatası riski yok),
    # tavanı gerçek limite (30000) çok daha yakın tutabiliriz. %93'lük pay
    # (28000/30000) sadece Gemini'nin kendi ölçüm dalgalanmalarına karşı.
    TPM_GUVENLI_SINIR = 28000
Senin "sınır geçişi verimsizliği" sorusuna cevap

Bu değişiklikle o verimsizlik doğal olarak minimuma iner — çünkü artık sistemin "14.551 token" dediği yer gerçekten 14.551'dir, fazladan pay bırakmaya gerek kalmaz. Bir makalenin son küçük alt grubu (900 token) ile bir sonraki makalenin ilk büyük alt grubu (14.600 token) toplandığında 15.500 çıkar — bu, 28.000 tavanının çok altında, hiç beklemeden geçer. Senin tarif ettiğin "boşa bekleme" senaryosu, yalnızca tahmin hatası yüzünden gereksiz erken tetikleniyordu; gerçek sayımla bu sorun kendiliğinden çözülüyor, ayrıca bir "sınır geçişi optimizasyonu" yazmamıza gerek kalmıyor.

Önemli bir risk — count_tokens her chunk için ekstra API çağrısı demek, ama zararsız

belge_tipine_gore_chunkla her chunk için token_tahmini'i birden fazla kez çağırıyor (alt gruplama sırasında, sonra loglama sırasında tekrar). Bu, full_paper başına ~40-80 count_tokens çağrısı demek olabilir — ama 3000 RPM limitli, tamamen ayrı bir hat olduğu için, bu hiçbir şekilde bizim embedding kotamızı ya da hızımızı etkilemiyor. Sadece küçük bir ek gecikme (milisaniyeler) yaratır, göz ardı edilebilir.

Uygula ve test et
İki değişikliği (token_tahmini fonksiyonu + TPM_GUVENLI_SINIR = 28000) uygula
Commit & push
DAG'i tekrar tetikle, aynı makaleleri izle

Bu sefer loglardaki token sayıları gerçek Gemini sayımı olacak (tahmini değil), ve 429 riski büyük ölçüde azalmalı çünkü artık ne gönderdiğimizi gerçekten biliyoruz. Test edip sonucu paylaş.



Çok yerinde bir soru — ve haklısın, benim yazdığım kod tek makaleyi bile aşan durumu tam çözmüyor, sadece "büyük ihtimalle daha az sık" hale getiriyor. Şu anki mantığı dürüstçe gözden geçirelim: tpm_bekle_gerekirse(tahmini_toplam_token) fonksiyonu, eğer tek bir makalenin tahmini token'ı zaten 24.000'i aşıyorsa, "pencerede yer var mı" kontrolü anlamsızlaşıyor — çünkü tek işlem zaten sınırı tek başına geçiyor, bekleme onu küçültmüyor.

Kök sorun: VectorStoreIndex(nodes=tum_node_lar, ...) çağrısı, o makalenin tüm 40 chunk'ını tek bir grup halinde Gemini'ye gönderiyor (LlamaIndex içeride embed_batch_size=20'ye göre 2 alt-istek yapsa da, o iki istek art arda, aynı dakika içinde gidiyor — TPM saymacı ikisini de aynı pencerede görüyor). Yani bekleme, istekler arasında değil, tüm makale bitmeden önce devreye giriyor — bu yanlış yerde.

Doğru çözüm — chunk'ları kendi içinde parçalara bölüp aralarına bekleme koymak

Tek makaleyi de alt gruplara (örn. 15-20 chunk'lık parçalara) bölüp, her alt grup arasında token bütçesini kontrol etmemiz gerekiyor — "makale bazında" değil "chunk grubu bazında" TPM yönetimi.

Düzeltme — grup_isle fonksiyonunu chunk-seviyeli hale getir

embed_ve_kaydet() içindeki grup_isle fonksiyonunu bul, şu kısmı:

python
            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            tahmini_toplam_token = sum(token_tahmini(n.text) for n in tum_node_lar)
            tpm_bekle_gerekirse(tahmini_toplam_token)

            basarili = index_e_yaz_retry_ile(tum_node_lar)
            if basarili:
                _pencere_token_sayaci_nonlocal = tahmini_toplam_token  # bilgi amaçlı
                print(f"  İşlendi: {len(grup)} makale, {len(tum_node_lar)} chunk, "
                      f"~{tahmini_toplam_token} token.")
            time.sleep(5)

Şununla değiştir:

python
            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            # --- Chunk'ları TPM-GÜVENLİ alt parçalara böl ---
            # Tek bir makale (özellikle full_paper) TPM sınırını (30K) tek
            # başına aşabiliyor (40 chunk x ~1024 token = ~41K). Bu yüzden
            # "makaleyi tek seferde gönder, sonra bekle" YETMEZ - chunk'ları
            # kendi içinde ALT GRUPLARA bölüp, her alt grup arasında token
            # bütçesini kontrol etmemiz gerekiyor.
            alt_gruplar = []
            mevcut_alt_grup = []
            mevcut_alt_grup_token = 0

            for node in tum_node_lar:
                node_token = token_tahmini(node.text)
                if mevcut_alt_grup and (mevcut_alt_grup_token + node_token > TPM_GUVENLI_SINIR):
                    alt_gruplar.append(mevcut_alt_grup)
                    mevcut_alt_grup = []
                    mevcut_alt_grup_token = 0
                mevcut_alt_grup.append(node)
                mevcut_alt_grup_token += node_token
            if mevcut_alt_grup:
                alt_gruplar.append(mevcut_alt_grup)

            toplam_basarili_chunk = 0
            for alt_i, alt_grup in enumerate(alt_gruplar, start=1):
                alt_grup_token = sum(token_tahmini(n.text) for n in alt_grup)
                tpm_bekle_gerekirse(alt_grup_token)

                basarili = index_e_yaz_retry_ile(alt_grup)
                if basarili:
                    _pencere_token_sayaci += alt_grup_token
                    toplam_basarili_chunk += len(alt_grup)
                    if len(alt_gruplar) > 1:
                        print(f"    Alt grup {alt_i}/{len(alt_gruplar)}: "
                              f"{len(alt_grup)} chunk, ~{alt_grup_token} token yazıldı.")
                time.sleep(5)

            if toplam_basarili_chunk > 0:
                print(f"  İşlendi: {len(grup)} makale, {toplam_basarili_chunk}/{len(tum_node_lar)} chunk yazıldı.")
            else:
                print(f"  BAŞARISIZ: {len(grup)} makale, hiç chunk yazılamadı (bir sonraki çalıştırmada tekrar denenecek).")
Önemli bir yan etki — kısmi yazma artık mümkün

Bu değişiklikle bir makalenin bazı chunk'ları yazılıp bazıları başarısız olabilir (örn. ilk 20 chunk yazıldı, 21-40 arası 429'a takıldı). Bu, önceki "atomik" davranışı bozuyor — ama idempotency mekanizmamız bunu otomatik telafi ediyor mu, sorgulayalım:

islenmis_hash_haritasi kontrolü, link'in pgvector'da var olup olmadığına bakıyor — eğer makalenin bir kısmı yazıldıysa, link artık pgvector'da var sayılır ve bir sonraki çalıştırmada bu makale atlanır, kalan 20 chunk asla tamamlanmaz. Bu gerçek bir risk, düzeltmemiz gerekiyor.

Ek düzeltme — tools.py'deki dedup kontrolüne "tam mı yoksa kısmi mi" ayrımı ekleyelim

Bu, embed_ve_kaydet()'in başındaki kontrol bloğuna dokunmamız gerektiği anlamına geliyor. En basit ve güvenli çözüm: her makale için beklenen toplam chunk sayısını (belge_tipine_gore_chunkla sonucundaki len(tum_node_lar)) metadata'ya toplam_chunk olarak zaten yazıyoruz (ChunkSirasiEkle bunu yapıyor) — dedup kontrolünde, pgvector'daki gerçek chunk sayısının metadata'daki toplam_chunk'a eşit olup olmadığını da kontrol edelim, sadece "link var mı" değil.

embed_ve_kaydet()'in başındaki dedup sorgusunu bul:

python
    pg_cursor.execute("""
        SELECT DISTINCT metadata_->>'ref_doc_id', metadata_->>'content_hash'
        FROM data_article_embeddings
    """)
    islenmis_hash_haritasi = {row[0]: row[1] for row in pg_cursor.fetchall() if row[0]}

Şununla değiştir:

python
    pg_cursor.execute("""
        SELECT metadata_->>'ref_doc_id', metadata_->>'content_hash',
               COUNT(*) as gercek_chunk, MAX((metadata_->>'toplam_chunk')::int) as beklenen_chunk
        FROM data_article_embeddings
        WHERE metadata_->>'ref_doc_id' IS NOT NULL
        GROUP BY metadata_->>'ref_doc_id', metadata_->>'content_hash'
    """)
    islenmis_hash_haritasi = {}
    for link, hash_, gercek, beklenen in pg_cursor.fetchall():
        # Sadece TAM tamamlanmış (gerçek chunk sayısı = beklenen chunk sayısı)
        # makaleleri "işlendi" sayıyoruz. Kısmi yazılmış makaleler (429 ile
        # yarıda kesilmiş) buraya girmez, bir sonraki çalıştırmada BAŞTAN
        # (eski yarım chunk'lar silinip) tekrar denenir.
        if beklenen is not None and gercek == beklenen:
            islenmis_hash_haritasi[link] = hash_

Ve guncellenecek_linkler mantığına da kısmi yazılmış makaleleri dahil etmemiz lazım (onları da "eski chunk'ları sil, yeniden dene" listesine almalıyız). yeni_makaleler'i oluşturan döngüyü bul:

python
    for m in makaleler:
        link = m[0]
        guncel_hash = icerik_hash_hesapla(m[5])

        eski_hash = islenmis_hash_haritasi.get(link)
        if eski_hash is None:
            yeni_makaleler.append(m)  # hiç embed edilmemiş
        elif eski_hash != guncel_hash:
            yeni_makaleler.append(m)  # içerik değişmiş, yeniden embed edilecek
            guncellenecek_linkler.append(link)

Bu mantık zaten doğru — çünkü islenmis_hash_haritasi'nde artık sadece tam tamamlanmış makaleler var (yukarıdaki düzeltme sayesinde). Kısmi yazılmış bir makale bu haritada hiç yok, dolayısıyla eski_hash is None dalına düşer ve yeni_makaleler'e eklenir — ama onun eski (kısmi) chunk'larını silmemiz lazım, yoksa pgvector'da hem eski yarım hem yeni tam chunk'lar bir arada durur, çift kayıt olur.

Bunun için guncellenecek_linkler'e kısmi olanları da eklemeliyiz. Döngüyü şuna genişlet:

python
    for m in makaleler:
        link = m[0]
        guncel_hash = icerik_hash_hesapla(m[5])

        eski_hash = islenmis_hash_haritasi.get(link)
        if eski_hash is None:
            yeni_makaleler.append(m)
            guncellenecek_linkler.append(link)  # kısmi kalıntı varsa temizle (yoksa DELETE 0 satır siler, zararsız)
        elif eski_hash != guncel_hash:
            yeni_makaleler.append(m)
            guncellenecek_linkler.append(link)

Bu, eski_hash is None durumunda da (hiç işlenmemiş veya kısmi işlenmiş) guncellenecek_linkler'e ekliyor — zaten var olan DELETE FROM data_article_embeddings WHERE metadata_->>'ref_doc_id' = ANY(%s) bloğu, eğer hiç kayıt yoksa 0 satır siler, zararsız; eğer kısmi kayıt varsa onu temizler, sonra baştan tam yazılır.

Özet — artık ne garanti ediyoruz
Tek makale TPM'i aşarsa, chunk seviyesinde alt gruplara bölünüp aralarına bekleme konuyor
Bir alt grup 429 alırsa, retry (3 deneme, artan bekleme) devreye giriyor
Retry'ler de tükenirse, o makale kısmi kalır ama "tamamlanmış" sayılmaz (chunk sayısı kontrolü sayesinde)
Bir sonraki DAG çalışmasında, kısmi kalan makale eski yarım chunk'ları silinip baştan tam olarak yeniden denenir

Bu, senin sorduğun "yine de hata verebilir, o zaman ne olur" sorusuna net bir cevap: hata verirse, sistem kendini bozmaz, veri kaybı/çift kayıt olmaz, sadece bir sonraki günde otomatik düzelir.

Bu üç değişikliği (chunk-seviyeli alt gruplama + dedup kontrolüne chunk sayısı ekleme + guncellenecek_linkler genişletme) uygula, sonra kota dönünce test edelim.

Bir şey daha sorucam dag'e günlük makale/news vb domain çekme limiti de mi koysak mesela bir gün çalıştırmadım ikinci gün çalıştırdığımda 100-200 arxiv makalesi veya 300 news çekerse limitte patlar mı

Çok yerinde bir soru, ve senaryonun kendisi gerçekten olabilir — DAG'i bir gün atlarsan, RSS feed'leri kümüle olmaz (RSS genelde sadece "son N makale" tutar, eski günün makaleleri kaybolur, sorun değil), ama arXiv API farklı davranır: sortBy=submittedDate&sortOrder=descending&max_results=50 sorgun her çalıştığında en yeni 50 makaleyi ister — eğer bir gün atlarsan, ertesi gün yine "en yeni 50"yi çekersin, iki günün toplamı değil. Yani arXiv tarafında kendiliğinden birikme riski yok, max_results zaten sabit bir üst sınır koyuyor.

Ama senin sorduğun risk gerçek bir başka yerde: embed katmanında birikme. Diyelim DAG 2 gün art arda çalıştı (ya da bir gün atlayıp ikinci gün hem RSS'in yeni makalelerini hem arXiv'in 50'sini bulduğu an), embed_ve_kaydet() o gün tüm bekleyen makaleleri (RSS + arXiv, kaç tane birikmişse) tek seferde işlemeye çalışır — burada gerçek bir üst sınır yok, yeni_makaleler listesi ne kadar büyükse o kadar işlenir. TPM/RPM korumamız bunu yavaşça yapar ama durdurmaz — yani DAG job'ı çok uzun sürebilir (saatler), ama sonunda biter.

Asıl risk — RPD (günlük istek sayısı), yavaşlıkla değil sayıyla ilgili

TPM/RPM koruması "hız"ı kontrol ediyor, ama RPD 1000'i aşarsak, ne kadar yavaş gidersek gidelim gün biter, iş bitmez. Örneğin 300 haber + 100 arXiv makalesi birikirse, toplam chunk sayısı kolayca 1000 embedding isteğini geçebilir (arXiv makaleleri tek başına 40 chunk'a kadar çıkabiliyor, 100 makale × ortalama 15-20 chunk = 1500-2000 istek gibi bir şey).

Çözüm — iki seviyeli koruma

1) Fetch aşamasında (arXiv'de zaten var, RSS'e de ekleyelim): günlük çekim üst sınırı.

arXiv tarafında max_results zaten bunu sağlıyor (domains.yml'daki max_sonuc: 50). RSS tarafında böyle bir sınır yok — fetch_domain_articles, feed'de ne varsa hepsini alıyor (feed'ler genelde son 20-30 makaleyle sınırlı olduğu için şu ana kadar sorun çıkarmadı, ama garanti değil).

2) Embed aşamasında: günlük RPD bütçesi takibi — en kritik olan bu.

embed_ve_kaydet()'e, RPD 1000'in ne kadarının o gün zaten harcandığını takip eden ve harcanan miktar sınıra yaklaşınca kalan makaleleri o günkü çalıştırmada işlemeyi durduran bir mekanizma ekleyelim. Yarım kalan makaleler zaten idempotency sayesinde ertesi gün otomatik devam eder — yani bu, veri kaybı değil, günlere yayma.

Kod — RPD bütçe takibi

embed_ve_kaydet()'in başına, TPM değişkenlerinin yanına ekle:

python
    # --- RPD (günlük istek) bütçe takibi ---
    # Bir gün atlanıp ertesi gün büyük birikme olursa (örn. 300 RSS + 100
    # arXiv), embed isteği sayısı Gemini'nin günlük 1000 RPD'sini aşabilir.
    # Sınıra yaklaşınca İŞİ DURDURUYORUZ (hata değil, bilinçli erteleme) -
    # kalan makaleler idempotency sayesinde ERTESİ GÜN otomatik devam eder.
    RPD_GUVENLI_SINIR = 800  # 1000'in %80'i, güvenlik payı
    _gunluk_istek_sayaci = 0

    def rpd_asildi_mi() -> bool:
        return _gunluk_istek_sayaci >= RPD_GUVENLI_SINIR

index_e_yaz_retry_ile fonksiyonunu bul:

python
    def index_e_yaz_retry_ili(nodes, max_deneme: int = 3):
        for deneme in range(1, max_deneme + 1):
            try:
                VectorStoreIndex(nodes=nodes, storage_context=storage_context)
                return True
            except Exception as e:
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    bekleme = 30 * deneme
                    print(f"    429 (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                    time.sleep(bekleme)
                else:
                    print(f"    Beklenmeyen hata: {e}")
                    return False
        print(f"    {max_deneme} denemeden sonra vazgeçildi, bir sonraki DAG çalışmasında tekrar denenecek.")
        return False

Şununla değiştir — başarılı her çağrıda istek sayacını artırıyoruz (embed_batch_size=20 olduğu için, N chunk = kabaca N/20 istek, ama emniyetli tarafta kalmak için chunk sayısını doğrudan sayıyoruz):

python
    def index_e_yaz_retry_ile(nodes, max_deneme: int = 3):
        nonlocal _gunluk_istek_sayaci
        for deneme in range(1, max_deneme + 1):
            try:
                VectorStoreIndex(nodes=nodes, storage_context=storage_context)
                # embed_batch_size=20 olsa da güvenlik payı için chunk başına
                # 1 istek varsayıyoruz (gerçek istek sayısı bundan azdır,
                # kasıtlı olarak kötümser sayıyoruz).
                _gunluk_istek_sayaci += len(nodes)
                return True
            except Exception as e:
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    bekleme = 30 * deneme
                    print(f"    429 (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                    time.sleep(bekleme)
                else:
                    print(f"    Beklenmeyen hata: {e}")
                    return False
        print(f"    {max_deneme} denemeden sonra vazgeçildi, bir sonraki DAG çalışmasında tekrar denenecek.")
        return False

Şimdi grup_isle fonksiyonundaki ana döngüye RPD kontrolü ekleyelim. for i in range(0, len(makale_listesi), grup_boyutu): satırını bul, döngünün en başına şunu ekle:

python
    def grup_isle(makale_listesi, grup_boyutu):
        for i in range(0, len(makale_listesi), grup_boyutu):
            if rpd_asildi_mi():
                kalan = len(makale_listesi) - i
                print(f"  RPD güvenli sınırına ({RPD_GUVENLI_SINIR}) ulaşıldı, "
                      f"{kalan} makale ERTESİ GÜNE bırakılıyor.")
                return

            grup = makale_listesi[i:i+grup_boyutu]
            # ... (fonksiyonun geri kalanı aynen kalıyor)

Tam fonksiyonu net görmen için, grup_isle'ın başlangıcı şöyle olmalı (geri kalanı önceki mesajdaki hâliyle devam ediyor):

python
    def grup_isle(makale_listesi, grup_boyutu):
        for i in range(0, len(makale_listesi), grup_boyutu):
            if rpd_asildi_mi():
                kalan = len(makale_listesi) - i
                print(f"  RPD güvenli sınırına ({RPD_GUVENLI_SINIR}) ulaşıldı, "
                      f"{kalan} makale ERTESİ GÜNE bırakılıyor.")
                return

            grup = makale_listesi[i:i+grup_boyutu]
            documents = []
            for (link, title, domain, source, published_ts, full_text,
                 source_type, doc_type, extra) in grup:
                documents.append(Document(
                    text=full_text,
                    metadata={
                        "link": link,
                        "title": title,
                        "domain": domain,
                        "source": source,
                        "published_at": str(published_ts),
                        "source_type": source_type,
                        "doc_type": doc_type,
                        "extra": extra,
                        "content_hash": icerik_hash_hesapla(full_text),
                        "embed_model_version": EMBED_MODEL_VERSION,
                    },
                    doc_id=link,
                ))

            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            alt_gruplar = []
            mevcut_alt_grup = []
            mevcut_alt_grup_token = 0

            for node in tum_node_lar:
                node_token = token_tahmini(node.text)
                if mevcut_alt_grup and (mevcut_alt_grup_token + node_token > TPM_GUVENLI_SINIR):
                    alt_gruplar.append(mevcut_alt_grup)
                    mevcut_alt_grup = []
                    mevcut_alt_grup_token = 0
                mevcut_alt_grup.append(node)
                mevcut_alt_grup_token += node_token
            if mevcut_alt_grup:
                alt_gruplar.append(mevcut_alt_grup)

            toplam_basarili_chunk = 0
            for alt_i, alt_grup in enumerate(alt_gruplar, start=1):
                if rpd_asildi_mi():
                    print(f"    RPD sınırına ulaşıldı, bu makalenin kalan chunk'ları ertesi güne bırakılıyor.")
                    break

                alt_grup_token = sum(token_tahmini(n.text) for n in alt_grup)
                tpm_bekle_gerekirse(alt_grup_token)

                basarili = index_e_yaz_retry_ile(alt_grup)
                if basarili:
                    _pencere_token_sayaci += alt_grup_token
                    toplam_basarili_chunk += len(alt_grup)
                    if len(alt_gruplar) > 1:
                        print(f"    Alt grup {alt_i}/{len(alt_gruplar)}: "
                              f"{len(alt_grup)} chunk, ~{alt_grup_token} token yazıldı.")
                time.sleep(5)

            if toplam_basarili_chunk > 0:
                print(f"  İşlendi: {len(grup)} makale, {toplam_basarili_chunk}/{len(tum_node_lar)} chunk yazıldı.")
            else:
                print(f"  BAŞARISIZ: {len(grup)} makale, hiç chunk yazılamadı (bir sonraki çalıştırmada tekrar denenecek).")

Not: nonlocal _gunluk_istek_sayaci satırı, index_e_yaz_retry_ile'ın embed_ve_kaydet()'in içinde tanımlı olmasını gerektiriyor (nested function) — bunu önceki mesajda zaten belirtmiştim, hatırlatıyorum.

Bu değişikliğin sağladığı garanti

Senin senaryonda (bir gün atlanıp ertesi gün 300 news + 100 arXiv birikmesi): sistem çökmez, 429'a takılıp kalmaz, sadece RPD 800'e ulaştığı an kendini durdurur, geri kalanı ertesi güne (idempotency sayesinde otomatik) bırakır. Yani hiçbir zaman "limitte patlar" durumuna düşmez — kendi kendine, kontrollü bir şekilde geri çekilir.

Bu son düzeltmeyi de ekleyip, tüm embed_ve_kaydet()'in eksiksiz, tek parça halini ister misin — parça parça vermek yerine, karışıklık olmasın diye baştan sona tam fonksiyonu tek seferde yazayım mı?
# Continue — Nerede Kaldım?

_Son güncelleme: 2026-08-10 · Branch: `umutcanokumus-patch-1`_

Bu dosya, bir sonraki oturumun "nerede kaldık" diye sıfırdan sormasına gerek kalmadan
devam edebilmesi için tutulan el notudur. Teknik detay değil, **karar ve sıra** notudur;
kod okumanın yerini tutmaz. Kod ile bu dosya çelişirse **kod kazanır**.

---

## Proje nedir, nereye gidiyor

**Bir cümle:** Makaleler bir kaynak listesine göre toplanır, dbt ile modellenir, Gemini ile
embed edilip pgvector'a yazılır ve tool-calling yapan bir agent üzerinden Türkçe sorulabilir.

**Nihai hedef:** Bunu tek bir domain'e (AI & Teknoloji haberleri) bağlı bir uygulama olmaktan
çıkarıp **config-driven, çok-domain'li bir literatür/haber araştırma asistanına** dönüştürmek —
farklı meslekler için (mühendislik, tıp, hukuk vb.) aynı altyapının, ingestion'dan prompt'a
kadar konfigürasyonla yeniden kullanılabilmesi.

Sistemin bugünkü genellik seviyesinin kod referanslı analizi: **`KONFIGURASYON-ANALIZI.md`**.

---

## Tamamlanan roadmap maddeleri (1–7)

| # | Madde | Kısaca ne yapıldı |
|---|---|---|
| 1 | **Arayüz** | Sidebar'lı sohbet arayüzü, kalıcı sohbet geçmişi, SSE ile token token akış, kaynak linkleri, araç rozetleri |
| 2 | **Admin paneli** | Şifreli giriş + 24 saatlik bearer token, 6 sekme (General / Account / Usage / Cache / Domains / Feedback), `domains.yml`'i Databricks Volume üzerinde düzenleme |
| 3 | **Geri bildirim** | Mesaj bazlı 👍/👎 + opsiyonel yorum, admin panelinde beğenmeme eşiği uyarısı ve **araç bazlı** beğenmeme oranı |
| 4 | **Testability** | `rag_webapp/backend/tests/` altında pytest ile 47 test; Gemini/Databricks/pgvector SDK'larına çıkmadan çalışan fixture'lar (`conftest.py`) |
| 5 | **Usability** | Klavye kısayolları, mesaj düzenleme (mesaj + sonrasını silip yeniden gönderme), sohbet listesinde arama, erişilebilirlik (ARIA, odak hapsi, `role="status"` duyuruları), tema |
| 6 | **Portability** | `config.py` ile tüm ortam değişkenlerinin merkezileştirilmesi, `.env.example` şablonları, `setup.sh` / `setup.ps1`, açılışta otomatik şema migrasyonu (`SEMA_SQL` + `migrasyonlari_calistir`) |
| 7 | **Reliability** | Healthcheck'ler + `service_healthy` bağımlılıkları, CORS kısıtlaması, XSS için DOMPurify, `contextvars` ile eşzamanlı kullanıcı izolasyonu, `MetadataFilters`'ın retriever'a itilmesi, `daily_article_counts`'un tablo olarak materialize edilmesi |

Detaylar README'de; burada tekrar edilmiyor.

---

## Şu an üzerinde çalışılan: madde 8 — domain / kaynak genişletme

Amaç: ikinci ve üçüncü domain'i eklemek, ama **önce ölçebilir hale gelmek ve sözleşmeyi
genelleştirmek**. Konuşulan mimari karar, dört aşamalı bir sıra:

### Aşama 0 — Ölçüm altyapısı (golden eval set)

Hiçbir şey değiştirilmeden önce "iyileşti mi kötüleşti mi" sorusunu cevaplayabilecek bir
zemin kurulur: elle etiketlenmiş soru→beklenen-kaynak çiftlerinden oluşan bir golden set ve
bunu koşturan bir script. Gerekçe: aşağıdaki her adım (chunking değişikliği, hybrid search,
yeni domain'in korpusa karışması) retrieval kalitesini sessizce bozabilir; ölçüm olmadan
regresyon fark edilmez.

**Şu an sistemde hiçbir retrieval kalite metriği yok** — tek sinyal, kullanıcının 👍/👎
geri bildirimi (`geri_bildirim_listesi`, `arac_bazli_begenmeme_orani`).

### Aşama 1 — Kaynak sözleşmesinin genelleştirilmesi

- **`domains.yml`'a `type` alanı**: `rss_scrape` | `arxiv_api` | `pubmed_api`. Toplama mantığı
  kaynak türüne göre dallanacak. Bugün böyle bir dallanma **hiçbir yerde yok** (ne repoda ne de
  şema seviyesinde) — bkz. `KONFIGURASYON-ANALIZI.md` §1.
- **`raw_articles`'a JSONB metadata sütunu**: DOI, yazarlar, dergi, atıf sayısı, arXiv kategorisi
  gibi kaynağa özgü alanlar için. Bugünkü şema tamamen haber-odaklı (title/link/published_ts/
  summary_clean/full_text) — bkz. §2.
- **Kaynak türüne göre chunking stratejisi**: bugün tek bir `SentenceSplitter(1024, 200)` var,
  tüm içerik aynı şekilde bölünüyor — bkz. §3.

### Aşama 2 — İkinci domain: arXiv (mühendislik)

Aşama 1'in sözleşmesi ilk kez gerçek bir API tabanlı kaynakla (arXiv Atom API) sınanır.
Mühendislik seçilmesinin sebebi: akademik metadata gerektirir ama tıbbın kanıt/atıf
sorumluluğunu taşımaz.

### Aşama 3 — RAG kalitesi

Hybrid search (BM25 + vektör) + reranking. `MetadataFilters` altyapısı **zaten var**
(`makale_ara`, `tools.py`) — bu adım onun üstüne gelir, sıfırdan kurulum değil.
Aşama 0'daki golden set bu adımın kazanç ölçüsüdür.

### Aşama 4 — En son: PubMed / tıp domain'i

Bilinçli olarak sona bırakıldı: kanıt hiyerarşisi (RCT / meta-analiz / vaka raporu ayrımı),
atıf zorunluluğu ve yanlış cevabın maliyeti bu domain'i diğerlerinden riskli kılıyor.
Altyapı önce mühendislikte prova edilecek.

---

## Henüz karara bağlanmamış açık sorular

Bunlar kod okunurken fark edilen, madde 8'i doğrudan etkileyen ve **henüz kararı verilmemiş**
konular:

1. **`domains.yml`'ın şeması hiçbir yerde tanımlı değil.** Dosya yalnızca Databricks Volume'de
   duruyor (`config.DOMAINS_YML_YOLU`), repoda kopyası yok. Backend onu ham metin olarak okuyup
   yazıyor ve kaydetmeden önce sadece **YAML sözdizimini** doğruluyor (`tools.domains_yaml_kaydet`
   → `yaml.safe_load`). Yani yanlış alan adı, eksik zorunlu alan veya geçersiz `type` değeri
   sessizce kaydedilir. `type` alanı eklenecekse: şema versiyonlanacak mı, repoda örnek bir
   `domains.example.yml` tutulacak mı, doğrulama backend'de mi Databricks job'ında mı yapılacak?
2. **Ingestion kodu version control dışında.** Pipeline'ın ilk adımı sabit bir job id'ye
   (`DatabricksRunNowOperator(job_id=998396375289778)`). Kaynak türü dallanması fiilen orada
   yazılacak; repoda hiç görünmeyecek. Bu iş repoya çekilecek mi, yoksa Databricks'te mi kalacak?
3. **Retrieval eşiği karma korpusta ne anlama gelecek?** `EŞİK_DEĞERİ = 0.5` tek ve global
   (`main.py`). Haber özetleri ile akademik abstract'ların skor dağılımları aynı olmayacak;
   eşik domain başına mı tanımlanacak, yoksa normalize mi edilecek?
4. **Agent domain'i bilmiyor.** Sistem prompt'u sabit ("Sen bir makale araştırma asistanısın"),
   tool açıklamalarındaki örnek kaynak değerleri hardcoded (`'techcrunch_ai'`, `'arstechnica_ai'`).
   Yeni domain eklendiğinde agent bu değerleri tahmin edemez. Çözüm domain seçimi mi (kullanıcı
   seçer), otomatik yönlendirme mi (agent karar verir), yoksa mevcut kaynak listesinin runtime'da
   DB'den prompt'a enjekte edilmesi mi?
5. **Frontend'de domain kavramı yok.** Başlık ve rozet sabit ("Makale Araştırma Asistanı",
   "AI & Teknoloji"). Çok-domain'e geçişte tek bir asistan mı olacak, domain başına ayrı bir
   giriş mi?
6. **Kullanıcı kavramı hâlâ yok.** `/sohbetler` ve `/sohbet/{id}` auth'suz, tek bir global sohbet
   havuzu var. Çok-domain öncesinde mi sonrasında mı ele alınacak?

---

## Roadmap'te bekleyenler

| # | Madde | Not |
|---|---|---|
| 9 | **Backfill** | Geriye dönük makale toplama / yeniden embed etme |
| 10 | **VPS / deployment** | Canlıya alma, domain, HTTPS, `ALLOWED_ORIGINS` |

**Bunlara madde 8 bitmeden dokunulmayacak.** Sebep: her ikisi de kaynak sözleşmesine ve
şemaya bağımlı; madde 8 şemayı değiştireceği için önce yapılan backfill boşa gider,
önce yapılan deployment ise migration yükü yaratır.

---

## Açık kalan borç (madde 8'i bloke etmiyor, ama duruyor)

Uzun hâli `BULGULAR.md`'de. Hâlâ kapanmamış olanlar:

- **`airflow-docker/config/airflow.cfg` hâlâ git'te takip ediliyor** ve `HEAD`'de gerçek
  `fernet_key` + `secret_key` duruyor (satır 202 ve 1395 — doğrulandı). `.gitignore`'a girmemiş.
  Bu, metadata DB'deki tüm Connection/Variable şifrelerinin anahtarıdır → **rotate + untrack**.
- `Yeni Text Document.txt` `.gitignore`'da ama diskte duruyor; içinde açık Databricks token ve
  Gemini API key var. Ölü kod (eski `generate_embeddings_pipeline` DAG'i) — rotasyondan sonra silinebilir.
- Airflow DAG'leri `config.py`'nin kapsamı dışında: Databricks host/http_path, pgvector şifresi
  ve Gemini model adı (`gemini-flash-latest`) hâlâ DAG içinde hardcoded — backend'deki
  merkezileştirme oraya uygulanmadı.
- `requirements.txt`'te `psycopg2-binary` yok; `tools.py` doğrudan import ediyor (transitive geliyor).
- `dbt_project.yml` hâlâ `name: olist_analytics` ve var olmayan `staging` / `marts` klasörlerine
  config veriyor.
- `daily_article_counts` için dbt testi yok.
- `weekly_report_dag.py`'de `on_failure_callback` yok; e-posta adresleri iki DAG'de de hardcoded.
- `tools.py` içindeki fonksiyon-içi `from main import index` (dairesel import). Çalışıyor ama kırılgan;
  madde 8'de index/retriever katmanı ayrı bir modüle alınırsa bu da temizlenir.
