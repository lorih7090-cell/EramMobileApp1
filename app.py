# -*- coding: utf-8 -*-
import os
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from core.downloader import QUALITIES, inspect_url, download_media

HOST = "127.0.0.1"
PORT = 8765
DATA_DIR = os.path.join(os.path.expanduser("~"), ".eram_mobile")
STATE_FILE = os.path.join(DATA_DIR, "tasks_mobile.json")
DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "EramMobile")

TASKS = {}
LOCK = threading.Lock()

STATUS_AR = {
    "queued": "في الانتظار",
    "downloading": "جاري التحميل",
    "processing": "جاري المعالجة",
    "done": "مكتمل",
    "error": "فشل التحميل",
}


def load_tasks():
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                items = json.load(f)
            for item in items:
                if item.get("status") in ("queued", "downloading", "processing"):
                    item["status"] = "error"
                    item["status_label"] = STATUS_AR["error"]
                    item["error"] = "توقف بسبب إغلاق التطبيق"
                TASKS[item["id"]] = item
    except Exception:
        pass


def save_tasks():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with LOCK:
            data = list(TASKS.values())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


HTML_PAGE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Eram Download Manager - Mobile</title>
<style>
  * { box-sizing: border-box; font-family: Tahoma, Arial, sans-serif; }
  body { margin: 0; background: #f1f5f9; color: #0f172a; }
  header {
    background: linear-gradient(135deg, #0b3d91, #0284c7);
    color: #fff; padding: 18px 16px; text-align: center;
  }
  header h1 { margin: 0; font-size: 20px; }
  header p { margin: 4px 0 0; font-size: 12px; opacity: 0.92; }
  .wrap { max-width: 720px; margin: 16px auto; padding: 0 12px 48px; }
  .card {
    background: #fff; border-radius: 12px; padding: 16px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06); margin-bottom: 14px;
  }
  label { display: block; font-size: 13px; font-weight: bold; margin-bottom: 6px; }
  input, select {
    width: 100%; padding: 11px 12px; border: 1px solid #cbd5e1;
    border-radius: 8px; font-size: 14px; margin-bottom: 12px; background: #fff;
  }
  input[type="url"] { direction: ltr; text-align: left; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; }
  button {
    border: none; border-radius: 8px; padding: 11px 15px;
    font-size: 14px; font-weight: bold; cursor: pointer;
  }
  .btn-primary { background: #1a73e8; color: #fff; flex: 1; min-width: 140px; }
  .btn-secondary { background: #e2e8f0; color: #0f172a; }
  .btn-small { padding: 6px 10px; font-size: 12px; background: #e2e8f0; color: #0f172a; }
  .tabs { display: flex; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
  .tab { background: #e2e8f0; color: #334155; padding: 7px 12px; border-radius: 8px; font-size: 13px; font-weight: bold; }
  .tab.active { background: #0b3d91; color: #fff; }
  .preview {
    display: none; border-top: 1px solid #e2e8f0; padding-top: 12px; margin-top: 10px;
  }
  .preview img { width: 100%; max-height: 230px; object-fit: cover; border-radius: 8px; margin-bottom: 8px; }
  .task {
    border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; margin-top: 10px; background: #f8fafc;
  }
  .task-title { font-weight: bold; font-size: 14px; margin-bottom: 6px; word-break: break-word; }
  .bar-bg { width: 100%; height: 10px; background: #e2e8f0; border-radius: 99px; overflow: hidden; }
  .bar-fill { height: 100%; width: 0%; background: #1a73e8; transition: width 0.25s; }
  .meta { font-size: 12px; color: #475569; margin-top: 6px; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .err { color: #dc2626; font-size: 12px; margin-top: 6px; word-break: break-word; }
  .ok { color: #15803d; font-size: 12px; margin-top: 6px; word-break: break-word; }
</style>
</head>
<body>
<header>
  <h1>Eram Download Manager</h1>
  <p>تطبيق تحميل الفيديوهات للموبايل  شركة إرم للبرمجة</p>
</header>
<div class="wrap">
  <div class="card">
    <label for="url">رابط الفيديو</label>
    <input id="url" type="url" placeholder="https://www.youtube.com/watch?v=..." />

    <label for="quality">الجودة المطلوبة</label>
    <select id="quality">
      <option value="best">أفضل جودة متاحة</option>
      <option value="1080">Full HD (1080p)</option>
      <option value="720">720p</option>
      <option value="480">480p</option>
      <option value="audio">صوت فقط (MP3)</option>
    </select>

    <div class="row">
      <button class="btn-secondary" type="button" onclick="pasteUrl()">لصق رابط</button>
      <button class="btn-secondary" type="button" onclick="inspectLink()">فحص الرابط</button>
      <button class="btn-primary" type="button" onclick="startDownload()">بدء التحميل</button>
    </div>

    <div id="preview" class="preview">
      <img id="thumb" src="" alt="" />
      <div id="vtitle" style="font-weight:bold;"></div>
      <div id="vmeta" style="font-size:12px;color:#475569;margin-top:4px;"></div>
    </div>
    <div id="msg"></div>
  </div>

  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
      <label style="margin:0;">سجل التحميلات</label>
      <button class="btn-small" type="button" onclick="clearFinished()">تنظيف المكتمل/الفاشل</button>
    </div>
    <div class="tabs">
      <button class="tab active" id="tab-all" type="button" onclick="setFilter('all')">الكل</button>
      <button class="tab" id="tab-active" type="button" onclick="setFilter('active')">قيد التحميل</button>
      <button class="tab" id="tab-done" type="button" onclick="setFilter('done')">مكتمل</button>
    </div>
    <div id="tasks"><div style="font-size:13px;color:#64748b;">لا توجد تحميلات بعد.</div></div>
  </div>
</div>

<script>
let currentFilter = "all";

function setFilter(f) {
  currentFilter = f;
  ["all", "active", "done"].forEach(k => {
    document.getElementById("tab-" + k).classList.toggle("active", k === f);
  });
  pollTasks();
}

function setMsg(text, isErr) {
  const el = document.getElementById("msg");
  el.className = isErr ? "err" : "ok";
  el.textContent = text;
}

async function pasteUrl() {
  try {
    const txt = await navigator.clipboard.readText();
    if (txt) {
      document.getElementById("url").value = txt.trim();
      setMsg("تم لصق الرابط من الحافظة.", false);
    }
  } catch (e) {
    setMsg("الصق الرابط يدويا في الحقل.", true);
  }
}

async function inspectLink() {
  const url = document.getElementById("url").value.trim();
  if (!url) return setMsg("الرجاء إدخال رابط أولا.", true);
  setMsg("جاري فحص الرابط...", false);
  try {
    const res = await fetch("/api/inspect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });
    const data = await res.json();
    if (!res.ok) return setMsg(data.error || "تعذر فحص الرابط", true);
    document.getElementById("preview").style.display = "block";
    document.getElementById("vtitle").textContent = data.title || "بدون عنوان";
    document.getElementById("vmeta").textContent = "المدة: " + (data.duration || 0) + " ثانية";
    const img = document.getElementById("thumb");
    if (data.thumbnail) { img.src = data.thumbnail; img.style.display = "block"; }
    else { img.style.display = "none"; }
    setMsg("تم فحص الرابط بنجاح.", false);
  } catch (e) {
    setMsg("خطأ في الاتصال بالخادم.", true);
  }
}

async function startDownload() {
  const url = document.getElementById("url").value.trim();
  const quality = document.getElementById("quality").value;
  if (!url) return setMsg("الرجاء إدخال رابط أولا.", true);
  setMsg("تمت إضافة التحميل إلى القائمة...", false);
  try {
    const res = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, quality })
    });
    const data = await res.json();
    if (!res.ok) return setMsg(data.error || "تعذر بدء التحميل", true);
    pollTasks();
  } catch (e) {
    setMsg("خطأ في إرسال طلب التحميل.", true);
  }
}

async function clearFinished() {
  try {
    await fetch("/api/clear_finished", { method: "POST" });
    pollTasks();
  } catch (e) {}
}

function fmtBytes(b) {
  if (!b || b <= 0) return "";
  if (b < 1048576) return (b / 1024).toFixed(1) + " KB";
  return (b / 1048576).toFixed(2) + " MB";
}

async function pollTasks() {
  try {
    const res = await fetch("/api/tasks");
    let list = await res.json();
    if (currentFilter === "active") {
      list = list.filter(t => t.status === "queued" || t.status === "downloading" || t.status === "processing");
    } else if (currentFilter === "done") {
      list = list.filter(t => t.status === "done");
    }
    const box = document.getElementById("tasks");
    if (!list.length) {
      box.innerHTML = '<div style="font-size:13px;color:#64748b;">لا توجد تحميلات في هذا القسم.</div>';
      return;
    }
    box.innerHTML = list.map(t => `
      <div class="task">
        <div class="task-title">${t.title || t.url}</div>
        <div class="bar-bg"><div class="bar-fill" style="width:${t.pct || 0}%;"></div></div>
        <div class="meta">
          <span>${t.status_label}</span>
          <span>${t.pct || 0}%  |  ${fmtBytes(t.downloaded)} / ${fmtBytes(t.total)}</span>
        </div>
        ${t.error ? `<div class="err">${t.error}</div>` : ""}
        ${t.path ? `<div class="ok">حفظ في: ${t.path}</div>` : ""}
      </div>
    `).join("");
  } catch (e) {}
}

setInterval(pollTasks, 1000);
pollTasks();
</script>
</body>
</html>
"""


def run_task(task_id, url, quality):
    def on_prog(info):
        with LOCK:
            t = TASKS.get(task_id)
            if not t:
                return
            t["status"] = info.get("status", "downloading")
            t["status_label"] = STATUS_AR.get(t["status"], t["status"])
            if "pct" in info:
                t["pct"] = info["pct"]
            if "downloaded" in info:
                t["downloaded"] = info["downloaded"]
            if "total" in info:
                t["total"] = info["total"]

    try:
        info = inspect_url(url)
        with LOCK:
            if task_id in TASKS and info.get("title"):
                TASKS[task_id]["title"] = info["title"]
        path = download_media(url, DOWNLOAD_DIR, quality=quality, on_progress=on_prog)
        with LOCK:
            t = TASKS[task_id]
            t["status"] = "done"
            t["status_label"] = STATUS_AR["done"]
            t["pct"] = 100
            t["path"] = path
        save_tasks()
    except Exception as e:
        with LOCK:
            t = TASKS[task_id]
            t["status"] = "error"
            t["status_label"] = STATUS_AR["error"]
            t["error"] = str(e)[:220]
        save_tasks()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, code, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self):
        n = int(self.headers.get("Content-Length", "0"))
        return json.loads((self.rfile.read(n) or b"{}").decode("utf-8"))

    def do_GET(self):
        if self.path == "/api/tasks":
            with LOCK:
                items = list(TASKS.values())
            self._json(200, items)
            return
        raw = HTML_PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path == "/api/clear_finished":
            with LOCK:
                keep = {k: v for k, v in TASKS.items() if v.get("status") in ("queued", "downloading", "processing")}
                TASKS.clear()
                TASKS.update(keep)
            save_tasks()
            self._json(200, {"ok": True})
            return

        try:
            data = self._read_body()
        except Exception:
            self._json(400, {"error": "بيانات غير صالحة"})
            return

        if self.path == "/api/inspect":
            url = str(data.get("url", "")).strip()
            if not url.startswith(("http://", "https://")):
                self._json(400, {"error": "الرابط يجب أن يبدأ بـ http:// أو https://"})
                return
            try:
                info = inspect_url(url)
                self._json(200, info)
            except Exception as e:
                self._json(400, {"error": str(e)[:200]})
            return

        if self.path == "/api/download":
            url = str(data.get("url", "")).strip()
            quality = str(data.get("quality", "best")).strip()
            if not url.startswith(("http://", "https://")):
                self._json(400, {"error": "الرابط يجب أن يبدأ بـ http:// أو https://"})
                return
            task_id = uuid.uuid4().hex[:8]
            with LOCK:
                TASKS[task_id] = {
                    "id": task_id,
                    "url": url,
                    "title": url,
                    "quality": quality,
                    "status": "queued",
                    "status_label": STATUS_AR["queued"],
                    "pct": 0,
                    "downloaded": 0,
                    "total": 0,
                    "path": "",
                    "error": "",
                }
            save_tasks()
            threading.Thread(target=run_task, args=(task_id, url, quality), daemon=True).start()
            self._json(200, {"id": task_id})
            return

        self._json(404, {"error": "غير موجود"})


def main():
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    load_tasks()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Eram Mobile Server running at http://{HOST}:{PORT}")
    print(f"Download folder: {DOWNLOAD_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
