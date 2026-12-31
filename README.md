# Dikte

**Windows için yerel çalışan, açık kaynak Türkçe sesle yazma uygulaması.**
Tuşu basılı tut, konuş, bırak: metin imlecin olduğu yere yazılır. Sesiniz bilgisayarınızdan çıkmaz.

*Local, open-source, push-to-talk Turkish dictation for Windows, powered by Whisper large-v3-turbo and whisper.cpp.*

## Özellikler

- **Canlı önizleme:** Siz konuşurken metin ekranın altında akar (NVIDIA ekran kartıyla).
- **Çoğu programda çalışır:** Panonuza dokunmadan doğrudan yazar.
- **Sesli komut:** "Yeni satır" ve "yeni paragraf".
- **Kişisel sözlük:** İsimleri, terimleri ve sık yapılan hataları öğretebilirsiniz.
- **Ses testi:** 20 cümle okuyun, hangi kelimelerde hata yapıldığını görün.
- **Gizlilik:** Dikte ederken ses yalnızca bellekte tutulur, diske yazılmaz. Mikrofon sadece tuş basılıyken açıktır. Kurulumdan sonra internet gerekmez.

## Kurulum

Gerekenler: Windows 10/11 (64 bit) ve [Python 3.10+](https://www.python.org/downloads/). NVIDIA ekran kartı önerilir.

1. Bu sayfada **Code → Download ZIP** ile indirip klasöre çıkarın.
2. `Kur.bat` dosyasına çift tıklayın.
3. Masaüstündeki **Dikte** kısayolunu açın.

Kurulum yaklaşık 1,3 GB indirir (ekran kartı yoksa 560 MB). Dosyalar resmî kaynaklarından gelir ve SHA-256 ile doğrulanır. Hepsi `%USERPROFILE%\.dikte` klasöründedir: kaldırmak için bu klasörü ve kısayolu silin.

## Kullanım

1. Yeşil **Hazır** yazısını bekleyin. İlk açılış bir dakikaya yaklaşabilir.
2. Yazmak istediğiniz yere tıklayın.
3. **Sağ Ctrl**'yi basılı tutun, **Dinliyorum** yazısını görünce konuşun, bitince bırakın.

Tek seferde en fazla 2 dakika konuşabilirsiniz. Tuşu pencereden F8 veya F9 yapabilirsiniz.

### Ses testi

Penceredeki **Ses testi** düğmesine basıp 20 cümleyi okuyun (yaklaşık 5 dakika). Sonunda doğru yazılan kelimelerin oranını ve hataları görürsünüz; isim ve terimleri seçip sözlüğe ekleyebilirsiniz.

Bu testin ses kayıtları `%USERPROFILE%\.dikte\ses-testi` klasöründe saklanır ve hiçbir yere gönderilmez. Test sonundaki düğmeyle silebilirsiniz.

### Sözlük ve ayarlar

Penceredeki **Sözlük ve ayarlar** düğmesi `ayarlar.json` dosyasını açar:

```json
{
  "sozluk": ["Dikte", "whisper.cpp"],
  "duzeltmeler": {"git hab": "GitHub"}
}
```

| Ayar | Ne yapar |
|---|---|
| `sozluk` | Modele ipucu verilen isim ve terimler |
| `duzeltmeler` | Yanlış yazılanı doğrusuyla değiştirir |
| `canli_onizleme` | Konuşurken metni gösterir |
| `dolgu_temizle` | "ııı", "eee" gibi sesleri atar |
| `ekran_karti` | `false` ise işlemciyle çalışır (yeniden başlatın) |
| `is_parcacigi` | İşlemciyle çeviride kullanılan iş parçacığı sayısı (yeniden başlatın) |

## Hız

i5-12450H ve RTX 4050 Laptop üzerinde, arka planda oyunlar açıkken ölçüldü:

| Ses | Ekran kartı | İşlemci |
|---|---|---|
| 3,6 sn | 0,7 sn | 13,8 sn |
| 10,3 sn | 0,8 sn | 19,2 sn |

## Bilinen sınırlar

- Yönetici olarak çalışan programlara yazamayabilir.
- Canlı önizleme, tam ekran çalışan bazı oyunların üstünde görünmez.
- Ekran kartıyla çalışırken yaklaşık 1,9 GB ekran kartı belleği kullanır.
- İşlemciyle çalışırken kısa kayıtlarda bazen bir cümle iki kez yazılabilir.
- Gürültüde ve birden fazla kişinin konuştuğu ortamlarda hata artar.

## Geliştirme

```powershell
& "$env:USERPROFILE\.dikte\venv\Scripts\python.exe" -m unittest discover tests
```

Hata bildirimi ve katkılar için Issues ve Pull requests bölümleri açıktır.

## Lisans ve teşekkür

Dikte [MIT](LICENSE) lisanslıdır. Kurulum şu bileşenleri kendi kaynaklarından indirir:
[Whisper](https://github.com/openai/whisper) (OpenAI, MIT), [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (MIT; CUDA paketi NVIDIA kitaplıkları içerir), [python-sounddevice](https://github.com/spatialaudio/python-sounddevice) (MIT) ve [NumPy](https://numpy.org) (BSD).
