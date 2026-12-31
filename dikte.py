"""Yerel Türkçe dikte: tuşu basılı tut, konuş, bırak; metin imlecin olduğu yere yazılır.

Ses yalnızca bellekte tutulur ve bu bilgisayardaki whisper-server'a gönderilir.
Tek istisna, kullanıcının başlattığı ses testidir: kayıtlar bu bilgisayarda saklanır.
"""
import ctypes
import io
import json
import math
import os
import queue
import re
import socket
import subprocess
import threading
import time
import urllib.request
import uuid
import wave
from ctypes import wintypes
from pathlib import Path

import numpy as np

from ses_testi import SesTesti

SURUM = "0.2.0"
KOK = Path(os.environ.get("DIKTE_VERI") or Path.home() / ".dikte")
MOTOR = KOK / "motor" / "Release" / "whisper-server.exe"
MOTOR_CUDA = KOK / "motor-cuda" / "Release" / "whisper-server.exe"
MODEL = KOK / "model" / "ggml-large-v3-turbo-q5_0.bin"
AYAR_DOSYASI = KOK / "ayarlar.json"
TEST_KLASORU = KOK / "ses-testi"

HIZ = 16000
EN_KISA_SN = 0.35
EN_UZUN_SN = 120
SESSIZLIK_ESIGI = 0.003
TUSLAR = {"Sağ Ctrl": 0xA3, "F8": 0x77, "F9": 0x78}
VARSAYILAN = {
    "tus": "Sağ Ctrl",
    "ekran_karti": True,
    "canli_onizleme": True,
    "dolgu_temizle": True,
    "sozluk": [],
    "duzeltmeler": {},
    "is_parcacigi": 4,
}
ONIZLEME_ARALIGI_SN = 0.7
ONIZLEME_PENCERESI_SN = 25

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAsyncKeyState.restype = ctypes.c_short


# ---------- ayarlar ----------
def ayarlari_oku():
    ayar = dict(VARSAYILAN)
    try:
        ayar.update(json.loads(AYAR_DOSYASI.read_text(encoding="utf-8-sig")))
    except FileNotFoundError:
        ayarlari_yaz(ayar)
    except (OSError, ValueError, TypeError):
        pass  # bozuk dosyanın üstüne yazma, varsayılanla devam et
    for ad, deger in VARSAYILAN.items():
        if type(ayar[ad]) is not type(deger):
            ayar[ad] = deger
    if ayar["tus"] not in TUSLAR:
        ayar["tus"] = VARSAYILAN["tus"]
    return ayar


