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

    figure, axes = plt.subplots(1, 3, figsize=(12, 3.5), constrained_layout=True)
    axes[0].bar(["保留", "拒绝"], [n_keep, max(0, n_total - n_keep)], color=["#4a7ebb", "#c0392b"])
    axes[0].set_title("候选 epoch 保留/拒绝")
    axes[0].set_ylabel("count")
    reasons = list(distribution.items())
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

        epochs = mne.Epochs(
            raw, events, event_id=event_id, tmin=tmin, tmax=tmax,
            baseline=baseline, reject=dict(eeg=reject_uv * 1e-6),
            preload=True, reject_by_annotation=True, verbose="ERROR",
        )
        n_total = len(events)
        n_keep = len(epochs)
        distribution = rejection_distribution(epochs.drop_log)
        condition_counts = {
            name: int(np.sum(epochs.events[:, 2] == code))
            for name, code in event_id.items()
        }
        figures = _save_epoch_figure(
            n_total, n_keep, distribution, condition_counts, figures_dir
        )
        record = StepRecord(
            step_id="S11_epoch", order=order, name="分段", requirement="FR-03",
            params={
                **params, "event_id": event_id,
                "baseline_source": "tool_applied",
                "baseline_applied_by_tool": True,
            },
            status="ok",
            reason=(
                f"按事件 {list(event_id)} 分段 [{tmin}, {tmax}] s，基线 {list(baseline)} s，"
                f"保留 {n_keep}/{n_total} 个 epoch。"
            ),
            metrics_before={"n_candidate_epochs": n_total},
            metrics_after={
                "M-EPO-01": epoch_retention(n_keep, n_total),
                "M-EPO-02": distribution,
                "n_keep": n_keep,
                "n_total": n_total,
                "event_id": event_id,
            },
            figures=figures,
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(epochs), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return epochs, record