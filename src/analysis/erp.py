"""S13 ERP 分析（FR-05）：条件平均、基线校正、峰值与潜伏期、分半信度、SME。

规范来源：specs/02-pipeline.md 第 5 节、specs/03-validation.md 1.7。
支持 Epochs 输入；Raw 或无事件时跳过并说明原因。
"""

from __future__ import annotations

from typing import Any

from pathlib import Path

import mne
import numpy as np

from core.config import get
from core.figures import save_figure
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from preprocess.filters import ParamError


def _window_mask(times: np.ndarray, window: tuple[float, float]) -> np.ndarray:
    return (times >= window[0]) & (times <= window[1])


def _eeg_data(epochs: mne.BaseEpochs) -> np.ndarray | None:
    picks = mne.pick_types(epochs.info, eeg=True, exclude="bads")
    if len(picks) == 0:
        return None
    return epochs.get_data(picks=picks)


def split_half_reliability(epochs: mne.BaseEpochs, window: tuple[float, float]) -> float | None:
    """M-ERP-01：奇数 trial 平均与偶数 trial 平均在搜索窗内的 Pearson 相关（逐通道后取均值）。

    口径：不做 Spearman-Brown 校正（规范允许但须写明，此处选择未校正）。
    """
    data = _eeg_data(epochs)
    if data is None or data.shape[0] < 4:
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
    data = _eeg_data(epochs)
    if data is None:
        return None
    n_trials = data.shape[0]
    if n_trials < 2:
        return None
    mask = _window_mask(epochs.times, window)
    if mask.sum() < 1:
        return None
    trial_means = data[:, :, mask].mean(axis=2) * 1e6
    per_channel = trial_means.std(axis=0, ddof=1) / np.sqrt(n_trials)
    return float(np.mean(per_channel))


def event_semantics(event_id: dict[str, int]) -> dict[str, Any]:
    """识别已知数据集的事件语义；未识别时如实标未知，不推断被试状态。"""
    names = set(event_id)
    if names and names <= {"T0", "T1", "T2"}:
        labels = {
            "T0": "运动想象休息/提示（PhysioNet EEGMMIDB）",
            "T1": "运动想象任务（PhysioNet EEGMMIDB）",
            "T2": "运动想象任务（PhysioNet EEGMMIDB）",
        }
        return {
            "kind": "motor_imagery",
            "stimulus_locked": False,
            "conditions": {name: labels.get(name, "运动想象事件") for name in event_id},
            "note": (
                "事件为运动想象指令（T0 休息、T1/T2 想象），非刺激锁定；"
                "峰值按事件锁时平均，不做因果或认知推断。"
            ),
        }
    if "rt" in names:
        labels = {
            name: (
                "反应时事件（反应锁定，非刺激锁定）"
                if name == "rt" else "视觉刺激事件（刺激锁定）"
            )
            for name in event_id
        }
        return {
            "kind": "mixed_reaction_time",
            "stimulus_locked": False,
            "conditions": labels,
            "note": (
                "rt 为反应时事件（反应锁定，非刺激锁定），square 为视觉刺激事件；"
                "两类事件语义不同，不合并解释。"
            ),
        }
    return {
        "kind": "unknown",
        "stimulus_locked": None,
        "conditions": {name: "事件语义未识别" for name in event_id},
        "note": "事件语义未识别；峰值按事件锁时平均，不做因果或认知推断。",
    }


def _save_erp_figure(
    evoked_by_condition: dict[str, Any],
    window: tuple[float, float],
    out_dir: str | Path | None,
) -> list[dict[str, str]]:
    if out_dir is None or not evoked_by_condition:
        return []
    import matplotlib.pyplot as plt
    figure, axis = plt.subplots(figsize=(9, 4))
    for condition, evoked in evoked_by_condition.items():
        axis.plot(
            evoked.times * 1000,
            evoked.data.mean(axis=0) * 1e6,
            linewidth=1.0, label=str(condition),
        )
    axis.axvspan(
        window[0] * 1000, window[1] * 1000,
        color="gray", alpha=0.15, label="peak search window",
    )
    axis.axvline(0.0, color="gray", linewidth=0.6, linestyle="--")
    axis.set_xlabel("time (ms)")
    axis.set_ylabel("amplitude (µV, channel mean)")
    axis.set_title("ERP 条件平均波形")
    axis.legend(fontsize=8)
    return save_figure(
        figure, out_dir, "S13_erp.png",
        "ERP 条件平均波形（µV–ms，搜索窗阴影）",
    )


