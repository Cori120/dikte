# Dikte kurulumu: motoru ve modeli resmî kaynaklarından indirir, SHA-256 ile doğrular.
# Kullanım: Kur.bat dosyasına çift tıklayın.  Seçenek: -Islemci (ekran kartı motorunu atla)
param([switch]$Islemci, [switch]$KisayolYok)
$ErrorActionPreference = 'Stop'
$veri = if ($env:DIKTE_VERI) { $env:DIKTE_VERI } else { Join-Path $env:USERPROFILE '.dikte' }
$inen = Join-Path $veri 'indirilen'
$surum = 'https://github.com/ggml-org/whisper.cpp/releases/download/b5907'

function Get-Dogrulanmis($Url, $Hedef, $Ozet) {
    $ad = Split-Path $Hedef -Leaf
    if ((Test-Path $Hedef) -and (Get-FileHash $Hedef).Hash -eq $Ozet) { Write-Host "  $ad hazır"; return }
    Write-Host "  $ad indiriliyor..."
    & curl.exe -L --fail --retry 3 --progress-bar -o "$Hedef.yarim" $Url
    if ($LASTEXITCODE) { throw "$ad indirilemedi. İnternet bağlantınızı kontrol edip yeniden deneyin." }
    if ((Get-FileHash "$Hedef.yarim").Hash -ne $Ozet) {
        Remove-Item "$Hedef.yarim"
        throw "$ad doğrulanamadı: dosya beklenenden farklı. Kurulum durduruldu."
    }
    Move-Item "$Hedef.yarim" $Hedef -Force
}

function Install-Motor($Ad, $Klasor, $Ozet) {
    $exe = Join-Path $veri "$Klasor\Release\whisper-server.exe"
    $isaret = Join-Path $veri "$Klasor\surum.txt"
    if ((Test-Path $exe) -and (Test-Path $isaret) -and (Get-Content $isaret) -eq $Ozet) { Write-Host "  $Ad hazır"; return }
    $zip = Join-Path $inen $Ad
    Get-Dogrulanmis "$surum/$Ad" $zip $Ozet
    New-Item -ItemType Directory -Force (Join-Path $veri $Klasor) | Out-Null
    & "$env:SystemRoot\System32\tar.exe" -xf $zip -C (Join-Path $veri $Klasor)
    if ($LASTEXITCODE -or -not (Test-Path $exe)) { throw "$Ad açılamadı." }
    Set-Content $isaret $Ozet
    Remove-Item $zip
}

try {
    New-Item -ItemType Directory -Force $inen, "$veri\model", "$veri\uygulama" | Out-Null

    Write-Host '1/4 Python'
    $python = $null
    foreach ($aday in @(@('py', '-3'), @('python'))) {
        if (-not (Get-Command $aday[0] -ErrorAction SilentlyContinue)) { continue }
        $ek = @($aday | Select-Object -Skip 1)
        $yol = & $aday[0] @ek -c "import sys; print(sys.executable if sys.version_info >= (3, 10) and sys.maxsize > 2**32 else '')"
        if ($LASTEXITCODE -eq 0 -and $yol) { $python = $yol; break }
    }
    if (-not $python) { throw 'Python 3.10 veya üstü (64 bit) bulunamadı. https://www.python.org/downloads/ adresinden kurup yeniden deneyin.' }
    $venv = Join-Path $veri 'venv'
    if (-not (Test-Path "$venv\Scripts\pythonw.exe")) { & $python -m venv $venv; if ($LASTEXITCODE) { throw 'Python ortamı kurulamadı.' } }
    & "$venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE) { throw 'Python paketleri kurulamadı.' }

    Write-Host '2/4 Çeviri motoru (whisper.cpp)'
    Install-Motor 'whisper-bin-x64.zip' 'motor' 'ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b'
    if (-not $Islemci -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
        Install-Motor 'whisper-bin-win-cuda-12.4.0-x64.zip' 'motor-cuda' '34f872ce724ca1ff0a4afca481853e5ee74250f8cb22153e499f953562846039'
    } else { Write-Host '  NVIDIA ekran kartı kullanılmayacak, çeviri işlemciyle yapılacak (daha yavaş).' }

    Write-Host '3/4 Model (OpenAI Whisper large-v3-turbo)'
    $model = "$veri\model\ggml-large-v3-turbo-q5_0.bin"
    $onceden = "$inen\ggml-large-v3-turbo-q5_0.bin"
    if ((Test-Path $onceden) -and -not (Test-Path $model)) { Move-Item $onceden $model }
    Get-Dogrulanmis 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin' $model '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2'

    Write-Host '4/4 Uygulama'
    Copy-Item (Join-Path $PSScriptRoot 'dikte.py'), (Join-Path $PSScriptRoot 'ses_testi.py'), (Join-Path $PSScriptRoot 'dikte.ico') "$veri\uygulama" -Force
    if (-not $KisayolYok) {
        $k = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Dikte.lnk'))
        $k.TargetPath = "$venv\Scripts\pythonw.exe"
        $k.Arguments = "`"$veri\uygulama\dikte.py`""
        $k.WorkingDirectory = "$veri\uygulama"
        $k.IconLocation = "$veri\uygulama\dikte.ico"
        $k.Save()
    }
    Write-Host "`nKurulum tamam. Masaüstündeki Dikte kısayoluyla açabilirsiniz." -ForegroundColor Green
} catch {
    Write-Host "`nKurulum tamamlanamadı: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
