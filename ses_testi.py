"""Ses testi: 20 cümle okunur, kelime hataları ölçülür. Kayıtlar yalnızca bu bilgisayarda kalır."""
import json
import os
import shutil
import time
from collections import Counter

CUMLELER = [
    "Bugün hava çok güzel, öğleden sonra yürüyüşe çıkalım.",
    "Toplantıyı yarın sabaha erteleyebilir miyiz?",
    "Çocuklar bahçede top oynarken yağmur başladı.",
    "Bu ödevi akşama kadar bitirmem gerekiyor.",
    "Kardeşim üniversite sınavına hazırlanıyor.",
    "Buzdolabında süt kalmamış, markete uğrar mısın?",
    "Şoför, köşedeki ağacın gölgesine park etti.",
    "İlgini çekerse sana güzel bir kitap önerebilirim.",
    "Görüşmeyeli nasılsın, işler yolunda mı?",
    "Spor yapmadan önce mutlaka ısınmalısın.",
    "Dün gece hiç uyuyamadım, bugün çok yorgunum.",
    "Gerçekten başardık, inanamıyorum!",
    "Yeter artık, aynı şeyi tekrar tekrar söylemek istemiyorum.",
    "Seni çok özledim, keşke burada olsaydın.",
    "Projeyi GitHub'a yükledim, bağlantıyı Discord'dan gönderiyorum.",
    "Yapay zekâ modelini kendi bilgisayarımda çalıştırıyorum.",
    "Ekran kartının belleği bu oyun için yeterli değil.",
    "WhatsApp'tan attığım videoyu izledin mi?",
    "Karşıdaki kırtasiyeden kâğıt ve kurşun kalem aldım.",
    "Değerlendirmelerinizi bekliyor, iyi çalışmalar diliyorum.",
]


# ---------- ölçüm ----------
def sadelestir(kelime):
    """Büyük harf, noktalama, kesme ve şapka farkı hata sayılmasın."""
    kelime = kelime.replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("âîû", "aiu"))
    return "".join(h for h in kelime if h.isalnum())


def kelimeler(metin):
    return [k for k in metin.replace("…", " ").split() if sadelestir(k)]


def hatalar(beklenen, duyulan):
    """En az değişiklikli eşleştirme. (beklenen, duyulan) farklarını verir; eksik veya fazla kelimede biri ''."""
    b, d = kelimeler(beklenen), kelimeler(duyulan)
    x, y = [sadelestir(k) for k in b], [sadelestir(k) for k in d]
    m = [[i + j if not i or not j else 0 for j in range(len(d) + 1)] for i in range(len(b) + 1)]
    for i in range(1, len(b) + 1):
        for j in range(1, len(d) + 1):
            m[i][j] = min(m[i - 1][j - 1] + (x[i - 1] != y[j - 1]), m[i - 1][j] + 1, m[i][j - 1] + 1)
    i, j, fark = len(b), len(d), []
    while i or j:
        if i and j and m[i][j] == m[i - 1][j - 1] + (x[i - 1] != y[j - 1]):
            i, j = i - 1, j - 1
            if x[i] != y[j]:
                fark.append((b[i], d[j]))
        elif i and m[i][j] == m[i - 1][j] + 1:
            i -= 1
            fark.append((b[i], ""))
        else:
            j -= 1
            fark.append(("", d[j]))
    return fark[::-1]


def dogruluk(sonuclar):
    """Doğru kelime yüzdesi: 100 - kelime hata oranı."""
    toplam = sum(len(kelimeler(s["beklenen"])) for s in sonuclar)
    hata = sum(len(hatalar(s["beklenen"], s["duyulan"])) for s in sonuclar)
    return max(0.0, 100 * (1 - hata / toplam)) if toplam else 0.0


def sozluk_bicimi(kelime):
    """GitHub'a, -> GitHub"""
    return kelime.replace("’", "'").split("'")[0].strip(".,;:!?\"()")


