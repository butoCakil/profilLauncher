# Panduan Argumen Peluncuran

Kekuatan sebenarnya Profile Launcher ada di kolom **Argumen**. Dengan argumen yang
tepat, satu profil bisa membuka VS Code langsung di folder proyek, PowerShell yang
sudah tersambung SSH, dan Chrome dengan profil serta tab tertentu — semuanya sekaligus.

---

## Aturan dasar

**Tidak semua tipe item mendukung argumen.**

| Tipe | Argumen | Folder kerja | Catatan |
|---|---|---|---|
| **Program** (`exe`) | ✅ | ✅ | Kendali penuh |
| **Shortcut** (`lnk`) | ✅ | ✅ | Argumen **ditambahkan** ke argumen bawaan shortcut |
| **Aplikasi** (`appid`) | ❌ | ❌ | Dijalankan lewat shell Windows |
| **File** / **URL** | ❌ | ❌ | Dibuka dengan aplikasi bawaan |

> **Tipe Shortcut menambah, bukan mengganti.** Kalau shortcut sudah punya argumen
> sendiri — misalnya Chrome Apps yang memakai `--app-id` — argumen yang kamu isi
> akan ditambahkan di belakangnya, dan argumen bawaannya tetap bekerja.
> Terverifikasi: menambahkan URL pada shortcut Google Gemini tetap membuka jendela
> Gemini, bukan Chrome biasa.

> **Kalau butuh kendali penuh, pilih tipe Program.** Saat menambahkan lewat
> **+ Aplikasi**, periksa dropdown "Cara peluncuran" — kalau tersedia pilihan
> bertipe Program, pilih itu. Kalau tidak ada, tambahkan `.exe`-nya langsung
> lewat tombol **+ File**.

> **Tipe Aplikasi tidak bisa diberi argumen sama sekali**, karena peluncurannya
> diserahkan ke shell Windows lewat `shell:AppsFolder`. Editor menonaktifkan
> field Argumen untuk tipe ini. Kalau aplikasi yang kamu inginkan hanya tersedia
> sebagai tipe Aplikasi, cari shortcut-nya di Start Menu lewat **+ File**.

**Tanda kutip.** Path yang mengandung spasi harus diapit tanda kutip ganda:

    "D:\Proyek Saya\web" --new-window

**Centang "Aplikasi console"** untuk PowerShell, CMD, dan Git Bash. Tanpa itu,
jendela terminalnya tidak muncul.

---

## PowerShell

Target: `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`
Centang: **Aplikasi console**

**Buka di folder tertentu:**

    -NoExit -Command "Set-Location 'D:\Proyek\web'"

**Langsung tersambung SSH:**

    -NoExit -Command "ssh benny@192.168.1.10"

**SSH dengan port khusus:**

    -NoExit -Command "ssh -p 2222 benny@server.simbiot.id"

**Aktifkan virtual environment Python lalu tetap terbuka:**

    -NoExit -Command "Set-Location 'D:\Proyek\api'; .\.venv\Scripts\Activate.ps1"

**Jalankan skrip lalu tutup sendiri** (tanpa `-NoExit`):

    -Command "D:\skrip\backup.ps1"

> `-NoExit` membuat jendela tetap terbuka setelah perintah selesai. Hampir selalu
> yang kamu mau, kecuali untuk skrip otomatis.

---

## Windows Terminal

Target: cari `wt.exe` — biasanya di `%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe`

**Buka di folder tertentu:**

    -d "D:\Proyek\web"

**Pilih profil terminal tertentu:**

    -p "Ubuntu" -d "\\wsl$\Ubuntu\home\benny"

**Dua tab sekaligus:**

    -d "D:\Proyek\web" ; new-tab -p "PowerShell" -d "D:\Proyek\api"

---

## Visual Studio Code

Target: `C:\Users\<nama>\AppData\Local\Programs\Microsoft VS Code\Code.exe`

**Buka folder proyek:**

    "D:\Proyek\web"

**Buka beberapa folder dalam satu jendela (multi-root):**

    "D:\Proyek\web" "D:\Proyek\api"

**Paksa jendela baru** (kalau VS Code sudah terbuka):

    --new-window "D:\Proyek\web"

**Buka berkas di baris tertentu:**

    --goto "D:\Proyek\web\index.php:120"

**Buka folder di server lewat Remote-SSH:**

    --folder-uri "vscode-remote://ssh-remote+benny@192.168.1.10/home/benny/proyek"

