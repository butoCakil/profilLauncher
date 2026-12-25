# Build lengkap: PyInstaller -> Inno Setup.
# Jalankan: powershell -ExecutionPolicy Bypass -File build.ps1
# Tambah -Install untuk langsung memasang hasilnya.

param(
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$ISCC = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
$DIST = Join-Path $PSScriptRoot 'dist\Launcher'

if (-not (Test-Path $ISCC)) {
    throw "ISCC.exe tidak ditemukan di $ISCC"
}

function Stop-Instance {
    # 1. Hasil build yang sedang berjalan — dicocokkan lewat path, bukan nama
    #    saja, supaya salinan terpasang di Program Files tidak ikut mati.
    foreach ($p in Get-Process -ErrorAction SilentlyContinue) {
        $path = $null
        try { $path = $p.Path } catch { }     # proses sistem menolak dibaca
        if ($path -and $path.StartsWith($DIST, 'OrdinalIgnoreCase')) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }

    # 2. Instance terpasang, kalau kebetulan juga berjalan.
    Get-Process Launcher -ErrorAction SilentlyContinue |
        Stop-Process -Force -ErrorAction SilentlyContinue

    # 3. Instance yang dijalankan dari sumber saat menguji: `python app.py`.
    #    Namanya python.exe, jadi tidak pernah terjaring pencarian nama
    #    "Launcher" — ini penyebab build gagal dengan Access denied.
    Get-CimInstance Win32_Process `
        -Filter "Name='python.exe' OR Name='pythonw.exe'" `
        -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'app\.py' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Clear-Dist {
    # Windows menunda penghapusan berkas yang masih dibuka proses lain
    # (delete-pending): berkasnya sudah ditandai hapus tapi foldernya belum
    # dianggap kosong, sehingga rmdir gagal dengan "Access is denied".
    # Handle-nya lepas sesaat kemudian, jadi dicoba ulang beberapa kali.
    for ($i = 1; $i -le 12; $i++) {
        if (-not (Test-Path $DIST)) { return }
        try {
            Remove-Item $DIST -Recurse -Force -ErrorAction Stop
            return
        } catch {
            Start-Sleep -Milliseconds 700
        }
    }
    throw @"
Tidak bisa menghapus $DIST.
Masih ada proses yang memegang berkas di dalamnya. Yang biasanya menahan:
  - jendela Explorer yang sedang membuka folder dist\Launcher
  - aplikasi yang dijalankan langsung dari dist\Launcher\Launcher.exe
  - pemindaian antivirus yang sedang berlangsung
Tutup semuanya lalu ulangi.
"@
}

Write-Host "[1/4] Menutup instance yang berjalan…" -ForegroundColor Cyan
Stop-Instance
Start-Sleep -Milliseconds 500

Write-Host "[2/4] Membersihkan hasil build lama…" -ForegroundColor Cyan
Clear-Dist

Write-Host "[3/4] Membangun .exe dengan PyInstaller…" -ForegroundColor Cyan
python -m PyInstaller launcher.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller gagal" }

Write-Host "[4/4] Mengkompilasi installer…" -ForegroundColor Cyan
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
