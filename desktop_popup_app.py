# -*- coding: utf-8 -*-
import os
import sys
import json
import time
import subprocess
import threading
import uuid
from PyQt6.QtCore import Qt, QTimer, QObject, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication, QAction
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QDialog, QVBoxLayout, QHBoxLayout,
    QFormLayout, QLineEdit, QPushButton, QComboBox, QProgressBar, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QFileDialog,
    QSystemTrayIcon, QMenu, QStyle
)
from core.downloader import (
    QUALITIES, DownloadPaused, DownloadCancelled,
    normalize_video_url, inspect_url, download_media
)

DATA_DIR = os.path.join(os.path.expanduser("~"), ".eram_mobile")
STATE_FILE = os.path.join(DATA_DIR, "desktop_tasks.json")
DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "EramDownloadManager")


def fmt_bytes(b):
    if not b or b <= 0:
        return ""
    if b < 1024:
        return f"{int(b)} B"
    if b < 1048576:
        return f"{b / 1024:.1f} KB"
    if b < 1073741824:
        return f"{b / 1048576:.2f} MB"
    return f"{b / 1073741824:.2f} GB"


def fmt_speed(s):
    if not s or s <= 0:
        return ""
    return fmt_bytes(s) + "/s"


class TaskBridge(QObject):
    progressed = pyqtSignal(str, dict)
    paused = pyqtSignal(str)
    cancelled = pyqtSignal(str)
    finished = pyqtSignal(str, str)
    failed = pyqtSignal(str, str)
    inspected = pyqtSignal(str, dict)


