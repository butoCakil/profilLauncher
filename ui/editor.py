import threading
from pathlib import PureWindowsPath

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from core.config import load_config, save_config
from core.scanner import load_known_appids, scan_all, search
from core.shortcut import create_profile_shortcut
from core.verify import get_verdict, verify_launch
from ui.icons import display_name, icon_for

TYPE_LABEL = {
    "appid": "Aplikasi", "lnk": "Shortcut", "exe": "Program",
    "file": "File", "url": "URL",
}
ICON_CHUNK = 15          # ikon per putaran, agar dialog tetap responsif
MARKER = {"warn": "⚠ ", "gagal": "✕ ", "ok": ""}


class ScanWorker(QObject):
    finished = Signal(list, list)          # entries, warnings

    def start(self, include_system: bool) -> None:
        def work():
            entries, warnings = scan_all(include_system=include_system)
            self.finished.emit(entries, warnings)

        threading.Thread(target=work, daemon=True).start()


class TestWorker(QObject):
    """Verifikasi butuh menunggu beberapa detik, jadi wajib di luar thread UI."""
    finished = Signal(str, str)            # status, pesan

    def __init__(self) -> None:
        super().__init__()
        self.busy = False

    def start(self, item: dict) -> bool:
        if self.busy:
            return False
        self.busy = True
        salinan = dict(item)               # item bisa berubah selama menunggu

        def work():
            status, pesan = verify_launch(salinan, load_known_appids())
            self.busy = False
            self.finished.emit(status, pesan)

        threading.Thread(target=work, daemon=True).start()
        return True


