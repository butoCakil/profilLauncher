from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from core import secrets


class SecretsEditor(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editor Laci")
        self.resize(820, 540)

        data = secrets.load()
        # salinan kerja: perubahan baru masuk ke disk saat Simpan ditekan
        self.drawers = [
            {"name": d.get("name", "?"),
             "items": [dict(i) for i in d.get("items", [])]}
            for d in data.get("drawers", [])
        ]
        self._loading = False

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_drawer_panel())
        split.addWidget(self._build_item_panel())
        split.setSizes([230, 590])

        lay = QVBoxLayout(self)

        catatan = QLabel(
            "Nilai dienkripsi dengan DPAPI Windows — terikat akun ini di komputer ini. "
            "Berkasnya tidak bisa dibaca dari akun atau komputer lain."
        )
        catatan.setWordWrap(True)
        lay.addWidget(catatan)

        lay.addWidget(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._reload_drawers()

    # ---------- panel kiri ----------

    def _build_drawer_panel(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)

        lay.addWidget(QLabel("Laci"))
        self.drawer_list = QListWidget()
        self.drawer_list.currentRowChanged.connect(lambda _: self._reload_items())
        lay.addWidget(self.drawer_list, 1)

        row = QHBoxLayout()
        for teks, slot in (("Tambah", self._add_drawer),
                           ("Ubah nama", self._rename_drawer),
                           ("Hapus", self._delete_drawer)):
            btn = QPushButton(teks)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        lay.addLayout(row)
        return box

    # ---------- panel kanan ----------

    def _build_item_panel(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)

        lay.addWidget(QLabel("Isi laci"))
        self.item_list = QListWidget()
        self.item_list.currentRowChanged.connect(lambda _: self._load_form())
        lay.addWidget(self.item_list, 1)

        row = QHBoxLayout()
        for teks, slot in (("Tambah", self._add_item),
                           ("↑", lambda: self._move(-1)),
                           ("↓", lambda: self._move(1)),
                           ("Hapus", self._delete_item)):
            btn = QPushButton(teks)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        lay.addLayout(row)

        group = QGroupBox("Entri")
        form = QFormLayout(group)

        self.f_title = QLineEdit()
        self.f_title.textChanged.connect(self._title_changed)
        form.addRow("Judul", self.f_title)

        nilai_row = QHBoxLayout()
        self.f_value = QLineEdit()
        self.f_value.setEchoMode(QLineEdit.Password)
        # textEdited, bukan textChanged: hanya ketikan pengguna yang menandai perubahan
        self.f_value.textEdited.connect(self._value_edited)
        nilai_row.addWidget(self.f_value, 1)

        self.btn_reveal = QPushButton("Lihat")
        self.btn_reveal.setCheckable(True)
        self.btn_reveal.toggled.connect(self._toggle_reveal)
        nilai_row.addWidget(self.btn_reveal)
        form.addRow("Nilai", nilai_row)

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        form.addRow("", self.hint)

        lay.addWidget(group)
        return box

    # ---------- data ----------

    def buka_di(self, nama_laci: str, tambah: bool = False) -> None:
        """Pilih laci sesuai yang sedang dibuka di panel, lalu boleh langsung
        menambah entri di sana — bukan di laci pertama."""
        for i, d in enumerate(self.drawers):
            if d.get("name") == nama_laci:
                self.drawer_list.setCurrentRow(i)
                break
        if tambah:
            # ditunda sampai dialog tampil, agar kotak isian muncul di atasnya
            QTimer.singleShot(0, self._add_item if self.drawers else self._add_drawer)

    def _drawer(self) -> dict | None:
        r = self.drawer_list.currentRow()
        return self.drawers[r] if 0 <= r < len(self.drawers) else None

    def _item(self) -> dict | None:
        d = self._drawer()
        r = self.item_list.currentRow()
        if d is None or not (0 <= r < len(d["items"])):
            return None
        return d["items"][r]

    def _reload_drawers(self, pilih: int = 0) -> None:
        self.drawer_list.clear()
        for d in self.drawers:
            self.drawer_list.addItem(f"{d['name']}  ({len(d['items'])})")
        if self.drawers:
            self.drawer_list.setCurrentRow(min(pilih, len(self.drawers) - 1))
        else:
            self._reload_items()

    def _reload_items(self, pilih: int = 0) -> None:
        self.item_list.clear()
        d = self._drawer()
        if d is None:
            self._load_form()
            return
        for it in d["items"]:
            self.item_list.addItem(it.get("title") or "(tanpa judul)")
        if d["items"]:
            self.item_list.setCurrentRow(min(pilih, len(d["items"]) - 1))
        else:
            self._load_form()

    def _load_form(self) -> None:
        self._loading = True
        self.btn_reveal.setChecked(False)
        item = self._item()
        aktif = item is not None

        for w in (self.f_title, self.f_value, self.btn_reveal):
            w.setEnabled(aktif)

        if item is None:
            self.f_title.clear()
            self.f_value.clear()
            self.hint.setText("")
            self._loading = False
            return

        self.f_title.setText(item.get("title", ""))

        if "_plain" in item:
            # suntingan yang belum disimpan menang atas nilai di disk
            self.f_value.setText(item["_plain"])
            self.hint.setText("• belum disimpan")
        else:
            ok, hasil = secrets.reveal(item)
            if ok:
                self.f_value.setText(hasil)
                self.hint.setText("")
            else:
                self.f_value.clear()
                self.hint.setText(
                    f"⚠ {hasil}\n\n"
                    "Entri ini kemungkinan dibuat di akun Windows atau komputer lain."
                )
        self._loading = False

    def _title_changed(self, teks: str) -> None:
        if self._loading:
            return
        item = self._item()
        if item is None:
            return
        item["title"] = teks
        r = self.item_list.currentRow()
        self.item_list.item(r).setText(teks or "(tanpa judul)")

    def _value_edited(self, teks: str) -> None:
        if self._loading:
            return
        item = self._item()
        if item is None:
            return
        # disimpan per-entri, bukan di satu variabel: beberapa entri boleh
        # diubah sebelum Simpan ditekan tanpa saling menimpa
        item["_plain"] = teks
        self.hint.setText("• belum disimpan")

    def _toggle_reveal(self, tampil: bool) -> None:
        self.f_value.setEchoMode(QLineEdit.Normal if tampil else QLineEdit.Password)
        self.btn_reveal.setText("Sembunyikan" if tampil else "Lihat")

    # ---------- aksi laci ----------

    def _add_drawer(self) -> None:
        nama, ok = QInputDialog.getText(self, "Laci baru", "Nama laci:")
        if not ok or not nama.strip():
            return
        self.drawers.append({"name": nama.strip(), "items": []})
        self._reload_drawers(len(self.drawers) - 1)

    def _rename_drawer(self) -> None:
        d = self._drawer()
        if d is None:
            return
        nama, ok = QInputDialog.getText(self, "Ubah nama", "Nama laci:", text=d["name"])
        if not ok or not nama.strip():
            return
        d["name"] = nama.strip()
        self._reload_drawers(self.drawer_list.currentRow())

    def _delete_drawer(self) -> None:
        d = self._drawer()
        r = self.drawer_list.currentRow()
        if d is None:
            return
        if QMessageBox.question(
            self, "Hapus laci",
            f"Hapus laci '{d['name']}' beserta {len(d['items'])} entrinya?"
        ) != QMessageBox.Yes:
            return
        self.drawers.pop(r)
        self._reload_drawers(max(0, r - 1))

    # ---------- aksi entri ----------

    def _add_item(self) -> None:
        d = self._drawer()
        if d is None:
            QMessageBox.information(self, "Belum ada laci", "Buat laci dulu.")
            return
        d["items"].append({"title": "Entri baru", "value": "", "_plain": ""})
        self._reload_drawers(self.drawer_list.currentRow())
        self._reload_items(len(d["items"]) - 1)
        self.f_title.setFocus()
        self.f_title.selectAll()

    def _delete_item(self) -> None:
        d = self._drawer()
        r = self.item_list.currentRow()
        if d is None or not (0 <= r < len(d["items"])):
            return
        d["items"].pop(r)
        self._reload_drawers(self.drawer_list.currentRow())
        self._reload_items(max(0, r - 1))

    def _move(self, delta: int) -> None:
        d = self._drawer()
        r = self.item_list.currentRow()
        if d is None or not (0 <= r < len(d["items"])):
            return
        baru = r + delta
        if not (0 <= baru < len(d["items"])):
            return
        d["items"][r], d["items"][baru] = d["items"][baru], d["items"][r]
        self._reload_items(baru)

    # ---------- simpan ----------

    def _save(self) -> None:
        # enkripsi hanya entri yang nilainya diubah; yang lain dibiarkan apa adanya
        try:
            for d in self.drawers:
                for it in d["items"]:
                    if "_plain" in it:
                        it["value"] = secrets.encrypt(it["_plain"])
        except OSError as e:
            QMessageBox.critical(self, "Gagal enkripsi", str(e))
            return

        # susun ulang hanya dari field yang memang disimpan, supaya nilai asli
        # di "_plain" tidak pernah ikut tertulis ke disk
        bersih = {
            "drawers": [
                {
                    "name": d["name"],
                    "items": [
                        {
                            "title": it.get("title", ""),
                            "value": it.get("value", ""),
                            # hitungan pemakaian ikut dibawa, jangan sampai ter-reset
                            "uses": int(it.get("uses", 0)),
                        }
                        for it in d["items"]
                    ],
                }
                for d in self.drawers
            ]
        }

        # pengaturan kunci bukan milik editor ini — bawa kembali apa adanya,
        # kalau tidak PIN akan terhapus diam-diam setiap kali menyimpan
        lama = secrets.load()
        if "lock" in lama:
            bersih["lock"] = lama["lock"]

        try:
            secrets.save(bersih)
        except OSError as e:
            QMessageBox.critical(self, "Gagal menyimpan", str(e))
            return

        self.accept()