def run(
    data: Any,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
    figures_dir: str | Path | None = None,
) -> tuple[dict[str, Any] | None, StepRecord]:
    with Timer() as timer:
        window = tuple(get(config, "erp.peak_search_window"))
        min_trials = int(get(config, "erp.min_trials"))
        baseline = tuple(get(config, "erp.baseline"))
        if len(window) != 2 or not window[0] < window[1]:
            raise ParamError(
                f"ERP 峰值搜索窗非法：{list(window)}，要求 start < end。请修改后重试。"
            )
        if len(baseline) != 2 or not baseline[0] < baseline[1]:
            raise ParamError(
                f"ERP 基线区间非法：{list(baseline)}，要求 start < end。请修改后重试。"
            )
        if min_trials < 1:
            raise ParamError(
                f"ERP 最小 trial 数必须 ≥ 1，当前为 {min_trials}。请修改后重试。"
            )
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
        context = meta.get("baseline_context") or {}
        context_applied = bool(context.get("baseline_applied_by_tool"))
        context_window = context.get("baseline_window")
        baseline_by_tool = False
        baseline_source = "input" if input_baseline is not None else "tool_applied"
        effective_baseline = input_baseline
        baseline_note = ""
        working = data
        if context_applied:
            baseline_source = "tool_applied"
            baseline_by_tool = True
            effective_baseline = list(context_window or baseline)
            baseline_note = (
                f"S11 已按配置施加基线 {effective_baseline} s，ERP 未重复施加。"
            )
        elif input_baseline is not None:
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
        evoked_by_condition: dict[str, Any] = {}
        empty_conditions: list[str] = []
        for condition in working.event_id:
            subset = working[condition]
            n_trials = len(subset)
            if n_trials == 0:
                empty_conditions.append(condition)
                conditions[condition] = {
                    "n_trials": 0,
                    "meets_min_trials": False,
                    "peaks": [],
                    "split_half_reliability": None,
                    "sme_uv": None,
                    "empty_condition": True,
                    "note": "该条件无保留 epoch，未计算平均波形。",
                }
                continue
            evoked = subset.average()
            evoked_by_condition[condition] = evoked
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
            reliability = split_half_reliability(subset, window)
            sme = sme_mean_amplitude(subset, window)
            conditions[condition] = {
                "n_trials": n_trials,
                "meets_min_trials": reliable,
                "peaks": peaks,
                "split_half_reliability": reliability,
                "sme_uv": sme,
                "empty_condition": False,
            }

        all_reliability = [c["split_half_reliability"] for c in conditions.values() if c["split_half_reliability"] is not None]
        all_sme = [c["sme_uv"] for c in conditions.values() if c["sme_uv"] is not None]
        per_condition = {
            name: {
                "M-ERP-01": data["split_half_reliability"],
                "M-ERP-02": data["sme_uv"],
                "n_trials": data["n_trials"],
                "meets_min_trials": data["meets_min_trials"],
                "peaks": data["peaks"],
                "empty_condition": data.get("empty_condition", False),
            }
            for name, data in conditions.items()
        }
        semantics = event_semantics(dict(working.event_id))
        figures = _save_erp_figure(evoked_by_condition, window, figures_dir)
        result = {
            "conditions": conditions,
            "per_condition": per_condition,
            "aggregation": "mean_across_conditions",
            "event_semantics": semantics,
            "peak_search_window": list(window),
            "baseline": list(baseline),
            "input_baseline": input_baseline,
            "baseline_applied": effective_baseline,
            "baseline_applied_by_tool": baseline_by_tool,
            "baseline_source": baseline_source,
            "min_trials": min_trials,
            "n_conditions": len(conditions),
            "empty_conditions": empty_conditions,
            "interpretation_allowed": {
                name: bool(c["meets_min_trials"]) for name, c in conditions.items()
            },
        }
        insufficient = [
            name for name, c in conditions.items()
            if c["n_trials"] > 0 and not c["meets_min_trials"]
        ]
        status = "degraded" if (
            insufficient or empty_conditions or baseline_source == "unavailable"
        ) else "ok"
        reason = (
            f"按 {len(conditions)} 个条件平均，{baseline_note}搜索窗 {list(window)} s。"
            + (f" 条件 {insufficient} 的 trial 数低于 {min_trials}，拒绝解读。" if insufficient else "")
            + (
                f" 条件 {empty_conditions} 无保留 epoch，未计算平均波形，其他条件继续。"
                if empty_conditions else ""
            )
        )
        record = StepRecord(
            step_id="S13_erp", order=order, name="ERP 分析", requirement="FR-05",
            params={**params, "event_id": dict(working.event_id)},
            status=status, reason=reason,
            metrics_before={"n_epochs": len(data)},
            metrics_after={
                "M-ERP-01": float(np.mean(all_reliability)) if all_reliability else None,
                "M-ERP-02": float(np.mean(all_sme)) if all_sme else None,
                "aggregation": "mean_across_conditions",
                "per_condition": per_condition,
                "peak_search_window": list(window),
                "event_semantics": semantics,
                "insufficient_conditions": insufficient,
                "empty_conditions": empty_conditions,
                "baseline_source": baseline_source,
                "baseline_applied_by_tool": baseline_by_tool,
                "baseline_applied": effective_baseline,
            },
            figures=figures,
            duration_s=timer.elapsed, input_hash=input_hash,
            output_hash=fingerprint(working), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return result, record