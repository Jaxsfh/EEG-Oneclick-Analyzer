"""S11 分段（FR-03）。规范来源：specs/02-pipeline.md 3.6。

降级路径：无事件 → skipped；输入已是分段数据 → skipped（计划书 5.4）。
"""

from __future__ import annotations

from typing import Any

import mne

from core.config import get
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from metrics.values import epoch_retention, rejection_distribution


def run_epoch(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
) -> tuple[Any, StepRecord]:
    with Timer() as timer:
        tmin = float(get(config, "preprocess.epoch.tmin"))
        tmax = float(get(config, "preprocess.epoch.tmax"))
        baseline = tuple(get(config, "preprocess.epoch.baseline"))
        reject_uv = float(get(config, "preprocess.epoch.reject_peak_to_peak_uv"))
        enabled = bool(get(config, "preprocess.epoch.enabled"))
        params = {
            "tmin": tmin, "tmax": tmax, "baseline": list(baseline),
            "reject_peak_to_peak_uv": reject_uv, "enabled": enabled,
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
        record = StepRecord(
            step_id="S11_epoch", order=order, name="分段", requirement="FR-03",
            params={**params, "event_id": event_id},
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
            duration_s=timer.elapsed, input_hash=fingerprint(raw),
            output_hash=fingerprint(epochs), software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return epochs, record