def ayarlari_yaz(ayar):
    AYAR_DOSYASI.write_text(json.dumps(ayar, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- klavye ----------
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):  # INPUT birleşiminin doğru boyutu için gerekli
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _GIRDI(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _GIRDI)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def basili(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def metni_yaz(metin):
    """Panoya dokunmadan Unicode tuş girdisi gönderir. Hepsi kabul edildiyse True."""
    son = time.time() + 2
    while any(basili(v) for v in (0x10, 0x11, 0x12, 0x5B, 0x5C)):  # Shift/Ctrl/Alt/Win
        if time.time() > son:
            return False
        time.sleep(0.01)
    for i, satir in enumerate(metin.split("\n")):
        if (i and not _satir_atla()) or not _satiri_yaz(satir):
            return False
    return True


def _satir_atla():
    """Shift+Enter: sohbet uygulamalarında mesajı göndermeden alt satıra geçer."""
    girdiler = (INPUT * 4)()
    for i, (vk, bayrak) in enumerate(((0x10, 0), (0x0D, 0), (0x0D, 2), (0x10, 2))):
        girdiler[i].type = 1
        girdiler[i].u.ki = KEYBDINPUT(vk, 0, bayrak, 0, 0)
    return user32.SendInput(4, girdiler, ctypes.sizeof(INPUT)) == 4


def _satiri_yaz(metin):
    kod = metin.encode("utf-16-le")
    birimler = [int.from_bytes(kod[i:i + 2], "little") for i in range(0, len(kod), 2)]
    for b in range(0, len(birimler), 40):
        parca = birimler[b:b + 40]
        girdiler = (INPUT * (2 * len(parca)))()
        for i, birim in enumerate(parca):
            for j, bayrak in enumerate((0x0004, 0x0004 | 0x0002)):  # UNICODE, KEYUP
                girdiler[2 * i + j].type = 1
                girdiler[2 * i + j].u.ki = KEYBDINPUT(0, birim, bayrak, 0, 0)
        if user32.SendInput(len(girdiler), girdiler, ctypes.sizeof(INPUT)) != len(girdiler):
            return False
        time.sleep(0.01)
    return True


# ---------- ses ----------
class Kayit:
    def __init__(self):
        import sounddevice as sd
        self.parcalar = []
        self.akis = sd.InputStream(samplerate=HIZ, channels=1, dtype="float32", callback=self._al)
        try:
            self.akis.start()
        except Exception:
            self.akis.close()
            raise

    def _al(self, veri, *_):
        self.parcalar.append(veri[:, 0].copy())

    def simdiye_kadar(self):
        parcalar = list(self.parcalar)
        return np.concatenate(parcalar) if parcalar else np.zeros(0, "float32")

    def bitir(self):
        self.akis.stop()
        self.akis.close()
        return np.concatenate(self.parcalar) if self.parcalar else np.zeros(0, "float32")


def konusma_var(ses):
    """En yüksek 100 ms'lik bölümün düzeyine bakar; sessizlikte Whisper metin uydurabilir."""
    n = HIZ // 10
    if len(ses) < EN_KISA_SN * HIZ:
        return False
    kare = ses[: len(ses) // n * n].reshape(-1, n)
    return float(np.sqrt((kare ** 2).mean(axis=1)).max()) > SESSIZLIK_ESIGI


def wav_yap(ses):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(HIZ)
        w.writeframes((np.clip(ses, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def ses_baglami(saniye):
    """Kısa kayıtta kodlayıcının işini azaltır (50 birim = 1 sn). 0 = tam 30 sn."""
    birim = math.ceil((saniye * 50 + 128) / 64) * 64
    return 0 if birim >= 1500 else max(birim, 512)


def temizle(metin):
    metin = re.sub(r"\s+", " ", metin).strip()
    # Whisper'ın sessizlikte ürettiği bilinen altyazı kalıpları
    if re.fullmatch(r"[\[(].*[\])]|altyaz[ıi] m\.?\s?k\.?|izlediğiniz için teşekkür(ler| ederim)\.?", metin, re.I):
        return ""
    return metin


def metni_isle(metin, ayar):
    """Dolgu seslerini atar, kişisel düzeltmeleri ve sesli komutları uygular."""
    if ayar["dolgu_temizle"]:
        metin = re.sub(r"(?<!\w)(?:[ıI]{2,}|[eE]{3,}|[hH]+m{2,})(?!\w)(?:\.{2,}|…|,)?\s*", "", metin)
    for yanlis, dogru in ayar["duzeltmeler"].items():
        if yanlis:
            metin = re.sub(rf"(?<!\w){re.escape(yanlis)}(?!\w)", lambda _: str(dogru), metin, flags=re.I)
    # Komut yalnızca tek başına bir cümle gibi söylendiyse çalışır.
    for komut, sonuc in (("yeni paragraf", "\n\n"), ("yeni satır", "\n")):
        metin = re.sub(rf"(^|[.!?,:;\n])\s*{komut}\s*(?:[.!?,:;]+\s*|$)",
                       lambda e: ("" if e[1] == "\n" else "." if e[1] == "," else e[1]) + sonuc, metin, flags=re.I)
    return re.sub(r"[ \t]+", " ", metin).strip(" ")


# ---------- motor ----------
def _is_nesnesi():
    """Uygulama nasıl kapanırsa kapansın motorun da kapanmasını sağlar."""
    class TEMEL(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                    ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class GENIS(ctypes.Structure):
        _fields_ = [("temel", TEMEL), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    nesne = kernel32.CreateJobObjectW(None, None)
    bilgi = GENIS()
    bilgi.temel.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(nesne, 9, ctypes.byref(bilgi), ctypes.sizeof(bilgi)):
        raise ctypes.WinError(ctypes.get_last_error())
    return nesne


class Motor:
    def __init__(self, ayar, cuda=False):
        exe = MOTOR_CUDA if cuda else MOTOR
        self.cuda = cuda
        for yol in (exe, MODEL):
            if not yol.exists():
                raise FileNotFoundError(f"Dosya eksik: {yol}")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.ayar = ayar
        self.surec = subprocess.Popen(
            [str(exe), "-m", str(MODEL), "-l", "tr", "-t", str(ayar["is_parcacigi"]),
             "--host", "127.0.0.1", "--port", str(self.port), "-nt", "-sns"]
            + ([] if cuda else ["-ng"]),
            cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        self._nesne = _is_nesnesi()
        kernel32.AssignProcessToJobObject(self._nesne, int(self.surec._handle))
        # Sistem vekil sunucusu ayarlı olsa bile ses bu bilgisayardan çıkmasın.
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def bekle(self, sure=90):
        son = time.time() + sure
        while time.time() < son:
            if self.surec.poll() is not None:
                raise RuntimeError(f"Motor kapandı (kod {self.surec.returncode})")
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.5).close()
                return
            except OSError:
                time.sleep(0.2)
        raise TimeoutError("Motor zamanında açılmadı")

    def cevir(self, ses, onizleme=False):
        # Kısaltılmış bağlam hızlıdır ama cümle tekrarına yol açabilir: ekran kartında
        # yalnızca önizlemede, işlemcide ise süre kabul edilebilir kalsın diye her zaman.
        baglam = ses_baglami(len(ses) / HIZ) if onizleme or not self.cuda else 0
        alanlar = {"response_format": "json", "language": "tr", "temperature": "0",
                   "audio_ctx": str(baglam)}
        if self.ayar["sozluk"]:
            alanlar["prompt"] = ", ".join(self.ayar["sozluk"]) + "."
        sinir = uuid.uuid4().hex
        govde = b"".join(
            f'--{sinir}\r\nContent-Disposition: form-data; name="{ad}"\r\n\r\n{deger}\r\n'.encode()
            for ad, deger in alanlar.items())
        govde += (f'--{sinir}\r\nContent-Disposition: form-data; name="file"; filename="ses.wav"\r\n'
                  "Content-Type: audio/wav\r\n\r\n").encode() + wav_yap(ses) + f"\r\n--{sinir}--\r\n".encode()
        istek = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/inference", govde,
            {"Content-Type": f"multipart/form-data; boundary={sinir}"})
        with self.http.open(istek, timeout=300) as yanit:
            veri = json.loads(yanit.read().decode("utf-8", "replace"))
        if "text" not in veri:
            raise RuntimeError(veri.get("error", "Motor yanıt vermedi"))
        return temizle(veri["text"])

    @classmethod
    def baslat(cls, ayar):
        """Önce ekran kartını dener (deneme çevirisiyle), olmazsa işlemciye döner."""
        for cuda in ([True] if ayar["ekran_karti"] and MOTOR_CUDA.exists() else []) + [False]:
            motor = cls(ayar, cuda)
            try:
                motor.bekle()
                if cuda:
                    motor.cevir(np.zeros(HIZ, "float32"))
                return motor
            except Exception:
                motor.kapat()
                if not cuda:
                    raise

    def kapat(self):
        if self.surec.poll() is None:
            self.surec.terminate()


# ---------- arayüz ----------
class Onizleme:
    """Ekranın altında, odağı çalmayan ve tıklamaları geçiren metin şeridi."""

    def __init__(self, ana):
        import tkinter as tk
        self.p = p = tk.Toplevel(ana)
        p.withdraw()
        p.overrideredirect(True)
        p.attributes("-topmost", True, "-alpha", 0.92)
        self.yazi = tk.Label(p, font=("Segoe UI", 14), fg="white", bg="#202124", padx=18, pady=10,
                             wraplength=760, justify="left")
        self.yazi.pack()
        p.update_idletasks()
        user32.GetParent.restype = wintypes.HWND
        pencere = wintypes.HWND(user32.GetParent(wintypes.HWND(p.winfo_id())) or p.winfo_id())
        # LAYERED | NOACTIVATE | TOOLWINDOW | TRANSPARENT
        stil = user32.GetWindowLongW(pencere, -20)
        user32.SetWindowLongW(pencere, -20, stil | 0x80000 | 0x8000000 | 0x80 | 0x20)

    def goster(self, metin):
        self.yazi.config(text=metin[-400:])
        self.p.update_idletasks()
        g, y = self.p.winfo_reqwidth(), self.p.winfo_reqheight()
        x = (self.p.winfo_screenwidth() - g) // 2
        self.p.geometry(f"+{x}+{self.p.winfo_screenheight() - y - 90}")
        self.p.deiconify()

    def gizle(self):
        self.p.withdraw()


class Uygulama:
    def __init__(self):
        import tkinter as tk
        from tkinter import ttk
        self.ayar = ayarlari_oku()
        self.olaylar, self.isler = queue.Queue(), queue.Queue()
        self.motor, self.kapaniyor = None, False
        self.p = p = tk.Tk()
        p.title(f"Dikte {SURUM}")
        p.geometry("600x280")
        simge = Path(__file__).with_name("dikte.ico")
        if simge.exists():
            p.iconbitmap(default=str(simge))
        p.attributes("-topmost", True)
        self.onizleme = Onizleme(p)
        self.onizleme_isi = queue.Queue(maxsize=1)
        self.kayit_no = 0
        self.durum = tk.Label(p, text="Model yükleniyor…", font=("Segoe UI", 13, "bold"), fg="white",
                              bg="#666666", pady=8)
        self.durum.pack(fill="x")
        ust = ttk.Frame(p, padding=(8, 6))
        ust.pack(fill="x")
        ttk.Label(ust, text="Basılı tutulacak tuş:").pack(side="left")
        self.tus = tk.StringVar(value=self.ayar["tus"])
        kutu = ttk.Combobox(ust, textvariable=self.tus, values=list(TUSLAR), state="readonly", width=10)
        kutu.pack(side="left", padx=6)
        kutu.bind("<<ComboboxSelected>>", self._tus_degisti)
        ttk.Button(ust, text="Son metni kopyala", command=self._kopyala).pack(side="right")
        ttk.Button(ust, text="Sözlük ve ayarlar", command=self._ayar_ac).pack(side="right", padx=6)
        ttk.Button(ust, text="Ses testi", command=self._test_ac).pack(side="right")
        self.test = None
        self.gecmis = tk.Text(p, wrap="word", font=("Segoe UI", 10), padx=8, pady=6, state="disabled")
        self.gecmis.pack(fill="both", expand=True)
        self.son_metin = ""
        p.protocol("WM_DELETE_WINDOW", self._kapat)
        for hedef in (self._calis, self._dinle, self._onizle):
            threading.Thread(target=hedef, daemon=True).start()
        p.after(50, self._olaylari_isle)

    def _tus_degisti(self, _):
        self._ayar_yenile()
        self.ayar["tus"] = self.tus.get()
        try:
            ayarlari_yaz(self.ayar)
        except OSError as h:
            self._bildir(f"Ayar kaydedilemedi: {h}", "#b3261e")
        self.p.focus_set()

    def _test_ac(self):
        if self.test:
            self.test.p.lift()
        elif self.motor is None:
            self._bildir("Ses testi için modelin yüklenmesini bekleyin", "#666666")
        else:
            self.test = SesTesti(self.p, TEST_KLASORU, wav_yap, lambda: self.ayar["tus"],
                                 self._sozluge_ekle, self._test_kapandi)

    def _test_kapandi(self):
        self.test = None

    def _sozluge_ekle(self, kelimeler):
        """Kullanıcının elle yaptığı değişiklikleri ezmemek için dosyanın güncel hâline ekler."""
        yeni = json.loads(AYAR_DOSYASI.read_text(encoding="utf-8-sig"))
        if not isinstance(yeni, dict) or not isinstance(yeni.get("sozluk", []), list):
            raise ValueError("ayarlar.json beklenen biçimde değil")
        yeni["sozluk"] = list(dict.fromkeys(yeni.get("sozluk", []) + kelimeler))
        ayarlari_yaz(yeni)
        self._ayar_yenile()

    def _pencere_bizim(self):
        surec = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), ctypes.byref(surec))
        return surec.value == os.getpid()

    def _ayar_ac(self):
        subprocess.Popen(["notepad.exe", str(AYAR_DOSYASI)])

    def _ayar_yenile(self):
        """Not Defteri'nde kaydedilen değişiklikler yeniden başlatmadan geçerli olur."""
        try:
            yeni = json.loads(AYAR_DOSYASI.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return  # yarım kalmış düzenleme: eldeki ayarla devam
        if isinstance(yeni, dict):
            for ad in ("sozluk", "duzeltmeler", "dolgu_temizle", "canli_onizleme"):
                if type(yeni.get(ad)) is type(VARSAYILAN[ad]):
                    self.ayar[ad] = yeni[ad]

    def _onizle(self):
        """Konuşma sürerken eldeki sesi çevirip ekranın altında gösterir."""
        while True:
            no, ses = self.onizleme_isi.get()
            motor = self.motor
            if no != self.kayit_no or not motor or not motor.cuda or not konusma_var(ses):
                continue
            sinir = ONIZLEME_PENCERESI_SN * HIZ
            try:
                metin = motor.cevir(ses[-sinir:], onizleme=True)
            except Exception:
                continue  # asıl çeviri hatayı ayrıca ele alır
            if metin and no == self.kayit_no:
                self.olaylar.put(("onizleme", ("… " if len(ses) > sinir else "") + metin, no))

    def _kopyala(self):
        if self.son_metin:
            self.p.clipboard_clear()
            self.p.clipboard_append(self.son_metin)

    def _kapat(self):
        self.kapaniyor = True
        if self.motor:
            self.motor.kapat()
        self.p.destroy()

    def _bildir(self, yazi, renk):
        self.olaylar.put(("durum", yazi, renk))

    def _hazir(self):
        yer = "ekran kartı" if self.motor and self.motor.cuda else "işlemci"
        self._bildir(f"Hazır ({yer}): {self.ayar['tus']} basılı tutup konuşun", "#2e7d32")

    def _olaylari_isle(self):
        while not self.olaylar.empty():
            tur, yazi, renk = self.olaylar.get()
            if tur == "durum":
                self.durum.config(text=yazi, bg=renk)
            elif tur == "onizleme":
                if renk == self.kayit_no:  # geç gelen eski önizlemeyi gösterme
                    self.onizleme.goster(yazi)
            elif tur == "gizle":
                self.onizleme.gizle()
            elif tur.startswith("test"):
                if self.test and tur == "test":
                    self.test.sonuc_geldi(*renk, yazi)
                elif self.test and tur == "test_durum":
                    self.test.durum_goster(yazi)
                elif self.test:
                    self.test.anlasilamadi(yazi)
            else:
                self.son_metin = yazi
                self.gecmis.config(state="normal")
                self.gecmis.insert("1.0", yazi + "\n\n")
                self.gecmis.config(state="disabled")
        if not self.kapaniyor:
            self.p.after(50, self._olaylari_isle)

    def _dinle(self):
        """Yalnızca seçilen tuşun durumuna bakar; başka tuşları kaydetmez."""
        while not self.kapaniyor:
            time.sleep(0.015)
            vk = TUSLAR[self.ayar["tus"]]
            if self.motor is None or not basili(vk):
                continue
            # Test penceresi açıkken başka programa yazmak yine mümkün olsun.
            test = self.test if self.test and self._pencere_bizim() else None
            if test and (test.bekliyor or not test.etkin()):
                while basili(vk):
                    time.sleep(0.02)
                continue
            cumle = (test.yol, test.sira) if test else None
            try:
                kayit = Kayit()
            except Exception as h:
                self._bildir(f"Mikrofon açılamadı: {h}", "#b3261e")
                if test:
                    self.olaylar.put(("test_olmadi", f"Mikrofon açılamadı: {h}", ""))
                while basili(vk):
                    time.sleep(0.02)
                continue
            self._ayar_yenile()
            self.kayit_no += 1
            self._bildir("Dinliyorum…", "#c62828")
            if test:
                self.olaylar.put(("test_durum", "Dinliyorum…", ""))
            canli = self.motor.cuda and self.ayar["canli_onizleme"] and not test
            if canli:
                self.olaylar.put(("onizleme", "Dinliyorum…", self.kayit_no))
            basla = son = time.time()
            while basili(vk) and time.time() - basla < EN_UZUN_SN:
                time.sleep(0.015)
                if canli and time.time() - son >= ONIZLEME_ARALIGI_SN and self.onizleme_isi.empty():
                    son = time.time()
                    self.onizleme_isi.put((self.kayit_no, kayit.simdiye_kadar()))
            self.kayit_no += 1  # bekleyen önizlemeleri geçersiz kıl
            self.olaylar.put(("gizle", "", ""))
            pencere = user32.GetForegroundWindow()
            time.sleep(0.12)  # son hece kesilmesin
            try:
                ses = kayit.bitir()
            except Exception as h:
                self._bildir(f"Kayıt hatası: {h}", "#b3261e")
                if test:
                    self.olaylar.put(("test_olmadi", f"Kayıt hatası, yeniden okuyun: {h}", ""))
                continue
            if konusma_var(ses):
                self._bildir("Yazıya çevriliyor…", "#ef6c00")
                if test:
                    test.bekliyor = True
                    self.olaylar.put(("test_durum", "Yazıya çevriliyor…", ""))
                self.isler.put((ses, pencere, cumle))
            elif len(ses) >= EN_KISA_SN * HIZ:
                self._bildir("Ses duyulmadı, mikrofonu kontrol edin", "#666666")
            else:
                self._hazir()
            if test and not test.bekliyor:
                self.olaylar.put(("test_olmadi", "Ses duyulmadı. Tuşu cümle bitene kadar basılı tutun, "
                                  "olmazsa mikrofonu kontrol edin.", ""))
            while basili(vk):  # süre sınırında tuş hâlâ basılıysa yeniden başlama
                time.sleep(0.02)

    def _calis(self):
        try:
            import sounddevice  # noqa: F401  (ilk basışta mikrofon daha çabuk açılsın)
            motor = Motor.baslat(self.ayar)
        except Exception as h:
            self._bildir(f"Başlatılamadı: {h}", "#b3261e")
            return
        self.motor = motor
        self._hazir()
        while True:
            ses, pencere, cumle = self.isler.get()
            try:
                basla = time.time()
                try:
                    metin = motor.cevir(ses)
                except Exception:
                    if not motor.cuda or self.kapaniyor:
                        raise
                    # Oyun ekran kartı belleğini doldurduysa kaydı kaybetme, işlemciyle çevir.
                    self._bildir("Ekran kartı kullanılamadı, işlemciyle çevriliyor…", "#ef6c00")
                    motor.kapat()
                    motor = Motor(self.ayar)
                    motor.bekle()
                    self.motor = motor
                    metin = motor.cevir(ses)
                metin = metni_isle(metin, self.ayar)
                if not metin:
                    self._bildir("Konuşma anlaşılamadı", "#666666")
                    if cumle:
                        self.olaylar.put(("test_olmadi", "Konuşma anlaşılamadı, aynı cümleyi yeniden okuyun.", ""))
                    continue
                if cumle:
                    self.olaylar.put(("test", metin, (*cumle, ses)))
                    self._hazir()
                    continue
                self.olaylar.put(("metin", metin, ""))
                if user32.GetForegroundWindow() != pencere:
                    self._bildir("Pencere değişti: metin aşağıda, kopyalayın", "#ef6c00")
                elif metni_yaz(metin if metin.endswith("\n") else metin + " "):
                    self._bildir(f"Yazıldı ({time.time() - basla:.1f} sn)", "#2e7d32")
                else:
                    self._bildir("Yazılamadı: metin aşağıda, kopyalayın", "#b3261e")
            except Exception as h:
                self._bildir(f"Hata: {h}", "#b3261e")
                if cumle:
                    self.olaylar.put(("test_olmadi", f"Çeviri yapılamadı, yeniden okuyun: {h}", ""))


def main():
    kernel32.CreateMutexW(None, False, "YerelTurkceDikte")
    if ctypes.get_last_error() == 183:
        user32.MessageBoxW(None, "Dikte zaten çalışıyor.", "Dikte", 0x40)
        return
    Uygulama().p.mainloop()


if __name__ == "__main__":
    main()
