# Profile Launcher + Widget Monitoring

Aplikasi Windows untuk membuka sekumpulan aplikasi, file, folder, dan URL secara
berurutan dalam satu klik, disertai widget monitoring sistem yang mengambang di desktop.

**Versi:** 1.3.0
**Status:** berfungsi penuh, sudah dipaketkan sebagai installer.
**Platform uji:** Windows 11 (build 26200), Python 3.14.5, PySide6 6.11.2.

---

## Lisensi dan Ketergantungan Pihak Ketiga

| Komponen | Lisensi | Catatan |
|---|---|---|
| PySide6 / Qt | LGPL v3 | Mode onedir dipakai agar DLL Qt tetap terpisah dan bisa diganti — syarat kepatuhan LGPL. Mode onefile lebih berisiko. |
| psutil | BSD-3 | Bebas dipakai. |
| PyInstaller | GPL dengan pengecualian | Aplikasi hasil build tidak tertular GPL. |
| Inno Setup | lihat catatan | Kompilernya menampilkan "Non-commercial use only". Perlu diperiksa kalau aplikasi ini dijual. |
| Speedtest CLI (Ookla) | EULA proprietary | **Tidak dibundel.** EULA membatasi pemakaian personal non-komersial. Aplikasi mendeteksinya saat berjalan; kalau tidak ada, menu berubah jadi tautan unduh. |

---

## 1. Struktur Proyek

```
launcher/
├── app.py                  # entry point; --profile <nama> menjalankan profil lalu keluar
├── launcher.spec           # konfigurasi PyInstaller (mode onedir)
├── installer.iss           # skrip Inno Setup (instalasi per-user)
├── launcher.ico            # ikon aplikasi
├── build.ps1               # build lengkap: PyInstaller -> Inno Setup
├── Launcher.vbs            # jalankan dari sumber tanpa jendela console
├── speedtest.exe           # opsional; TIDAK dibundel di installer (lisensi Ookla)
├── core/
│   ├── paths.py            # program_dir() vs data_dir() + migrasi
│   ├── config.py           # baca/tulis profiles.json (atomic write)
│   ├── secrets.py          # laci clipboard: enkripsi DPAPI + kunci tampilan
│   ├── clipboard.py        # salin tanpa jejak di riwayat clipboard Windows
│   ├── runner.py           # eksekusi item profil
│   ├── scanner.py          # pindai aplikasi terpasang
│   ├── monitors.py         # CPU, RAM, disk, baterai, jaringan, drive lepas
│   ├── speedtest.py        # pembungkus binary Ookla
│   ├── shortcut.py         # shortcut profil + toggle autostart
│   ├── tracker.py          # pelacakan & penutupan jendela per profil
│   └── verify.py           # verifikasi peluncuran + catatan hasil uji
└── ui/
    ├── widget.py           # widget floating utama
    ├── panel.py            # rel tab + laci geser (Profil dan Clipboard)
    ├── editor.py           # editor profil + picker aplikasi
    ├── secrets_editor.py   # editor laci clipboard
    ├── gauges.py           # komponen bar dan sparkline
    └── icons.py            # ikon via IShellItemImageFactory + cache
```

