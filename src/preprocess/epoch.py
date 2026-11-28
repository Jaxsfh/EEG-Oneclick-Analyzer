"""S11 分段（FR-03）。规范来源：specs/02-pipeline.md 3.6。

降级路径：无事件 → skipped；输入已是分段数据 → skipped（计划书 5.4）。
"""

from __future__ import annotations

from typing import Any

import mne
import numpy as np

from core.config import get
from core.figures import save_figure
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from metrics.values import epoch_retention, rejection_distribution
from preprocess.filters import ParamError

EVENT_REPEATED_POLICIES = ("drop", "merge", "error")
_DROP_REASON_LABELS = {
    "NO_DATA": "窗口超出数据范围",
    "TOO_SHORT": "数据段过短",
    "DROP DUPLICATE": "同采样点重复事件",
    "MERGE DUPLICATE": "同采样点重复事件",
    "BAD_ACQ_SKIP": "采集坏段标注",
    "BAD_boundary": "边界标注",
}


def _drop_reason_label(reason: str) -> str:
    if reason in _DROP_REASON_LABELS:
        return _DROP_REASON_LABELS[reason]
    return f"峰峰值超阈值（通道 {reason}）"


def _aggregate_drop_reasons(distribution: dict[str, int]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for reason, count in distribution.items():
        label = _drop_reason_label(str(reason))
        counts[label] = counts.get(label, 0) + int(count)
    return counts


def _format_drop_reasons(distribution: dict[str, int]) -> str:
    counts = _aggregate_drop_reasons(distribution)
    if not counts:
        return "未记录拒绝原因"
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return "、".join(f"{label} {count}" for label, count in ordered)


def _event_labels(codes: list[int], event_id: dict[str, int]) -> list[str]:
    names_by_code: dict[int, list[str]] = {}
    for name, code in event_id.items():
        names_by_code.setdefault(int(code), []).append(str(name))
    labels: set[str] = set()
    for code in codes:
        labels.update(names_by_code.get(int(code), [str(code)]))
    return sorted(labels)


def _detect_repeated_events(events: np.ndarray, event_id: dict[str, int]) -> dict[str, Any]:
    """统计同采样点首个之外的事件数；drop 策略下该数即丢弃数。"""
    counts: dict[int, int] = {}
    for sample in events[:, 0]:
        key = int(sample)
        counts[key] = counts.get(key, 0) + 1
    duplicated_samples = {sample for sample, count in counts.items() if count > 1}
    seen: set[int] = set()
    repeated_codes: list[int] = []
    involved_codes: list[int] = []
    for event in events:
        sample = int(event[0])
        code = int(event[2])
        if sample not in duplicated_samples:
            continue
        involved_codes.append(code)
        if sample in seen:
            repeated_codes.append(code)
        else:
            seen.add(sample)
    return {
        "n_repeated_events": len(repeated_codes),
        "n_repeated_event_samples": len(duplicated_samples),
        "repeated_event_labels": _event_labels(involved_codes, event_id),
    }


def _repeated_event_param_error(
    event_repeated: str, repeated: dict[str, Any]
) -> ParamError:
    labels = "、".join(repeated["repeated_event_labels"]) or "无"
    return ParamError(
        f"分段参数 event_repeated=\"{event_repeated}\" 与数据冲突："
        f"检测到 {repeated['n_repeated_events']} 个同采样点重复事件"
        f"（涉及 {repeated['n_repeated_event_samples']} 个采样点；标签：{labels}）。"
        "请改为 drop 或 merge，或清理事件标注后重试。"
    )


def _save_epoch_figure(
    n_total: int,
    n_keep: int,
    distribution: dict[str, int],
    condition_counts: dict[str, int],
    out_dir: str | Path | None,
) -> list[dict[str, str]]:
    if out_dir is None:
        return []
    import matplotlib.pyplot as plt

    if n_keep == 0:
        figure, axis = plt.subplots(figsize=(7.5, 3.5), constrained_layout=True)
        counts = _aggregate_drop_reasons(distribution)
        if counts:
            ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
            labels = [label for label, _ in ordered]
            values = [value for _, value in ordered]
            axis.barh(labels, values, color="#c0392b")
            axis.set_xlabel("丢弃事件数")
            axis.set_title("epoch 全部被拒绝：丢弃原因")
        else:
            axis.text(
                0.5, 0.5, "全部候选 epoch 被拒绝；未记录原因",
                ha="center", va="center", transform=axis.transAxes,
            )
            axis.set_axis_off()
        return save_figure(
            figure, out_dir, "S11_epoch.png",
            "分段全部被拒绝的丢弃原因统计",
        )

    figure, axes = plt.subplots(1, 3, figsize=(12, 3.5), constrained_layout=True)
    axes[0].bar(["保留", "拒绝"], [n_keep, max(0, n_total - n_keep)], color=["#4a7ebb", "#c0392b"])
    axes[0].set_title("候选 epoch 保留/拒绝")
    axes[0].set_ylabel("count")
    reasons = list(_aggregate_drop_reasons(distribution).items())
    if reasons:
        axes[1].bar([key for key, _ in reasons], [value for _, value in reasons], color="#e67e22")
        axes[1].tick_params(axis="x", rotation=30, labelsize=7)
    else:
        axes[1].text(0.5, 0.5, "无拒绝原因", ha="center", va="center", transform=axes[1].transAxes)
    axes[1].set_title("拒绝原因分布")
    axes[1].set_ylabel("count")
    if condition_counts:
        axes[2].bar(list(condition_counts), list(condition_counts.values()), color="#27ae60")
        axes[2].tick_params(axis="x", rotation=30, labelsize=7)
    else:
        axes[2].text(0.5, 0.5, "无保留试次", ha="center", va="center", transform=axes[2].transAxes)
    axes[2].set_title("保留试次按条件")
    axes[2].set_ylabel("count")
    return save_figure(
        figure, out_dir, "S11_epoch.png",
        "分段保留、拒绝原因与条件试次概览",
    )


def run_epoch(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
    figures_dir: str | Path | None = None,
) -> tuple[Any, StepRecord]:
    with Timer() as timer:
        tmin = float(get(config, "preprocess.epoch.tmin"))
        tmax = float(get(config, "preprocess.epoch.tmax"))
        baseline_value = get(config, "preprocess.epoch.baseline")
        if not baseline_value or len(baseline_value) != 2:
            raise ParamError("分段基线必须为 [start, end] 两元素区间。请修改后重试。")
        baseline = (float(baseline_value[0]), float(baseline_value[1]))
        reject_uv = float(get(config, "preprocess.epoch.reject_peak_to_peak_uv"))
        enabled = bool(get(config, "preprocess.epoch.enabled"))
        event_repeated = get(config, "preprocess.epoch.event_repeated")
        if event_repeated not in EVENT_REPEATED_POLICIES:
            raise ParamError(
                f"分段参数 event_repeated={event_repeated!r} 非法；"
                "合法值为 drop、merge、error。请修改后重试。"
            )
        if tmin >= tmax:
            raise ParamError(
                f"分段窗口非法：tmin={tmin} 必须小于 tmax={tmax}。请修改后重试。"
            )
        if baseline[0] >= baseline[1]:
            raise ParamError(
                f"基线区间非法：start={baseline[0]} 必须小于 end={baseline[1]}。"
            )
        if baseline[0] < tmin or baseline[1] > tmax:
            raise ParamError(
                f"基线区间 {list(baseline)} 必须落在分段窗口 [{tmin}, {tmax}] 内。"
            )
        if reject_uv < 0:
            raise ParamError(
                f"峰峰值拒绝阈值必须 ≥ 0 µV，当前为 {reject_uv}。请修改后重试。"
            )
        params = {
            "tmin": tmin, "tmax": tmax, "baseline": list(baseline),
            "reject_peak_to_peak_uv": reject_uv, "enabled": enabled,
            "event_repeated": event_repeated,
            "baseline_source": None, "baseline_applied_by_tool": False,
        }

        def skipped(reason: str) -> tuple[Any, StepRecord]:
            record = StepRecord(
                step_id="S11_epoch", order=order, name="分段", requirement="FR-03",
                params=params, status="skipped", reason=reason,
                metrics_after={"M-EPO-01": None, "M-EPO-02": {}},
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(raw), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return raw, record

        if not enabled:
            return skipped("配置 preprocess.epoch.enabled=false，未执行分段。")
        if meta["is_epoched"]:
            return skipped("输入已是分段数据（SET epochs），跳过分段步骤。")
        if int(meta["n_events"]) == 0:
            return skipped("数据无事件标记，无法分段；ERP 分析将置灰。")

        events, event_id = mne.events_from_annotations(raw, verbose="ERROR")
        configured = get(config, "preprocess.epoch.event_id")
        if configured:
            event_id = {k: v for k, v in event_id.items() if k in configured}
            events = events[[i for i, e in enumerate(events) if e[2] in event_id.values()]]
        if len(events) == 0:
            return skipped("按配置筛选后无可用事件，无法分段。")

        repeated = _detect_repeated_events(events, event_id)
        if event_repeated == "error" and repeated["n_repeated_events"] > 0:
            raise _repeated_event_param_error(event_repeated, repeated)
        try:
            epochs = mne.Epochs(
                raw, events, event_id=event_id, tmin=tmin, tmax=tmax,
                baseline=baseline, reject=dict(eeg=reject_uv * 1e-6),
                preload=True, reject_by_annotation=True,
                event_repeated=event_repeated, verbose="ERROR",
            )
        except RuntimeError as exc:
            if "Event time samples were not unique" in str(exc):
                raise _repeated_event_param_error(event_repeated, repeated) from exc
            raise
        n_total = len(events)
        n_keep = len(epochs)
        epoch_conditions = dict(epochs.event_id)
        distribution = rejection_distribution(epochs.drop_log)
        condition_counts = {
            name: int(np.sum(epochs.events[:, 2] == code))
            for name, code in epoch_conditions.items()
        }
        empty_conditions = [
            name for name, count in condition_counts.items() if count == 0
        ]
        figures = _save_epoch_figure(
            n_total, n_keep, distribution, condition_counts, figures_dir
        )
        status = "ok"
        reason = (
            f"按事件 {list(epoch_conditions)} 分段 [{tmin}, {tmax}] s，"
            f"基线 {list(baseline)} s，保留 {n_keep}/{n_total} 个 epoch。"
        )
        metrics_after = {
            "M-EPO-01": epoch_retention(n_keep, n_total),
            "M-EPO-02": distribution,
            "n_keep": n_keep,
            "n_total": n_total,
            "event_id": epoch_conditions,
        }
        n_repeated = repeated["n_repeated_events"]
        if n_repeated > 0:
            labels = "、".join(repeated["repeated_event_labels"]) or "无"
            metrics_after.update({
                "n_repeated_events": n_repeated,
                "n_repeated_event_samples": repeated["n_repeated_event_samples"],
                "repeated_event_labels": repeated["repeated_event_labels"],
            })
            if event_repeated == "drop":
                metrics_after["n_repeated_events_dropped"] = n_repeated
                status = "degraded"
                reason += (
                    f" 检测到 {n_repeated} 个同采样点重复事件"
                    f"（涉及 {repeated['n_repeated_event_samples']} 个采样点；标签：{labels}），"
                    "已按 drop 策略保留首个并丢弃其余。"
                )
            elif event_repeated == "merge":
                status = "degraded"
                reason += (
                    f" 检测到 {n_repeated} 个同采样点重复事件"
                    f"（涉及 {repeated['n_repeated_event_samples']} 个采样点；标签：{labels}），"
                    "已按 merge 策略合并为组合事件。"
                )
        if empty_conditions:
            metrics_after["empty_conditions"] = empty_conditions
            status = "degraded"
            if n_keep == 0:
                reason += (
                    f" 所有候选 epoch 均被丢弃（{_format_drop_reasons(distribution)}）。"
                    "请检查数据伪迹、事件位置或边界标注；必要时在专家模式调整分段窗口"
                    "或峰峰值拒绝阈值后重试。"
                )
            else:
                reason += (
                    f" 条件 {'、'.join(empty_conditions)} 的保留试次为 0，"
                    "ERP 将跳过该条件。"
                )
        record = StepRecord(
            step_id="S11_epoch", order=order, name="分段", requirement="FR-03",
            params={
                **params, "event_id": epoch_conditions,
                "baseline_source": "tool_applied",
                "baseline_applied_by_tool": True,
            },
            status=status, reason=reason,
            metrics_before={"n_candidate_epochs": n_total},
            metrics_after=metrics_after,
            figures=figures,
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(epochs), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return epochs, record