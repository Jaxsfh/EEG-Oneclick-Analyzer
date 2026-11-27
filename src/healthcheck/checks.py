"""数据体检（FR-02）。只报告不修改数据；坏道判定函数与预处理共用（OI-05）。

规范来源：specs/02-pipeline.md 第 2 节、specs/03-validation.md 1.1。
"""

from __future__ import annotations

from typing import Any

import mne
import numpy as np

from core.config import get
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from reading.loader import eeg_data, eeg_names


def _window_std(data: np.ndarray, window: int) -> np.ndarray:
    n_samples = data.shape[1]
    if window >= n_samples:
        return data.std(axis=1, keepdims=True)
    starts = range(0, n_samples - window + 1, max(1, window // 2))
    return np.stack([data[:, s : s + window].std(axis=1) for s in starts], axis=1)


def detect_flat_channels(
    raw: mne.io.BaseRaw, config: dict[str, Any]
) -> tuple[list[str], np.ndarray]:
    """返回 (平坦通道名, 每通道是否平坦的布尔数组)。判据：滑动窗标准差低于阈值。"""
    data = eeg_data(raw)
    names = eeg_names(raw)
    threshold_v = float(get(config, "healthcheck.flat_std_uv")) * 1e-6
    window = max(1, int(float(get(config, "healthcheck.flat_min_duration_s")) * raw.info["sfreq"]))
    stds = _window_std(data, window)
    flat_mask = (stds < threshold_v).any(axis=1)
    return [names[i] for i in np.flatnonzero(flat_mask)], flat_mask


def detect_noisy_channels(
    raw: mne.io.BaseRaw, config: dict[str, Any]
) -> tuple[list[str], float | None, np.ndarray | None, str | None]:
    """返回 (高噪声通道名, 最大 z 分数, 每通道方差 z 分数, 不可用原因)。

    通道数 < 3 或方差全相等时 z 分数无意义，返回 None，不填假值（FR-07）。
    """
    data = eeg_data(raw)
    names = eeg_names(raw)
    variances = data.var(axis=1)
    if len(variances) < 3:
        return [], None, None, "通道数 < 3，方差 z 分数无意义"
    spread = float(variances.std())
    if spread == 0.0:
        return [], None, None, "全部通道方差相等，方差 z 分数无意义"
    z = (variances - variances.mean()) / spread
    threshold = float(get(config, "healthcheck.noisy_z_threshold"))
    return [names[i] for i in np.flatnonzero(z > threshold)], float(z.max()), z, None


def detect_bad_channels(raw: mne.io.BaseRaw, config: dict[str, Any]) -> dict[str, Any]:
    """体检与预处理共用的坏道判定（OI-05）。"""
    flat_names, flat_mask = detect_flat_channels(raw, config)
    noisy_names, max_z, z, z_reason = detect_noisy_channels(raw, config)
    bad = sorted(set(flat_names) | set(noisy_names))
    names = eeg_names(raw)
    n_total = len(names)
    return {
        "bad_channels": bad,
        "flat_channels": flat_names,
        "noisy_channels": noisy_names,
        "max_variance_z": max_z,
        "max_variance_z_reason": z_reason,
        "variance_z": {} if z is None else dict(zip(names, np.round(z, 6).tolist())),
        "n_total": n_total,
        "bad_ratio": (len(bad) / n_total) if n_total else 0.0,
        "flat_mask": flat_mask,
    }


def effective_duration_s(raw: mne.io.BaseRaw, config: dict[str, Any], flat_mask: np.ndarray) -> float:
    """可用时长口径：滑窗内平坦通道占比 < `healthcheck.flat_majority_fraction` 的时间累计秒数。"""
    if flat_mask.size == 0:
        return float(raw.times[-1])
    fraction = float(get(config, "healthcheck.flat_majority_fraction"))
    window = max(1, int(float(get(config, "healthcheck.flat_min_duration_s")) * raw.info["sfreq"]))
    data = eeg_data(raw)
    n_samples = data.shape[1]
    if window >= n_samples:
        usable = float(flat_mask.mean()) < fraction
        return float(raw.times[-1]) if usable else 0.0
    starts = list(range(0, n_samples - window + 1, max(1, window // 2)))
    covered = np.zeros(n_samples, dtype=bool)
    for start in starts:
        window_flat = (data[:, start : start + window].std(axis=1) < float(get(config, "healthcheck.flat_std_uv")) * 1e-6)
        if window_flat.mean() < fraction:
            covered[start : start + window] = True
    return float(covered.sum() / raw.info["sfreq"])


def run(raw: mne.io.BaseRaw, meta: dict[str, Any], config: dict[str, Any], order: int) -> tuple[dict[str, Any], StepRecord]:
    """S02_healthcheck：输出体检摘要，不修改数据。"""
    with Timer() as timer:
        detection = detect_bad_channels(raw, config)
        duration = effective_duration_s(raw, config, detection["flat_mask"])
        n_channels = len(eeg_names(raw))
        summary = {
            "n_channels": n_channels,
            "sfreq": float(raw.info["sfreq"]),
            "duration_s": float(raw.times[-1]),
            "n_events": int(meta["n_events"]),
            "event_types": dict(meta["event_types"]),
            "raw_screen_kind": "原始数据初筛",
            "raw_screen_flat_channels": detection["flat_channels"],
            "raw_screen_noisy_channels": detection["noisy_channels"],
            "raw_screen_channels": detection["bad_channels"],
            "raw_screen_ratio": detection["bad_ratio"],
            "max_variance_z": detection["max_variance_z"],
            "max_variance_z_reason": detection["max_variance_z_reason"],
            "effective_duration_s": duration,
            "montage_available": bool(meta["montage_available"]),
            "is_epoched": bool(meta["is_epoched"]),
            "eog_channels": list(meta["eog_channels"]),
        }
        few_channels = n_channels < int(get(config, "healthcheck.min_channels"))
        status = "degraded" if few_channels else "ok"
        reason = (
            f"EEG 通道数 {n_channels} 少于 {get(config, 'healthcheck.min_channels')}，空间覆盖不足。"
            if few_channels
            else "体检完成，只报告不修改数据。"
        )
        record = StepRecord(
            step_id="S02_healthcheck",
            order=order,
            name="数据体检",
            requirement="FR-02",
            params={
                "flat_std_uv": get(config, "healthcheck.flat_std_uv"),
                "flat_min_duration_s": get(config, "healthcheck.flat_min_duration_s"),
                "noisy_z_threshold": get(config, "healthcheck.noisy_z_threshold"),
            },
            status=status,
            reason=reason,
            metrics_after={
                "M-HC-02": len(summary["raw_screen_flat_channels"]),
                "M-HC-03": summary["max_variance_z"],
                "M-HC-03_unavailable_reason": detection["max_variance_z_reason"],
                "M-HC-04": summary["effective_duration_s"],
                "raw_screen_ratio": summary["raw_screen_ratio"],
            },
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(raw),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return summary, record