**Data pengguna** terpisah di `%LOCALAPPDATA%\ProfileLauncher\`:

```
ProfileLauncher/
├── profiles.json           # profil + pengaturan widget
├── appid_cache.json        # cache AppID hasil scan, untuk validasi
├── secrets.json            # laci clipboard; nilainya terenkripsi DPAPI
└── verified.json           # hasil uji peluncuran, diindeks per target
```

**Ketergantungan:** `psutil`, `PySide6`, `pyinstaller` (hanya untuk build).

---

## 2. Arsitektur

Pemisahan utama adalah antara **engine** (`core/`) dan **UI** (`ui/`). Engine tidak
mengimpor apa pun dari UI, sehingga profil bisa dipanggil dari widget, dari shortcut
Desktop, atau dari command line tanpa mengubah logika inti.

### Format profil

```json
{
  "profiles": [
    {
      "name": "Koding",
      "items": [
        {
          "type": "exe",
          "target": "C:\\...\\powershell.exe",
          "args": "-NoExit",
          "cwd": "",
          "name": "Windows PowerShell",
          "delay": 1.5,
          "admin": false,
          "console": true
        }
      ]
    }
  ],
  "widget": {
    "metrics": { "cpu": true, "ram": true, "net": true,
                 "battery": true, "disk": true, "removable": true },
    "locked": false,
    "on_top": true,
    "view": "percent",
    "orient": "horizontal",
    "opacity": 92,
    "pos": [640, 12]
  }
}
```

`name` adalah nama tampilan yang bisa diedit pengguna; kalau kosong, diturunkan dari
target. `opacity` adalah alpha latar belakang dalam persen — **bukan** `setWindowOpacity`,
karena itu akan membuat teks dan grafik ikut memudar. `view` mengatur bentuk
(persen/bar/grafik), `orient` mengatur arah (horizontal/vertikal); keduanya
independen.

### Lima tipe item

| Tipe | Dieksekusi dengan | Dukungan argumen | Catatan |
|---|---|---|---|
| `exe` | `subprocess.Popen` | ya | flag `console` menentukan jendela console |
| `lnk` | `os.startfile(arguments=…)` | ya, ditambahkan | argumen bawaan .lnk tetap terpakai |
| `appid` | `explorer.exe shell:AppsFolder\<id>` | **tidak** | satu-satunya cara untuk aplikasi MSIX/Store |
| `file` | `os.startfile` | tidak | dibuka dengan handler default |
| `url` | `os.startfile` | tidak | dibuka dengan browser default |

---

## 3. Temuan Penting

Bagian ini adalah inti dokumentasi. Semuanya ditemukan lewat pengujian langsung,
bukan asumsi, dan beberapa di antaranya tidak terdokumentasi dengan jelas di mana pun.

### 3.1 Peluncuran aplikasi

**`explorer.exe shell:AppsFolder\<AppID>` bekerja untuk semua bentuk AppID.**
Diuji pada UWP/MSIX (`5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App`), ProgID
(`Chrome`, `cc.arduino.IDE2`), GUID folder (`{6D809377-...}\WinRAR\WinRAR.exe`),
Chrome web app (`Chrome._crx_...`), dan path absolut. Tidak perlu logika berbeda per bentuk.

**Tapi `explorer.exe` SELALU melaporkan sukses,** bahkan untuk AppID yang tidak ada.
Diuji dengan `Bogus.TidakAda_xxxxxxxx!App` → tetap `[OK]`. Karena itu setiap AppID
divalidasi terhadap `appid_cache.json` sebelum dieksekusi.

**Tipe `appid` tidak mendukung argumen, working directory, maupun mode administrator,**
karena eksekusinya diserahkan ke shell. Kalau butuh argumen, harus pakai `exe` atau `lnk`.
Editor menonaktifkan field-field itu secara otomatis untuk tipe `appid`.

**Tipe `lnk` mendukung argumen, dan sifatnya menambah — bukan mengganti.**
`os.startfile(path, arguments=...)` meneruskan argumen ke shortcut, dan argumen bawaan
shortcut tetap dipakai. Terverifikasi dengan shortcut Google Gemini yang punya
`--app-id` sendiri: menambahkan URL tetap membuka jendela Gemini, bukan Chrome biasa.

Bug yang sempat ada: `run_item` memanggil `os.startfile(target)` tanpa meneruskan
`args`, padahal editor mengizinkan field itu diisi untuk tipe `lnk`. Argumennya
diabaikan diam-diam. Diperbaiki di v1.2.

**Aplikasi GUI membocorkan stdout ke proses induk.** VS Code mencetak log internalnya
ke console launcher. Solusinya `stdout`/`stderr` diarahkan ke `DEVNULL` untuk aplikasi GUI,
sementara aplikasi console diberi `CREATE_NEW_CONSOLE` agar punya jendela sendiri.

### 3.2 Pemindaian aplikasi

Dua sumber digabung: shortcut `.lnk` dari Start Menu (user + machine), dan `Get-StartApps`
lewat PowerShell. Hasilnya digabung berdasarkan nama ternormalisasi.

**Klasifikasi shortcut rusak ada tiga cabang, bukan dua:**

| `TargetPath` | Berkas ada | Kesimpulan |
|---|---|---|
| terisi | ya | valid |
| kosong | — | aplikasi MSIX, **normal** — tetap dipakai |
| terisi | tidak | **rusak** — dibuang |

Ditemukan lewat `Claude.lnk` yang menunjuk ke instalasi Squirrel lama yang sudah
tergantikan versi MSIX. Gagal dengan `WinError 1223`.

**`C:\Windows\Installer\{GUID}\` bukan folder sistem.** Aplikasi yang dipasang lewat MSI
(contoh: CorelDRAW) punya shortcut yang menunjuk ke stub di sana. Aturan "target di
`C:\Windows` berarti aplikasi sistem" salah menangkapnya.

**`cmd.exe` dan `powershell.exe` sebagai host perlu perlakuan khusus.** Shortcut yang
menunjuk ke `cmd.exe` **dengan argumen** (misal Developer Command Prompt yang memanggil
`VsDevCmd.bat`) adalah alat pengembangan, bukan alat sistem. Tanpa argumen berarti
shell polos — itu memang alat sistem.

**Status sistem ditentukan oleh launcher prioritas tertinggi, bukan gabungan semuanya.**
Percobaan awal "kalau ada satu launcher non-sistem maka bukan sistem" membuat Event Viewer
dan Task Manager lolos ke daftar utama, karena keduanya punya AppID
`Microsoft.AutoGenerated.*` yang tidak terdeteksi sebagai sistem. Sebaliknya, "kalau ada
satu yang sistem maka sistem" akan salah menangkap Git Bash. Yang benar: nilai skor
tertinggi yang menentukan.

**Nama aplikasi bisa berbeda penulisan antar sumber.** "Live captions" vs "LiveCaptions",
"Magnifier" vs "Magnify", "Recovery Drive" vs "RecoveryDrive". Kunci penggabungan
harus dinormalisasi (huruf-angka saja).

**`Format-Table` memotong output PowerShell.** Untuk konsumsi program harus
`ConvertTo-Json -Compress -Depth 4`.

Hasil akhir: 274 entri mentah → **108 aplikasi** setelah penggabungan dan penyaringan.

### 3.3 Monitoring

- **CPU butuh dua kali sampling.** `psutil.cpu_percent(interval=None)` selalu
  mengembalikan `0.0` pada panggilan pertama. Perlu priming.
- **Throughput dihitung dari selisih counter dibagi waktu nyata** (`perf_counter`),
  bukan diasumsikan tepat 1 detik. Counter bisa reset saat adapter di-restart,
  jadi selisih negatif diperlakukan sebagai 0.
- **Deteksi drive lepas pakai `GetDriveTypeW`** (Win32 API), bukan `psutil.disk_partitions()`
  yang menandai removable lewat string opts yang tidak konsisten antar versi Windows.
- **Konektivitas dicek via TCP ke 8.8.8.8:53**, bukan ping — ICMP sering diblokir firewall.
- **Grafik hanya bermakna untuk CPU, RAM, dan jaringan.** Baterai dan disk berubah dalam
  hitungan menit sampai jam; di mode grafik keduanya otomatis jatuh ke bentuk bar.
- **Riwayat grafik disimpan di widget, bukan di komponen sparkline,** supaya tidak hilang
  saat mode tampilan diganti.

Akurasi diverifikasi terhadap Task Manager: CPU, RAM, dan bentuk grafik throughput cocok.

### 3.4 Qt / PySide6

Tiga jebakan yang memakan waktu paling banyak:

**`QWidget` polos tidak menggambar background dari stylesheet.** Perlu override
`paintEvent` dengan `QStyle.PE_Widget`. Tanpa itu, latar dan border tidak muncul sama
sekali — dan bug ini tak terlihat kalau wallpaper kebetulan gelap.

**`deleteLater()` tidak melepas layout sampai event loop berputar.** Membangun ulang
layout langsung setelahnya ditolak Qt dengan pesan *"already has a layout"*, dan widget
jadi kosong. Solusi: `QWidget().setLayout(old)` melepasnya seketika.

**`setParent(None)` memindahkan kepemilikan objek ke Python,** dan tanpa referensi
Python objeknya langsung dibuang GC. Memanggil `item.widget()` dua kali berturut-turut
membuat panggilan kedua mengembalikan `None`. Simpan ke variabel lokal dulu.

Selain itu: `SP_ComputerIcon` adalah anggota enum `QStyle.StandardPixmap`, bukan atribut
instance style. Dan notifikasi tray tidak andal muncul di Windows 11 untuk aplikasi
yang baru mendaftarkan tray icon lalu langsung menutupnya — lebih baik diam saat sukses.

### 3.5 Ikon (Tahap 1)

**Membaca aset MSIX langsung adalah jalan buntu.** Percobaan awal mengambil logo dari
`AppxManifest.xml` gagal karena dua alasan berlapis:

1. Nama logo berbeda antar paket — Claude memakai `Assets\Square44x44Logo.png`,
   WhatsApp memakai `Assets\AppList.png`.
2. **Berkas yang tertulis di manifest belum tentu ada secara fisik.** WhatsApp tidak
   punya `AppList.png` polos; yang ada hanya varian berkualifikasi seperti
   `AppList.scale-200.png`, `AppList.targetsize-24_altform-unplated.png`, dan puluhan
   lainnya. Meniru sendiri logika resolusi MRT milik Windows (skala, ukuran target,
   tema, plated/unplated) terlalu rapuh.

Catatan sampingan: folder `C:\Program Files\WindowsApps` ternyata **bisa dibaca** untuk
berkas aset — ACL-nya mengizinkan read. Jadi hambatannya bukan izin akses.

**`IShellItemImageFactory` adalah jalur tunggal yang benar.** Satu API menangani semua
tipe karena itulah yang dipakai Explorer sendiri. Diuji berhasil untuk ketujuh kasus:

| Tipe | Nama parsing | Hasil |
|---|---|---|
| MSIX | `shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude` | ikon Claude asli |
| MSIX | `shell:AppsFolder\5319275A.WhatsAppDesktop_...!App` | ikon WhatsApp asli |
| Chrome web app | `shell:AppsFolder\Chrome._crx_pglogg...` | ikon Gemini, bukan Chrome |
| `.lnk` | path shortcut | ikon aplikasi |
| `.lnk` (stub MSI) | path shortcut CorelDRAW | ikon CorelDRAW asli |
| `.exe` | path executable | ikon aplikasi |
| folder | path folder | ikon folder |

Implementasinya lewat `ctypes` dengan pemanggilan vtable manual (slot 2 = `Release`,
slot 3 = `GetImage`), lalu `GetDIBits` untuk mengubah HBITMAP menjadi `QImage`.
Format hasilnya BGRA premultiplied, cocok dengan `QImage.Format_ARGB32_Premultiplied`.
`biHeight` diberi nilai negatif supaya urutan barisnya atas-ke-bawah.

**Path dari `QFileDialog` memakai garis miring depan** (`C:/Users/...`), sementara
`SHCreateItemFromParsingName` menuntut separator Windows. Dengan forward slash ia
melempar `E_INVALIDARG` (`WinError -2147024809`) — dan karena kegagalannya jatuh ke
fallback, gejalanya menyesatkan: *semua* file tampil dengan ikon generik, baik yang
ada maupun yang tidak. Diselesaikan dengan `str(PureWindowsPath(path))`.

**Ikon dimuat bertahap**, 15 per putaran event loop. Memuat 108 ikon sekaligus akan
membekukan dialog; dengan pemuatan bertahap daftar terasa siap dalam 2-3 detik dan
tetap bisa digulir selama proses berlangsung. Sebuah nomor generasi mencegah pemuatan
ikon basi kalau filter pencarian berubah di tengah jalan.

**Cache ikon bertahan selama aplikasi berjalan.** Konsekuensinya, ikon file yang sudah
dihapus tetap tampil sampai aplikasi di-restart. Ini disengaja — cache itu yang membuat
daftar terasa cepat, dan tombol Uji tetap melaporkan kondisi sebenarnya.

### 3.6 Speedtest

Perbandingan langsung pada koneksi yang sama:

| | Download | Upload |
|---|---|---|
| `speedtest-cli` (library Python) | 6.63 Mbps | 3.78 Mbps |
| Ookla CLI resmi | 12.05 Mbps | 5.46 Mbps |
| Ookla CLI resmi (ulangan) | 12.44 Mbps | 6.33 Mbps |

Library Python melaporkan sekitar **setengah** dari nilai sebenarnya. Ookla resmi dipakai.

Catatan implementasi: run pertama mencetak teks lisensi sebelum JSON, jadi parser
mengambil baris JSON terakhir. Binary diverifikasi dengan `--version` karena `pip install
speedtest-cli` juga memasang file bernama `speedtest.exe` yang berbeda.

**Catatan lisensi:** EULA Ookla membatasi pemakaian untuk *personal, non-commercial use*.
Ini menjadi penghalang kalau aplikasi didistribusikan secara komersial.

### 3.7 Packaging

**`Path(__file__).parent` rusak di bawah PyInstaller.** Saat frozen, `__file__` menunjuk
ke folder ekstraksi sementara, sehingga `profiles.json` akan ditulis ke temp dan **hilang
setiap kali aplikasi ditutup**. Diselesaikan dengan `core/paths.py::app_dir()` yang
memeriksa `sys.frozen` dan memakai folder `sys.executable`.

**Mode onedir dipilih, bukan onefile.** Onefile mengekstrak ~100 MB ke temp setiap kali
dijalankan — terlalu lambat untuk aplikasi yang jalan saat boot. Onedir startup-nya
hampir instan. Mode onedir juga lebih aman dari sisi lisensi LGPL PySide6, karena
DLL Qt tetap terpisah dan bisa diganti pengguna.

Ukuran hasil build: **113 MB** dengan daftar `EXCLUDES` (tanpa itu di atas 200 MB).

**Selalu tutup aplikasi sebelum build ulang.** `_psutil_windows.pyd` terkunci oleh
proses yang berjalan dan PyInstaller gagal menghapus folder lama. Sudah ditangani
`build.ps1`.

### 3.8 Installer (Tahap 2)

**Inno Setup terpasang per-user** di `%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe`,
bukan di Program Files — konsisten dengan pola instalasi lain di mesin ini ketika
winget berjalan tanpa hak admin.

**Instalasi per-user dipilih**, dengan `PrivilegesRequired=lowest` dan `{autopf}`
yang meng-ekspansi ke `%LOCALAPPDATA%\Programs\ProfileLauncher`. Alasannya: tanpa UAC,
bisa dipasang di PC tanpa hak admin, dan autostart lewat folder Startup memang
per-user. Konstanta `auto*` memudahkan beralih ke machine-wide nanti.

**`CloseApplications=yes` tidak cukup.** Restart Manager gagal menutup widget —
tampaknya karena jendelanya `Qt.Tool` frameless sehingga tidak dikenali sebagai
jendela top-level yang bisa ditutup. Gejalanya dialog *"Setup was unable to
automatically close all applications"*. `CloseApplications=force` menyelesaikannya,
dengan konsekuensi `closeEvent` tidak dijalankan sehingga posisi widget yang belum
tersimpan hilang saat update.

**Uninstaller punya masalah yang sama, dan `force` tidak berlaku untuknya.** Shortcut
Startup dan Desktop terhapus, tapi folder instalasi tertinggal (27 berkas, 51 MB)
karena proses yang masih hidup mengunci berkasnya — uninstaller menyerah diam-diam.
Diselesaikan dengan `InitializeUninstall()` yang memanggil `taskkill /F /IM Launcher.exe`
sebelum uninstall dimulai.

**Instance ganda adalah penyebab akar** dari uninstall yang tertinggal, dan juga
membuat dua widget bertumpuk kalau shortcut diklik saat autostart sudah berjalan.
Lebih buruk: keduanya menulis ke `profiles.json` yang sama. Diselesaikan dengan named
mutex `Local\ProfileLauncher_<GUID>` di `app.py`. Handle mutex disimpan di lingkup
modul agar tetap hidup selama proses berjalan.

Catatan penting: **mode `--profile` sengaja tidak dibatasi single instance.** Kalau
ikut dikunci, shortcut Desktop per profil akan mati begitu autostart aktif.

**`profiles.json` tidak disertakan di `[Files]`.** Aplikasi membuatnya sendiri saat
pertama jalan, sehingga update tidak pernah menimpa data pengguna. Terverifikasi:
profil bertahan utuh melewati siklus build → installer → pasang ulang.

**Ukuran:** folder terpasang 113 MB, installer 31,9 MB berkat kompresi LZMA2.

**Pemborosan yang belum dipangkas:** PyInstaller masih menyertakan `Qt6Qml.dll`,
`Qt6Quick.dll`, `Qt6VirtualKeyboard.dll`, `Qt6Pdf.dll`, dan 150+ berkas terjemahan Qt
yang tidak dipakai sama sekali.

**Catatan lisensi:** Inno Setup 6.7 menampilkan "Non-commercial use only" saat
kompilasi. Perlu diperiksa ulang kalau aplikasi ini nanti dijual.

### 3.9 Pemisahan lokasi data (Tahap 3)

Sebelumnya `app_dir()` memberi satu lokasi untuk program dan data. Sekarang dipisah
tegas di `core/paths.py`:

| Fungsi | Lokasi | Isi |
|---|---|---|
| `program_dir()` | folder `.exe` | `speedtest.exe`, `app.py` (mode sumber) |
| `data_dir()` | `%LOCALAPPDATA%\ProfileLauncher` | `profiles.json`, `appid_cache.json` |

Folder data sengaja **di luar** `Programs\`, bukan di dalam folder instalasi. Dengan
begitu data tetap utuh saat program dihapus — terverifikasi: setelah uninstall dengan
jawaban "No" pada pertanyaan hapus profil, folder program hilang sementara
`profiles.json` bertahan, dan pemasangan ulang langsung membaca profil lama.

`migrate_legacy_data()` memindahkan berkas dari lokasi lama sekali saja, dipanggil di
`main()` sebelum apa pun membaca konfigurasi. Aman dipanggil berulang karena
melewatkan berkas yang sumbernya tidak ada atau tujuannya sudah terisi, dan menelan
`OSError` diam-diam untuk kasus folder program read-only.

**Jebakan saat menguji:** widget lama yang masih hidup di memori membuat migrasi
tampak gagal — folder data tidak terbentuk dan profil tetap terbaca dari lokasi lama.
Padahal kode barunya belum pernah dijalankan. Selalu pastikan semua instance mati
sebelum menyimpulkan hasil pengujian.

### 3.10 Verifikasi peluncuran (v1.1)

Muncul dari pemakaian nyata: shortcut ChatGPT web app terdaftar dengan sehat namun
tidak membuka apa pun. Semua sinyal statis mengatakan valid — `chrome_proxy.exe` ada,
AppID terdaftar di `Get-StartApps`, folder web app masih ada di
`Web Applications\_crx_...`. Terbukti web app-nya sendiri yang rusak di Chrome:
menjalankan perintahnya langsung pun gagal, sementara Gemini dengan mekanisme identik
berhasil.

**Tidak ada cara statis untuk memastikan sebuah item akan berjalan.** Windows sendiri
tidak tahu sampai dicoba. Yang bisa dilakukan hanyalah verifikasi pasca-peluncuran:
`core/verify.py` mencatat daftar jendela top-level lewat `EnumWindows`, menjalankan
item, lalu menunggu hingga 6 detik untuk melihat apakah muncul jendela baru.

Hasilnya tiga kemungkinan: `ok`, `gagal` (peluncuran ditolak), atau `warn` (tidak ada
jendela baru). `warn` **adalah heuristik, bukan vonis** — aplikasi lambat, aplikasi
tray tanpa jendela, dan aplikasi yang sudah terbuka semuanya menghasilkan `warn`.
Pesan ke pengguna menyebutkan ketiga kemungkinan itu.

**Catatan uji disimpan global, bukan per-item.** `verified.json` diindeks dengan kunci
`tipe|target`, sehingga satu kali menguji berlaku di semua profil dan — yang lebih
penting — muncul sebagai penanda di picker aplikasi saat memilih. Tanpa itu fiturnya
nyaris tidak berguna, karena pengguna tetap harus mengingat sendiri mana yang rusak.

Entri di picker hanya ditandai `⚠` kalau **semua** cara peluncurannya bermasalah.
Kalau salah satu terbukti bekerja, yang ditandai hanya baris dropdown-nya — masalahnya
di cara peluncuran tertentu, bukan di aplikasinya.

### 3.11 Kosmetik dan pengaturan (v1.1)

**Lebar tetap untuk semua nilai persen.** Sebelumnya hanya NET yang dikunci; CPU juga
bergeser saat berubah dari 4% ke 12%. Sekarang semua metrik `BAR_CAPABLE` memakai
`setFixedWidth` selebar `"100%⚡"` dengan perataan kanan.

**Panah jaringan dipisah jadi dua label**, masing-masing lebar tetap, dengan warna
panah disamakan dengan warna garis grafiknya (biru untuk unduh, merah muda untuk
unggah) lewat HTML inline di `QLabel`.

**Skala warna baterai dibalik.** `level_color(pct, invert=True)`: merah di bawah 15%,
kuning di bawah 35%, hijau di atasnya. Sebelumnya baterai penuh justru merah.

**Toggle "Selalu di atas"** mengubah `WindowStaysOnTopHint` saat berjalan. Perlu
diperhatikan: `setWindowFlags` menyembunyikan jendela dan mereset posisinya, jadi
posisi harus disimpan lalu dipulihkan manual, diikuti `show()`.

**Toggle autostart** membuat atau menghapus shortcut di folder Startup lewat
`core/shortcut.py::set_autostart()`. Terverifikasi bekerja dari `.exe` beku —
targetnya menunjuk `Launcher.exe`, bukan `pythonw.exe`.

### 3.12 Menutup profil (v1.2)

**Yang dicatat adalah handle jendela, bukan PID.** Ini keputusan desain yang penting.
Kalau yang dicatat PID, membuka folder lewat profil akan mencatat `explorer.exe`, dan
menutupnya berarti menutup **semua** jendela Explorer termasuk yang dibuka manual.
Hal yang sama berlaku untuk Chrome: jendela kedua berbagi proses dengan yang pertama.

Terverifikasi: membuka Chrome manual, lalu membuka Chrome lagi lewat profil dengan
`--new-window`, lalu menutup profil — hanya jendela dari profil yang tertutup.

`core/tracker.py` mengambil daftar jendela sebelum profil dijalankan, menunggu
4 detik setelahnya agar aplikasi lambat sempat muncul, lalu mencatat selisihnya
sebagai milik profil tersebut. Jendela milik proses aplikasi sendiri dikecualikan
lewat perbandingan dengan `os.getpid()`.

**Penutupan memakai `WM_CLOSE`, bukan terminasi paksa.** Itu setara mengklik tombol X:
dialog "simpan perubahan?" tetap muncul dan pengguna bisa menjawabnya. Penutupan
dilakukan satu per satu dengan menunggu tiap jendela benar-benar hilang (batas 30
detik), sehingga dialog tidak menumpuk. Jendela yang batal ditutup dilaporkan sebagai
tersisa, bukan dipaksa.

**Catatan hanya bertahan selama widget berjalan.** Handle jendela tidak bermakna
setelah proses mati, jadi tidak disimpan ke disk. Konsekuensinya: profil yang
dijalankan sebelum widget di-restart tidak bisa ditutup lewat menu. Submenu
"Tutup profil" hanya muncul kalau ada jendela yang masih hidup.

### 3.13 Orientasi vertikal (v1.2)

Orientasi dipisah dari varian tampilan — menu "Orientasi" dan "Tampilan" berdiri
sendiri, sehingga enam kombinasi tersedia tanpa membuat satu menu berisi enam entri
yang membingungkan.

Tata letak vertikal memakai `QGridLayout` di dalam `QVBoxLayout`: label di kolom kiri,
nilai rata kanan di kolom kanan yang diregangkan, dan bar atau grafik menempati baris
tersendiri membentang dua kolom. Untuk jaringan, unduh dan unggah jadi dua baris
terpisah.

**Bug yang muncul dan penyebabnya patut diingat:** label lama tidak terhapus saat
berganti orientasi, sehingga teks bertumpuk. Penyebabnya `_clear_layout` yang hanya
menelusuri satu tingkat — pada layout bersarang, `item.widget()` mengembalikan `None`
untuk item yang berupa layout, jadi widget di dalamnya luput. Mode horizontal tidak
punya layout bersarang, makanya bug ini tidak pernah muncul sebelumnya. Diselesaikan
dengan `_purge()` yang rekursif.

**Garis pemisah memakai `QFrame` dengan `HLine`, bukan label berisi karakter `─`.**
Karakter selalu berukuran tetap dan tidak bisa meregang mengikuti lebar widget.

Tinggi widget di mode vertikal + grafik dengan enam metrik mencapai sekitar 800 piksel.
Ini dibiarkan apa adanya: pengguna mengaturnya dengan mematikan metrik yang tidak
diperlukan, dan dengan tiga metrik tingginya sudah sangat wajar.

### 3.14 Laci clipboard (v1.3)

Menyimpan data yang sering disalin — username, token, nomor, kredensial SSH — di
bawah judul yang terlihat, sementara nilainya tetap tersembunyi. Menggantikan
kebiasaan memakai Sticky Notes, yang memajang isinya di layar dan menuntut blok lalu
salin.

**Enkripsi memakai DPAPI** (`CryptProtectData` / `CryptUnprotectData` lewat `ctypes`),
terikat ke akun Windows. Tanpa master password: nilainya terbuka otomatis selama
pengguna masuk sebagai dirinya, dan tidak terbaca di akun atau mesin lain.

**PIN mengunci tampilan, bukan data.** Disimpan sebagai PBKDF2-HMAC-SHA256, 200 ribu
putaran, salt acak 16 byte, dibandingkan dengan `hmac.compare_digest`; biayanya
terukur ~0,09 detik per percobaan. Gunanya menahan orang yang menemukan laptop sedang
menyala, bukan menahan serangan teknis — siapa pun yang bisa membaca `secrets.json`
dan menjalankan Python di akun yang sama tetap bisa membukanya. Konsekuensinya PIN
yang lupa tidak berbahaya: hapus bagian `"lock"` di `secrets.json`, datanya utuh.

**Salinan tidak masuk riwayat clipboard.** Tiga format Windows didaftarkan dengan
nilai DWORD 0: `ExcludeClipboardContentFromMonitorProcessing`,
`CanIncludeInClipboardHistory`, `CanUploadToCloudClipboard`. Clipboard juga
dibersihkan 30 detik setelah disalin, tetapi hanya kalau isinya masih sama — supaya
salinan pengguna sendiri tidak ikut terhapus.

**Bug yang paling mahal: `argtypes` wajib diset pada setiap panggilan Win32.** Salin
diam-diam tidak melakukan apa pun. Tanpa `argtypes`, `ctypes` mengirim handle
`HGLOBAL` 64-bit sebagai int 32-bit; handle terpotong dan `SetClipboardData` menerima
sampah. Diperparah oleh `except OSError` yang tidak menangkap apa pun, karena
`ctypes.ArgumentError` bukan turunan `OSError` — kegagalannya lolos tanpa suara.
Sekarang setiap panggilan punya tanda tangan lengkap, pengecualiannya ditangkap
secara luas, dan hasilnya diverifikasi dengan membaca ulang clipboard: tidak ada
laporan berhasil tanpa bukti.

### 3.15 Rel tab dan laci geser (v1.3)

Tombol `☰` dan `🔑` di pojok widget diganti rel tab di tepi kanan — dua tab, Profil
dan Clipboard. Di orientasi horizontal rel ditiadakan dan kedua tab menjadi anggota
bilah itu sendiri, dengan laci jatuh ke bawah (atau naik ke atas kalau bawah layar
mepet), selebar 75% bilah dan ditengahkan.

**Latar jendela mengambang tidak muncul tanpa `paintEvent`.** `QWidget` polos tidak
menggambar `background` dari stylesheet. Gejalanya menipu: teks dan tombol tampil
normal melayang di atas wallpaper, seolah panelnya transparan karena disengaja.
Pelajaran yang sama sudah pernah didapat untuk widget utama, lalu terulang pada panel.

**`setStyleSheet` tidak berlaku pada widget yang sudah dipoles.** Transparansi panel
tidak pernah mengikuti pengaturan widget sampai `style().unpolish()` lalu `polish()`
dipanggil setelahnya.

**Jendela `Qt.Tool` harus berinduk dan mewarisi flag "selalu di atas".** Rel yang
dibuat tanpa induk menjadi jendela lepas dengan `WindowStaysOnTopHint` permanen, dan
tertinggal mengambang di atas aplikasi lain saat widget sendiri sudah turun.

**Animasi laci: yang dianimasikan geometri jendela, bukan posisinya.** Seluruh isi
tinggal di wadah berukuran tetap yang ditambatkan ke sisi luar — sisi yang bergerak —
lalu jendelanya melebar dari 1 piksel sampai penuh dan memotong wadah itu. Hasilnya
isi tampak ditarik keluar dari balik widget alih-alih ikut melar-mengkerut. Menutup
memakai jalur yang sama dengan `InCubic` dan durasi lebih pendek. Rel ikut maju
sejauh lebar laci, seperti gagang yang menempel di mukanya.

**Pesan ditempatkan di dalam laci, bukan di bilah widget.** Di orientasi horizontal,
teks status di dalam bilah mengganggu dan menggeser tata letaknya. Tempelan kecil di
dasar laci diletakkan di luar layout sebagai anak wadah, sehingga daftar entri tidak
bergeser sedikit pun saat pesan muncul atau hilang. Satu pengecualian: "laci dikunci"
tetap tampil di bilah, karena pesan itu muncul justru saat lacinya ditutup.

**Sudut membulat menyisakan celah di sambungan.** Sudut `#root` di sisi yang ditempeli
rel disikukan; lengkungannya sudah ditanggung tab. Gaya hanya dipasang ulang saat sisi
rel benar-benar berubah, karena `setStyleSheet` memicu resize dan resize memanggil
penataan rel — memanggilnya tanpa syarat akan berputar tanpa henti.

