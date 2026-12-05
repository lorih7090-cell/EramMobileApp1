(() => {
  "use strict";
  if (window.__eramMobileBtn) return;
  window.__eramMobileBtn = true;

  const BTN_ID = "eram-mobile-dl-btn";
  let currentVideo = null;

  function isCandidateVideo(v) {
    if (!v || !v.isConnected) return false;
    const r = v.getBoundingClientRect();
    if (r.width < 180 || r.height < 110) return false;
    const cs = getComputedStyle(v);
    return cs.display !== "none" && cs.visibility !== "hidden";
  }

  function pickBestVideo() {
    const vids = Array.from(document.querySelectorAll("video")).filter(isCandidateVideo);
    if (!vids.length) return null;
    vids.sort((a, b) => {
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      return (rb.width * rb.height) - (ra.width * ra.height);
    });
    return vids[0];
  }

  function removeBtn() {
    const old = document.getElementById(BTN_ID);
    if (old) old.remove();
  }

  function makeBtn() {
    const b = document.createElement("button");
    b.id = BTN_ID;
    b.type = "button";
    b.textContent = "\u2B07 تحميل";
    b.style.cssText =
      "position:fixed;top:14px;right:14px;z-index:2147483647;padding:8px 14px;" +
      "background:#1a73e8;color:#fff;border:none;border-radius:18px;" +
      "font:bold 13px Tahoma,Arial,sans-serif;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,0.4);";
    b.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      b.textContent = "جاري الإرسال...";
      chrome.runtime.sendMessage({ type: "download", url: location.href }, (res) => {
        void chrome.runtime.lastError;
        if (res && res.ok) {
          b.textContent = "\u2714 تم الإرسال";
          b.style.background = "#15803d";
        } else {
          b.textContent = "افتح التطبيق أولا";
          b.style.background = "#dc2626";
        }
        setTimeout(() => {
          b.textContent = "\u2B07 تحميل";
          b.style.background = "#1a73e8";
        }, 2200);
      });
    });
    return b;
  }

  setInterval(() => {
    const v = pickBestVideo();
    if (!v) {
      currentVideo = null;
      removeBtn();
      return;
    }
    currentVideo = v;
    if (!document.getElementById(BTN_ID)) {
      document.documentElement.appendChild(makeBtn());
    }
  }, 500);
})();
