"""Streamlit 分析图的全局单例灯箱（FR-06 图片预览）。"""

from __future__ import annotations

LIGHTBOX_HTML = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"></head><body>
<script>
(function () {
  "use strict";
  var parentWindow;
  var doc;
  try {
    parentWindow = window.parent;
    doc = parentWindow.document;
  } catch (error) {
    return;
  }
  if (!doc || doc.getElementById("eeg-lightbox")) return;

  var style = doc.createElement("style");
  style.id = "eeg-lightbox-style";
  style.textContent = `
    [data-testid="stImage"] img { cursor: zoom-in !important; }
    [data-testid="stImage"] button,
    [data-testid="stImage"] [data-testid="stElementToolbar"],
    [data-testid="stImage"] [data-testid="stImageButton"] {
      display: none !important;
    }
    #eeg-lightbox {
      position: fixed; inset: 0; z-index: 2147483000; display: none;
      align-items: center; justify-content: center;
      background: rgba(4, 8, 18, 0.84);
      -webkit-backdrop-filter: blur(14px); backdrop-filter: blur(14px);
      overscroll-behavior: contain; touch-action: none;
      font-family: "Segoe UI", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
    }
    #eeg-lightbox.open { display: flex; }
    #eeg-lightbox .eeg-lb-stage {
      position: absolute; inset: 0; overflow: hidden;
      user-select: none; -webkit-user-select: none;
    }
    #eeg-lightbox .eeg-lb-image {
      position: absolute; left: 50%; top: 50%; max-width: 92vw; max-height: 86vh;
      transform-origin: center center; cursor: grab; user-select: none;
      -webkit-user-select: none; border-radius: 10px;
      box-shadow: 0 26px 80px rgba(0, 0, 0, 0.55);
      will-change: transform;
    }
    #eeg-lightbox .eeg-lb-image.dragging { cursor: grabbing; }
    #eeg-lightbox .eeg-lb-bar {
      position: fixed; top: 14px; left: 50%; transform: translateX(-50%);
      z-index: 2; display: flex; align-items: center; gap: 10px;
      padding: 7px 10px; border: 1px solid rgba(180, 205, 255, 0.25);
      border-radius: 999px; background: rgba(11, 18, 36, 0.88);
      color: #f1f5f9; font-size: 12px; box-shadow: 0 12px 34px rgba(0,0,0,.3);
    }
    #eeg-lightbox .eeg-lb-ratio { min-width: 54px; text-align: center; color: #f5a642; font-weight: 700; }
    #eeg-lightbox .eeg-lb-bar button {
      border: 1px solid rgba(180, 205, 255, 0.24); border-radius: 999px;
      background: rgba(28, 43, 78, 0.72); color: #f1f5f9;
      padding: 4px 9px; font: inherit; cursor: pointer;
    }
    #eeg-lightbox .eeg-lb-bar button:hover { border-color: #f5a642; color: #ffd9a0; }
    #eeg-lightbox .eeg-lb-hint {
      position: fixed; bottom: 14px; left: 50%; transform: translateX(-50%);
      color: #cbd5e1; font-size: 11px; letter-spacing: 0.02em;
      background: rgba(11, 18, 36, 0.72); border: 1px solid rgba(180,205,255,.14);
      border-radius: 999px; padding: 5px 10px; white-space: nowrap;
      pointer-events: none;
    }
    @media (prefers-reduced-motion: reduce) {
      #eeg-lightbox * { transition: none !important; }
    }
  `;
  doc.head.appendChild(style);

  var overlay = doc.createElement("div");
  overlay.id = "eeg-lightbox";
  overlay.setAttribute("aria-hidden", "true");
  overlay.innerHTML = `
    <div class="eeg-lb-stage" data-eeg-stage="1">
      <img class="eeg-lb-image" alt="" draggable="false">
    </div>
    <div class="eeg-lb-bar" role="toolbar" aria-label="图片预览控制">
      <span class="eeg-lb-ratio" data-eeg-ratio="1">100%</span>
      <button type="button" data-eeg-action="reset">重置</button>
      <button type="button" data-eeg-action="close">关闭</button>
    </div>
    <div class="eeg-lb-hint">滚轮缩放 · 拖拽平移 · 双击重置 · Esc 关闭</div>
  `;
  doc.body.appendChild(overlay);
  var image = overlay.querySelector(".eeg-lb-image");
  var ratio = overlay.querySelector("[data-eeg-ratio]");
  var stage = overlay.querySelector("[data-eeg-stage]");
  var closeButton = overlay.querySelector('[data-eeg-action="close"]');
  var scale = 1;
  var tx = 0;
  var ty = 0;
  var dragging = false;
  var startX = 0;
  var startY = 0;
  var startTx = 0;
  var startTy = 0;
  var previousOverflow = "";

  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }
  function apply() {
    image.style.transform = "translate(-50%, -50%) translate(" + tx + "px, " + ty + "px) scale(" + scale + ")";
    ratio.textContent = Math.round(scale * 100) + "%";
  }
  function reset() { scale = 1; tx = 0; ty = 0; apply(); }
  function open(source, alt) {
    image.src = source;
    image.alt = alt || "分析图预览";
    reset();
    overlay.classList.add("open");
    overlay.setAttribute("aria-hidden", "false");
    previousOverflow = doc.body.style.overflow;
    doc.body.style.overflow = "hidden";
    closeButton.focus();
  }
  function close() {
    overlay.classList.remove("open");
    overlay.setAttribute("aria-hidden", "true");
    doc.body.style.overflow = previousOverflow;
    image.removeAttribute("src");
    dragging = false;
    image.classList.remove("dragging");
  }
  function zoomAt(clientX, clientY, factor) {
    var next = clamp(scale * factor, 0.5, 8);
    var rect = overlay.getBoundingClientRect();
    var cx = clientX - (rect.left + rect.width / 2);
    var cy = clientY - (rect.top + rect.height / 2);
    tx = cx - (cx - tx) * (next / scale);
    ty = cy - (cy - ty) * (next / scale);
    scale = next;
    apply();
  }

  doc.addEventListener("click", function (event) {
    var target = event.target;
    if (!target || !target.closest) return;
    var imageElement = target.closest('[data-testid="stImage"] img');
    if (!imageElement) return;
    event.preventDefault();
    event.stopPropagation();
    open(imageElement.currentSrc || imageElement.src, imageElement.alt);
  }, true);

  overlay.addEventListener("click", function (event) {
    if (event.target === overlay || event.target === stage) close();
  });
  closeButton.addEventListener("click", close);
  overlay.querySelector('[data-eeg-action="reset"]').addEventListener("click", reset);
  image.addEventListener("dblclick", function (event) {
    event.preventDefault();
    event.stopPropagation();
    reset();
  });
  image.addEventListener("dragstart", function (event) { event.preventDefault(); });
  image.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    dragging = true;
    startX = event.clientX;
    startY = event.clientY;
    startTx = tx;
    startTy = ty;
    image.classList.add("dragging");
    if (image.setPointerCapture) image.setPointerCapture(event.pointerId);
  });
  doc.addEventListener("pointermove", function (event) {
    if (!dragging) return;
    event.preventDefault();
    tx = startTx + event.clientX - startX;
    ty = startTy + event.clientY - startY;
    apply();
  }, { passive: false });
  function endDrag() {
    dragging = false;
    image.classList.remove("dragging");
  }
  doc.addEventListener("pointerup", endDrag);
  doc.addEventListener("pointercancel", endDrag);
  overlay.addEventListener("wheel", function (event) {
    if (!overlay.classList.contains("open")) return;
    event.preventDefault();
    event.stopPropagation();
    zoomAt(event.clientX, event.clientY, event.deltaY < 0 ? 1.12 : 0.89);
  }, { passive: false });
  doc.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && overlay.classList.contains("open")) close();
  });
})();
</script>
</body></html>
"""