"""S13 ERP 分析（FR-05）：条件平均、基线校正、峰值与潜伏期、分半信度、SME。

规范来源：specs/02-pipeline.md 第 5 节、specs/03-validation.md 1.7。
支持 Epochs 输入；Raw 或无事件时跳过并说明原因。
"""

from __future__ import annotations

from typing import Any

import mne
import numpy as np

from core.config import get
from core.step_record import StepRecord, Timer, fingerprint, software_versions


def _window_mask(times: np.ndarray, window: tuple[float, float]) -> np.ndarray:
    return (times >= window[0]) & (times <= window[1])


def split_half_reliability(epochs: mne.BaseEpochs, window: tuple[float, float]) -> float | None:
    """M-ERP-01：奇数 trial 平均与偶数 trial 平均在搜索窗内的 Pearson 相关（逐通道后取均值）。

    口径：不做 Spearman-Brown 校正（规范允许但须写明，此处选择未校正）。
    """
    data = epochs.get_data(picks="eeg")
    if data.shape[0] < 4:
        return None
    mask = _window_mask(epochs.times, window)
    if mask.sum() < 3:
        return None
    odd = data[0::2][:, :, mask].mean(axis=0)
    even = data[1::2][:, :, mask].mean(axis=0)
    correlations = []
    for channel in range(odd.shape[0]):
        a, b = odd[channel], even[channel]
        if a.std() == 0 or b.std() == 0:
            continue
        correlations.append(float(np.corrcoef(a, b)[0, 1]))
    return float(np.mean(correlations)) if correlations else None


def sme_mean_amplitude(epochs: mne.BaseEpochs, window: tuple[float, float]) -> float | None:
    """M-ERP-02：**平均波幅口径**的解析 SME，单位 µV。

    SME = 单 trial 窗内平均波幅的样本标准差(ddof=1) / sqrt(N)，逐通道后取均值。
    这是均值的标准误定义式。峰值口径 SME 需 bootstrap，本阶段不实现（规范注明）。
    """
    data = epochs.get_data(picks="eeg")
    n_trials = data.shape[0]
    if n_trials < 2:
        return None
    mask = _window_mask(epochs.times, window)
    if mask.sum() < 1:
        return None
    trial_means = data[:, :, mask].mean(axis=2) * 1e6
    per_channel = trial_means.std(axis=0, ddof=1) / np.sqrt(n_trials)
    return float(np.mean(per_channel))


def run(
    data: Any,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
) -> tuple[dict[str, Any] | None, StepRecord]:
    with Timer() as timer:
        window = tuple(get(config, "erp.peak_search_window"))
        min_trials = int(get(config, "erp.min_trials"))
        baseline = tuple(get(config, "erp.baseline"))
        params = {"peak_search_window": list(window), "min_trials": min_trials, "baseline": list(baseline)}
        input_hash = fingerprint(data)

        def skipped(reason: str) -> tuple[None, StepRecord]:
            record = StepRecord(
                step_id="S13_erp", order=order, name="ERP 分析", requirement="FR-05",
                params=params, status="skipped", reason=reason,
                metrics_after={"M-ERP-01": None, "M-ERP-02": None},
                duration_s=timer.elapsed, input_hash=input_hash, output_hash=input_hash,
                software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return None, record

        if not isinstance(data, mne.BaseEpochs):
            return skipped("输入不是分段数据（无事件或分段被跳过），无法做 ERP 分析。")
        if len(data) == 0:
            return skipped("分段后无保留 epoch，无法做 ERP 分析。")

        times = data.times
        mask = _window_mask(times, window)
        input_baseline = list(data.baseline) if data.baseline is not None else None
        baseline_by_tool = False
        baseline_source = "input" if input_baseline is not None else "config"
        effective_baseline = input_baseline
        baseline_note = ""
        working = data
        if input_baseline is not None:
            baseline_note = f"输入已带基线 {input_baseline}，未重复施加。"
        elif baseline[0] < float(data.tmin) or baseline[1] > float(data.tmax):
            baseline_source = "unavailable"
            baseline_note = (
                f"基线窗 {list(baseline)} 超出数据时间范围 "
                f"[{float(data.tmin):.3f}, {float(data.tmax):.3f}]，未施加基线。"
            )
        else:
            working = data.copy().apply_baseline(baseline, verbose="ERROR")
            baseline_by_tool = True
            effective_baseline = list(baseline)
            baseline_note = f"已按配置施加基线 {list(baseline)} s。"
        params = {
            **params,
            "baseline": list(baseline),
            "input_baseline": input_baseline,
            "baseline_source": baseline_source,
            "baseline_applied_by_tool": baseline_by_tool,
        }
        conditions: dict[str, Any] = {}
        evoked_list = []
        for condition in working.event_id:
            subset = working[condition]
            n_trials = len(subset)
            evoked = subset.average()
            evoked_list.append(evoked)
            amplitudes = evoked.data * 1e6
            peaks = []
            for index, name in enumerate(evoked.ch_names):
                segment = amplitudes[index][mask]
                if segment.size == 0:
                    continue
                offset = int(np.argmax(np.abs(segment)))
                peaks.append({
                    "channel": name,
                    "peak_amplitude_uv": float(segment[offset]),
                    "peak_latency_ms": float(times[mask][offset] * 1000),
                    "polarity": "positive" if segment[offset] >= 0 else "negative",
                })
            reliable = n_trials >= min_trials
            conditions[condition] = {
                "n_trials": n_trials,
                "meets_min_trials": reliable,
                "peaks": peaks,
                "split_half_reliability": split_half_reliability(subset, window),
                "sme_uv": sme_mean_amplitude(subset, window),
            }

        all_reliability = [c["split_half_reliability"] for c in conditions.values() if c["split_half_reliability"] is not None]
        all_sme = [c["sme_uv"] for c in conditions.values() if c["sme_uv"] is not None]
        result = {
            "conditions": conditions,
            "peak_search_window": list(window),
            "baseline": list(baseline),
            "input_baseline": input_baseline,
            "baseline_applied": effective_baseline,
            "baseline_applied_by_tool": baseline_by_tool,
            "baseline_source": baseline_source,
            "min_trials": min_trials,
            "n_conditions": len(conditions),
            "interpretation_allowed": {
                name: bool(c["meets_min_trials"]) for name, c in conditions.items()
            },
        }
        insufficient = [name for name, c in conditions.items() if not c["meets_min_trials"]]
        status = "degraded" if (insufficient or baseline_source == "unavailable") else "ok"
        reason = (
            f"按 {len(conditions)} 个条件平均，{baseline_note}搜索窗 {list(window)} s。"
            + (f" 条件 {insufficient} 的 trial 数低于 {min_trials}，拒绝解读。" if insufficient else "")
        )
        record = StepRecord(
            step_id="S13_erp", order=order, name="ERP 分析", requirement="FR-05",
            params={**params, "event_id": dict(working.event_id)},
            status=status, reason=reason,
            metrics_before={"n_epochs": len(data)},
            metrics_after={
                "M-ERP-01": float(np.mean(all_reliability)) if all_reliability else None,
                "M-ERP-02": float(np.mean(all_sme)) if all_sme else None,
                "per_condition": {
                    name: {"M-ERP-01": c["split_half_reliability"], "M-ERP-02": c["sme_uv"], "n_trials": c["n_trials"]}
                    for name, c in conditions.items()
                },
                "insufficient_conditions": insufficient,
                "baseline_source": baseline_source,
            },
            duration_s=timer.elapsed, input_hash=input_hash,
            output_hash=fingerprint(working), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return result, record