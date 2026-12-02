# Yerel RAG Asistanı (Microsoft Foundry Local)

Embedding ve cevap üretiminin ikisi de kendi bilgisayarında, Foundry Local üzerinden çalışan bir soru-cevap asistanı. Sorular ve bilgi tabanı bir bulut servisine gönderilmez.

Bilgi tabanı olarak iki sık sorulan sorular kaynağı kullanılır:

- `source/teknofest_faq.txt`: TEKNOFEST (kaynak: https://teknofest.org/tr/kurumsal/sss/, Kasım 2026)
- `source/microsoft_faq.txt`: Microsoft 365 Education (kaynak: https://www.microsoft.com/en/education/products/frequently-asked-questions, Kasım 2026)

Metinlerin hakları ilgili kuruluşlara aittir; yalnızca eğitim amaçlı proje kapsamında kullanılmıştır.

Akış: kullanıcı sorusu → embedding (Foundry Local) → SQLite'tan en benzer kayıtlar → eşik → (gerekirse LLM ile doğrulama) → Foundry Local LLM → cevap + kaynak

## Dil kuralı

Kod, dosya adları, değişkenler, veritabanı şeması ve kod yorumları İngilizce; kullanıcıya gösterilen mesajlar ve bu belge Türkçedir. Bilgi tabanı İngilizcedir, sorular iki dilde sorulabilir. "Bilgim yok" mesajı her durumda aynı ve iki dillidir: `Bu konuda bilgim yok. / I don't have that information.`

## Mimari

| Katman | Kullanılan |
|---|---|
| Arayüz | Komut satırı (CLI) |
| Veri katmanı | SQLite (`knowledge.db`, tablolar `documents` ve `aliases`) |
| Embedding | Foundry Local, `qwen3-embedding-0.6b` |
| LLM | Foundry Local, `qwen3.5-2b` |

İki model de aynı `FoundryLocalManager` oturumunu kullanır (`foundry.py`). Asistan genellikle soruyla aynı dilde cevap verir (Türkçe soruya Türkçe, İngilizce soruya İngilizce). Her cevabın altında cevabın dayandığı kaynak metin gösterilir.

**Embedding modeli.** Vektörler Foundry Local'in embedding istemcisiyle (`generate_embeddings`) üretilir. `qwen3-embedding-0.6b` talimat duyarlı bir modeldir: sorgulara kısa bir görev talimatı eklenir (`QUERY_PREFIX`), kayıt metinlerine eklenmez. Vektörler kodda L2 normalize edilir (`embedder.py`), böylece kosinüs benzerliği nokta çarpımına eşit olur.

Önceki sürümde embedding için `sentence-transformers` ve `multilingual-e5-base` kullanılıyordu. Görev gereği embedding'ler Foundry Local'e taşındı. Skor ölçeği değiştiği için eşik yeniden kalibre edildi (aşağıya bakın).

## Arama yöntemi

Her kayıt iki vektörle saklanır: tüm metin (soru + cevap) ve yalnızca soru satırı. Sorgu skoru ikisinin ağırlıklı ortalamasıdır:

`skor = W_QUESTION × soru_benzerliği + (1 - W_QUESTION) × tüm_metin_benzerliği`

**Türkçe takma sorular.** Bilgi tabanı İngilizce olduğu için Türkçe sorular İngilizce soru satırıyla doğrudan karşılaştırıldığında skor düşük kalıyordu. Bunun için `aliases_tr.txt` dosyasında her kaydın cevapladığı Türkçe sorular elle yazıldı (40 kayıt, 67 Türkçe soru). Aramada "soru benzerliği" olarak, İngilizce soru satırı ile o kaydın Türkçe takma sorularından en yüksek olanı kullanılır. Kaynak metinler değiştirilmez, cevaplar hep orijinal İngilizce metinden üretilir.

Dosya biçimi: `İngilizce soru (kaydın ilk satırı, birebir) || Türkçe soru 1 || Türkçe soru 2 ...`

**Koruma katmanları.** Cevabı bilgi tabanında olmayan sorulara uydurma cevap verilmemesi için sırayla şu kontroller çalışır:

1. **Eşik (`THRESHOLD`).** En iyi skor eşiğin altındaysa asistan "bilgim yok" der. Konu dışı sorular (Bitcoin, Paris, hava durumu, "Merhaba") burada elenir.
2. **Skor farkı filtresi (`SCORE_MARGIN`).** Eşiği geçen kayıtlardan yalnızca en iyi skordan en fazla 0.03 düşük olanlar LLM'e verilir. Konuyla alakalı ikinci bir kayıt verildiğinde 2B model cevabı karıştırıyordu.
3. **Zayıf eşleşme doğrulaması (`VERIFY_BELOW`).** Skoru 0.70'in altında kalan eşleşmelerde LLM'e "bu kayıt soruyla aynı konuda mı?" diye sorulur (`SAME` / `DIFFERENT`). `DIFFERENT` ise asistan "bilgim yok" der. Bu katman, yeni embedding modelinde konuya yakın ama cevabı kaynakta olmayan genel sorularda ("what is microsoft?", "Microsoft kimdir?") modelin kendi genel bilgisinden cevap vermesini engellemek için eklendi. Eşik bu soruları ayıramaz: "what is microsoft?" 0.598 alırken cevabı kaynakta olan "Finale kalan takımlar için konaklama sağlanıyor mu?" 0.551 alır.
4. **Sayı/miktar ön kontrolü.** Sayı ya da miktar soran sorularda ("kaç", "en fazla", "ne kadar", "how many" vb.) LLM'e "bu kayıt sorulan bilgiyi doğrudan içeriyor mu?" diye sorulur; cevap hayırsa asistan "bilgim yok" der ("TEKNOFEST'te kaç takım yarışır?").

Ayarlar:

| Ayar | Yer | Değer | Anlamı |
|---|---|---|---|
| `W_QUESTION` | `config.py` | 0.6 | Soru vektörünün ağırlığı |
| `THRESHOLD` | `config.py` | 0.46 | Bu skorun altındaki kayıtlar kullanılmaz |
| `VERIFY_BELOW` | `config.py` | 0.70 | Bu skorun altındaki eşleşmeler LLM ile doğrulanır |
| `TOP_K` | `config.py` | 3 | Aranan en fazla kayıt sayısı |
| `SCORE_MARGIN` | `assistant.py` | 0.03 | En iyi skordan bu kadar düşük kayıtlar LLM'e verilmez |
| `USE_PRECHECK` | `assistant.py` | `True` | Doğrulama ve ön kontrol adımları açık/kapalı |

**Eşiğin seçimi.** `qwen3-embedding-0.6b` skorları eski modele göre daha düşük bir ölçekte üretir. Eski eşik (0.82) yeni modelde 44 aramadan yalnızca 29'unu geçirdi: sıralama doğruydu ama skorlar düşüktü. Yeni modelde en yüksek reddedilen skor 0.372, en düşük doğru cevaplanan skor 0.551 olduğundan eşik bu ikisinin ortasına, 0.46'ya ayarlandı.

## Kurulum

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Proje Windows'ta `foundry-local-sdk-winml` paketiyle geliştirildi. Başka işletim sistemlerinde Foundry Local belgelerindeki uygun SDK paketi gerekir.

Modeller (embedding ve LLM) ilk çalıştırmada Foundry Local üzerinden indirilir.
Modeller bir kez indirildikten sonra asistan internet bağlantısı olmadan da çalışır (uçak modunda doğrulandı).

## Çalıştırma

1. Dokümanları `source/` klasörüne `.txt` olarak koy. Kayıtlar boş satırla ayrılır; her kaydın ilk satırı soru, kalanı cevaptır. Dosyanın başında başlık ya da boş satır olmamalıdır. İstersen `aliases_tr.txt` dosyasına (proje ana klasörü, `source/` içi değil) o kayıtların Türkçe sorularını ekle.
2. Veritabanını üret: `python ingest.py` (eşleşmeyen takma ad anahtarları için `UYARI` yazar)
3. İsteğe bağlı, arama kalitesini ölç: `python test_retrieval.py`
4. Asistanı başlat: `python assistant.py` (çıkış için `q`)
5. İsteğe bağlı, uçtan uca cevap testi: `python test_end_to_end.py`

Doküman, takma ad dosyası ya da embedding modeli değişirse 2. adım yeniden çalıştırılmalıdır. Asistan ve uçtan uca test aynı anda çalıştırılmamalıdır, ikisi de Foundry Local oturumu açar. `FOUNDRY_APP_NAME` değeri (`config.py`) değiştirilmemelidir; yeni bir ad Foundry Local'in modelleri yeniden indirmesine ve asistanın çok yavaşlamasına yol açtı.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `config.py` | Ortak ayarlar |
| `foundry.py` | Foundry Local oturumunu bir kez başlatır, modelleri indirir ve yükler |
| `embedder.py` | Foundry Local embedding modeliyle vektör üretir (sorgu/kayıt öneki, L2 normalizasyon) |
| `aliases_tr.txt` | Kayıtların Türkçe soru varyantları (arama için) |
| `ingest.py` | Dokümanları parçalar, embed eder, takma adlarla birlikte SQLite'a yazar |
| `retriever.py` | Karma arama (İngilizce soru + Türkçe takma adlar + tam metin) |
| `assistant.py` | CLI asistanı; tüm akış `respond()` fonksiyonundadır (eşik, skor farkı filtresi, doğrulama, ön kontrol, cevap temizleme) |
| `test_retrieval.py` | Arama doğruluğu ve eşik testi |
| `test_end_to_end.py` | Uçtan uca cevap değerlendirmesi, `evaluation.md` üretir |
| `evaluation.md` | Uçtan uca test sonuçları |
| `test.py` | Foundry Local kurulum testi |

## Değerlendirme

### Arama testi (`test_retrieval.py`): 44/44

| Grup | Sonuç | Açıklama |
|---|---|---|
| A. Bilinen sorular | 16/16 | Bir kısmı `aliases_tr.txt` içindeki ifadelerle aynı, skorlar şişkin olabilir |
| B. Yeni ifadeler | 17/17 | Takma adlarda olmayan Türkçe sorular. Asıl ölçü bu grup |
| C. Konu dışı ve çok genel sorular | 11/11 | "Merhaba", "Hello", "Bu nedir?", "???" gibi kenar durumlar dahil, hepsi eşikte reddedildi |

Reddedilen soruların en yüksek skoru 0.372, doğru cevaplanan soruların en düşüğü 0.551 ("Finale kalan takımlar için konaklama sağlanıyor mu?"). Eşik (0.46) bu aralığın ortasındadır.

### Uçtan uca test (`test_end_to_end.py`): 38 soru, otomatik kontrol 37/38

Cevaplar elle okunarak değerlendirildi:

| Sonuç | Sayı |
|---|---|
| Cevap verilen sorular: doğru | 14 |
| Cevap verilen sorular: küçük hata (üslup/çeviri), bilgi doğru | 10 |
| Cevap verilen sorular: yanlış bilgi | 0 |
| Cevabı kaynakta olmayan, konu dışı ya da çok genel sorular: doğru reddedildi | 13/13 |
| Cevabı kaynakta olan ama reddedilen soru | 1 |

Test sorularından ikisi bilerek zayıf eşleşmeli ama cevabı kaynakta olan sorulardır ("Finale kalan takımlar için konaklama sağlanıyor mu?", "Windows 11 almaya değer mi?"); ikisi de cevaplandı. Ayrıca iki genel soru ("what is microsoft?", "Microsoft kimdir?") bilgi tabanında cevabı olmadığı için reddedilmesi beklenen sorulardır; ikisi de reddedildi.

Küçük hataların hepsi İngilizce kaynağın Türkçeye çevrilmesinden ya da cevap biçiminden gelir: bozuk çeviri ("environment" yerine "çeviklik", "accommodation" yerine "kahramanluk"), cevabın soruyu tekrarlayarak başlaması, Türkçe-İngilizce karışık cümleler.

Tek otomatik ❌ "Microsoft 365 Education kaç para?" sorusudur: ön kontrol, kayıtta fiyat bulunmadığı için soruyu reddetti. Kayıt yalnızca "üç kademe var" bilgisini içerir.

Ortalama cevap süresi 3.5 saniyedir (38 sorunun ortalaması). Süre soruya göre değişir: eşikte reddedilenler anında, doğrulama ya da ön kontrolde reddedilenler yaklaşık 1.6 saniye, cevap üretilenler 2.4 ile 12 saniye arasında sürdü.

Ayrıntılar `evaluation.md` dosyasındadır. Tablodaki "Otomatik" sütunu kaba bir anahtar kelime kontrolüdür ve bozuk çeviri içeren cevapları da geçmiş sayabilir; asıl ölçü "Elle değerlendirme" sütunudur.

## Kaynaklar ve referanslar

Proje, Microsoft Tech Community'deki "Building Your First Local RAG Application with Foundry Local" yazısındaki mimariyi izler (https://techcommunity.microsoft.com/blog/azuredevcommunityblog/building-your-first-local-rag-application-with-foundry-local/4501968). Foundry Local kurulumu, embedding ve sohbet istemcisi için Microsoft Learn'deki Foundry Local başlangıç kılavuzu ile "Tutorial: Build a RAG application" eğitimi izlendi.

## Bilinen kısıtlar

- **Küçük bilgi tabanı:** İki kaynak, toplam 40 soru-cevap kaydı. Arama yöntemi soru-cevap formatına göre ayarlandı; düz paragraf içeren dokümanlarda ayrıca test edilmeli.
- **Takma adlar elle yazılır:** Yeni bir kayıt eklendiğinde Türkçe sorularının `aliases_tr.txt` içine eklenmesi gerekir; eklenmezse kayıt yine bulunur, ama Türkçe sorularda skoru daha düşük çıkabilir.
- **Eşik ve doğrulama küçük bir test setine göre ayarlandı:** Eşik (0.46) ve `VERIFY_BELOW` (0.70) 44 soruluk arama testi ve 38 soruluk uçtan uca testle seçildi. Yeni kayıtlar eklendiğinde ya da başka sorular sorulduğunda yeniden kalibre edilmeli. Konuya yakın genel sorular eşiği geçebilir; bunları doğrulama adımı yakalar.
- **Doğrulama ve ön kontrol küçük modele dayanır:** İki adım da 2B modelin `SAME/DIFFERENT` ve `YES/NO` kararlarını kullanır. İlk denemede `YES/NO` biçimi "Finale kalan takımlar için konaklama sağlanıyor mu?" sorusunu yanlışlıkla reddetti, `SAME/DIFFERENT` biçimine geçilince düzeldi. Model her soruda aynı kararı vermeyebilir.
- **Ön kontrol kelime listesine bağlı:** Ön kontrol yalnızca "kaç", "en fazla", "ne kadar" gibi sayı/miktar sözcükleri geçen sorularda çalışır. Kısmi bilgi içeren kayıtlarda soruyu fazla katı reddedebilir ("Microsoft 365 Education kaç para?": kayıtta fiyat yok ama "üç kademe var" bilgisi var).
- **Küçük LLM:** 2 milyar parametreli model İngilizce kaynak metinden Türkçe üretirken zaman zaman bozuk çeviri ya da cümle yapar, cevabı soruyu tekrarlayarak başlatabilir ve bazen Türkçe cevaba İngilizce ifadeler karıştırır. Bu yüzden her cevapla birlikte kaynak metin gösterilir, kullanıcı cevabı bununla karşılaştırabilir. Daha büyük model (4B) bu bilgisayarda cevap üretilmeden iptal edildiği için kullanılamadı.
- **Cevap süresi:** Ortalama 3.5 saniye/soru ölçüldü. Cevap üretilen sorularda süre 2.4 ile 12 saniye arasında değişti. Yavaşlığın kaynağı kesin belirlenemedi.
- **Yalnızca Windows'ta denendi:** Foundry Local Windows, macOS ve Linux'u destekler, ama proje yalnızca Windows'ta (`foundry-local-sdk-winml`) çalıştırıldı.
- **Brute-force arama:** Tüm kayıtlar bellekte taranır; bu boyutta sorun yok, binlerce kayıtta yavaşlar.