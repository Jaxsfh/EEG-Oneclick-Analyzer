"""S14 质量指标汇总与红黄绿评级（FR-07）。

规范来源：specs/03-validation.md 第 1 节。
硬约束：覆盖 18 项指标；每项展示取值 + 阈值 + 评级 + 可配置标记；**禁止单一黑箱总分**。
"""

from __future__ import annotations

import hashlib
from typing import Any

from core.config import get
from core.step_record import StepRecord, Timer, software_versions

METRIC_REGISTRY: dict[str, dict[str, str]] = {
    "M-HC-01": {"name": "坏道比例（用于插值的坏道）", "unit": "比例", "step": "S05_bads_detect"},
    "M-HC-02": {"name": "平坦通道数", "unit": "个", "step": "S02_healthcheck"},
    "M-HC-03": {"name": "高噪声通道最大方差 z", "unit": "无量纲", "step": "S02_healthcheck"},
    "M-HC-04": {"name": "有效时长", "unit": "s", "step": "S02_healthcheck"},
    "M-FIL-01": {"name": "工频峰衰减量（联合效果）", "unit": "dB", "step": "S04_bandpass"},
    "M-FIL-02": {"name": "通带内谱形保留", "unit": "无量纲", "step": "S04_bandpass"},
    "M-BAD-01": {"name": "插值通道与邻近通道相关性", "unit": "无量纲", "step": "S06_bads_interpolate"},
    "M-ICA-01": {"name": "剔除成分数", "unit": "个", "step": "S10_ica_apply"},
    "M-ICA-02": {"name": "剔除成分的分类概率", "unit": "概率", "step": "S10_ica_apply"},
    "M-ICA-03": {"name": "前额通道方差下降比", "unit": "比例", "step": "S10_ica_apply"},
    "M-ICA-04": {"name": "被剔除的 EOG 相关方差", "unit": "V²", "step": "S10_ica_apply"},
    "M-ICA-05": {"name": "剩余方差保留率", "unit": "比例", "step": "S10_ica_apply"},
    "M-EPO-01": {"name": "epoch 保留率", "unit": "比例", "step": "S11_epoch"},
    "M-EPO-02": {"name": "拒绝原因分布", "unit": "计数", "step": "S11_epoch"},
    "M-PSD-01": {"name": "1/f 拟合优度（中位数）", "unit": "无量纲", "step": "S12_spectrum"},
    "M-PSD-02": {"name": "alpha 窗内最大谱峰高度", "unit": "dB", "step": "S12_spectrum"},
    "M-ERP-01": {"name": "奇偶 trial 分半信度（跨条件均值）", "unit": "无量纲", "step": "S13_erp"},
    "M-ERP-02": {"name": "标准化测量误差 SME（平均波幅口径，跨条件均值）", "unit": "µV", "step": "S13_erp"},
}

RATINGS = ("green", "yellow", "red", "info", "unavailable")


def _scalar(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def rate_value(value: Any, spec: dict[str, Any] | None) -> str:
    if value is None:
        return "unavailable"
    if spec is None:
        return "info"
    number = _scalar(value)
    if number is None:
        return "unavailable"
    green = float(spec["green"])
    yellow = float(spec["yellow"])
    if spec["direction"] == "higher":
        if number >= green:
            return "green"
        if number >= yellow:
            return "yellow"
        return "red"
    if number <= green:
        return "green"
    if number <= yellow:
        return "yellow"
    return "red"


def _ica02_value(metrics: dict[str, Any]) -> Any:
    detail = metrics.get("M-ICA-02")
    if not isinstance(detail, list) or not detail:
        return None
    probabilities = [item.get("proba") for item in detail if isinstance(item, dict)]
    probabilities = [p for p in probabilities if isinstance(p, (int, float))]
    return min(probabilities) if probabilities else None


def build_table(records: list[StepRecord], config: dict[str, Any]) -> list[dict[str, Any]]:
    by_step = {record.step_id: record for record in records}
    thresholds = get(config, "metrics.thresholds")
    informational = set(get(config, "metrics.informational"))
    table: list[dict[str, Any]] = []

    for metric_id, meta in METRIC_REGISTRY.items():
        record = by_step.get(meta["step"])
        metrics = record.metrics_after if record else {}
        if metric_id == "M-ICA-02":
            value = _ica02_value(metrics)
        else:
            value = metrics.get(metric_id)
        spec = None if metric_id in informational else thresholds.get(metric_id)
        rating = rate_value(value, spec)
        calibrated = bool(spec.get("calibrated", False)) if spec else False
        reason = None
        if rating == "unavailable":
            reason = (
                metrics.get(f"{metric_id}_unavailable_reason")
                or metrics.get("no_eog_limitation_note")
                or (record.reason if record and record.status != "ok" else None)
                or "该步骤未产出此指标（跳过、降级或输入不适用）。"
            )
        table.append({
            "metric_id": metric_id,
            "name": meta["name"],
            "unit": meta["unit"],
            "step_id": meta["step"],
            "value": value,
            "thresholds": spec,
            "rating": rating,
            "configurable": True,
            "calibrated": calibrated,
            "calibration_note": "已校准" if calibrated else "占位阈值，未校准",
            "unavailable_reason": reason,
        })
    return table


def run(
    records: list[StepRecord], config: dict[str, Any], order: int
) -> tuple[dict[str, Any], StepRecord]:
    with Timer() as timer:
        table = build_table(records, config)
        counts = {rating: sum(1 for row in table if row["rating"] == rating) for rating in RATINGS}
        missing = [m for m in METRIC_REGISTRY if m not in {row["metric_id"] for row in table}]
        uncalibrated = sum(
            1 for row in table if row["thresholds"] and not row["calibrated"]
        )
        result = {
            "table": table,
            "rating_counts": counts,
            "n_metrics": len(table),
            "coverage_complete": not missing,
            "missing_metrics": missing,
            "uncalibrated_threshold_count": uncalibrated,
            "has_single_total_score": False,
        }
        aggregate = hashlib.sha256(
            "|".join(r.output_hash for r in records).encode()
        ).hexdigest()
        record = StepRecord(
            step_id="S14_metrics", order=order, name="质量指标与评级", requirement="FR-07",
            params={"n_metrics": len(METRIC_REGISTRY), "informational": sorted(set(get(config, "metrics.informational")))},
            status="ok" if not missing else "failed",
            reason=(
                f"覆盖 {len(table)}/{len(METRIC_REGISTRY)} 项指标；评级分布 {counts}。"
                "每项均展示取值、阈值与可配置标记，不输出单一总分。"
                if not missing else f"指标覆盖不全，缺失 {missing}。"
            ),
            metrics_after={
                "rating_counts": counts,
                "coverage_complete": not missing,
                "uncalibrated_threshold_count": uncalibrated,
            },
            duration_s=timer.elapsed,
            input_hash=aggregate, output_hash=aggregate, software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return result, record