---

## 4. Alur Kerja Pengembangan

```powershell
# jalankan dari sumber
python app.py

# jalankan satu profil tanpa widget
python app.py --profile Koding

# pindai aplikasi dari CLI (tanpa GUI)
python main.py --scan claude -v
python main.py --scan --system
python main.py --test "appid:Claude_pzs8sxrjxfjjc!Claude"

# build lengkap: PyInstaller -> Inno Setup
.\build.ps1

# build sekaligus pasang
.\build.ps1 -Install
```

`build.ps1` menutup instance yang berjalan lebih dulu, lalu menjalankan PyInstaller
dan Inno Setup berurutan. Ini mencegah kesalahan yang pernah terjadi: mengkompilasi
installer dari `dist\` yang belum di-build ulang, sehingga perubahan kode tidak ikut
terbawa ke aplikasi terpasang.

**Lokasi program:** `%LOCALAPPDATA%\Programs\ProfileLauncher`
**Lokasi data:** `%LOCALAPPDATA%\ProfileLauncher`
**Autostart:** shortcut di folder Startup (terlihat di Task Manager → Startup apps)
**Installer:** `installer_output\ProfileLauncher-<versi>-Setup.exe`

> Data pengguna terpisah dari folder program, jadi uninstall maupun update tidak
> pernah menyentuhnya. Uninstaller menanyakan secara eksplisit kalau kamu ingin
> profil ikut dihapus.

---

## 5. Batasan yang Diketahui

- Klasifikasi aplikasi sistem bersifat heuristik, dikalibrasi terhadap satu mesin.
  Belum diuji di PC dengan konfigurasi berbeda.
- Verifikasi peluncuran hanya berlaku setelah pengguna menekan Uji. Item yang belum
  pernah diuji tidak punya penanda apa pun — tidak ada cara mengetahuinya tanpa
  menjalankan.
- Ambang 6 detik pada verifikasi belum divalidasi terhadap aplikasi berat seperti
  Photoshop atau CorelDRAW; mungkin menghasilkan `warn` palsu.
- Jeda antar-item bersifat tetap; aplikasi tidak benar-benar ditunggu sampai jendelanya siap.
- Deteksi flashdisk lewat polling 5 detik, bukan event `WM_DEVICECHANGE`.
- Skala grafik jaringan otomatis, sehingga satu lonjakan besar menekan sisa grafik.
- Instance kedua keluar diam-diam; kalau widget tersembunyi di balik jendela lain,
  mengklik shortcut terlihat seperti tidak melakukan apa-apa.
- Mengganti mode tampilan saat speedtest berjalan menghilangkan teks statusnya
  (hasilnya tetap masuk ke tooltip).
- Cache ikon bertahan selama aplikasi berjalan, jadi ikon berkas yang sudah dihapus
  tetap tampil sampai restart.
