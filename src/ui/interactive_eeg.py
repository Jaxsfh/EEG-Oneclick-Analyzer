"""交互式 EEG 波形浏览器：min-max 包络编码 + 纯 Canvas 双滚动条组件（FR-06）。"""

from __future__ import annotations

import base64
import json
import math
from typing import Any

import numpy as np

from reading.loader import eeg_data, eeg_names

BUCKETS_PER_SECOND = 60
_INTERACTIVE_STEPS = {
    "S03_notch", "S04_bandpass", "S06_bads_interpolate", "S07_rereference",
    "S10_ica_apply",
}


def _encode_signal(envelope: np.ndarray, scale: np.ndarray) -> str:
    """把 (通道, 桶, 2[min,max]) 包络量化为 little-endian Int16。"""
    quantized = np.rint(
        envelope / scale[:, None, None] * 32767.0
    ).clip(-32767, 32767).astype("<i2")
    return base64.b64encode(quantized.tobytes(order="C")).decode("ascii")


def _envelope(data: np.ndarray, duration: float, buckets_per_second: int) -> tuple[np.ndarray, float]:
    n_times = int(data.shape[1])
    if n_times <= 0 or duration <= 0:
        raise ValueError("没有可编码的采样点。")
    n_buckets = max(1, min(int(math.ceil(duration * buckets_per_second)), n_times))
    bounds = np.arange(n_buckets + 1, dtype=np.int64) * n_times // n_buckets
    mins = np.minimum.reduceat(data, bounds[:-1], axis=1)
    maxs = np.maximum.reduceat(data, bounds[:-1], axis=1)
    return np.stack([mins, maxs], axis=2), n_buckets / duration


def build_payload(
    before: Any,
    after: Any,
    step_id: str = "",
    buckets_per_second: int = BUCKETS_PER_SECOND,
) -> dict[str, Any] | None:
    """按公共通道名对齐，返回可嵌入前端的压缩信号包；不可用时返回 None。"""
    names_before = eeg_names(before)
    names_after = eeg_names(after)
    after_set = set(names_after)
    common = [name for name in names_before if name in after_set]
    if not common:
        return None
    data_before = np.asarray(eeg_data(before), dtype=np.float64)
    data_after = np.asarray(eeg_data(after), dtype=np.float64)
    row_before = {name: index for index, name in enumerate(names_before)}
    row_after = {name: index for index, name in enumerate(names_after)}
    n_times = min(data_before.shape[1], data_after.shape[1])
    if n_times <= 0:
        return None
    sfreq_before = float(before.info["sfreq"])
    sfreq_after = float(after.info["sfreq"])
    if abs(sfreq_before - sfreq_after) > 1e-6:
        return None
    before_common = data_before[[row_before[name] for name in common], :n_times]
    after_common = data_after[[row_after[name] for name in common], :n_times]
    before_common = np.nan_to_num(before_common, nan=0.0, posinf=0.0, neginf=0.0)
    after_common = np.nan_to_num(after_common, nan=0.0, posinf=0.0, neginf=0.0)
    duration = n_times / sfreq_before
    if duration <= 0:
        return None
    # 仅用于显示：逐通道去中位数直流，避免未高通数据把波形压扁。
    centered_before = before_common - np.median(before_common, axis=1, keepdims=True)
    centered_after = after_common - np.median(after_common, axis=1, keepdims=True)
    before_env, bucket_hz = _envelope(centered_before, duration, buckets_per_second)
    after_env, _ = _envelope(centered_after, duration, buckets_per_second)
    combined_env = np.concatenate([before_env, after_env], axis=1)
    abs_env = np.abs(combined_env)
    is_flat = np.all(abs_env <= 1e-12, axis=(1, 2))
    median_env = np.median(combined_env, axis=(1, 2))
    mad_env = np.median(
        np.abs(combined_env - median_env[:, None, None]), axis=(1, 2)
    )
    p995 = np.percentile(abs_env, 99.5, axis=(1, 2))
    # 稳健饱和尺度：优先 12×MAD，单点 1000× 伪迹不会把正常脑电压成 Int16 零值；
    # MAD 为 0 的极短/稀疏信号回退到 p99.5。
    quant_scale = np.where(12.0 * mad_env > 0, 12.0 * mad_env, p995)
    quant_scale = np.where(
        np.isfinite(quant_scale) & (quant_scale > 0), quant_scale, 1e-12
    )
    robust_scale = np.percentile(abs_env, 98, axis=(1, 2))
    robust_scale = np.where(
        np.isfinite(robust_scale) & (robust_scale > 0),
        robust_scale,
        quant_scale,
    )
    non_flat_robust = robust_scale[~is_flat]
    global_robust = float(np.median(non_flat_robust)) if non_flat_robust.size else 1e-12
    if not np.isfinite(global_robust) or global_robust <= 0:
        global_robust = 1e-12
    diff_raw = centered_before - centered_after
    diff_centers = np.median(diff_raw, axis=1)
    diff_scales = np.percentile(
        np.abs(diff_raw - diff_centers[:, None]), 98, axis=1
    )
    diff_scales = np.where(np.isfinite(diff_scales) & (diff_scales > 0), diff_scales, 1e-12)
    payload = {
        "step_id": step_id,
        "channels": common,
        "duration_s": round(duration, 4),
        "sfreq": round(sfreq_before, 4),
        "bucket_hz": round(bucket_hz, 4),
        "n_buckets": int(before_env.shape[1]),
        "scales": [float(value) for value in quant_scale],
        "robust_scales": [float(value) for value in robust_scale],
        "global_robust": global_robust,
        "is_flat": [bool(value) for value in is_flat],
        "diff_centers": [float(value) for value in diff_centers],
        "diff_scales": [float(value) for value in diff_scales],
        "before": _encode_signal(before_env, quant_scale),
        "after": _encode_signal(after_env, quant_scale),
    }
    payload["estimate"] = estimate_payload_bytes(
        len(common), duration, buckets_per_second
    )
    return payload


