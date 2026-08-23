# Build lengkap: PyInstaller -> Inno Setup.
# Jalankan: powershell -ExecutionPolicy Bypass -File build.ps1
# Tambah -Install untuk langsung memasang hasilnya.

param(
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$ISCC = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"

if (-not (Test-Path $ISCC)) {
    throw "ISCC.exe tidak ditemukan di $ISCC"
}

Write-Host "[1/3] Menutup instance yang berjalan…" -ForegroundColor Cyan
Get-Process Launcher -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

Write-Host "[2/3] Membangun .exe dengan PyInstaller…" -ForegroundColor Cyan
python -m PyInstaller launcher.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller gagal" }

Write-Host "[3/3] Mengkompilasi installer…" -ForegroundColor Cyan
& $ISCC installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup gagal" }

$setup = Get-ChildItem installer_output -Filter "*.exe" |
         Sort-Object LastWriteTime -Descending |
         Select-Object -First 1

$ukuran = "{0:N1} MB" -f ($setup.Length / 1MB)
Write-Host "`nSelesai: $($setup.FullName)  ($ukuran)" -ForegroundColor Green

if ($Install) {
    Write-Host "Menjalankan installer…" -ForegroundColor Cyan
    & $setup.FullName
}