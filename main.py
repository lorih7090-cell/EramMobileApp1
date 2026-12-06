# -*- coding: utf-8 -*-
import os
import threading
from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.progressbar import ProgressBar
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from core.downloader import QUALITIES, normalize_video_url, inspect_url, download_media


class EramMobileLayout(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=14, spacing=10, **kwargs)
        self.quality_map = {label: key for key, label, _ in QUALITIES}
        labels = [label for _, label, _ in QUALITIES]

        self.add_widget(Label(
            text="Eram Download Manager",
            size_hint_y=None, height=40, bold=True
        ))

        self.url_input = TextInput(
            hint_text="الصق رابط الفيديو هنا...",
            multiline=False, size_hint_y=None, height=44
        )
        self.add_widget(self.url_input)

        row_btns = BoxLayout(size_hint_y=None, height=42, spacing=8)
        btn_paste = Button(text="لصق الرابط")
        btn_paste.bind(on_press=self.paste_link)
        btn_inspect = Button(text="فحص")
        btn_inspect.bind(on_press=self.inspect_link)
        row_btns.add_widget(btn_paste)
        row_btns.add_widget(btn_inspect)
        self.add_widget(row_btns)

        self.spinner = Spinner(
            text=labels[0], values=labels,
            size_hint_y=None, height=42
        )
        self.add_widget(self.spinner)

        btn_dl = Button(
            text="بدء التحميل", size_hint_y=None, height=48, bold=True
        )
        btn_dl.bind(on_press=self.start_dl)
        self.add_widget(btn_dl)

        self.info_lbl = Label(text="", size_hint_y=None, height=46)
        self.add_widget(self.info_lbl)

        self.bar = ProgressBar(max=100, value=0, size_hint_y=None, height=24)
        self.add_widget(self.bar)

        self.status_lbl = Label(text="جاهز للتحميل", size_hint_y=None, height=36)
        self.add_widget(self.status_lbl)

        self.add_widget(Label(text=""))

    def get_out_dir(self):
        shared = "/sdcard/Download/EramDownloadManager"
        if os.path.exists("/sdcard/Download"):
            return shared
        return os.path.join(os.path.expanduser("~"), "Downloads", "EramDownloadManager")

    def paste_link(self, *_):
        txt = (Clipboard.paste() or "").strip()
        if txt:
            self.url_input.text = txt

    def inspect_link(self, *_):
        raw = self.url_input.text.strip()
        if not raw:
            self.status_lbl.text = "أدخل رابطا أولا"
            return
        self.status_lbl.text = "جاري فحص الرابط..."

        def worker():
            try:
                info = inspect_url(raw)
                title = info.get("title") or raw
                dur = info.get("duration") or 0
                Clock.schedule_once(lambda *_: self._set_info(f"{title} ({dur}s)", "تم الفحص"))
            except Exception as e:
                Clock.schedule_once(lambda *_: self._set_info("", f"فشل الفحص: {str(e)[:90]}"))

        threading.Thread(target=worker, daemon=True).start()

    def _set_info(self, info_txt, st_txt):
        self.info_lbl.text = info_txt
        self.status_lbl.text = st_txt

    def start_dl(self, *_):
        raw = self.url_input.text.strip()
        clean = normalize_video_url(raw) or raw
        if not clean.startswith(("http://", "https://")):
            self.status_lbl.text = "رابط غير صالح"
            return
        q_key = self.quality_map.get(self.spinner.text, "best")
        out_dir = self.get_out_dir()
        self.bar.value = 0
        self.status_lbl.text = "جاري التحميل..."

        def on_prog(p):
            pct = int(p.get("pct", 0))
            Clock.schedule_once(lambda *_, v=pct: setattr(self.bar, "value", v))

        def worker():
            try:
                path = download_media(clean, out_dir, quality=q_key, on_progress=on_prog)
                Clock.schedule_once(lambda *_: self._done(path))
            except Exception as e:
                Clock.schedule_once(lambda *_: self._fail(str(e)[:110]))

        threading.Thread(target=worker, daemon=True).start()

    def _done(self, path):
        self.bar.value = 100
        self.status_lbl.text = f"اكتمل: {os.path.basename(path)}"

    def _fail(self, err):
        self.status_lbl.text = f"خطأ: {err}"


class EramDownloadApp(App):
    def build(self):
        self.title = "Eram Download Manager"
        return EramMobileLayout()


if __name__ == "__main__":
    EramDownloadApp().run()

