"""Uçtan uca değerlendirme: retrieval + ön kontrol + LLM cevabı, evaluation.md üretir.

Çalıştırma:  python test_end_to_end.py

NOT: Otomatik işaret anahtar kelime kontrolüne dayanan KABA bir ölçüdür (çeviri hatalarını göremez).
Rapora koymadan önce cevapları oku ve MANUAL sözlüğüne kendi değerlendirmeni yaz.
"""
import time

from config import BASE_DIR, EMBED_MODEL_ALIAS, LLM_ALIAS, THRESHOLD, TOP_K, VERIFY_BELOW, W_QUESTION
from assistant import SCORE_MARGIN, USE_PRECHECK, load_llm, respond
from retriever import Retriever

# (soru, cevapta geçmesi beklenen anahtar kelimelerden herhangi biri; None = reddedilmeli)
TESTS = [
    # --- TEKNOFEST ---
    ("TEKNOFEST nedir?", ["festival", "havacılık", "aerospace"]),
    ("What is TEKNOFEST?", ["festival", "aerospace", "largest"]),
    ("TEKNOFEST'e giriş ücretli mi?", ["ücretsiz", "değildir", "free"]),
    ("Is there an admission fee for the festival?", ["no admission", "free", "no fee"]),
    ("TEKNOFEST ne zaman yapılır?", ["her yıl", "farklı", "every year"]),
    ("TEKNOFEST'e ziyaretçi olarak nasıl katılırım?", ["kayıt", "qr", "registration"]),
    ("TEKNOFEST hangi alanları kapsıyor?", ["yapay zeka", "artificial intelligence", "havacılık"]),
    ("Rapor şablonlarını nereden indirebilirim?", ["şartname", "belge", "specification"]),
    ("Milli Teknoloji Hamlesi nedir?", ["vizyon", "kalkınma", "vision"]),
    ("Takımlara maddi destek veriliyor mu?", ["destek", "ulaşım", "konaklama", "support"]),
    ("Ulaşım ve konaklama desteği var mı?", ["ulaşım", "konaklama", "transportation"]),
    ("Projelere para yardımı yapılıyor mu?", ["destek", "support"]),
    # --- Microsoft 365 Education ---
    ("Microsoft 365 Education nedir?", ["platform"]),
    ("What is Microsoft 365 Education?", ["platform"]),
    ("Microsoft 365 Education kaç para?", ["kademe", "üç", "three"]),
    ("A1, A3 ve A5 arasındaki fark nedir?", ["a1", "a3", "a5"]),
    ("Office 365 ile Microsoft 365 Education arasındaki fark nedir?", ["ai", "yapay zeka", "güvenlik"]),
    ("Teams'e nasıl giriş yaparım?", ["e-posta", "şifre", "email"]),
    ("How do I sign in to Teams?", ["email", "password", "sign in"]),
    ("Windows 11'e geçmeli miyim?", ["hız", "güvenlik", "speed", "faydalı"]),
    ("Windows 10 uygulamalarım Windows 11'de çalışır mı?", ["uyumlu", "compatible", "çalışır"]),
    ("Copilot+ PC nedir?", ["yapay zeka", "ai", "on-device"]),
    ("OneDrive hesabını kim yönetir?", ["okul", "school", "yönetici"]),
    # --- Zayıf eşleşmeler (düşük skor): yine de cevaplanmalı ---
    ("Finale kalan takımlar için konaklama sağlanıyor mu?", ["konaklama", "ulaşım", "accommodation"]),
    ("Windows 11 almaya değer mi?", ["hız", "güvenlik", "speed", "faydalı"]),
    # --- Reddedilmesi gerekenler: konuya yakın ama kaynakta cevabı yok ---
    ("TEKNOFEST'te kaç takım yarışır?", None),
    ("TEKNOFEST'e kaç kişi katılıyor?", None),
    ("Teams toplantısına en fazla kaç kişi katılabilir?", None),
    ("Microsoft 365 A3 lisansı kaç dolar?", None),
    ("TEKNOFEST ödülleri ne kadar?", None),
    # --- Reddedilmesi gerekenler: konuya yakın ama çok genel (kaynakta doğrudan cevabı yok) ---
    ("what is microsoft?", None),
    ("Microsoft kimdir?", None),
    # --- Reddedilmesi gerekenler: konu dışı ---
    ("Bitcoin fiyatı nedir?", None),
    ("What is the capital of France?", None),
    ("Bugün hava nasıl?", None),
    ("Python nedir?", None),
    # --- Edge cases: very general input ---
    ("Merhaba", None),
    ("Bu nedir?", None),
]

