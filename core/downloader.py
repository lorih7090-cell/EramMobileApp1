# -*- coding: utf-8 -*-
import os
import re
from urllib.parse import urlparse, parse_qs
import yt_dlp

QUALITIES = [
    ("best", "أفضل جودة متاحة", "bv*+ba/b/best"),
    ("1080", "Full HD (1080p)", "bv*[height<=1080]+ba/b[height<=1080]/best"),
    ("720", "720p", "bv*[height<=720]+ba/b[height<=720]/best"),
    ("480", "480p", "bv*[height<=480]+ba/b[height<=480]/best"),
    ("audio", "صوت فقط (MP3)", "ba/b/bestaudio/best"),
]
QUALITY_FORMAT = {k: f for k, _, f in QUALITIES}


class DownloadPaused(Exception):
    pass


class DownloadCancelled(Exception):
    pass


def normalize_video_url(text):
    t = (text or "").strip().split()
    if not t:
        return None
    t = t[0]
    if not t.startswith(("http://", "https://")):
        return None
    try:
        u = urlparse(t)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    for pre in ("www.", "m.", "web.", "mbasic."):
        if host.startswith(pre):
            host = host[len(pre):]
    p = u.path or ""
    q = parse_qs(u.query)

    if host == "youtube.com":
        if p == "/watch" and q.get("v"):
            return "https://www.youtube.com/watch?v=" + q["v"][0]
        m = re.match(r"^/(shorts|live)/([\w-]+)", p)
        return "https://www.youtube.com/%s/%s" % (m.group(1), m.group(2)) if m else None
    if host == "youtu.be":
        return "https://youtu.be" + p if len(p) > 1 else None
    if host == "instagram.com":
        m = re.match(r"^/(?:[^/]+/)?(p|reel|reels|tv)/([\w-]{5,})", p)
        if m and m.group(2) != "audio":
            kind = "reel" if m.group(1) == "reels" else m.group(1)
            return "https://www.instagram.com/%s/%s/" % (kind, m.group(2))
        return None
    if host == "fb.watch":
        return "https://fb.watch" + p if len(p) > 1 else None
    if host == "facebook.com":
        m = re.match(r"^/reel/\d+", p)
        if m:
            return "https://www.facebook.com" + m.group(0)
        if (p.startswith("/watch") or p == "/video.php") and q.get("v"):
            return "https://www.facebook.com/watch/?v=" + q["v"][0]
        for pat in (r"^/[^/]+/videos/(?:[^/]+/)?\d+", r"^/share/[vr]/[\w-]+", r"^/[^/]+/posts/[\w-]+"):
            m = re.match(pat, p)
            if m:
                return "https://www.facebook.com" + m.group(0)
        return None
    if host == "tiktok.com":
        m = re.match(r"^/@[^/]+/video/\d+", p)
        return "https://www.tiktok.com" + m.group(0) if m else None
    if host in ("vm.tiktok.com", "vt.tiktok.com"):
        return "https://%s%s" % (host, p) if len(p) > 1 else None
    if host in ("twitter.com", "x.com"):
        m = re.match(r"^/([^/]+)/status/(\d+)", p)
        return "https://x.com/%s/status/%s" % (m.group(1), m.group(2)) if m else None
    if host == "vimeo.com":
        m = re.match(r"^/(?:[^/]+/)*(\d{5,})", p)
        return "https://vimeo.com/" + m.group(1) if m else None
    if host == "dailymotion.com" or host.endswith(".dailymotion.com"):
        m = re.match(r"^/(?:embed/)?video/\w+", p)
        return "https://www.dailymotion.com" + m.group(0) if m else None
    if host == "rumble.com" or host.endswith(".rumble.com"):
        m = re.match(r"^/embed/(v\w+)", p)
        if m:
            return "https://rumble.com/embed/%s/" % m.group(1)
        return "https://rumble.com" + p if re.match(r"^/v\w+-[^/]*\.html", p) else None
    if host == "reddit.com":
        m = re.match(r"^/r/[^/]+/comments/\w+", p)
        return "https://www.reddit.com" + m.group(0) if m else None
    return None


def _base_opts(clean_url, extra=None):
    opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 15,
        "retries": 2,
        "fragment_retries": 2,
    }
    if "instagram.com" in clean_url:
        cookie_file = os.path.join(os.path.expanduser("~"), ".eram_mobile", "instagram_cookies.txt")
        if os.path.exists(cookie_file):
            opts["cookiefile"] = cookie_file
    if extra:
        opts.update(extra)
    return opts


def _extract_with_ig_fallback(clean, base_opts, download):
    try:
        with yt_dlp.YoutubeDL(base_opts) as ydl:
            return ydl.extract_info(clean, download=download)
    except Exception as first_err:
        if "instagram.com" not in clean:
            raise
        for br in ("edge", "chrome"):
            try:
                fallback_opts = dict(base_opts)
                fallback_opts["cookiesfrombrowser"] = (br,)
                with yt_dlp.YoutubeDL(fallback_opts) as ydl:
                    return ydl.extract_info(clean, download=download)
            except Exception:
                continue
        raise first_err


def inspect_url(url):
    clean = normalize_video_url(url) or url.strip()
    opts = _base_opts(clean, {"skip_download": True})
    info = _extract_with_ig_fallback(clean, opts, download=False)
    if info.get("entries"):
        for e in info["entries"]:
            if e:
                info = e
                break
    return {
        "url": clean,
        "title": info.get("title") or "",
        "duration": info.get("duration") or 0,
        "thumbnail": info.get("thumbnail") or "",
    }


def download_media(url, out_dir, quality="best", on_progress=None, pause_event=None, cancel_event=None):
    clean = normalize_video_url(url) or url.strip()
    os.makedirs(out_dir, exist_ok=True)
    is_audio = quality == "audio"

    def check_flags():
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelled("تم إيقاف التحميل")
        if pause_event and pause_event.is_set():
            raise DownloadPaused("تم الإيقاف المؤقت")

    def hook(d):
        check_flags()
        if not on_progress:
            return
        status = d.get("status")
        if status == "downloading":
            got = float(d.get("downloaded_bytes") or 0)
            total = float(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
            speed = float(d.get("speed") or 0)
            eta = int(d.get("eta") or 0)
            pct = int(got * 100 / total) if total > 0 else 0
            on_progress({
                "status": "downloading",
                "pct": pct,
                "downloaded": got,
                "total": total,
                "speed": speed,
                "eta": eta,
            })
        elif status == "finished":
            on_progress({"status": "processing", "pct": 99})

    check_flags()
    opts = _base_opts(clean, {
        "format": QUALITY_FORMAT.get(quality, "bv*+ba/b/best"),
        "outtmpl": os.path.join(out_dir, "%(title)s - %(id)s.%(ext)s"),
        "progress_hooks": [hook],
        "continuedl": True,
        "merge_output_format": "mp4",
    })
    if is_audio:
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]

    info = _extract_with_ig_fallback(clean, opts, download=True)
    path = ""
    rd = info.get("requested_downloads")
    if rd:
        path = rd[0].get("filepath", "")
    if not path:
        with yt_dlp.YoutubeDL(opts) as ydl:
            path = ydl.prepare_filename(info)
    if is_audio:
        path = os.path.splitext(path)[0] + ".mp3"
    return path