class QuickAddDialog(QDialog):
    def __init__(self, parent, url="", quality="best", folder=DOWNLOAD_DIR):
        super().__init__(parent)
        self.setWindowTitle("Eram Download Manager - تحميل سريع")
        self.setMinimumWidth(560)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.url_edit = QLineEdit(url)
        self.url_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.url_edit.setPlaceholderText("الصق أو أدخل رابط الفيديو هنا...")
        form.addRow("رابط الفيديو:", self.url_edit)

        self.quality_box = QComboBox()
        for key, label, _ in QUALITIES:
            self.quality_box.addItem(label, key)
        idx = self.quality_box.findData(quality)
        self.quality_box.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow("الجودة:", self.quality_box)

        row_dir = QHBoxLayout()
        self.folder_edit = QLineEdit(folder)
        self.folder_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        btn_browse = QPushButton("تصفح...")
        btn_browse.clicked.connect(self.choose_dir)
        row_dir.addWidget(self.folder_edit, 1)
        row_dir.addWidget(btn_browse)
        form.addRow("مجلد الحفظ:", row_dir)

        lay.addLayout(form)

        self.info_lbl = QLabel("")
        self.info_lbl.setWordWrap(True)
        self.info_lbl.setStyleSheet("color:#0b3d91; font-weight:bold;")
        lay.addWidget(self.info_lbl)

        self.err_lbl = QLabel("")
        self.err_lbl.setStyleSheet("color:#dc2626;")
        lay.addWidget(self.err_lbl)

        btns = QHBoxLayout()
        btn_paste = QPushButton("لصق من الحافظة")
        btn_paste.clicked.connect(self.paste_from_clipboard)
        btn_start = QPushButton("بدء التحميل")
        btn_start.setDefault(True)
        btn_start.setStyleSheet("background:#1a73e8; color:#fff; font-weight:bold; padding:8px 18px;")
        btn_start.clicked.connect(self.accept_if_valid)
        btn_cancel = QPushButton("إغلاق")
        btn_cancel.clicked.connect(self.reject)

        btns.addWidget(btn_paste)
        btns.addStretch(1)
        btns.addWidget(btn_start)
        btns.addWidget(btn_cancel)
        lay.addLayout(btns)

        if url:
            self.fetch_preview(url)

    def paste_from_clipboard(self):
        txt = (QGuiApplication.clipboard().text() or "").strip()
        if txt:
            self.url_edit.setText(txt)
            self.fetch_preview(txt)

    def choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "اختر مجلد الحفظ", self.folder_edit.text())
        if d:
            self.folder_edit.setText(os.path.normpath(d))

    def fetch_preview(self, raw_url):
        clean = normalize_video_url(raw_url) or raw_url.strip()
        if not clean.startswith(("http://", "https://")):
            return
        self.info_lbl.setText("جاري قراءة معلومات الفيديو...")

        def worker():
            try:
                info = inspect_url(clean)
                title = info.get("title") or clean
                dur = info.get("duration") or 0
                QTimer.singleShot(0, lambda: self.info_lbl.setText(f"العنوان: {title}  |  المدة: {dur} ثانية"))
            except Exception:
                QTimer.singleShot(0, lambda: self.info_lbl.setText(""))

        threading.Thread(target=worker, daemon=True).start()

    def accept_if_valid(self):
        u = self.url_edit.text().strip()
        if not u.startswith(("http://", "https://")):
            self.err_lbl.setText("الرجاء إدخال رابط صحيح يبدأ بـ http:// أو https://")
            return
        self.accept()

    def values(self):
        u = self.url_edit.text().strip()
        clean = normalize_video_url(u) or u
        return clean, self.quality_box.currentData(), (self.folder_edit.text().strip() or DOWNLOAD_DIR)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Eram Download Manager")
        self.resize(1120, 600)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self.tasks = []
        self.controls = {}
        self.folder = DOWNLOAD_DIR
        self.quality = "best"
        self._popup_open = False
        self._last_clip = ""
        self._last_clip_ts = 0.0
        self._quitting = False

        self.bridge = TaskBridge()
        self.bridge.progressed.connect(self.on_progressed)
        self.bridge.paused.connect(self.on_paused)
        self.bridge.cancelled.connect(self.on_cancelled)
        self.bridge.finished.connect(self.on_finished)
        self.bridge.failed.connect(self.on_failed)
        self.bridge.inspected.connect(self.on_inspected)

        self.build_ui()
        self.setup_tray()
        self.load_tasks()

        self.clipboard = QGuiApplication.clipboard()
        self.clipboard.dataChanged.connect(self.on_clipboard_changed)

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)

        top = QHBoxLayout()
        btn_add = QPushButton("+ إضافة رابط")
        btn_add.setStyleSheet("background:#1a73e8; color:#fff; font-weight:bold; padding:7px 14px;")
        btn_add.clicked.connect(lambda: self.open_quick_dialog(""))

        self.btn_pause = QPushButton("إيقاف مؤقت")
        self.btn_pause.clicked.connect(self.pause_selected)

        self.btn_resume = QPushButton("استئناف")
        self.btn_resume.clicked.connect(self.resume_selected)

        self.btn_stop = QPushButton("إيقاف")
        self.btn_stop.clicked.connect(self.stop_selected)

        self.btn_open_file = QPushButton("فتح الملف")
        self.btn_open_file.clicked.connect(self.open_selected_file)

        self.btn_open_dir = QPushButton("فتح المجلد")
        self.btn_open_dir.clicked.connect(self.open_selected_folder)

        self.btn_delete = QPushButton("حذف")
        self.btn_delete.clicked.connect(self.delete_selected)

        btn_clear = QPushButton("تنظيف المكتمل")
        btn_clear.clicked.connect(self.clear_completed)

        for b in (
            btn_add, self.btn_pause, self.btn_resume, self.btn_stop,
            self.btn_open_file, self.btn_open_dir, self.btn_delete, btn_clear
        ):
            top.addWidget(b)
        top.addStretch(1)
        lay.addLayout(top)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
            "العنوان / الرابط", "الجودة", "الحجم", "التقدم", "السرعة", "الحالة / المسار"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.table.doubleClicked.connect(self.open_selected_file)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 150)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table)

        bottom = QHBoxLayout()
        self.status_lbl = QLabel("جاهز  انسخ أي رابط فيديو لتنبثق نافذة التحميل فورا")
        self.status_lbl.setStyleSheet("color:#475569; font-weight:bold;")
        bottom.addWidget(self.status_lbl)
        bottom.addStretch(1)
        lay.addLayout(bottom)

        self.update_buttons()

    def setup_tray(self):
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown)
        self.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("Eram Download Manager")

        menu = QMenu()
        act_show = QAction("إظهار البرنامج", self)
        act_show.triggered.connect(self.show_window)
        act_add = QAction("إضافة رابط سريع", self)
        act_add.triggered.connect(lambda: self.open_quick_dialog(""))
        act_quit = QAction("خروج نهائي", self)
        act_quit.triggered.connect(self.quit_app)

        menu.addAction(act_show)
        menu.addAction(act_add)
        menu.addSeparator()
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda r: self.show_window() if r == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self.tray.show()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self._quitting = True
        for ctrl in self.controls.values():
            ctrl["cancel"].set()
        self.save_tasks()
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event):
        if self._quitting:
            event.accept()
            return
        event.ignore()
        self.hide()
        self.tray.showMessage(
            "Eram Download Manager",
            "البرنامج يعمل في الخلفية  انسخ أي رابط فيديو لتظهر نافذة التحميل تلقائيا.",
            QSystemTrayIcon.MessageIcon.Information,
            2500,
        )

    def _selected_task(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.tasks):
            return row, self.tasks[row]
        return -1, None

    def update_buttons(self):
        _, t = self._selected_task()
        if not t:
            for b in (
                self.btn_pause, self.btn_resume, self.btn_stop,
                self.btn_open_file, self.btn_open_dir, self.btn_delete
            ):
                b.setEnabled(False)
            return
        st = t.get("state", "")
        self.btn_pause.setEnabled(st == "downloading")
        self.btn_resume.setEnabled(st in ("paused", "stopped", "error"))
        self.btn_stop.setEnabled(st in ("downloading", "paused"))
        self.btn_open_file.setEnabled(st == "done" and bool(t.get("path")) and os.path.exists(t["path"]))
        self.btn_open_dir.setEnabled(True)
        self.btn_delete.setEnabled(st != "downloading")

    def on_clipboard_changed(self):
        if self._popup_open:
            return
        txt = (self.clipboard.text() or "").strip()
        if not txt or len(txt) > 500 or "\n" in txt:
            return
        norm = normalize_video_url(txt)
        if not norm:
            return
        now = time.time()
        if norm == self._last_clip and (now - self._last_clip_ts) < 15:
            return
        self._last_clip = norm
        self._last_clip_ts = now
        QTimer.singleShot(120, lambda u=norm: self.open_quick_dialog(u))

    def open_quick_dialog(self, preset_url=""):
        if self._popup_open:
            return
        self._popup_open = True
        try:
            dlg = QuickAddDialog(self, preset_url, self.quality, self.folder)
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            if dlg.exec():
                url, qual, folder = dlg.values()
                self.quality = qual
                self.folder = folder
                self.start_download_task(url, qual, folder)
        finally:
            self._popup_open = False

    def start_download_task(self, url, quality, folder):
        task_id = uuid.uuid4().hex[:8]
        row = 0
        self.table.insertRow(row)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)

        self.table.setItem(row, 0, QTableWidgetItem(url))
        self.table.setItem(row, 1, QTableWidgetItem(quality))
        self.table.setItem(row, 2, QTableWidgetItem(""))
        self.table.setCellWidget(row, 3, bar)
        self.table.setItem(row, 4, QTableWidgetItem(""))
        self.table.setItem(row, 5, QTableWidgetItem("جاري التحميل..."))

        rec = {
            "id": task_id,
            "url": url,
            "title": url,
            "quality": quality,
            "folder": folder,
            "size_text": "",
            "pct": 0,
            "state": "downloading",
            "status": "جاري التحميل...",
            "path": "",
        }
        self.tasks.insert(0, rec)
        self.table.selectRow(0)
        self.save_tasks()
        self.update_buttons()
        self._launch_worker(rec)

    def _launch_worker(self, rec):
        task_id = rec["id"]
        pause_ev = threading.Event()
        cancel_ev = threading.Event()
        self.controls[task_id] = {"pause": pause_ev, "cancel": cancel_ev}

        def inspect_worker():
            try:
                info = inspect_url(rec["url"])
                if info.get("title"):
                    self.bridge.inspected.emit(task_id, {"title": info["title"]})
            except Exception:
                pass

        def dl_worker():
            def on_prog(p):
                self.bridge.progressed.emit(task_id, p)

            try:
                out_path = download_media(
                    rec["url"],
                    rec.get("folder") or DOWNLOAD_DIR,
                    quality=rec.get("quality") or "best",
                    on_progress=on_prog,
                    pause_event=pause_ev,
                    cancel_event=cancel_ev,
                )
                self.bridge.finished.emit(task_id, out_path)
            except DownloadPaused:
                self.bridge.paused.emit(task_id)
            except DownloadCancelled:
                self.bridge.cancelled.emit(task_id)
            except Exception as e:
                self.bridge.failed.emit(task_id, str(e)[:200])

        threading.Thread(target=inspect_worker, daemon=True).start()
        threading.Thread(target=dl_worker, daemon=True).start()

    def pause_selected(self):
        _, t = self._selected_task()
        if not t or t.get("state") != "downloading":
            return
        ctrl = self.controls.get(t["id"])
        if ctrl:
            ctrl["pause"].set()

    def stop_selected(self):
        _, t = self._selected_task()
        if not t:
            return
        ctrl = self.controls.get(t["id"])
        if ctrl:
            ctrl["cancel"].set()
        if t.get("state") == "paused":
            self.on_cancelled(t["id"])

    def resume_selected(self):
        row, t = self._selected_task()
        if not t or t.get("state") not in ("paused", "stopped", "error"):
            return
        t["state"] = "downloading"
        t["status"] = "جاري الاستئناف..."
        st = self.table.item(row, 5)
        if st:
            st.setText(t["status"])
        self.save_tasks()
        self.update_buttons()
        self._launch_worker(t)

    def open_selected_file(self):
        _, t = self._selected_task()
        if not t:
            return
        p = t.get("path") or ""
        if p and os.path.exists(p):
            os.startfile(p)
        else:
            self.open_selected_folder()

    def open_selected_folder(self):
        _, t = self._selected_task()
        folder = (t.get("folder") if t else None) or self.folder
        os.makedirs(folder, exist_ok=True)
        p = t.get("path") if t else ""
        if p and os.path.exists(p):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
        else:
            os.startfile(folder)

    def delete_selected(self):
        row, t = self._selected_task()
        if not t or t.get("state") == "downloading":
            return
        self.controls.pop(t["id"], None)
        self.tasks.pop(row)
        self.table.removeRow(row)
        self.save_tasks()
        self.update_buttons()

    def clear_completed(self):
        for i in range(len(self.tasks) - 1, -1, -1):
            if self.tasks[i].get("state") in ("done", "stopped", "error"):
                tid = self.tasks[i]["id"]
                self.controls.pop(tid, None)
                self.tasks.pop(i)
                self.table.removeRow(i)
        self.save_tasks()
        self.update_buttons()

    def _find_row_by_id(self, task_id):
        for idx, t in enumerate(self.tasks):
            if t["id"] == task_id:
                return idx, t
        return -1, None

    def on_inspected(self, task_id, data):
        idx, t = self._find_row_by_id(task_id)
        if idx >= 0 and data.get("title"):
            t["title"] = data["title"]
            it = self.table.item(idx, 0)
            if it:
                it.setText(t["title"])
            self.save_tasks()

    def on_progressed(self, task_id, p):
        idx, t = self._find_row_by_id(task_id)
        if idx < 0:
            return
        pct = int(p.get("pct", t["pct"]))
        t["pct"] = pct
        got = p.get("downloaded", 0)
        tot = p.get("total", 0)
        spd = p.get("speed", 0)
        if tot > 0:
            t["size_text"] = f"{fmt_bytes(got)} / {fmt_bytes(tot)}"
        elif got > 0:
            t["size_text"] = fmt_bytes(got)

        t["status"] = "جاري دمج الصوت والفيديو..." if p.get("status") == "processing" else "جاري التحميل..."

        sz_item = self.table.item(idx, 2)
        if sz_item:
            sz_item.setText(t["size_text"])
        bar = self.table.cellWidget(idx, 3)
        if isinstance(bar, QProgressBar):
            bar.setValue(pct)
        sp_item = self.table.item(idx, 4)
        if sp_item:
            sp_item.setText(fmt_speed(spd))
        st = self.table.item(idx, 5)
        if st:
            st.setText(t["status"])

    def on_paused(self, task_id):
        idx, t = self._find_row_by_id(task_id)
        if idx < 0:
            return
        t["state"] = "paused"
        t["status"] = "متوقف مؤقتا"
        sp_item = self.table.item(idx, 4)
        if sp_item:
            sp_item.setText("")
        st = self.table.item(idx, 5)
        if st:
            st.setText(t["status"])
        self.save_tasks()
        self.update_buttons()

    def on_cancelled(self, task_id):
        idx, t = self._find_row_by_id(task_id)
        if idx < 0:
            return
        t["state"] = "stopped"
        t["status"] = "تم الإيقاف"
        sp_item = self.table.item(idx, 4)
        if sp_item:
            sp_item.setText("")
        st = self.table.item(idx, 5)
        if st:
            st.setText(t["status"])
        self.save_tasks()
        self.update_buttons()

    def on_finished(self, task_id, out_path):
        idx, t = self._find_row_by_id(task_id)
        if idx < 0:
            return
        t["state"] = "done"
        t["pct"] = 100
        t["status"] = f"مكتمل: {out_path}"
        t["path"] = out_path
        bar = self.table.cellWidget(idx, 3)
        if isinstance(bar, QProgressBar):
            bar.setValue(100)
        sp_item = self.table.item(idx, 4)
        if sp_item:
            sp_item.setText("")
        st = self.table.item(idx, 5)
        if st:
            st.setText(t["status"])
        self.save_tasks()
        self.update_buttons()

    def on_failed(self, task_id, err_msg):
        idx, t = self._find_row_by_id(task_id)
        if idx < 0:
            return
        t["state"] = "error"
        t["status"] = f"فشل: {err_msg}"
        sp_item = self.table.item(idx, 4)
        if sp_item:
            sp_item.setText("")
        st = self.table.item(idx, 5)
        if st:
            st.setText(t["status"])
        self.save_tasks()
        self.update_buttons()

    def save_tasks(self):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.tasks, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def load_tasks(self):
        try:
            if not os.path.exists(STATE_FILE):
                return
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                items = json.load(f)
            for t in reversed(items):
                if t.get("state") == "downloading":
                    t["state"] = "paused"
                    t["status"] = "متوقف مؤقتا"
                row = 0
                self.table.insertRow(row)
                bar = QProgressBar()
                bar.setRange(0, 100)
                bar.setValue(int(t.get("pct", 0)))
                self.table.setItem(row, 0, QTableWidgetItem(t.get("title") or t.get("url") or ""))
                self.table.setItem(row, 1, QTableWidgetItem(t.get("quality") or "best"))
                self.table.setItem(row, 2, QTableWidgetItem(t.get("size_text") or ""))
                self.table.setCellWidget(row, 3, bar)
                self.table.setItem(row, 4, QTableWidgetItem(""))
                self.table.setItem(row, 5, QTableWidgetItem(t.get("status") or ""))
                self.tasks.insert(0, t)
        except Exception:
            pass


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
