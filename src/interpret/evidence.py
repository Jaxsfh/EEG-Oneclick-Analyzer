"""解读证据的合法性校验与取值解析（审查 02 M7；批次 3 报告交叉校验的基础）。

规范来源：specs/04-interpretation.md §1「证据路径合法性」。
证据只允许指向 18 项指标、per_condition 单条件指标，或真实存在于
步骤记录 / 分析字典 / 元信息 / 配置中的路径。
"""

from __future__ import annotations

import math
import re
from typing import Any

from metrics.rating import METRIC_REGISTRY

ALLOWED_METRIC_IDS = frozenset(METRIC_REGISTRY)

_PATTERNS = (
    re.compile(r"^per_condition\.[^.]+\.M-ERP-0[12]$"),
    re.compile(r"^spectrum\.band_power_relative\.(delta|theta|alpha|beta|gamma)$"),
    re.compile(r"^spectrum\.alpha_peaks\.[^.]+$"),
    re.compile(r"^erp\.conditions\.[^.]+\.(n_trials|peaks\.[^.]+)$"),
    re.compile(r"^erp\.(min_trials|peak_search_window)$"),
    re.compile(r"^meta\.[^.]+$"),
    re.compile(r"^summary\.[^.]+$"),
    re.compile(r"^metrics\.[^.]+$"),
    re.compile(r"^config\..+$"),
    re.compile(r"^record\.[^.]+\.(status|reason)$"),
)


class EvidenceError(ValueError):
    """证据编号非法或字段无法解析。"""


def is_legal_metric_id(metric_id: str) -> bool:
    if metric_id in ALLOWED_METRIC_IDS:
        return True
    return any(pattern.match(metric_id) for pattern in _PATTERNS)


