# Roadmap Pengembangan

**Scope yang disepakati:** Tahap 1 sampai Tahap 3 adalah pekerjaan yang direncanakan.
Tahap 4 ke atas bersifat **opsional** dan hanya dikerjakan kalau memang diputuskan
untuk dilanjutkan.

---

## ✅ Tahap 0 — Selesai

Fondasi aplikasi. Semua terverifikasi langsung di mesin target.

- Engine peluncuran: 5 tipe item, jeda per-item, mode admin, mode console
- Validasi AppID terhadap cache (mencegah "sukses palsu" dari `explorer.exe`)
- Scanner aplikasi: gabungan Start Menu + `Get-StartApps`, penyaringan sistem,
  penggabungan duplikat, pembuangan shortcut rusak
- Widget floating: 6 metrik, 3 varian tampilan (persen/bar/grafik), riwayat 60 detik,
  posisi dan pengaturan tersimpan
- Editor profil GUI: picker aplikasi, pengaturan per-item, tombol uji, reorder
- Speedtest on-demand via Ookla CLI
- Packaging PyInstaller onedir + autostart via folder Startup
- Shortcut Desktop per profil

---

## ✅ Tahap 1 — Kosmetik: ikon + nama aplikasi — Selesai

- Ikon asli di daftar item, picker aplikasi, dropdown cara peluncuran, dan menu profil
- Nama tampilan yang bisa diedit dan tersimpan per item
- Transparansi latar yang bisa diatur (6 tingkat, tanpa restart)

Jalur teknisnya: `IShellItemImageFactory` lewat `ctypes`, satu API untuk semua tipe.
Membaca aset MSIX langsung dari manifest terbukti jalan buntu. Detailnya di
README bagian 3.5.

Batasan yang diterima: cache ikon bertahan selama aplikasi berjalan, sehingga ikon
file yang sudah dihapus tetap tampil sampai restart. Tombol Uji tetap melaporkan
kondisi sebenarnya.

---

## ✅ Tahap 2 — Installer — Selesai

- Skrip Inno Setup, instalasi per-user tanpa UAC
- Opsi centang saat pemasangan: shortcut Desktop dan autostart
- Uninstaller bersih, dengan pertanyaan apakah profil ikut dihapus
- Ikon aplikasi terpasang di `.exe`, installer, dan uninstaller
- `build.ps1` menjalankan PyInstaller + Inno Setup berurutan
- Pencegahan instance ganda dengan named mutex

Tiga masalah yang ditemukan dan diselesaikan: Restart Manager gagal menutup widget
(`CloseApplications=force`), uninstaller meninggalkan berkas terkunci
(`InitializeUninstall` + `taskkill`), dan instance ganda yang jadi penyebab akar
keduanya. Detailnya di README bagian 3.8.

`speedtest.exe` tidak dibundel karena batasan lisensi Ookla. Aplikasi mendeteksinya
saat berjalan; kalau tidak ada, menu berubah jadi "Unduh Speedtest CLI…".

Ukuran installer 31,9 MB.

**Langkah berikutnya sebelum Tahap 3:** bagikan installer ini ke beberapa orang lain.
Aplikasi baru pernah dijalankan di satu mesin, dan scanner-nya penuh heuristik yang
dikalibrasi untuk isi Start Menu satu komputer.

---

## ✅ Tahap 3 — Refactor path ke LOCALAPPDATA — Selesai

- `core/paths.py` dipisah jadi `program_dir()` dan `data_dir()`
- Data pengguna pindah ke `%LOCALAPPDATA%\ProfileLauncher`
- Migrasi otomatis dari lokasi lama, aman dipanggil berulang
- Uninstaller menghapus folder data hanya kalau pengguna menyetujuinya

Terverifikasi: setelah uninstall dengan jawaban "No", folder program hilang sementara
`profiles.json` bertahan, dan pemasangan ulang langsung membaca profil lama tanpa
pengembalian manual.

Ini juga menghapus prasyarat teknis terbesar menuju MSIX, karena folder instalasi
MSIX bersifat read-only.

---

## ✅ v1.1.0 — Perbaikan dari pemakaian nyata — Selesai

Muncul setelah aplikasi dipakai sehari-hari, bukan dari pengujian terencana.

**Verifikasi peluncuran.** Tombol Uji sekarang mencatat jendela top-level sebelum dan
sesudah peluncuran, lalu melaporkan `ok` / `warn` / `gagal`. Hasilnya disimpan global
di `verified.json` dan muncul sebagai penanda `⚠` di picker aplikasi maupun daftar
item. Sifatnya heuristik dan hanya berlaku setelah pengguna menguji — tidak ada cara
statis untuk memastikan sebuah item akan berjalan.