class AppPicker(QDialog):
    """Pilih aplikasi hasil scan, lengkap dengan pilihan cara peluncuran."""

    _cache: dict[bool, list] = {}          # include_system -> entries

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pilih aplikasi")
        self.resize(600, 540)

        self.entries = []
        self.result_item = None
        self._icon_queue: list[int] = []
        self._icon_gen = 0                 # cegah pemuatan ikon basi setelah filter berubah

        lay = QVBoxLayout(self)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Ketik untuk mencari…")
        self.search_box.textChanged.connect(self._filter)
        lay.addWidget(self.search_box)

        self.chk_system = QCheckBox("Tampilkan aplikasi sistem")
        self.chk_system.toggled.connect(self._reload)
        lay.addWidget(self.chk_system)

        self.list = QListWidget()
        self.list.setIconSize(QSize(24, 24))
        self.list.currentRowChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _: self._accept())
        lay.addWidget(self.list, 1)

        lay.addWidget(QLabel("Cara peluncuran:"))
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._on_launcher_change)
        lay.addWidget(self.combo)

        self.verdict_hint = QLabel("")
        self.verdict_hint.setWordWrap(True)
        lay.addWidget(self.verdict_hint)

        self.status = QLabel("Memindai aplikasi…")
        lay.addWidget(self.status)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.ok_button = buttons.button(QDialogButtonBox.Ok)
        self.ok_button.setEnabled(False)

        self.worker = ScanWorker()
        self.worker.finished.connect(self._on_scanned)
        self._reload()

    def _reload(self) -> None:
        key = self.chk_system.isChecked()
        if key in self._cache:
            self._on_scanned(self._cache[key], [])
            return
        self.list.clear()
        self.status.setText("Memindai aplikasi…")
        self.ok_button.setEnabled(False)
        self.worker.start(key)

    def _on_scanned(self, entries: list, warnings: list) -> None:
        self._cache[self.chk_system.isChecked()] = entries
        self.entries = entries
        if warnings:
            self.status.setText("Peringatan: " + "; ".join(warnings))
        else:
            self.status.setText(f"{len(entries)} aplikasi ditemukan.")
        self._filter()

    def _entry_marker(self, entry: dict) -> str:
        """Tandai kalau SEMUA cara peluncuran pernah bermasalah.

        Kalau salah satu cara terbukti bekerja, entri tidak ditandai — pengguna
        tinggal memilih cara yang benar lewat dropdown.
        """
        launchers = entry.get("launchers", [])
        if not launchers:
            return ""
        verdicts = [get_verdict(lc) for lc in launchers]
        if any(v == "ok" for v in verdicts):
            return ""
        if all(v in ("warn", "gagal") for v in verdicts):
            return "⚠ "
        return ""

    def _filter(self) -> None:
        kw = self.search_box.text().strip()
        shown = search(self.entries, kw) if kw else self.entries

        self._icon_gen += 1
        self.list.clear()
        for e in shown:
            item = QListWidgetItem(f"{self._entry_marker(e)}{e['name']}")
            item.setData(Qt.UserRole, e)
            self.list.addItem(item)

        if self.list.count():
            self.list.setCurrentRow(0)

        # ikon dimuat bertahap: 111 panggilan shell sekaligus akan membekukan dialog
        self._icon_queue = list(range(self.list.count()))
        QTimer.singleShot(0, lambda gen=self._icon_gen: self._load_icons(gen))

    def _load_icons(self, gen: int) -> None:
        if gen != self._icon_gen:
            return                          # daftar sudah berganti, hentikan
        for _ in range(ICON_CHUNK):
            if not self._icon_queue:
                return
            row = self._icon_queue.pop(0)
            item = self.list.item(row)
            if item is None:
                continue
            entry = item.data(Qt.UserRole)
            if entry and entry.get("launchers"):
                item.setIcon(icon_for(entry["launchers"][0], 32))
        QTimer.singleShot(0, lambda: self._load_icons(gen))

    def _on_select(self, row: int) -> None:
        self.combo.clear()
        if row < 0:
            self.ok_button.setEnabled(False)
            self.verdict_hint.setText("")
            return
        entry = self.list.item(row).data(Qt.UserRole)
        for lc in entry["launchers"]:
            tanda = MARKER.get(get_verdict(lc), "")
            label = f"{tanda}{TYPE_LABEL.get(lc['type'], lc['type'])} — {lc['target']}"
            self.combo.addItem(icon_for(lc, 32), label, lc)
        self.ok_button.setEnabled(bool(entry["launchers"]))

    def _on_launcher_change(self, _index: int) -> None:
        lc = self.combo.currentData()
        if lc is None:
            self.verdict_hint.setText("")
            return
        v = get_verdict(lc)
        if v == "warn":
            self.verdict_hint.setText(
                "⚠ Uji sebelumnya tidak mendeteksi jendela baru untuk cara peluncuran ini."
            )
        elif v == "gagal":
            self.verdict_hint.setText("✕ Uji sebelumnya gagal dijalankan.")
        elif v == "ok":
            self.verdict_hint.setText("✓ Pernah diuji dan berhasil.")
        else:
            self.verdict_hint.setText("")

    def _accept(self) -> None:
        lc = self.combo.currentData()
        if lc is None:
            return
        row = self.list.currentRow()
        nama = self.list.item(row).text().lstrip("⚠✕ ") if row >= 0 else ""
        self.result_item = {
            "type": lc["type"], "target": lc["target"],
            "args": lc.get("args", ""), "cwd": lc.get("cwd", ""),
            "name": nama,
            "delay": 1.0, "admin": False, "console": False,
        }
        self.accept()