def onceki_dogruluk(klasor, haric=None):
    """Tamamlanmış son testin doğruluğu; yoksa None."""
    for dosya in sorted(klasor.glob("*/sonuc.json"), reverse=True):
        if dosya.parent == haric:
            continue
        try:
            veri = json.loads(dosya.read_text(encoding="utf-8"))
            if veri["tamamlandi"]:
                return float(veri["dogruluk"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


# ---------- pencere ----------
class SesTesti:
    """`sira` ve `bekliyor` dinleme iş parçacığından okunur; arayüze yalnızca ana iş parçacığı dokunur."""

    def __init__(self, ana, klasor, wav_yap, tus_adi, sozluge_ekle, kapaninca):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.klasor, self.wav_yap, self.tus_adi = klasor, wav_yap, tus_adi
        self.sozluge_ekle, self.kapaninca = sozluge_ekle, kapaninca
        self.p = p = tk.Toplevel(ana)
        p.title("Dikte ses testi")
        p.geometry("640x430")
        p.minsize(560, 400)
        p.attributes("-topmost", True)
        p.protocol("WM_DELETE_WINDOW", self.kapat)
        self.govde = None
        self.basla()

    def basla(self):
        self.sira, self.bekliyor = 0, False
        self.sonuclar = {}
        self.yol = self.klasor / time.strftime("%Y-%m-%d_%H%M%S")
        self._yenile()
        ttk, tk, g = self.ttk, self.tk, self.govde
        self.baslik = ttk.Label(g, font=("Segoe UI", 10))
        self.baslik.pack(anchor="w")
        self.cubuk = ttk.Progressbar(g, maximum=len(CUMLELER))
        self.cubuk.pack(fill="x", pady=(4, 14))
        self.cumle = tk.Label(g, font=("Segoe UI", 18, "bold"), wraplength=580, justify="left", anchor="w")
        self.cumle.pack(fill="x")
        ttk.Label(g, text=f"{self.tus_adi()} tuşunu basılı tutup cümleyi doğal sesinizle okuyun, sonra bırakın.",
                  font=("Segoe UI", 10)).pack(anchor="w", pady=(8, 14))
        self.sonuc = tk.Label(g, font=("Segoe UI", 11), wraplength=580, justify="left", anchor="w")
        self.sonuc.pack(fill="x")
        alt = ttk.Frame(g)
        alt.pack(side="bottom", fill="x")
        self.geri = ttk.Button(alt, text="Öncekini tekrar oku", command=self._geri, state="disabled")
        self.geri.pack(side="left")
        ttk.Label(g, text="Ses kayıtları yalnızca bu bilgisayarda saklanır. Test sonunda silebilirsiniz.",
                  foreground="#666666").pack(side="bottom", anchor="w", pady=(0, 8))
        self._goster()

    def _yenile(self):
        if self.govde:
            self.govde.destroy()
        self.govde = self.ttk.Frame(self.p, padding=20)
        self.govde.pack(fill="both", expand=True)

    def _goster(self):
        self.baslik.config(text=f"Cümle {self.sira + 1} / {len(CUMLELER)}")
        self.cubuk.config(value=len(self.sonuclar))
        self.cumle.config(text=CUMLELER[self.sira])

    def _geri(self):
        if self.sira and not self.bekliyor:
            self.sira -= 1
            self.geri.config(state="disabled")
            self._goster()

    def etkin(self):
        return self.sira is not None

    def durum_goster(self, yazi):
        if self.etkin():
            self.sonuc.config(text=yazi, fg="#666666")

    def anlasilamadi(self, yazi="Konuşma anlaşılamadı, aynı cümleyi yeniden okuyun."):
        self.bekliyor = False
        if self.etkin():
            self.sonuc.config(text=yazi, fg="#b3261e")

    def sonuc_geldi(self, deneme, sira, ses, duyulan):
        if deneme != self.yol or sira != self.sira:  # test bu arada yeniden başlatıldı
            return
        self.bekliyor = False
        beklenen = CUMLELER[sira]
        try:
            self.yol.mkdir(parents=True, exist_ok=True)
            (self.yol / f"{sira + 1:02d}.wav").write_bytes(self.wav_yap(ses))
            self.sonuclar[sira] = {"dosya": f"{sira + 1:02d}.wav", "beklenen": beklenen, "duyulan": duyulan}
            self._kaydet()
        except OSError as h:
            self.anlasilamadi(f"Kayıt saklanamadı: {h}")
            return
        fark = hatalar(beklenen, duyulan)
        self.sonuc.config(text=("Önceki cümle doğru yazıldı." if not fark else f"Önceki cümle şöyle yazıldı: {duyulan}"),
                          fg="#2e7d32" if not fark else "#b45309")
        self.sira += 1
        self.geri.config(state="normal")
        if self.sira == len(CUMLELER):
            self.sira = None
            self._ozet()
        else:
            self._goster()

    def _kaydet(self):
        liste = [self.sonuclar[i] for i in sorted(self.sonuclar)]
        veri = {"tamamlandi": len(liste) == len(CUMLELER), "dogruluk": round(dogruluk(liste), 1), "cumleler": liste}
        (self.yol / "sonuc.json").write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")

    def _ozet(self):
        tk, ttk = self.tk, self.ttk
        liste = [self.sonuclar[i] for i in sorted(self.sonuclar)]
        onceki = onceki_dogruluk(self.klasor, self.yol)
        self._yenile()
        g = self.govde
        tk.Label(g, text=f"Doğru kelime oranı: %{dogruluk(liste):.1f}".replace(".", ","),
                 font=("Segoe UI", 20, "bold"), anchor="w").pack(fill="x")
        if onceki is not None:
            ttk.Label(g, text=f"Önceki test: %{onceki:.1f}".replace(".", ",")).pack(anchor="w")
        alt = ttk.Frame(g)
        alt.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(alt, text="Yeniden test et", command=self.basla).pack(side="left")
        ttk.Button(alt, text="Kayıtları aç", command=lambda: os.startfile(self.yol)).pack(side="left", padx=6)
        ttk.Button(alt, text="Bu testin kayıtlarını sil", command=self._sil).pack(side="right")
        self.bilgi = ttk.Label(g, foreground="#2e7d32")
        self.bilgi.pack(side="bottom", anchor="w")
        fark = Counter(f for s in liste for f in hatalar(s["beklenen"], s["duyulan"]))
        if not fark:
            ttk.Label(g, text="Hiç hata yok.").pack(anchor="w", pady=10)
            return
        ttk.Label(g, text="Hatalı kelimeler (beklenen → yazılan). İsim ve terimleri seçip sözlüğe ekleyin:",
                  wraplength=580).pack(anchor="w", pady=(10, 4))
        self.farklar = [f for f, _ in fark.most_common()]
        ttk.Button(g, text="Seçilenleri sözlüğe ekle", command=self._ekle).pack(side="bottom", anchor="w", pady=(6, 4))
        cerceve = ttk.Frame(g)
        cerceve.pack(fill="both", expand=True)
        kaydirma = ttk.Scrollbar(cerceve)
        kaydirma.pack(side="right", fill="y")
        self.kutu = tk.Listbox(cerceve, selectmode="multiple", font=("Segoe UI", 11), height=6,
                               yscrollcommand=kaydirma.set)
        self.kutu.pack(side="left", fill="both", expand=True)
        kaydirma.config(command=self.kutu.yview)
        for b, d in self.farklar:
            self.kutu.insert("end", f"{b or '(fazladan)'}  →  {d or '(yazılmadı)'}")

    def _ekle(self):
        secilen = [sozluk_bicimi(self.farklar[i][0]) for i in self.kutu.curselection()]
        secilen = list(dict.fromkeys(k for k in secilen if k))
        if not secilen:
            self.bilgi.config(text="Önce listeden bir kelime seçin.")
            return
        try:
            self.sozluge_ekle(secilen)
            self.bilgi.config(text="Sözlüğe eklendi: " + ", ".join(secilen))
        except (OSError, ValueError) as h:
            self.bilgi.config(text=f"Eklenemedi: {h}")

    def _sil(self):
        from tkinter import messagebox
        if messagebox.askyesno("Kayıtları sil", "Bu testin ses kayıtları ve sonucu kalıcı olarak silinsin mi?",
                               parent=self.p):
            try:
                shutil.rmtree(self.yol)
            except OSError as h:
                self.bilgi.config(text=f"Silinemedi: {h}")
                return
            self.kapat()

    def kapat(self):
        self.sira = None
        self.p.destroy()
        self.kapaninca()