**Kosmetik.** Lebar tetap untuk semua nilai persen (CPU tidak lagi bergeser saat
4% → 12%), panah unduh/unggah dipisah dengan warna sesuai grafiknya, dan skala warna
baterai dibalik — merah untuk baterai lemah, bukan untuk baterai penuh.

**Pengaturan baru.** Toggle "Selalu di atas" dan toggle autostart, keduanya di menu
klik kanan dan berlaku tanpa restart.

---

## ⚪ Tahap 4 — Microsoft Store (opsional)

Hanya dikerjakan kalau memang diputuskan untuk dilanjutkan. Prasyarat teknis terbesar
(pemisahan lokasi data) sudah selesai di Tahap 3. Yang tersisa:

**Lisensi Ookla.** EULA-nya membatasi pemakaian untuk *personal, non-commercial use*.
Sudah tidak dibundel sejak Tahap 2, tapi kalau fitur speedtest ingin tetap ada di
versi Store, perlu diganti ke LibreSpeed (open source) atau implementasi sendiri.

**Autostart di MSIX.** Shortcut di folder Startup tidak berlaku. Harus dideklarasikan
sebagai `StartupTask` di manifest, dan pengguna mengaturnya lewat Settings Windows.

**Perilaku aplikasi.** Aplikasi ini memanggil PowerShell dan meluncurkan aplikasi lain.
Paket Win32 full-trust bisa melakukannya, tapi kemungkinan mengundang pertanyaan
saat sertifikasi. Perlu deskripsi yang jelas.

**Lisensi PySide6 (LGPL).** Boleh untuk produk berbayar, dengan syarat pengguna bisa
mengganti library Qt. Mode onedir memenuhi syarat; onefile lebih berisiko.

**Lisensi Inno Setup.** Kompilernya menampilkan "Non-commercial use only" saat
dijalankan. Perlu diperiksa apakah ini berlaku untuk kompiler atau untuk installer
yang dihasilkan — dan kalau memang membatasi, MSIX untuk Store tidak memakai Inno
Setup sama sekali, jadi mungkin jadi tidak relevan.

**Jenis akun.** Registrasi kini gratis untuk Individual maupun Company (per Mei 2026),
tapi akun Individual ditujukan untuk distribusi non-komersial. Untuk menjual,
kemungkinan perlu akun Company dengan verifikasi entitas bisnis.

Urutan kalau dikerjakan: putuskan nasib speedtest → paket MSIX + StartupTask → submit.

---

## ✅ v1.2.0 — Tutup profil & dokumentasi argumen — Selesai

**Tombol tutup profil.** Submenu di `☰` untuk menutup semua jendela yang dibuka
sebuah profil. Memakai `WM_CLOSE` sehingga dialog "simpan perubahan?" tetap muncul,
dan dilakukan satu per satu dengan menunggu tiap jendela benar-benar tertutup.

Yang dicatat adalah handle jendela, bukan PID — sehingga menutup profil yang membuka
Chrome tidak ikut menutup jendela Chrome yang dibuka manual. Terverifikasi.

Batasan: catatan hanya bertahan selama widget berjalan, karena handle jendela tidak
bermakna setelah proses mati.

**Dokumentasi argumen** (`ARGUMEN.md`) berisi contoh untuk PowerShell, Windows
Terminal, VS Code termasuk Remote-SSH, Chrome, Firefox, Git Bash, dan XAMPP.

**Mode orientasi vertikal.** Menu "Orientasi" terpisah dari "Tampilan", sehingga
enam kombinasi tersedia. Tata letak vertikal: label kiri, nilai kanan, bar atau
grafik di baris tersendiri.

**Perbaikan bug:** tipe `lnk` mengabaikan argumen. `run_item` memanggil
`os.startfile(target)` tanpa meneruskan `args`, padahal editor mengizinkan field itu
diisi. Sekarang argumen diteruskan, dan terbukti bersifat menambah — argumen bawaan
shortcut tetap bekerja.

**Perbaikan bug:** `_clear_layout` hanya menelusuri satu tingkat, sehingga widget di
dalam layout bersarang tidak terhapus saat berganti orientasi dan teksnya bertumpuk.
Diselesaikan dengan penelusuran rekursif.

---

## ✅ v1.3.0 — Laci clipboard & rombak UI — Selesai

**Laci clipboard.** Menyimpan data yang sering disalin di bawah judul yang terlihat,
nilainya tersembunyi. Klik judul menyalin; tombol "Lihat" muncul saat kursor di atas
baris. Entri yang sering dipakai naik sendiri ke atas, diurutkan dari hitungan
pemakaian; urutan manual jadi penentu kedua.

Nilainya dienkripsi DPAPI, terikat akun Windows, tanpa master password. Salinan tidak
masuk riwayat clipboard (Win+V) dan dibersihkan 30 detik kemudian — tetapi hanya kalau
isinya masih sama, supaya salinan pengguna sendiri tidak ikut terhapus.