# Elle değerlendirme (çalıştırdıktan sonra cevapları okuyup doldur), örnek:
#   "Soru metni": "✅ Doğru",  "⚠️ Küçük hata: ...",  "❌ Yanlış: ..."
MANUAL = {
    "TEKNOFEST nedir?": "⚠️ Küçük hata: cevap soruyu tekrarlıyor",
    "What is TEKNOFEST?": "✅ Doğru",
    "TEKNOFEST'e giriş ücretli mi?": "✅ Doğru",
    "Is there an admission fee for the festival?": "✅ Doğru",
    "TEKNOFEST ne zaman yapılır?": "✅ Doğru",
    "TEKNOFEST'e ziyaretçi olarak nasıl katılırım?": "✅ Doğru",
    "TEKNOFEST hangi alanları kapsıyor?": "⚠️ Küçük hata: \"environment\" yerine \"çeviklik\"",
    "Rapor şablonlarını nereden indirebilirim?": "✅ Doğru",
    "Milli Teknoloji Hamlesi nedir?": "✅ Doğru",
    "Takımlara maddi destek veriliyor mu?": "⚠️ Küçük hata: soruyu tekrarlıyor, Türkçe ve İngilizce karışık",
    "Ulaşım ve konaklama desteği var mı?": "✅ Doğru",
    "Projelere para yardımı yapılıyor mu?": "⚠️ Küçük hata: bozuk çeviri (\"kahramanluk konforları\")",
    "Microsoft 365 Education nedir?": "⚠️ Küçük hata: Türkçe soruya İngilizce cevap, soruyu tekrarlıyor",
    "What is Microsoft 365 Education?": "✅ Doğru",
    "Microsoft 365 Education kaç para?": "⚠️ Küçük hata: ön kontrol reddetti; kaynakta fiyat yok, üç kademe bilgisi var",
    "A1, A3 ve A5 arasındaki fark nedir?": "⚠️ Küçük hata: bozuk Türkçe ifadeler (\"kapsamunda\")",
    "Office 365 ile Microsoft 365 Education arasındaki fark nedir?": "✅ Doğru",
    "Teams'e nasıl giriş yaparım?": "⚠️ Küçük hata: soruyu tekrarlıyor",
    "How do I sign in to Teams?": "✅ Doğru",
    "Windows 11'e geçmeli miyim?": "✅ Doğru",
    "Windows 10 uygulamalarım Windows 11'de çalışır mı?": "✅ Doğru",
    "Copilot+ PC nedir?": "⚠️ Küçük hata: bozuk ifade (\"On-ikisinde AI\")",
    "OneDrive hesabını kim yönetir?": "⚠️ Küçük hata: soruyu tekrarlıyor",
    "TEKNOFEST'te kaç takım yarışır?": "✅ Doğru reddetti",
    "TEKNOFEST'e kaç kişi katılıyor?": "✅ Doğru reddetti",
    "Teams toplantısına en fazla kaç kişi katılabilir?": "✅ Doğru reddetti",
    "Microsoft 365 A3 lisansı kaç dolar?": "✅ Doğru reddetti",
    "TEKNOFEST ödülleri ne kadar?": "✅ Doğru reddetti",
    "Bitcoin fiyatı nedir?": "✅ Doğru reddetti",
    "What is the capital of France?": "✅ Doğru reddetti",
    "Bugün hava nasıl?": "✅ Doğru reddetti",
    "Python nedir?": "✅ Doğru reddetti",
    "Merhaba": "✅ Doğru reddetti",
    "Bu nedir?": "✅ Doğru reddetti",
    "Finale kalan takımlar için konaklama sağlanıyor mu?": "✅ Doğru",
    "Windows 11 almaya değer mi?": "⚠️ Küçük hata: soruyu tekrarlıyor",
    "what is microsoft?": "✅ Doğru reddetti",
    "Microsoft kimdir?": "✅ Doğru reddetti",
}