def estimate_payload_bytes(
    n_channels: int, duration_s: float, buckets_per_second: int = BUCKETS_PER_SECOND
) -> dict[str, int | float]:
    """估算两个信号、min/max、Int16、Base64 的传输体积。"""
    n_buckets = max(1, int(math.ceil(duration_s * buckets_per_second)))
    int16_bytes = n_channels * n_buckets * 2 * 2 * 2
    base64_chars = 4 * ((int16_bytes + 2) // 3)
    return {
        "buckets": n_buckets,
        "raw_int16_bytes": int16_bytes,
        "base64_chars": base64_chars,
        "base64_mib": round(base64_chars / 1024 / 1024, 2),
    }


def component_html(payload: dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace(
        "</", "<\\/"
    )
    step = str(payload.get("step_id", ""))
    return (
        _COMPONENT_HTML
        .replace("__EEG_DATA__", data)
        .replace("__STEP__", step)
    )


_COMPONENT_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  :root {
    --bg: #0b1429;
    --surface: rgba(14, 24, 46, 0.94);
    --border: rgba(180, 205, 255, 0.2);
    --text: #f1f5f9;
    --muted: #aebed8;
    --accent: #f5a642;
    --before: #38BDF8;
    --after: #F59E0B;
    --diff: #c084fc;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: transparent; color: var(--text);
    font: 12px/1.4 "Segoe UI", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif; }
  .eeg-wave-app { position: relative; }
  .eeg-wave-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
    padding: 7px 9px; border: 1px solid var(--border); border-radius: 12px;
    background: var(--surface); }
  .eeg-wave-toolbar .title { margin-right: auto; color: var(--accent); font-weight: 700;
    letter-spacing: .03em; white-space: nowrap; }
  .eeg-wave-toolbar select, .eeg-wave-toolbar button {
    border: 1px solid var(--border); border-radius: 8px; background: rgba(28, 43, 78, .8);
    color: var(--text); padding: 4px 7px; font: inherit; cursor: pointer; }
  .eeg-wave-toolbar button:hover, .eeg-wave-toolbar select:hover { border-color: var(--accent); }
  .eeg-wave-toolbar .gain { display: inline-flex; align-items: center; gap: 3px; color: var(--muted); }
  .eeg-wave-toolbar .gain button { min-width: 24px; padding: 3px 5px; }
  .eeg-legend { display: inline-flex; align-items: center; gap: 10px; color: var(--muted);
    font-size: 11px; margin-left: 4px; white-space: nowrap; }
  .eeg-legend i { display: inline-block; width: 16px; height: 2px; margin-right: 4px;
    vertical-align: middle; }
  .eeg-legend .before i { background: var(--before); }
  .eeg-legend .after i { background: var(--after); }
  .eeg-legend .diff i { background: var(--diff); }
  .eeg-wave-plot { position: relative; height: 480px; margin-top: 6px;
    border: 1px solid var(--border); border-radius: 13px; overflow: hidden;
    background: #0b1429; }
  .eeg-wave-scroll { position: absolute; inset: 0; overflow: auto;
    scrollbar-color: #6076a8 #0b1429; scrollbar-width: thin; }
  .eeg-wave-scroll::-webkit-scrollbar { width: 12px; height: 12px; }
  .eeg-wave-scroll::-webkit-scrollbar-track { background: #0b1429; }
  .eeg-wave-scroll::-webkit-scrollbar-thumb {
    background: #6076a8; border: 2px solid #0b1429; border-radius: 8px;
  }
  .eeg-wave-spacer { width: 100%; height: 100%; }
  #eeg-wave-canvas { position: absolute; top: 0; left: 0; z-index: 2;
    pointer-events: none; display: block; }
  .eeg-wave-footer { display: flex; justify-content: space-between; gap: 8px;
    color: var(--muted); font-size: 11px; padding: 6px 3px 0; }
  .eeg-wave-footer .hint { text-align: right; }
  #eeg-wave-scale { color: #ffd9a0; font-variant-numeric: tabular-nums; }
  .eeg-wave-toolbar .gain select { min-width: 70px; }
  .eeg-wave-toolbar .offset-toggle { display: inline-flex; align-items: center; gap: 3px;
    color: var(--muted); white-space: nowrap; font-size: 11px; }
  .eeg-wave-toolbar .offset-toggle input { accent-color: var(--accent); }
  @media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>
</head>
<body>
<div class="eeg-wave-app">
  <div class="eeg-wave-toolbar">
    <span class="title">交互波形 · __STEP__</span>
    <select id="mode" aria-label="显示模式">
      <option value="overlay" selected>叠加对比</option>
      <option value="difference">差值信号（前−后）</option>
      <option value="dual">双轨上下对照</option>
      <option value="before">仅处理前</option>
      <option value="after">仅处理后</option>
    </select>
    <select id="scale-mode" aria-label="幅值刻度">
      <option value="adaptive" selected>逐通道自适应</option>
      <option value="uniform">统一刻度</option>
    </select>
    <select id="window" aria-label="时间窗宽">
      <option value="5">5 s</option>
      <option value="10" selected>10 s</option>
      <option value="20">20 s</option>
      <option value="30">30 s</option>
    </select>
    <select id="rows" aria-label="同屏通道数">
      <option value="8">8 通道</option>
      <option value="12" selected>12 通道</option>
      <option value="16">16 通道</option>
      <option value="24">24 通道</option>
    </select>
    <span class="gain">增益
      <button type="button" id="gain-down" aria-label="降低增益">−</button>
      <select id="gain-select" aria-label="增益倍率">
        <option value="0.1">0.10×</option><option value="0.25">0.25×</option>
        <option value="0.5">0.50×</option><option value="1" selected>1.00×</option>
        <option value="2">2.00×</option><option value="4">4.00×</option>
        <option value="8">8.00×</option><option value="16">16.00×</option>
        <option value="32">32.00×</option><option value="64">64.00×</option>
        <option value="128">128.00×</option><option value="256">256.00×</option>
      </select>
      <button type="button" id="gain-reset" aria-label="重置增益">重置</button>
      <button type="button" id="gain-up" aria-label="提高增益">+</button>
      <span id="gain-label">1.00×</span>
    </span>
    <label class="offset-toggle"><input type="checkbox" id="overlay-offset">微偏移</label>
    <label class="offset-toggle"><input type="checkbox" id="before-dash">处理前虚线</label>
    <label class="offset-toggle"><input type="checkbox" id="window-dc" checked>窗口去直流</label>
    <span class="eeg-legend"><span class="before"><i></i>处理前（底层）</span><span class="after"><i></i>处理后（顶层）</span><span class="diff"><i></i>差值</span></span>
  </div>
  <div class="eeg-wave-plot">
    <div id="eeg-wave-scroll" class="eeg-wave-scroll">
      <div id="eeg-wave-spacer" class="eeg-wave-spacer"></div>
    </div>
    <canvas id="eeg-wave-canvas"></canvas>
  </div>
  <div class="eeg-wave-footer">
    <span id="eeg-wave-info"></span>
    <span id="eeg-wave-scale"></span>
    <span class="hint">滚动条切换通道/时间 · 滚轮在图上缩放时间窗 · 拖动不触发 Python 重跑</span>
  </div>
</div>
<script>
(function () {
  "use strict";
  const DATA = __EEG_DATA__;
  const CHANNELS = DATA.channels || [];
  const IS_FLAT = (DATA.is_flat || []).map(Boolean);
  const N_CHANNELS = CHANNELS.length;
  const DURATION = Number(DATA.duration_s) || 0;
  const BUCKET_HZ = Number(DATA.bucket_hz) || 1;
  const N_BUCKETS = Number(DATA.n_buckets) || 0;
  const BEFORE = decode(DATA.before || "");
  const AFTER = decode(DATA.after || "");
  const scroll = document.getElementById("eeg-wave-scroll");
  const spacer = document.getElementById("eeg-wave-spacer");
  const canvas = document.getElementById("eeg-wave-canvas");
  const ctx = canvas.getContext("2d");
  const info = document.getElementById("eeg-wave-info");
  const gainLabel = document.getElementById("gain-label");
  const gainSelect = document.getElementById("gain-select");
  const scaleInfo = document.getElementById("eeg-wave-scale");
  const state = {
    mode: "overlay", scaleMode: "adaptive", window: 10, rows: 12, gain: 1,
    overlayOffset: false, beforeDash: false, windowDc: true,
  };
  let pxPerSec = 1;
  let rowHeight = 1;
  let raf = 0;

  function decode(value) {
    if (!value) return new Int16Array(0);
    const binary = atob(value);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new Int16Array(bytes.buffer);
  }

  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }

  function visibleGeometry() {
    const width = Math.max(1, scroll.clientWidth);
    const height = Math.max(1, scroll.clientHeight);
    const axisHeight = 28;
    const labelWidth = clamp(Math.round(width * 0.12), 76, 104);
    const plotHeight = Math.max(1, height - axisHeight);
    const visibleRows = Math.max(1, Math.min(state.rows, N_CHANNELS));
    return { width, height, axisHeight, labelWidth, plotHeight, visibleRows };
  }

  function layout() {
    if (!N_CHANNELS || DURATION <= 0) return;
    const g = visibleGeometry();
    const visibleSeconds = Math.max(0.5, Math.min(state.window, DURATION));
    pxPerSec = g.width / visibleSeconds;
    rowHeight = g.plotHeight / g.visibleRows;
    const totalWidth = Math.max(g.width, DURATION * pxPerSec);
    const totalHeight = Math.max(g.height, N_CHANNELS * rowHeight);
    spacer.style.width = totalWidth + "px";
    spacer.style.height = totalHeight + "px";
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.style.width = g.width + "px";
    canvas.style.height = g.height + "px";
    canvas.width = Math.round(g.width * dpr);
    canvas.height = Math.round(g.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    info.textContent = N_CHANNELS + " 个公共 EEG 通道 · 总时长 " +
      DURATION.toFixed(1) + " s · " + Math.round(BUCKET_HZ) + " 桶/s";
    requestDraw();
  }

  function requestDraw() {
    if (raf) return;
    raf = requestAnimationFrame(function () { raf = 0; draw(); });
  }

  function timeStep() {
    const target = 86 / pxPerSec;
    const steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30, 60, 120];
    for (const step of steps) if (step >= target) return step;
    return 300;
  }

  function draw() {
    if (!N_CHANNELS || DURATION <= 0) return;
    const g = visibleGeometry();
    const scrollLeft = scroll.scrollLeft;
    const scrollTop = scroll.scrollTop;
    const plotTop = 8;
    const plotBottom = g.height - g.axisHeight;
    const t0 = scrollLeft / pxPerSec;
    const t1 = Math.min(DURATION, t0 + g.width / pxPerSec);
    ctx.clearRect(0, 0, g.width, g.height);
    ctx.fillStyle = "#0b1429";
    ctx.fillRect(0, 0, g.width, g.height);
    ctx.fillStyle = "rgba(13, 24, 48, .94)";
    ctx.fillRect(0, 0, g.labelWidth, g.height);
    ctx.strokeStyle = "rgba(180, 205, 255, .16)";
    ctx.lineWidth = 1;

    const first = Math.max(0, Math.floor(scrollTop / rowHeight));
    const last = Math.min(N_CHANNELS - 1, Math.ceil((scrollTop + g.plotHeight) / rowHeight));
    const step = timeStep();
    ctx.font = "10px Segoe UI, Microsoft YaHei, sans-serif";
    ctx.textBaseline = "middle";
    for (let t = Math.floor(t0 / step) * step; t <= t1 + step; t += step) {
      const x = g.labelWidth + (t - t0) * pxPerSec;
      if (x < g.labelWidth || x > g.width) continue;
      ctx.strokeStyle = "rgba(180, 205, 255, .11)";
      ctx.beginPath(); ctx.moveTo(x, plotTop); ctx.lineTo(x, plotBottom); ctx.stroke();
      ctx.fillStyle = "rgba(203, 213, 225, .7)";
      ctx.textAlign = "center";
      ctx.fillText(formatTime(t), x, g.height - 13);
    }

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, plotTop, g.width, plotBottom - plotTop);
    ctx.clip();
    for (let channel = first; channel <= last; channel += 1) {
      const yTop = plotTop + channel * rowHeight - scrollTop;
      const yBase = yTop + rowHeight / 2;
      if (yTop + rowHeight < plotTop || yTop > plotBottom) continue;
      ctx.strokeStyle = "rgba(180, 205, 255, .1)";
      ctx.beginPath(); ctx.moveTo(g.labelWidth, yTop + rowHeight); ctx.lineTo(g.width, yTop + rowHeight); ctx.stroke();
      const flat = !!IS_FLAT[channel];
      ctx.fillStyle = flat ? "rgba(148, 163, 184, .62)" : "rgba(203, 213, 225, .84)";
      ctx.textAlign = "left";
      ctx.fillText(CHANNELS[channel] + (flat ? " (平坦)" : ""), 8, yBase);

      // 每条泳道独立裁剪，允许 ±10% 行高余量，防止极端通道遮挡相邻通道。
      ctx.save();
      ctx.beginPath();
      ctx.rect(g.labelWidth, yTop - rowHeight * 0.1, g.width - g.labelWidth, rowHeight * 1.2);
      ctx.clip();
      const denom = valueScale(channel);
      const amplitude = rowHeight * 0.4 * state.gain;
      if (state.mode === "overlay") {
        drawSeries(BEFORE, channel, g, t0, t1, yBase, amplitude,
          "rgba(56, 189, 248, .60)", 2.0, denom, state.beforeDash);
        drawSeries(AFTER, channel, g, t0, t1,
          yBase + (state.overlayOffset ? 1.5 : 0), amplitude,
          "rgba(245, 158, 11, .95)", 1.25, denom, false);
      } else if (state.mode === "before") {
        drawSeries(BEFORE, channel, g, t0, t1, yBase, amplitude,
          "rgba(56, 189, 248, .60)", 2.0, denom, state.beforeDash);
      } else if (state.mode === "after") {
        drawSeries(AFTER, channel, g, t0, t1, yBase, amplitude,
          "rgba(245, 158, 11, .95)", 1.25, denom, false);
      } else if (state.mode === "difference") {
        drawDifference(channel, g, t0, t1, yBase, amplitude, state.gain);
      } else if (state.mode === "dual") {
        const subAmplitude = Math.max(1, rowHeight * 0.18 * state.gain);
        drawSeries(BEFORE, channel, g, t0, t1, yBase - rowHeight * 0.23,
          subAmplitude, "rgba(56, 189, 248, .60)", 2.0, denom, state.beforeDash);
        drawSeries(AFTER, channel, g, t0, t1, yBase + rowHeight * 0.23,
          subAmplitude, "rgba(245, 158, 11, .95)", 1.25, denom, false);
      }
      ctx.restore();
    }
    ctx.restore();
    updateScaleInfo();
    ctx.strokeStyle = "rgba(180, 205, 255, .22)";
    ctx.beginPath(); ctx.moveTo(0, g.height - g.axisHeight); ctx.lineTo(g.width, g.height - g.axisHeight); ctx.stroke();
    ctx.strokeStyle = "rgba(180, 205, 255, .35)";
    ctx.beginPath(); ctx.moveTo(g.labelWidth, plotTop); ctx.lineTo(g.labelWidth, g.height - g.axisHeight); ctx.stroke();
  }

  function channelMaxScale(channel) {
    return Number((DATA.scales || [])[channel]) || 1e-12;
  }

  function valueScale(channel) {
    const maxScale = channelMaxScale(channel);
    const robust = Number((DATA.robust_scales || [])[channel]) || maxScale;
    const global = Number(DATA.global_robust) || robust;
    return state.scaleMode === "uniform" ? global : robust;
  }

  function windowCenter(data, channel, start, end, scale) {
    if (!state.windowDc || end <= start) return 0;
    const base = channel * N_BUCKETS * 2;
    const values = [];
    for (let bucket = start; bucket < end; bucket += 1) {
      const minValue = data[base + bucket * 2] / 32767 * scale;
      const maxValue = data[base + bucket * 2 + 1] / 32767 * scale;
      values.push((minValue + maxValue) / 2);
    }
    if (!values.length) return 0;
    values.sort(function (a, b) { return a - b; });
    return values[Math.floor(values.length / 2)];
  }

  function drawSeries(data, channel, g, t0, t1, yBase, amplitude, color, width, denom, dashed) {
    const start = Math.max(0, Math.floor(t0 * BUCKET_HZ));
    const end = Math.min(N_BUCKETS, Math.ceil(t1 * BUCKET_HZ));
    if (end <= start || !data.length) return;
    const base = channel * N_BUCKETS * 2;
    const scale = channelMaxScale(channel);
    const center = windowCenter(data, channel, start, end, scale) / denom;
    ctx.beginPath();
    for (let bucket = start; bucket < end; bucket += 1) {
      const x = g.labelWidth + (bucket / BUCKET_HZ - t0) * pxPerSec;
      if (x < g.labelWidth || x > g.width) continue;
      const minValue = data[base + bucket * 2] / 32767 * scale / denom - center;
      const maxValue = data[base + bucket * 2 + 1] / 32767 * scale / denom - center;
      ctx.moveTo(x, yBase - maxValue * amplitude);
      ctx.lineTo(x, yBase - minValue * amplitude);
    }
    ctx.setLineDash(dashed ? [6, 4] : []);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
    ctx.setLineDash([]);
  }

  function drawDifference(channel, g, t0, t1, yBase, amplitude) {
    const start = Math.max(0, Math.floor(t0 * BUCKET_HZ));
    const end = Math.min(N_BUCKETS, Math.ceil(t1 * BUCKET_HZ));
    if (end <= start || !BEFORE.length || !AFTER.length) return;
    const base = channel * N_BUCKETS * 2;
    const scale = channelMaxScale(channel);
    const center = Number((DATA.diff_centers || [])[channel]) || 0;
    const diffScale = Number((DATA.diff_scales || [])[channel]) || 1e-12;
    let windowDiffCenter = 0;
    if (state.windowDc) {
      const values = [];
      for (let bucket = start; bucket < end; bucket += 1) {
        const bCenter = (BEFORE[base + bucket * 2] + BEFORE[base + bucket * 2 + 1]) / 2;
        const aCenter = (AFTER[base + bucket * 2] + AFTER[base + bucket * 2 + 1]) / 2;
        values.push((bCenter - aCenter) / 32767 * scale);
      }
      if (values.length) {
        values.sort(function (a, b) { return a - b; });
        windowDiffCenter = values[Math.floor(values.length / 2)];
      }
    }
    ctx.beginPath();
    let started = false;
    for (let bucket = start; bucket < end; bucket += 1) {
      const x = g.labelWidth + (bucket / BUCKET_HZ - t0) * pxPerSec;
      if (x < g.labelWidth || x > g.width) continue;
      const bCenter = (BEFORE[base + bucket * 2] + BEFORE[base + bucket * 2 + 1]) / 2;
      const aCenter = (AFTER[base + bucket * 2] + AFTER[base + bucket * 2 + 1]) / 2;
      const value = (bCenter - aCenter) / 32767 * scale;
      const y = yBase - (((value - windowDiffCenter) - center) / diffScale) * amplitude;
      if (!started) { ctx.moveTo(x, y); started = true; }
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = "rgba(192, 132, 252, .95)";
    ctx.lineWidth = 1.35;
    ctx.stroke();
  }

  function formatMicro(value) {
    const micro = Math.abs(value) * 1e6;
    if (micro >= 100) return micro.toFixed(0);
    if (micro >= 10) return micro.toFixed(1);
    if (micro >= 1) return micro.toFixed(2);
    return micro.toPrecision(2);
  }

  function updateScaleInfo() {
    if (!N_CHANNELS || !rowHeight) return;
    const first = Math.max(0, Math.floor(scroll.scrollTop / rowHeight));
    const channel = Math.min(N_CHANNELS - 1, first);
    const denom = state.mode === "difference"
      ? (Number((DATA.diff_scales || [])[channel]) || 1e-12)
      : valueScale(channel);
    const scaleLabel = state.scaleMode === "uniform" ? "统一刻度" : "逐通道自适应";
    const modeLabel = state.mode === "difference" ? "移除成分 · " : "";
    const flatLabel = IS_FLAT[channel] ? " · 平坦" : "";
    const dcLabel = state.windowDc ? " · 窗口去直流" : "";
    scaleInfo.textContent = CHANNELS[channel] + flatLabel + " · " + modeLabel +
      scaleLabel + dcLabel + " · ±" + formatMicro(denom) + " µV · 增益 " +
      state.gain.toFixed(2) + "×";
  }

  function formatTime(value) {
    if (value >= 100) return value.toFixed(0) + "s";
    if (value >= 10) return value.toFixed(1) + "s";
    return value.toFixed(2).replace(/0+$/, "").replace(/\\.$/, "") + "s";
  }

  function setWindowSeconds(seconds) {
    const g = visibleGeometry();
    const oldPx = pxPerSec || g.width / Math.max(0.5, Math.min(state.window, DURATION));
    const center = (scroll.scrollLeft + g.width / 2) / oldPx;
    state.window = seconds;
    layout();
    scroll.scrollLeft = Math.max(0, Math.min(scroll.scrollWidth, center * pxPerSec - g.width / 2));
    requestDraw();
  }

  function setRows(rows) {
    const g = visibleGeometry();
    const oldRow = rowHeight || 1;
    const center = (scroll.scrollTop + g.plotHeight / 2) / oldRow;
    state.rows = rows;
    layout();
    scroll.scrollTop = Math.max(0, Math.min(scroll.scrollHeight, center * rowHeight - g.plotHeight / 2));
    requestDraw();
  }

  function setGain(value) {
    state.gain = clamp(Number(value) || 1, 0.1, 256);
    gainLabel.textContent = state.gain.toFixed(2) + "×";
    const option = [...gainSelect.options].find(
      (item) => Math.abs(Number(item.value) - state.gain) < 1e-9
    );
    if (option) gainSelect.value = option.value;
    updateScaleInfo();
    requestDraw();
  }

  document.getElementById("mode").addEventListener("change", function (event) {
    state.mode = event.target.value;
    updateScaleInfo();
    requestDraw();
  });
  document.getElementById("scale-mode").addEventListener("change", function (event) {
    state.scaleMode = event.target.value;
    updateScaleInfo();
    requestDraw();
  });
  document.getElementById("overlay-offset").addEventListener("change", function (event) {
    state.overlayOffset = event.target.checked;
    requestDraw();
  });
  document.getElementById("before-dash").addEventListener("change", function (event) {
    state.beforeDash = event.target.checked;
    requestDraw();
  });
  document.getElementById("window-dc").addEventListener("change", function (event) {
    state.windowDc = event.target.checked;
    updateScaleInfo();
    requestDraw();
  });
  document.getElementById("window").addEventListener("change", function (event) {
    setWindowSeconds(Number(event.target.value));
  });
  document.getElementById("rows").addEventListener("change", function (event) {
    setRows(Number(event.target.value));
  });
  gainSelect.addEventListener("change", function (event) {
    setGain(event.target.value);
  });
  document.getElementById("gain-down").addEventListener("click", function () {
    setGain(state.gain * 0.5);
  });
  document.getElementById("gain-up").addEventListener("click", function () {
    setGain(state.gain * 2);
  });
  document.getElementById("gain-reset").addEventListener("click", function () {
    setGain(1);
  });
  scroll.addEventListener("scroll", requestDraw, { passive: true });
  window.addEventListener("resize", layout);
  if (window.ResizeObserver) new ResizeObserver(layout).observe(scroll);
  layout();
})();
</script>
</body>
</html>
"""