class ProfileEditor(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editor Profil")
        self.resize(940, 620)

        self.cfg = load_config()
        self.profiles = [dict(p) for p in self.cfg.get("profiles", [])]
        for p in self.profiles:
            p["items"] = [dict(i) for i in p.get("items", [])]

        self._loading = False
        self._test_row = -1                 # baris yang sedang diuji

        self.tester = TestWorker()
        self.tester.finished.connect(self._on_tested)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_profile_panel())
        split.addWidget(self._build_item_panel())
        split.setSizes([250, 690])

        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._reload_profiles()

    # ---------- panel kiri ----------

    def _build_profile_panel(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)

        lay.addWidget(QLabel("Profil"))
        self.profile_list = QListWidget()
        self.profile_list.currentRowChanged.connect(self._on_profile_change)
        lay.addWidget(self.profile_list, 1)

        row = QHBoxLayout()
        for text, slot in (("Tambah", self._add_profile),
                           ("Ubah nama", self._rename_profile),
                           ("Hapus", self._delete_profile)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        lay.addLayout(row)

        btn_shortcut = QPushButton("Buat shortcut Desktop")
        btn_shortcut.clicked.connect(self._make_shortcut)
        lay.addWidget(btn_shortcut)
        return box

    # ---------- panel kanan ----------

    def _build_item_panel(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)

        lay.addWidget(QLabel("Item yang dibuka (urut dari atas)"))
        self.item_list = QListWidget()
        self.item_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.item_list.setIconSize(QSize(32, 32))
        self.item_list.currentRowChanged.connect(self._on_item_change)
        lay.addWidget(self.item_list, 1)

        row = QHBoxLayout()
        self.btn_test = None
        for text, slot in (("+ Aplikasi", self._add_app),
                           ("+ File", self._add_file),
                           ("+ Folder", self._add_folder),
                           ("+ URL", self._add_url),
                           ("↑", self._move_up),
                           ("↓", self._move_down),
                           ("Hapus", self._remove_item),
                           ("Uji", self._test_item)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            row.addWidget(btn)
            if text == "Uji":
                self.btn_test = btn
        lay.addLayout(row)

        group = QGroupBox("Pengaturan item")
        form = QFormLayout(group)

        self.f_name = QLineEdit()
        self.f_name.textChanged.connect(lambda _: self._write_back())
        form.addRow("Nama tampilan", self.f_name)

        self.f_target = QLineEdit()
        self.f_target.setReadOnly(True)
        form.addRow("Target", self.f_target)

        self.f_args = QLineEdit()
        self.f_args.textChanged.connect(lambda _: self._write_back())
        form.addRow("Argumen", self.f_args)

        self.f_cwd = QLineEdit()
        self.f_cwd.textChanged.connect(lambda _: self._write_back())
        form.addRow("Folder kerja", self.f_cwd)

        self.f_delay = QDoubleSpinBox()
        self.f_delay.setRange(0.0, 60.0)
        self.f_delay.setSingleStep(0.5)
        self.f_delay.setSuffix(" detik")
        self.f_delay.valueChanged.connect(lambda _: self._write_back())
        form.addRow("Jeda sesudahnya", self.f_delay)

        self.f_console = QCheckBox("Aplikasi console (beri jendela sendiri)")
        self.f_console.toggled.connect(lambda _: self._write_back())
        form.addRow("", self.f_console)

        self.f_admin = QCheckBox("Jalankan sebagai administrator")
        self.f_admin.toggled.connect(lambda _: self._write_back())
        form.addRow("", self.f_admin)

        self.f_hint = QLabel("")
        self.f_hint.setWordWrap(True)
        form.addRow("", self.f_hint)

        lay.addWidget(group)
        return box

    # ---------- data ----------

    def _current_profile(self) -> dict | None:
        row = self.profile_list.currentRow()
        return self.profiles[row] if 0 <= row < len(self.profiles) else None

    def _current_item(self) -> dict | None:
        prof = self._current_profile()
        row = self.item_list.currentRow()
        if prof is None or not (0 <= row < len(prof["items"])):
            return None
        return prof["items"][row]

    def _item_label(self, item: dict) -> str:
        tipe = TYPE_LABEL.get(item["type"], item["type"])
        tanda = MARKER.get(get_verdict(item), "")
        return f"{tanda}{display_name(item)}\n{tipe} · {item.get('target', '')}"

    def _reload_profiles(self, select: int = 0) -> None:
        self.profile_list.clear()
        for p in self.profiles:
            self.profile_list.addItem(f"{p.get('name', '?')}  ({len(p.get('items', []))})")
        if self.profiles:
            self.profile_list.setCurrentRow(min(select, len(self.profiles) - 1))
        else:
            self._reload_items()

    def _reload_items(self, select: int = 0) -> None:
        self.item_list.clear()
        prof = self._current_profile()
        if prof is None:
            self._load_form(None)
            return
        for it in prof["items"]:
            entry = QListWidgetItem(icon_for(it, 32), self._item_label(it))
            self.item_list.addItem(entry)
        if prof["items"]:
            self.item_list.setCurrentRow(min(select, len(prof["items"]) - 1))
        else:
            self._load_form(None)

    def _on_profile_change(self, _row: int) -> None:
        self._reload_items()

    def _on_item_change(self, _row: int) -> None:
        self._load_form(self._current_item())

    def _load_form(self, item: dict | None) -> None:
        self._loading = True
        enabled = item is not None
        for w in (self.f_name, self.f_args, self.f_cwd,
                  self.f_delay, self.f_console, self.f_admin):
            w.setEnabled(enabled)

        if item is None:
            for w in (self.f_name, self.f_target, self.f_args, self.f_cwd):
                w.clear()
            self.f_delay.setValue(0.0)
            self.f_console.setChecked(False)
            self.f_admin.setChecked(False)
            self.f_hint.setText("")
            self._loading = False
            return

        self.f_name.setText(display_name(item))
        self.f_target.setText(item.get("target", ""))
        self.f_args.setText(item.get("args", ""))
        self.f_cwd.setText(item.get("cwd", ""))
        self.f_delay.setValue(float(item.get("delay", 0) or 0))
        self.f_console.setChecked(bool(item.get("console")))
        self.f_admin.setChecked(bool(item.get("admin")))

        petunjuk = []
        # batasan nyata per tipe, bukan sekadar hiasan
        if item["type"] == "appid":
            self.f_args.setEnabled(False)
            self.f_cwd.setEnabled(False)
            self.f_console.setEnabled(False)
            self.f_admin.setEnabled(False)
            petunjuk.append(
                "Tipe Aplikasi dijalankan lewat shell Windows, jadi tidak mendukung "
                "argumen, folder kerja, maupun mode administrator."
            )
        elif item["type"] in ("file", "url"):
            self.f_args.setEnabled(False)
            self.f_console.setEnabled(False)
            self.f_admin.setEnabled(False)
            petunjuk.append("Dibuka dengan aplikasi bawaan Windows untuk tipe ini.")

        v = get_verdict(item)
        if v == "warn":
            petunjuk.append(
                "⚠ Uji terakhir tidak mendeteksi jendela baru. Item ini mungkin "
                "tidak berfungsi."
            )
        elif v == "gagal":
            petunjuk.append("✕ Uji terakhir gagal dijalankan.")

        self.f_hint.setText("\n\n".join(petunjuk))
        self._loading = False

    def _write_back(self) -> None:
        if self._loading:
            return
        item = self._current_item()
        if item is None:
            return
        item["name"] = self.f_name.text()
        item["args"] = self.f_args.text()
        item["cwd"] = self.f_cwd.text()
        item["delay"] = self.f_delay.value()
        item["console"] = self.f_console.isChecked()
        item["admin"] = self.f_admin.isChecked()

        row = self.item_list.currentRow()
        self.item_list.item(row).setText(self._item_label(item))

    # ---------- aksi profil ----------

    def _add_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Profil baru", "Nama profil:")
        if not ok or not name.strip():
            return
        name = name.strip()
        if any(p.get("name", "").casefold() == name.casefold() for p in self.profiles):
            QMessageBox.warning(self, "Nama terpakai", f"Profil '{name}' sudah ada.")
            return
        self.profiles.append({"name": name, "items": []})
        self._reload_profiles(len(self.profiles) - 1)

    def _rename_profile(self) -> None:
        prof = self._current_profile()
        if prof is None:
            return
        name, ok = QInputDialog.getText(self, "Ubah nama", "Nama profil:", text=prof["name"])
        if not ok or not name.strip():
            return
        prof["name"] = name.strip()
        self._reload_profiles(self.profile_list.currentRow())

    def _delete_profile(self) -> None:
        row = self.profile_list.currentRow()
        prof = self._current_profile()
        if prof is None:
            return
        if QMessageBox.question(
            self, "Hapus profil", f"Hapus profil '{prof['name']}' beserta semua itemnya?"
        ) != QMessageBox.Yes:
            return
        self.profiles.pop(row)
        self._reload_profiles(max(0, row - 1))

    def _make_shortcut(self) -> None:
        prof = self._current_profile()
        if prof is None:
            return

        # shortcut memanggil profil berdasarkan nama, jadi profil harus sudah tersimpan
        saved = load_config().get("profiles", [])
        if not any(p.get("name") == prof["name"] for p in saved):
            QMessageBox.information(
                self, "Simpan dulu",
                f"Profil '{prof['name']}' belum tersimpan.\n"
                "Tekan Simpan sebelum membuat shortcut.",
            )
            return

        ok, info = create_profile_shortcut(prof["name"])
        if ok:
            QMessageBox.information(
                self, "Shortcut dibuat",
                f"Shortcut tersimpan di:\n{info}\n\n"
                "Bisa juga di-pin ke taskbar lewat klik kanan pada shortcut-nya.",
            )
        else:
            QMessageBox.warning(self, "Gagal membuat shortcut", info)

    # ---------- aksi item ----------

    def _append_item(self, item: dict) -> None:
        prof = self._current_profile()
        if prof is None:
            QMessageBox.information(self, "Belum ada profil", "Buat profil dulu.")
            return
        prof["items"].append(item)
        self._reload_profiles(self.profile_list.currentRow())
        self._reload_items(len(prof["items"]) - 1)

    def _add_app(self) -> None:
        if self._current_profile() is None:
            QMessageBox.information(self, "Belum ada profil", "Buat profil dulu.")
            return
        dlg = AppPicker(self)
        if dlg.exec() == QDialog.Accepted and dlg.result_item:
            self._append_item(dlg.result_item)

    def _add_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Pilih file")
        if not path:
            return
        path = str(PureWindowsPath(path))       # Qt mengembalikan garis miring depan
        kind = "exe" if path.lower().endswith(".exe") else "file"
        self._append_item({
            "type": kind, "target": path, "args": "", "cwd": "", "name": "",
            "delay": 1.0, "admin": False, "console": False,
        })

    def _add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Pilih folder")
        if not path:
            return
        path = str(PureWindowsPath(path))       # Qt mengembalikan garis miring depan
        self._append_item({
            "type": "file", "target": path, "args": "", "cwd": "", "name": "",
            "delay": 0.5, "admin": False, "console": False,
        })

    def _add_url(self) -> None:
        url, ok = QInputDialog.getText(self, "Tambah URL", "Alamat:", text="https://")
        if not ok or not url.strip():
            return
        self._append_item({
            "type": "url", "target": url.strip(), "args": "", "cwd": "", "name": "",
            "delay": 0.5, "admin": False, "console": False,
        })

    def _move(self, delta: int) -> None:
        prof = self._current_profile()
        row = self.item_list.currentRow()
        if prof is None or not (0 <= row < len(prof["items"])):
            return
        new = row + delta
        if not (0 <= new < len(prof["items"])):
            return
        prof["items"][row], prof["items"][new] = prof["items"][new], prof["items"][row]
        self._reload_items(new)

    def _move_up(self) -> None:
        self._move(-1)

    def _move_down(self) -> None:
        self._move(1)

    def _remove_item(self) -> None:
        prof = self._current_profile()
        row = self.item_list.currentRow()
        if prof is None or not (0 <= row < len(prof["items"])):
            return
        prof["items"].pop(row)
        self._reload_profiles(self.profile_list.currentRow())
        self._reload_items(max(0, row - 1))

    # ---------- uji ----------

    def _test_item(self) -> None:
        item = self._current_item()
        if item is None:
            return
        if not self.tester.start(item):
            return
        self._test_row = self.item_list.currentRow()
        self.btn_test.setEnabled(False)
        self.btn_test.setText("Menguji…")

    def _on_tested(self, status: str, pesan: str) -> None:
        self.btn_test.setEnabled(True)
        self.btn_test.setText("Uji")

        # hasil sudah dicatat verify_launch ke penyimpanan global;
        # di sini hanya menyegarkan tampilan
        prof = self._current_profile()
        row = self._test_row
        if prof is not None and 0 <= row < len(prof["items"]):
            item = prof["items"][row]
            widget_item = self.item_list.item(row)
            if widget_item is not None:
                widget_item.setText(self._item_label(item))
            if row == self.item_list.currentRow():
                self._load_form(item)

        if status == "ok":
            QMessageBox.information(self, "Uji item", f"Berhasil.\n\n{pesan}")
        elif status == "warn":
            QMessageBox.warning(self, "Uji item — tidak pasti", pesan)
        else:
            QMessageBox.critical(self, "Uji item — gagal", f"Gagal dijalankan: {pesan}")

    # ---------- simpan ----------

    def _save(self) -> None:
        empty = [p["name"] for p in self.profiles if not p["items"]]
        if empty:
            if QMessageBox.question(
                self, "Profil kosong",
                "Profil berikut tidak punya item: " + ", ".join(empty) + "\nTetap simpan?"
            ) != QMessageBox.Yes:
                return
        # muat ulang agar pengaturan widget yang berubah di luar tidak tertimpa
        cfg = load_config()
        cfg["profiles"] = self.profiles
        save_config(cfg)
        self.accept()