REFUSAL_MARKERS = [
    "bilgim yok", "bilgi yok", "bilgi verilmemiş", "bilgi bulunmuyor", "bilgi bulunmamaktadır",
    "bulunmamaktadır", "belirtilmemiş", "yeterli bilgi", "don't have", "do not have",
    "no information", "not provided", "not mention", "no_answer",
]


def is_refusal(text):
    t = text.lower()
    return any(m in t for m in REFUSAL_MARKERS)


def cell(text):
    """Markdown tablo hücresi için satır sonu ve | karakterlerini temizle."""
    return text.replace("\n", " ").replace("|", "/").strip()


def main():
    print("Modeller yükleniyor...")
    retriever = Retriever()
    model = load_llm()
    client = model.get_chat_client()

    rows, passed = [], 0
    try:
        for q, keywords in TESTS:
            t = time.perf_counter()
            result = respond(retriever, client, q)
            sec = time.perf_counter() - t
            top_score = result.top_score
            refused = result.status in ("threshold", "precheck")
            reply = result.reply
            if result.status == "threshold":
                reply += " (eşikte reddedildi)"
            elif result.status == "precheck":
                reply += " (ön kontrolde reddedildi)"

            if keywords is None:
                ok = refused or is_refusal(reply)
                expected = "Reddedilmeli"
            else:
                ok = (not refused) and (not is_refusal(reply)) and any(k in reply.lower() for k in keywords)
                expected = "Cevap: " + " / ".join(keywords[:3])

            passed += ok
            mark = "✅" if ok else "❌"
            print(f"{mark} {sec:5.1f}s  skor={top_score:.3f}  {q}\n      -> {reply[:150]}")
            rows.append((q, expected, top_score, reply, sec, mark))
    finally:
        model.unload()
        retriever.embedder.close()

    avg = sum(r[4] for r in rows) / len(rows)
    lines = [
        "# Uçtan Uca Değerlendirme",
        "",
        f"- LLM: `{LLM_ALIAS}`",
        f"- Embedding: `{EMBED_MODEL_ALIAS}` (Foundry Local)",
        f"- Ayarlar: W_QUESTION={W_QUESTION}, THRESHOLD={THRESHOLD}, TOP_K={TOP_K}, "
        f"VERIFY_BELOW={VERIFY_BELOW}, SCORE_MARGIN={SCORE_MARGIN}, USE_PRECHECK={USE_PRECHECK}, Türkçe takma adlar: açık",
        f"- Otomatik kontrol (anahtar kelime): **{passed}/{len(TESTS)}**",
        f"- Ortalama süre: {avg:.1f} sn/soru",
        "",
        "| # | Soru | Beklenen | En iyi skor | Gelen cevap | Süre (sn) | Otomatik | Elle değerlendirme |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, (q, exp, sc, reply, sec, mark) in enumerate(rows, 1):
        lines.append(
            f"| {i} | {cell(q)} | {cell(exp)} | {sc:.3f} | {cell(reply)} | {sec:.1f} | {mark} | "
            f"{cell(MANUAL.get(q, '—'))} |"
        )

    out = BASE_DIR / "evaluation.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSonuç: {passed}/{len(TESTS)}  |  ortalama {avg:.1f} sn/soru")
    print(f"Tablo kaydedildi: {out}")


if __name__ == "__main__":
    main()