**Buka folder di WSL:**

    --folder-uri "vscode-remote://wsl+Ubuntu/home/benny/proyek"

> Remote-SSH memerlukan ekstensi **Remote - SSH** terpasang di VS Code, dan host
> yang dituju sebaiknya sudah terdaftar di `~/.ssh/config` agar tidak menanyakan
> kata sandi setiap kali.

---

## Google Chrome

Target: `C:\Program Files\Google\Chrome\Application\chrome.exe`

**Buka beberapa tab sekaligus:**

    https://simbiot.id https://github.com/butoCakil

**Pilih profil Chrome tertentu:**

    --profile-directory="Profile 1" https://mail.google.com

**Jendela baru, bukan tab di jendela yang sudah ada:**

    --new-window https://simbiot.id

**Mode aplikasi** (tanpa address bar dan tab, seperti aplikasi desktop):

    --app=https://chat.openai.com

**Mode penyamaran:**

    --incognito https://example.com

**Menemukan nama folder profil Chrome:** buka `chrome://version` di profil yang
dimaksud, lihat baris **Profile Path**. Bagian terakhirnya (`Default`, `Profile 1`,
`Profile 2`, …) itulah yang dipakai di `--profile-directory`.

---

## Firefox

Target: `C:\Program Files\Mozilla Firefox\firefox.exe`

**Beberapa tab:**

    -new-tab https://simbiot.id -new-tab https://github.com

**Jendela baru:**

    -new-window https://simbiot.id

**Profil tertentu:**

    -P "Kerja" -new-window https://simbiot.id

---

## Explorer / Folder

Untuk membuka folder, lebih mudah pakai tombol **+ Folder** — tidak perlu argumen.

Kalau ingin folder terpilih pada berkas tertentu, pakai tipe Program:

Target: `C:\Windows\explorer.exe`

    /select,"D:\Proyek\web\index.php"

---

## Git Bash

Target: `C:\Program Files\Git\git-bash.exe`
Centang: **Aplikasi console**

**Buka di folder proyek:**

    --cd="D:\Proyek\web"

---

## XAMPP

Target: `C:\xampp\xampp-control.exe`

Control Panel tidak menerima argumen untuk menyalakan servis. Untuk menjalankan
Apache dan MySQL langsung, pakai tipe Program dengan:

Target: `C:\xampp\apache_start.bat` (dan `mysql_start.bat` sebagai item terpisah)
Centang: **Aplikasi console**

---

## Contoh profil lengkap

**Profil "Ngoding Web"**

| # | Tipe | Target | Argumen | Jeda |
|---|---|---|---|---|
| 1 | Program | `xampp-control.exe` | — | 2 detik |
| 2 | Program | `Code.exe` | `"D:\Proyek\web"` | 3 detik |
| 3 | Program | `powershell.exe` | `-NoExit -Command "Set-Location 'D:\Proyek\web'"` | 1 detik |
| 4 | Program | `chrome.exe` | `--new-window http://localhost/web https://github.com/butoCakil` | 0 |

**Profil "Remote Server"**

| # | Tipe | Target | Argumen | Jeda |
|---|---|---|---|---|
| 1 | Program | `powershell.exe` | `-NoExit -Command "ssh benny@server.simbiot.id"` | 2 detik |
| 2 | Program | `Code.exe` | `--folder-uri "vscode-remote://ssh-remote+benny@server.simbiot.id/var/www"` | 0 |

---

## Kalau argumen tidak bekerja

1. **Pastikan tipenya Program atau Shortcut**, bukan Aplikasi. Tipe Aplikasi
   mengabaikan argumen sepenuhnya.
2. **Tekan tombol Uji** di editor. Kalau muncul `⚠`, kemungkinan argumennya salah
   atau aplikasinya menolak dijalankan seperti itu.
3. **Uji manual di PowerShell** dulu untuk memastikan argumennya benar:

       & "C:\Program Files\Google\Chrome\Application\chrome.exe" --new-window https://simbiot.id

   Kalau di PowerShell pun tidak jalan, masalahnya di argumen — bukan di aplikasi ini.
4. **Periksa tanda kutip.** Path berspasi tanpa kutip adalah penyebab paling sering.
5. **Ingat bahwa Shortcut menambah argumen.** Kalau shortcut-nya sudah punya
   argumen yang bertabrakan dengan punyamu, hasilnya bisa tidak terduga. Pakai
   tipe Program kalau ingin kendali penuh.