**PIN opsional yang mengunci tampilan, bukan data.** PBKDF2-HMAC-SHA256, 200 ribu
putaran. Disengaja tidak dijadikan bagian dari kunci enkripsi: PIN yang lupa tidak
berarti data hilang, cukup hapus bagian `"lock"` di `secrets.json`.

**Rombak UI: rel tab menggantikan tombol `☰` dan `🔑`.** Dua tab di tepi kanan widget
— Profil dan Clipboard — dengan laci geser setinggi widget. Di orientasi horizontal
tab menyatu ke dalam bilah dan laci jatuh ke bawah atau naik ke atas tergantung ruang
layar, selebar 75% bilah dan ditengahkan, tingginya mengikuti isi dalam batas tertentu.

Pemilihan laci berada di dalam panel sebagai deretan keping berwarna, bukan
`QTabWidget` — pane bawaannya putih dan tidak bisa diserasikan dengan tema gelap.

**Tombol ＋ dan ⚙** di kepala panel membuka editor yang sesuai; untuk Clipboard,
editor dibuka tepat pada laci yang sedang dilihat.

**Perbaikan bug: salin clipboard diam-diam tidak bekerja.** `argtypes` tidak diset
pada panggilan Win32, sehingga handle 64-bit terpotong jadi 32-bit. Tidak terdeteksi
karena `ctypes.ArgumentError` bukan turunan `OSError` dan tertelan `except OSError`.
Hasil salin kini diverifikasi dengan membaca ulang clipboard.

**Perbaikan bug: latar panel tidak tergambar** karena `QWidget` polos tidak menggambar
`background` dari stylesheet tanpa `paintEvent`. **Transparansi tidak mengikuti
widget** sampai `unpolish`/`polish` dipanggil setelah `setStyleSheet`. **Rel
tertinggal mengambang di atas aplikasi lain** karena dibuat tanpa induk dan dengan
`WindowStaysOnTopHint` permanen.

---

## ❌ Ditolak — Battery charge threshold

Diusulkan sebagai toggle di widget. **Tidak dikerjakan.**

Tidak ada API Windows standar; fiturnya ada di firmware dan berbeda tiap vendor.

**Investigasi pada ThinkPad X1 (20KKS42D00):**

Perangkat kerasnya jelas mendukung — Lenovo Vantage bisa mengaturnya (diuji pada
85%/90%). Tapi tidak ada jalur yang bisa diakses dari luar:

| Yang dicoba | Hasil |
|---|---|
| `Lenovo_BiosSetting` di `root\WMI` | kelas terdaftar, **nol instance** bahkan dengan admin |
| Namespace WMI khusus Lenovo | tidak ada; hanya `root\WMI` |
| Kelas WMI baterai | semuanya standar Microsoft, bukan Lenovo |
| CLI di folder VantageService | tidak ada; semua `.exe` adalah addin host ~47 KB |
| Nilai ambang di registry | tidak tersimpan di `HKLM:\SOFTWARE\Lenovo` |

Kesimpulan: Vantage membaca dan menulis langsung ke **embedded controller** lewat
driver privatnya. Meniru caranya berarti membalikkan protokol tak terdokumentasi
untuk menulis ke firmware — dan nilai yang salah di sana tidak bisa dibatalkan
dengan menutup aplikasi.

Terlalu berisiko untuk aplikasi yang dibagikan, dan hanya akan bekerja di sebagian
merek sambil gagal diam-diam di merek lain. Lenovo Vantage sudah menyediakannya
dengan aman untuk pemakaian pribadi.

---

## ⚪ Ide Lain (tidak terjadwal)

Dicatat supaya tidak hilang, bukan untuk dikerjakan sekarang:

- Hotkey global untuk memanggil profil tanpa membuka widget
- Menunggu jendela aplikasi benar-benar siap, bukan jeda tetap
- Deteksi flashdisk instan lewat event `WM_DEVICECHANGE`
- Skala logaritmik untuk grafik jaringan
- Impor/ekspor profil (berguna untuk memasang konfigurasi seragam di lab komputer)
- Profil bersyarat, misal item tertentu hanya dijalankan kalau terhubung jaringan
- Pangkas dependensi Qt yang tidak dipakai (Qml, Quick, VirtualKeyboard, Pdf, dan
  150+ berkas terjemahan) — bisa memangkas puluhan MB
- Instance kedua mengangkat widget yang sudah berjalan ke depan, alih-alih keluar
  diam-diam (butuh komunikasi antar-proses)
- Ambang verifikasi yang bisa diatur, untuk aplikasi berat yang lambat muncul
- Verifikasi otomatis seluruh item dalam satu profil sekaligus, bukan satu per satu
