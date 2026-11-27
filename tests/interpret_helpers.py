"""解读测试共用的 PipelineResult 覆盖工具（不属于测试用例）。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any

from core.pipeline import PipelineResult


def _rebuild(result: PipelineResult, **changes: Any) -> PipelineResult:
    fields = {
        "data": result.data,
        "meta": result.meta,
        "summary": result.summary,
        "records": result.records,
        "config_snapshot": result.config_snapshot,
        "analysis": result.analysis,
        "processed_raw": result.processed_raw,
    }
    fields.update(changes)
    return PipelineResult(**fields)


def override_metric(result: PipelineResult, metric_id: str, value: Any) -> PipelineResult:
    analysis = deepcopy(result.analysis)
    for row in analysis["metrics"]["table"]:
        if row["metric_id"] == metric_id:
            row["value"] = value
    return _rebuild(result, analysis=analysis)


def override_record(
    result: PipelineResult,
    step_id: str,
    *,
    status: str | None = None,
    reason: str | None = None,
    metrics_after: dict[str, Any] | None = None,
) -> PipelineResult:
    records = []
    for record in result.records:
        if record.step_id != step_id:
            records.append(record)
            continue
        changes: dict[str, Any] = {}
        if status is not None:
            changes["status"] = status
        if reason is not None:
            changes["reason"] = reason
        if metrics_after is not None:
            changes["metrics_after"] = {**(record.metrics_after or {}), **metrics_after}
        records.append(replace(record, **changes))
    return _rebuild(result, records=records)


def override_meta(result: PipelineResult, **changes: Any) -> PipelineResult:
    return _rebuild(result, meta={**result.meta, **changes})


def override_summary(result: PipelineResult, **changes: Any) -> PipelineResult:
    return _rebuild(result, summary={**result.summary, **changes})


def override_analysis(result: PipelineResult, **changes: Any) -> PipelineResult:
    analysis = deepcopy(result.analysis)
    analysis.update(changes)
    return _rebuild(result, analysis=analysis)