# ArticlesPipeline - Tek komutla kurulum scripti
# Kullanım: .\setup.ps1

$ErrorActionPreference = "Stop"

Write-Host "=== ArticlesPipeline Kurulum ===" -ForegroundColor Cyan

# 1) .env dosyalarini kontrol et / olustur
$envDosyalari = @(
    @{ Ornek = "airflow-docker\.env.example"; Hedef = "airflow-docker\.env" },
    @{ Ornek = "rag_webapp\backend\.env.example"; Hedef = "rag_webapp\backend\.env" }
)

foreach ($dosya in $envDosyalari) {
    if (Test-Path $dosya.Hedef) {
        Write-Host "[OK] $($dosya.Hedef) zaten var, atlaniyor." -ForegroundColor Green
    } else {
        Copy-Item $dosya.Ornek $dosya.Hedef
        Write-Host "[UYARI] $($dosya.Hedef) olusturuldu - lutfen icini doldur!" -ForegroundColor Yellow
    }
}

# 2) FERNET_KEY bos mu kontrol et, bossa uret
$airflowEnv = Get-Content "airflow-docker\.env" -Raw
if ($airflowEnv -match "FERNET_KEY=\s*$" -or $airflowEnv -notmatch "FERNET_KEY=") {
    Write-Host "FERNET_KEY bulunamadi/bos, otomatik uretiliyor..." -ForegroundColor Yellow
    $fernetKey = python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>$null
    if ($fernetKey) {
        Add-Content "airflow-docker\.env" "`nFERNET_KEY=$fernetKey"
        Write-Host "[OK] FERNET_KEY uretildi ve eklendi." -ForegroundColor Green
    } else {
        Write-Host "[HATA] FERNET_KEY uretilemedi - Python veya cryptography kutuphanesi eksik olabilir." -ForegroundColor Red
        Write-Host "Elle uretmek icin: python -c ""from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())""" -ForegroundColor Yellow
    }
}

# 3) Kritik degiskenlerin doldurulup doldurulmadigini kontrol et
$backendEnv = Get-Content "rag_webapp\backend\.env" -Raw
$eksikler = @()
if ($backendEnv -match "GEMINI_API_KEY=\s*$") { $eksikler += "GEMINI_API_KEY" }
if ($backendEnv -match "ADMIN_PASSWORD=\s*$") { $eksikler += "ADMIN_PASSWORD" }

if ($eksikler.Count -gt 0) {
    Write-Host ""
    Write-Host "[DUR] rag_webapp\backend\.env icinde doldurulmamis alanlar var:" -ForegroundColor Red
    $eksikler | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    Write-Host ""
    Write-Host "Lutfen dosyayi doldur, sonra scripti tekrar calistir." -ForegroundColor Yellow
    exit 1
}

# 4) Docker Compose ile servisleri baslat
Write-Host ""
Write-Host "Docker servisleri baslatiliyor..." -ForegroundColor Cyan
Set-Location "airflow-docker"
docker compose up -d

if ($LASTEXITCODE -ne 0) {
    Write-Host "[HATA] docker compose up basarisiz oldu." -ForegroundColor Red
    exit 1
}

# 5) rag-backend'in saglikli olmasini bekle
Write-Host ""
Write-Host "rag-backend'in hazir olmasi bekleniyor..." -ForegroundColor Cyan
$deneme = 0
$hazir = $false
while ($deneme -lt 30 -and -not $hazir) {
    Start-Sleep -Seconds 2
    $durum = docker compose ps rag-backend --format json | ConvertFrom-Json
    if ($durum.Health -eq "healthy") {
        $hazir = $true
    }
    $deneme++
}

Set-Location ".."

if ($hazir) {
    Write-Host ""
    Write-Host "=== Kurulum tamamlandi! ===" -ForegroundColor Green
    Write-Host "Airflow UI:  http://localhost:8080  (airflow / airflow)" -ForegroundColor Cyan
    Write-Host "RAG Backend: http://localhost:8001/health" -ForegroundColor Cyan
    Write-Host "Frontend:    rag_webapp\frontend\index.html dosyasini tarayicida ac" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Sonraki adim: Airflow UI'da 'gemini_api_key', 'databricks_token', 'gmail_app_password' Variable'larini ve 'databricks_default' connection'ini tanimla." -ForegroundColor Yellow
} else {
    Write-Host ""
    Write-Host "[UYARI] rag-backend 60 saniye icinde saglikli duruma gecmedi." -ForegroundColor Yellow
    Write-Host "Kontrol et: docker compose logs rag-backend --tail 50" -ForegroundColor Yellow
}