def _mean(values: list[Any]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return sum(numbers) / len(numbers) if numbers else None


def _walk(node: Any, parts: list[str]) -> Any:
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            raise EvidenceError(f"路径不存在：{'.'.join(parts)}")
        node = node[part]
    return node


def _table_row(result: Any, metric_id: str) -> dict[str, Any]:
    for row in result.analysis.get("metrics", {}).get("table", []):
        if row.get("metric_id") == metric_id:
            return row
    raise EvidenceError(f"指标表中没有 {metric_id}")


def _metric_field(result: Any, metric_id: str, field: str) -> Any:
    row = _table_row(result, metric_id)
    if field == "value":
        return row.get("value")
    if field == "threshold":
        return (row.get("thresholds") or {}).get("yellow")
    record = next(
        (
            item for item in result.records
            if item.step_id == (METRIC_REGISTRY.get(metric_id) or {}).get("step")
        ),
        None,
    )
    if record is None:
        raise EvidenceError(f"{metric_id} 没有对应步骤记录")
    metrics = record.metrics_after or {}
    if metric_id == "M-ICA-02" and field == "detail":
        return metrics.get("M-ICA-02")
    if field in metrics:
        return metrics[field]
    raise EvidenceError(f"{metric_id} 的字段 {field} 不存在于步骤记录")


def _per_condition(result: Any, metric_id: str, field: str) -> Any:
    _, condition, key = metric_id.split(".")
    erp = result.analysis.get("erp") or {}
    values = (erp.get("per_condition") or {}).get(condition)
    if values is None:
        raise EvidenceError(f"ERP 缺少条件 {condition}")
    if field not in ("value", key):
        raise EvidenceError(f"{metric_id} 不支持字段 {field}")
    return values.get(key)


def _spectrum(result: Any, metric_id: str, field: str) -> Any:
    spectrum = result.analysis.get("spectrum") or {}
    parts = metric_id.split(".")
    if parts[1] == "band_power_relative":
        band = parts[2]
        values = (spectrum.get("band_power_relative") or {}).get(band)
        if values is None:
            raise EvidenceError(f"频谱缺少频段 {band}")
        if field == "mean":
            return _mean(values)
        if field == "value":
            return values
        raise EvidenceError(f"频段 {band} 不支持字段 {field}")
    channel = parts[2]
    peaks = [
        peak for peak in spectrum.get("alpha_peaks") or []
        if peak.get("channel") == channel
    ]
    if not peaks:
        raise EvidenceError(f"没有通道 {channel} 的 alpha 峰")
    peak = peaks[0]
    if field not in peak:
        raise EvidenceError(f"alpha 峰没有字段 {field}")
    return peak[field]


def _erp(result: Any, metric_id: str, field: str) -> Any:
    erp = result.analysis.get("erp") or {}
    parts = metric_id.split(".")
    if parts[1] == "conditions":
        condition = parts[2]
        data = (erp.get("conditions") or {}).get(condition)
        if data is None:
            raise EvidenceError(f"ERP 缺少条件 {condition}")
        if len(parts) == 4 and parts[3] == "n_trials":
            if field not in ("value", "n_trials"):
                raise EvidenceError(f"{metric_id} 不支持字段 {field}")
            return data.get("n_trials")
        if len(parts) == 5 and parts[3] == "peaks":
            channel = parts[4]
            peaks = [peak for peak in data.get("peaks") or [] if peak.get("channel") == channel]
            if not peaks:
                raise EvidenceError(f"条件 {condition} 没有通道 {channel} 的峰")
            if field not in peaks[0]:
                raise EvidenceError(f"峰没有字段 {field}")
            return peaks[0][field]
        raise EvidenceError(f"无法解析 {metric_id}")
    if len(parts) == 2 and parts[1] in ("min_trials", "peak_search_window"):
        if field not in ("value", parts[1]):
            raise EvidenceError(f"{metric_id} 不支持字段 {field}")
        return erp.get(parts[1])
    raise EvidenceError(f"无法解析 {metric_id}")


def resolve_evidence(result: Any, config: dict[str, Any], entry: dict[str, Any]) -> Any:
    """返回证据在真实结果中的取值；不存在则抛 EvidenceError。"""
    metric_id = str(entry["metric_id"])
    field = str(entry["field"])
    if not is_legal_metric_id(metric_id):
        raise EvidenceError(f"非法证据编号：{metric_id}")
    if metric_id in ALLOWED_METRIC_IDS:
        return _metric_field(result, metric_id, field)
    if metric_id.startswith("per_condition."):
        return _per_condition(result, metric_id, field)
    if metric_id.startswith("spectrum."):
        return _spectrum(result, metric_id, field)
    if metric_id.startswith("erp."):
        return _erp(result, metric_id, field)
    if metric_id.startswith("meta."):
        node = _walk(result.meta, metric_id.split(".")[1:])
        if field not in ("value", metric_id.split(".")[-1]):
            raise EvidenceError(f"{metric_id} 不支持字段 {field}")
        return node
    if metric_id.startswith("summary."):
        node = _walk(result.summary, metric_id.split(".")[1:])
        if field not in ("value", metric_id.split(".")[-1]):
            raise EvidenceError(f"{metric_id} 不支持字段 {field}")
        return node
    if metric_id.startswith("metrics."):
        node = _walk(result.analysis.get("metrics") or {}, metric_id.split(".")[1:])
        if field not in ("value", metric_id.split(".")[-1]):
            raise EvidenceError(f"{metric_id} 不支持字段 {field}")
        return node
    if metric_id.startswith("config."):
        node = _walk(config, metric_id.split(".")[1:])
        if field != "value":
            raise EvidenceError(f"{metric_id} 不支持字段 {field}")
        return node
    if metric_id.startswith("record."):
        _, step_id, attribute = metric_id.split(".")
        record = next(
            (item for item in result.records if item.step_id == step_id), None
        )
        if record is None:
            raise EvidenceError(f"没有步骤记录 {step_id}")
        if field not in ("value", attribute):
            raise EvidenceError(f"{metric_id} 不支持字段 {field}")
        return getattr(record, attribute)
    raise EvidenceError(f"无法解析 {metric_id}")


def values_match(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-12)
    return left == right