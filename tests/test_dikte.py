"""Motor gerektirmeyen testler:  python -m unittest discover tests"""
import io
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

_gecici = tempfile.TemporaryDirectory()
os.environ["DIKTE_VERI"] = _gecici.name
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dikte as d  # noqa: E402
import ses_testi as st  # noqa: E402


def isle(metin, **ek):
    return d.metni_isle(metin, {**d.VARSAYILAN, **ek})


class MetinTesti(unittest.TestCase):
    def test_yeni_satir_komutu(self):
        self.assertEqual(isle("Merhaba. Yeni satır. Nasılsın?"), "Merhaba.\nNasılsın?")
        self.assertEqual(isle("Merhaba, yeni satır, nasılsın?"), "Merhaba.\nnasılsın?")
        self.assertEqual(isle("Yeni satır."), "\n")
        self.assertEqual(isle("Bitti. Yeni paragraf. Başla."), "Bitti.\n\nBaşla.")

    def test_cumle_icindeki_yeni_satir_komut_degildir(self):
        for metin in ("Buraya yeni satır eklemeliyiz.", "Yeni satır eklemeyi unutma."):
            self.assertEqual(isle(metin), metin)

    def test_dolgu_sesleri(self):
        self.assertEqual(isle("Iıı, yarın gelirim."), "yarın gelirim.")
        self.assertEqual(isle("Yarın eee gelirim."), "Yarın gelirim.")
        self.assertEqual(isle("Iıı tamam", dolgu_temizle=False), "Iıı tamam")
        self.assertEqual(isle("Kalınlığı 5 mm, eni 3 cm."), "Kalınlığı 5 mm, eni 3 cm.")

    def test_duzeltmeler(self):
        sozluk = {"git hab": "GitHub"}
        self.assertEqual(isle("Kodu Git hab'a yükle.", duzeltmeler=sozluk), "Kodu GitHub'a yükle.")
        self.assertEqual(isle("alt", duzeltmeler={"alt": r"\1"}), r"\1")

    def test_sessizlik_uydurmalari(self):
        for metin in ("Altyazı M.K.", "[Müzik]", "İzlediğiniz için teşekkürler."):
            self.assertEqual(d.temizle(metin), "")
        self.assertEqual(d.temizle("  Teşekkürler,\n görüşürüz. "), "Teşekkürler, görüşürüz.")


class SesTesti(unittest.TestCase):
    def test_konusma_var(self):
        self.assertFalse(d.konusma_var(np.zeros(d.HIZ, "float32")))
        self.assertFalse(d.konusma_var(np.ones(100, "float32")))
        self.assertTrue(d.konusma_var(np.full(d.HIZ, 0.1, "float32")))

    def test_wav(self):
        with wave.open(io.BytesIO(d.wav_yap(np.zeros(1600, "float32")))) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getnframes()), (16000, 1, 1600))

    def test_ses_baglami(self):
        for sn in (0.5, 3, 10, 24, 29, 60):
            b = d.ses_baglami(sn)
            self.assertTrue(b == 0 or sn * 50 < b < 1500)
        self.assertEqual(d.ses_baglami(60), 0)


class AyarTesti(unittest.TestCase):
    def test_bozuk_ve_yanlis_turdeki_ayarlar(self):
        d.AYAR_DOSYASI.write_text("{bozuk", encoding="utf-8")
        self.assertEqual(d.ayarlari_oku(), d.VARSAYILAN)
        self.assertEqual(d.AYAR_DOSYASI.read_text(encoding="utf-8"), "{bozuk")
        d.AYAR_DOSYASI.write_text(json.dumps({"tus": "yok", "sozluk": "x", "ekran_karti": False}), encoding="utf-8-sig")
        ayar = d.ayarlari_oku()
        self.assertEqual((ayar["tus"], ayar["sozluk"], ayar["ekran_karti"]), ("Sağ Ctrl", [], False))


class SesTestiOlcumu(unittest.TestCase):
    def test_bicim_farki_hata_degildir(self):
        self.assertEqual(st.hatalar("İlgini çekerse, kâğıt GitHub'a!", "ilgini çekerse kağıt Github’a."), [])
        self.assertNotEqual(st.hatalar("ışık", "isik"), [])

    def test_yanlis_eksik_ve_fazla_kelime(self):
        self.assertEqual(st.hatalar("yarın geç gelirim", "yarın genç gelirim"), [("geç", "genç")])
        self.assertEqual(st.hatalar("yarın geç gelirim", "yarın gelirim"), [("geç", "")])
        self.assertEqual(st.hatalar("yarın gelirim", "yarın da gelirim"), [("", "da")])
        self.assertEqual(st.hatalar("bir iki", ""), [("bir", ""), ("iki", "")])

    def test_dogruluk(self):
        self.assertEqual(st.dogruluk([{"beklenen": "a b c d", "duyulan": "a b x d"}]), 75)
        self.assertEqual(st.dogruluk([{"beklenen": "a", "duyulan": "x y z"}]), 0)
        self.assertEqual(st.dogruluk([]), 0)

    def test_sozluk_bicimi(self):
        self.assertEqual(st.sozluk_bicimi("Discord'dan"), "Discord")
        self.assertEqual(st.sozluk_bicimi("köşedeki,"), "köşedeki")

    def test_onceki_sonuc_yalnizca_tamamlanan_testten(self):
        kok = Path(_gecici.name) / "ses-testi"
        for ad, tamam, oran in (("1", True, 90), ("2", True, 95), ("3", False, 50)):
            (kok / ad).mkdir(parents=True)
            (kok / ad / "sonuc.json").write_text(json.dumps({"tamamlandi": tamam, "dogruluk": oran}), encoding="utf-8")
        self.assertEqual(st.onceki_dogruluk(kok), 95)
        self.assertEqual(st.onceki_dogruluk(kok, haric=kok / "2"), 90)


if __name__ == "__main__":
    unittest.main()
