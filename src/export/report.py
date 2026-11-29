"""FR-08 HTML 报告与 PDF 导出。

规范来源：specs/05-ui-report.md 第 2 节。
- 8 个必需章节；自包含 HTML（图片 base64）；
- 报告数值与步骤记录交叉校验，不一致则 ReportError（不输出可疑报告）；
- PDF 由 xhtml2pdf 渲染，缺失依赖/字体时抛 ReportError（HTML 仍可用）。
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import shutil
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import mne
from jinja2 import Environment, FileSystemLoader, select_autoescape

from core.config import get
from core.figures import FIGURE_DPI
from core.step_record import StepRecord, Timer, software_versions
from interpret.engine import build_interpret_record, interpret

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
SEMISYNTHETIC_PATH = (
    Path(__file__).resolve().parents[2] / "outputs" / "semisynthetic_validation.json"
)
PDF_GLYPH_SAMPLE = "脑电报告质量评级µ²≤≥−"
_PDF_FONT_LOCK = threading.Lock()


@dataclass(frozen=True)
class PdfFontSelection:
    normal: Path
    bold: Path


class ReportError(RuntimeError):
    """报告生成失败（数值不一致、PDF 不可用等）。"""


# --- 数值台账：每个展示数值登记来源，渲染后复核 ---

_MISSING = object()


class NumberLedger:
    def __init__(self, sources: dict[str, Any]):
        self.sources = sources
        self.entries: list[dict[str, Any]] = []

    def add(self, value: Any, source_path: str, kind: str = "num", digits: int = 2) -> str:
        if value is None:
            raise ReportError(f"报告数值来源为 None：{source_path}")
        text = _format(value, kind, digits)
        self.entries.append({"value": value, "source_path": source_path, "text": text})
        return text

    def verify(self) -> None:
        for entry in self.entries:
            actual = _resolve(self.sources, entry["source_path"])
            if actual is _MISSING:
                raise ReportError(f"报告数值缺少来源：{entry['source_path']}")
            if actual is None:
                raise ReportError(f"报告数值来源为 None：{entry['source_path']}")
            if not _close(actual, entry["value"]):
                raise ReportError(
                    f"报告数值与来源不一致：{entry['source_path']} 期望 {entry['value']}，实际 {actual}"
                )


def _resolve(sources: Any, path: str) -> Any:
    node = sources
    for part in path.split("."):
        if isinstance(node, dict):
            if part not in node:
                return _MISSING
            node = node[part]
        elif isinstance(node, list) and part.isdigit():
            index = int(part)
            if index >= len(node):
                return _MISSING
            node = node[index]
        else:
            return _MISSING
    return node


def _close(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-12)
    return left == right


def _format(value: Any, kind: str, digits: int) -> str:
    if value is None:
        return "不可用"
    if kind == "pct":
        return f"{float(value) * 100:.{digits}f}%"
    if kind == "sci":
        return f"{float(value):.{digits}e}"
    if kind == "int":
        return f"{int(value)}"
    if kind == "raw":
        return str(value)
    number = float(value)
    if number != 0.0 and abs(number) < 1e-4:
        return f"{number:.3e}"
    return f"{number:.{digits}f}"


# --- 交叉校验 ---

def _metric_from_record(record: Any, metric_id: str) -> Any:
    metrics = record.metrics_after or {}
    if metric_id == "M-ICA-02":
        detail = metrics.get("M-ICA-02")
        if isinstance(detail, list):
            probabilities = [
                item.get("proba") for item in detail
                if isinstance(item, dict) and isinstance(item.get("proba"), (int, float))
            ]
            return min(probabilities) if probabilities else None
        return None
    return metrics.get(metric_id)


def cross_check_metrics(table: list[dict[str, Any]], records: list[Any]) -> None:
    """指标表取值必须与对应步骤记录一致；来源缺失或 None 不一致即失败。"""
    by_step = {record.step_id: record for record in records}
    for row in table:
        record = by_step.get(row["step_id"])
        if record is None:
            raise ReportError(f"{row['metric_id']} 找不到来源步骤 {row['step_id']}")
        metrics = record.metrics_after or {}
        value = row.get("value")
        if row["metric_id"] == "M-ICA-02":
            if "M-ICA-02" not in metrics:
                if value is None and record.status in ("skipped", "disabled"):
                    continue
                raise ReportError(f"{row['metric_id']} 在 {row['step_id']} 记录中缺失")
        elif row["metric_id"] not in metrics:
            if value is None and record.status in ("skipped", "disabled"):
                continue
            raise ReportError(f"{row['metric_id']} 在 {row['step_id']} 记录中缺失")
        actual = _metric_from_record(record, row["metric_id"])
        if value is None:
            if actual is not None:
                raise ReportError(
                    f"{row['metric_id']} 表值为 None，但 {row['step_id']} 记录为 {actual}"
                )
            continue
        if actual is None:
            raise ReportError(
                f"{row['metric_id']} 来源为 None，但表值为 {value}"
            )
        if isinstance(actual, dict) and isinstance(value, dict):
            if actual != value:
                raise ReportError(f"{row['metric_id']} 与 {row['step_id']} 记录不一致")
            continue
        if not _close(value, actual):
            raise ReportError(
                f"{row['metric_id']} 表值 {value} 与 {row['step_id']} 记录 {actual} 不一致"
            )


def _cross_check_analysis_records(result: Any) -> None:
    """S12/S13 记录与分析字典必须一致；任一被篡改即失败。"""
    by_step = {record.step_id: record for record in result.records}
    spectrum = result.analysis.get("spectrum") or {}
    s12 = by_step.get("S12_spectrum")
    if s12 is not None:
        metrics = s12.metrics_after or {}
        for key in ("band_power_absolute_uv2", "band_power_relative", "aperiodic_fit", "alpha_peaks", "bands"):
            if key not in metrics:
                raise ReportError(f"S12_spectrum 记录缺少 {key}")
            expected = spectrum.get(key)
            if expected is None:
                if metrics[key] not in (None, {}, []):
                    raise ReportError(f"S12_spectrum.{key} 与频谱结果不一致")
            elif metrics[key] != expected:
                raise ReportError(f"S12_spectrum.{key} 与频谱结果不一致")

    erp = result.analysis.get("erp")
    s13 = by_step.get("S13_erp")
    if erp is not None:
        if s13 is None or "per_condition" not in (s13.metrics_after or {}):
            raise ReportError("S13_erp 记录缺少 per_condition")
        per_condition = s13.metrics_after["per_condition"]
        for condition, data in erp.get("conditions", {}).items():
            record = per_condition.get(condition)
            if record is None:
                raise ReportError(f"S13_erp 缺少条件 {condition}")
            pairs = (
                ("M-ERP-01", data.get("split_half_reliability")),
                ("M-ERP-02", data.get("sme_uv")),
                ("n_trials", data.get("n_trials")),
                ("peaks", data.get("peaks")),
            )
            for key, expected in pairs:
                if key not in record:
                    raise ReportError(f"S13_erp {condition} 记录缺少 {key}")
                if record[key] != expected:
                    raise ReportError(f"S13_erp {condition}.{key} 与 ERP 结果不一致")


# --- 图片 ---

def _image_data(path: str | Path | None) -> str | None:
    if not path:
        return None
    file_path = Path(path)
    if not file_path.exists():
        return None
    return base64.b64encode(file_path.read_bytes()).decode()


def _figure_to_data(figure: Any) -> str | None:
    buffer = io.BytesIO()
    figure.savefig(
        buffer, format="png", dpi=FIGURE_DPI, bbox_inches="tight", pad_inches=0.18
    )
    return base64.b64encode(buffer.getvalue()).decode()


def _psd_figure(spectrum: dict[str, Any]) -> str | None:
    freqs = spectrum.get("freqs") or []
    psd = spectrum.get("mean_psd") or []
    if not freqs or not psd:
        return None
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(7, 3), constrained_layout=True)
    axis.semilogy(freqs, psd, linewidth=1.0)
    axis.set_xlabel("frequency (Hz)")
    axis.set_ylabel("PSD (V²/Hz)")
    channels = spectrum.get("ch_names") or []
    title = f"平均 PSD（{len(channels)} 个可用 EEG 通道均值）" if channels else "平均 PSD"
    axis.set_title(title, fontsize=10, pad=8)
    data = _figure_to_data(figure)
    plt.close(figure)
    return data


def _erp_figure(result: Any) -> str | None:
    if not isinstance(result.data, mne.BaseEpochs) or len(result.data) == 0:
        return None
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    epochs = result.data
    figure, axis = plt.subplots(figsize=(7, 3))
    plotted = False
    for condition in epochs.event_id:
        subset = epochs[condition]
        if len(subset) == 0:
            continue
        evoked = subset.average()
        times = evoked.times * 1000
        axis.plot(times, evoked.data.mean(axis=0) * 1e6, linewidth=1.0, label=str(condition))
        plotted = True
    if not plotted:
        plt.close(figure)
        return None
    axis.axvline(0.0, color="gray", linewidth=0.6, linestyle="--")
    axis.set_xlabel("time (ms)")
    axis.set_ylabel("amplitude (uV, channel mean)")
    axis.set_title("condition averages")
    axis.legend(fontsize=7)
    data = _figure_to_data(figure)
    plt.close(figure)
    return data


# --- 报告上下文 ---

SPECTRUM_BANDS = ("delta", "theta", "alpha", "beta", "gamma")
PREPROCESS_STEPS = (
    "S02_healthcheck", "S03_notch", "S04_bandpass", "S05_bads_detect",
    "S06_bads_interpolate", "S07_rereference", "S08_ica_fit",
    "S09_ica_classify", "S10_ica_apply", "S11_epoch",
)

PAIR_LABELS = {
    "input_is_epoched": "输入已分段",
    "flat_std_uv": "平坦判据 (µV)",
    "flat_min_duration_s": "平坦最短时长 (s)",
    "noisy_z_threshold": "高噪声 z 阈值",
    "M-HC-02": "平坦通道数",
    "M-HC-03": "M-HC-03 最大方差 z",
    "M-HC-03_unavailable_reason": "M-HC-03 不可用原因",
    "M-HC-04": "M-HC-04 有效时长 (s)",
    "raw_screen_ratio": "初筛坏道比例",
    "freqs": "目标频率 (Hz)",
    "width_hz": "带宽 (Hz)",
    "enabled": "启用",
    "nyquist": "Nyquist (Hz)",
    "applied_freqs": "已应用频率 (Hz)",
    "disabled_freqs": "自动禁用频率 (Hz)",
    "l_freq": "低切 (Hz)",
    "h_freq": "高切 (Hz)",
    "method": "方法",
    "fir_design": "FIR 设计",
    "M-FIL-01": "M-FIL-01 工频衰减 (dB)",
    "M-FIL-02": "M-FIL-02 波形保持相关",
    "z_threshold": "坏道 z 阈值",
    "z_threshold_source": "z 阈值来源",
    "corr_threshold": "邻域相关阈值",
    "bads_kind": "坏道用途",
    "bads_for_interpolation": "用于插值的坏道",
    "M-HC-01": "M-HC-01 用于插值的坏道比例",
    "n_bad": "坏道数",
    "n_total": "通道总数",
    "low_correlation_channels": "低相关通道",
    "all_channels_bad": "全部通道为坏道",
    "interpolate": "启用插值",
    "interpolate_method": "插值方法",
    "min_neighbors": "最少邻域数",
    "n_neighbors_for_metric": "指标邻域数",
    "M-BAD-01": "M-BAD-01 插值后邻域相关最小值",
    "interpolated_channels": "已插值通道",
    "not_interpolated": "未插值通道",
    "neighbor_correlations": "邻域相关",
    "excluded_bads": "排除的坏道",
    "reference": "参考",
    "n_excluded_bads": "排除坏道数",
    "n_components": "成分数",
    "requested_n_components": "请求成分数",
    "random_state": "随机种子",
    "max_iter": "最大迭代",
    "fit_highpass_hz": "拟合高通 (Hz)",
    "min_channels": "最低通道数",
    "n_eeg_channels": "EEG 通道数",
    "requested_method": "请求方法",
    "used_method": "使用方法",
    "ic_threshold": "ICLabel 剔除阈值",
    "iclabel_min_channels": "ICLabel 最低通道数",
    "rule_corr_threshold": "规则法相关阈值",
    "rule_kurtosis_threshold": "规则法峰度阈值",
    "reject_classes": "剔除类别",
    "M-ICA-01": "M-ICA-01 剔除成分数",
    "M-ICA-02": "M-ICA-02 剔除成分概率",
    "model_name": "模型名称",
    "model_version": "模型版本",
    "iclabel_weight": "ICLabel 权重信息",
    "excluded_components": "剔除成分",
    "M-ICA-03": "M-ICA-03 前额方差下降比",
    "M-ICA-04": "M-ICA-04 被剔除的 EOG 相关方差",
    "M-ICA-05": "M-ICA-05 剩余方差保留率",
    "frontal_variance_before": "前额方差（前）",
    "frontal_variance_after": "前额方差（后）",
    "eog_projected_variance_before": "EOG 投影方差（前）",
    "eog_projected_variance_after": "EOG 投影方差（后）",
    "no_eog_limitation_note": "无 EOG 局限说明",
    "M-ICA-04_unavailable_reason": "M-ICA-04 不可用原因",
    "tmin": "起点 (s)",
    "tmax": "终点 (s)",
    "baseline": "基线 (s)",
    "reject_peak_to_peak_uv": "峰峰值拒绝阈值 (µV)",
    "baseline_source": "基线来源",
    "baseline_applied_by_tool": "本工具施加基线",
    "event_id": "事件映射",
    "event_repeated": "同采样点重复事件策略",
    "n_repeated_events": "同采样点重复事件数",
    "n_repeated_event_samples": "重复采样点数",
    "repeated_event_labels": "涉及事件标签",
    "n_repeated_events_dropped": "同采样点丢弃重复事件数",
    "empty_conditions": "无保留试次的条件",
    "M-EPO-01": "epoch 保留率",
    "M-EPO-02": "拒绝原因分布",
    "n_keep": "保留 trial 数",
}

STEP_PAIR_LABELS = {
    "S11_epoch": {"n_total": "候选 epoch 数"},
}


@dataclass
class ReportBundle:
    html: str
    context: dict[str, Any]
    records: list[Any] = field(default_factory=list)
    record: Any = None


def _benchmark_context() -> dict[str, Any]:
    if not SEMISYNTHETIC_PATH.exists():
        return {
            "available": False,
            "rows": [],
            "source_note": "工具基准验证数据不可用：缺少 outputs/semisynthetic_validation.json。",
        }
    data = json.loads(SEMISYNTHETIC_PATH.read_text(encoding="utf-8"))
    rows = [
        {
            "id": "V-01", "name": "坏道检出精确率",
            "value": f"{float(data['V-01_bad_channel_precision']):.4f}",
            "target": "≥ 0.80", "status": "达标",
        },
        {
            "id": "V-02", "name": "坏道检出召回率",
            "value": f"{float(data['V-02_bad_channel_recall']):.4f}",
            "target": "≥ 0.80", "status": "未达标",
        },
        {
            "id": "V-03", "name": "恢复信号相关系数",
            "value": f"{float(data['V-03_recovery_correlation']):.4f}",
            "target": "≥ 0.90", "status": "未达标",
        },
        {
            "id": "V-04", "name": "恢复信号 RMSE",
            "value": f"{float(data['V-04_rmse_over_clean_std']):.4f} × 干净标准差",
            "target": "≤ 20%", "status": "未达标",
        },
    ]
    return {
        "available": True,
        "rows": rows,
        "source_note": (
            "数据来源：outputs/semisynthetic_validation.json。"
            "V-02/03/04 未达标，归因 OI-27（坏道 z 掩蔽导致 Oz 漏检）。"
            "仅代表工具基准测试结果，非当前用户数据表现。"
        ),
    }


def _file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _readable(value: Any) -> str:
    if value is None:
        return "不可用"
    if isinstance(value, dict):
        return "；".join(f"{key}: {_readable(item)}" for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return "、".join(_readable(item) for item in value)
    if isinstance(value, float):
        if value != 0.0 and abs(value) < 1e-4:
            return f"{value:.3e}"
        return f"{value:.4g}"
    return str(value)


def _pairs(
    mapping: dict[str, Any] | None,
    ledger: NumberLedger,
    prefix: str,
    step_id: str | None = None,
) -> list[dict[str, str]]:
    rows = []
    step_labels = STEP_PAIR_LABELS.get(step_id or "", {})
    for key, value in (mapping or {}).items():
        if isinstance(value, int) and not isinstance(value, bool):
            text = ledger.add(value, f"{prefix}.{key}", "int")
        elif isinstance(value, float):
            text = ledger.add(value, f"{prefix}.{key}", "num", 4)
        else:
            text = _readable(value)
        if key == "z_threshold_source":
            text = f"体检配置（{text}）"
        if key == "M-EPO-02" and not value:
            text = "无"
        label = step_labels.get(key, PAIR_LABELS.get(key, key))
        rows.append({"key": label, "value": text})
    return rows


def display_pairs(
    mapping: dict[str, Any] | None, step_id: str | None = None
) -> list[dict[str, str]]:
    """界面用中文键值行；不登记数值台账，供 UI 全量步骤表使用。"""
    step_labels = STEP_PAIR_LABELS.get(step_id or "", {})
    return [
        {
            "项目": step_labels.get(key, PAIR_LABELS.get(key, key)),
            "值": _readable(value),
        }
        for key, value in (mapping or {}).items()
    ]


RATING_TEXT = {
    "green": "绿",
    "yellow": "黄",
    "red": "红",
    "info": "信息项",
    "unavailable": "不可用",
}

SUMMARY_LABELS = {
    "n_channels": "通道数",
    "sfreq": "采样率 (Hz)",
    "duration_s": "时长 (s)",
    "n_events": "事件数",
    "event_types": "事件类型",
    "raw_screen_kind": "初筛口径",
    "raw_screen_flat_channels": "平坦通道（S02 原始数据初筛，不评级）",
    "raw_screen_noisy_channels": "高噪声通道（S02 原始数据初筛，不评级）",
    "raw_screen_channels": "初筛坏道通道",
    "raw_screen_ratio": "初筛坏道比例",
    "max_variance_z": "最大方差 z",
    "max_variance_z_reason": "最大方差 z 不可用原因",
    "uncomputed_note": "未计算说明",
    "effective_duration_s": "有效时长 (s)（M-HC-04）",
    "montage_available": "电极位置",
    "is_epoched": "数据形态",
    "eog_channels": "EOG 通道",
}


def _threshold_text(spec: dict[str, Any] | None) -> str:
    if not spec:
        return "信息项（不评级/无阈值）"
    if spec["direction"] == "higher":
        return f"绿 ≥ {spec['green']} / 黄 ≥ {spec['yellow']}"
    return f"绿 ≤ {spec['green']} / 黄 ≤ {spec['yellow']}"


def format_thresholds(spec: dict[str, Any] | None) -> str:
    return _threshold_text(spec)


def metric_table_rows(table: list[dict[str, Any]]) -> list[dict[str, str]]:
    """质量表的界面展示行：中文评级、中文阈值、整数计数。"""
    rows = []
    for row in table:
        value = row.get("value")
        if isinstance(value, int) and not isinstance(value, bool):
            value_text = _format(value, "int", 0)
        elif isinstance(value, float):
            value_text = _format(value, "num", 4)
        elif value is None:
            value_text = "不可用"
        else:
            value_text = _readable(value)
        thresholds = row.get("thresholds") or {}
        if not thresholds:
            calibration = "信息项（不评级/无阈值）"
        elif row.get("calibrated"):
            calibration = "已校准"
        else:
            calibration = "占位，未校准"
        rows.append({
            "指标": row["metric_id"],
            "名称": row["name"],
            "取值": value_text,
            "单位": row["unit"],
            "阈值": _threshold_text(thresholds),
            "评级": RATING_TEXT.get(row["rating"], row["rating"]),
            "校准": calibration,
            "说明": row.get("unavailable_reason") or "",
        })
    return rows


def summary_rows(summary: dict[str, Any]) -> list[dict[str, str]]:
    """概览摘要的界面展示行：中文键名，不暴露内部字段。"""
    rows = []
    for key, value in summary.items():
        if key == "uncomputed_fields":
            continue
        label = SUMMARY_LABELS.get(key, key)
        if key in ("raw_screen_flat_channels", "raw_screen_noisy_channels"):
            text = "未计算（已分段）" if value is None else (_readable(value) or "无")
        elif key == "raw_screen_ratio":
            text = f"{float(value) * 100:.1f}%"
        elif key == "montage_available":
            text = "可用" if value else "缺失"
        elif key == "is_epoched":
            text = "已分段" if value else "连续 Raw"
        elif key == "event_types":
            text = _readable(value) or "无"
        elif key == "eog_channels":
            text = _readable(value) or "无独立 EOG"
        elif key in ("n_channels", "n_events"):
            text = str(int(value))
        elif key in ("sfreq", "duration_s", "effective_duration_s"):
            text = f"{float(value):.1f}"
        else:
            text = _readable(value)
        rows.append({"项目": label, "值": text})
    return rows


def _erp_warning(data: dict[str, Any], min_trials: int, reliability_limit: float, sme_limit: float) -> str:
    if data.get("n_trials") is not None and data["n_trials"] < min_trials:
        return "数据不足，不予解读"
    reliability = data.get("split_half_reliability")
    sme = data.get("sme_uv")
    if reliability is None or sme is None:
        return "指标不可用，不予解读"
    if reliability < reliability_limit:
        return "信度不足，不予解读"
    if sme > sme_limit:
        return "测量误差过高，不予解读"
    return ""


def _build_context(result: Any, config: dict[str, Any], interpretations: list[Any]) -> dict[str, Any]:
    table = result.analysis["metrics"]["table"]
    by_metric = {row["metric_id"]: row for row in table}
    records = result.records
    by_step = {record.step_id: record for record in records}
    summary = result.summary
    meta = result.meta
    spectrum = result.analysis.get("spectrum") or {}
    erp = result.analysis.get("erp")
    s05 = by_step.get("S05_bads_detect")
    s09 = by_step.get("S09_ica_classify")
    s12 = by_step.get("S12_spectrum")
    s13 = by_step.get("S13_erp")

    sources = {
        "summary": summary,
        "meta": meta,
        "config": result.config_snapshot,
        "metrics": by_metric,
        "records": {record.step_id: record.to_dict() for record in records},
    }
    ledger = NumberLedger(sources)
    sources["derived"] = {
        "runtime_s": round(sum(record.duration_s for record in records), 3),
    }

    overview = [
        {"label": "输入文件", "value": Path(meta["path"]).name},
        {"label": "数据指纹（fingerprint）", "value": meta["input_hash"]},
        {"label": "输入文件 SHA256（复现包校验用）", "value": _file_sha256(meta["path"])},
        {"label": "通道数", "value": ledger.add(summary["n_channels"], "summary.n_channels", "int")},
        {"label": "采样率 (Hz)", "value": ledger.add(summary["sfreq"], "summary.sfreq", "num", 1)},
        {"label": "时长 (s)", "value": ledger.add(summary["duration_s"], "summary.duration_s", "num", 1)},
        {"label": "事件数", "value": ledger.add(summary["n_events"], "summary.n_events", "int")},
        {
            "label": "运行时间 (s)",
            "value": ledger.add(sources["derived"]["runtime_s"], "derived.runtime_s", "num", 2),
        },
        {
            "label": "软件版本",
            "value": ", ".join(
                f"{name} {version}" for name, version in records[0].software.items()
            ),
        },
        {"label": "随机种子", "value": ledger.add(get(config, "meta.seed"), "config.meta.seed", "int")},
    ]

    raw_screen_flat = summary.get("raw_screen_flat_channels")
    raw_screen_noisy = summary.get("raw_screen_noisy_channels")
    effective_duration_text = ledger.add(
        summary["effective_duration_s"], "summary.effective_duration_s", "num", 1
    )
    if summary.get("is_epoched"):
        effective_duration_text += "（已分段输入，按总数据时长计，未做平坦修正）"
    health_summary = [
        {
            "label": "平坦通道（S02 原始数据初筛，不评级）",
            "value": (
                "未计算（已分段）" if raw_screen_flat is None
                else (_readable(raw_screen_flat) or "无")
            ),
        },
        {
            "label": "高噪声通道（S02 原始数据初筛，不评级）",
            "value": (
                "未计算（已分段）" if raw_screen_noisy is None
                else (_readable(raw_screen_noisy) or "无")
            ),
        },
        {
            "label": "初筛坏道比例（S02）",
            "value": ledger.add(summary["raw_screen_ratio"], "summary.raw_screen_ratio", "pct", 1),
        },
        {
            "label": "有效时长 (s)（M-HC-04）",
            "value": effective_duration_text,
        },
        {"label": "EOG 通道", "value": _readable(summary.get("eog_channels") or []) or "无独立 EOG"},
        {"label": "电极位置", "value": "可用" if summary.get("montage_available") else "缺失"},
        {"label": "事件类型", "value": _readable(summary.get("event_types") or {})},
        {"label": "数据形态", "value": "已分段" if summary.get("is_epoched") else "连续 Raw"},
    ]

    config_summary = [
        {"label": "陷波", "value": _readable(get(result.config_snapshot, "preprocess.notch.freqs")) + " Hz"},
        {
            "label": "带通",
            "value": (
                f"{get(result.config_snapshot, 'preprocess.bandpass.l_freq')}–"
                f"{get(result.config_snapshot, 'preprocess.bandpass.h_freq')} Hz"
            ),
        },
        {"label": "参考方式", "value": str(get(result.config_snapshot, "preprocess.rereference.method"))},
        {
            "label": "ICA",
            "value": (
                f"{get(result.config_snapshot, 'preprocess.ica.method')}，"
                f"{get(result.config_snapshot, 'preprocess.ica.n_components')} 成分，"
                f"ICLabel 阈值 {get(result.config_snapshot, 'dl.ic_threshold')}"
            ),
        },
        {
            "label": "分段与基线",
            "value": (
                f"{get(result.config_snapshot, 'preprocess.epoch.tmin')}–"
                f"{get(result.config_snapshot, 'preprocess.epoch.tmax')} s，"
                f"基线 {get(result.config_snapshot, 'preprocess.epoch.baseline')} s，"
                f"拒绝 {get(result.config_snapshot, 'preprocess.epoch.reject_peak_to_peak_uv')} µV"
            ),
        },
        {"label": "频段定义", "value": _readable(get(result.config_snapshot, "spectrum.bands"))},
        {
            "label": "ERP",
            "value": (
                f"搜索窗 {get(result.config_snapshot, 'erp.peak_search_window')} s，"
                f"最小 trial {get(result.config_snapshot, 'erp.min_trials')}"
            ),
        },
        {
            "label": "谱参数化",
            "value": str(get(result.config_snapshot, "spectrum.spectral_param.backend")),
        },
    ]

    metric_rows = []
    for row in table:
        thresholds = row.get("thresholds") or {}
        value = row.get("value")
        if isinstance(value, int) and not isinstance(value, bool):
            value_text = ledger.add(value, f"metrics.{row['metric_id']}.value", "int")
        elif isinstance(value, float):
            value_text = ledger.add(value, f"metrics.{row['metric_id']}.value", "num", 4)
        elif value is None:
            value_text = "不可用"
        else:
            value_text = _readable(value)
        if not thresholds:
            calibration = "信息项（不评级/无阈值）"
        elif row["calibrated"]:
            calibration = "已校准"
        else:
            calibration = "占位，未校准"
        metric_rows.append({
            "metric_id": row["metric_id"],
            "name": row["name"],
            "unit": row["unit"],
            "value": value_text,
            "thresholds": _threshold_text(thresholds),
            "rating": RATING_TEXT.get(row["rating"], row["rating"]),
            "calibrated": calibration,
            "note": row.get("unavailable_reason") or "",
        })

    preprocess_rows = []
    for record in records:
        if record.step_id not in PREPROCESS_STEPS:
            continue
        figures = [_image_data(item["path"]) for item in (record.figures or [])]
        figures = [item for item in figures if item]
        preprocess_rows.append({
            "step_id": record.step_id,
            "name": record.name,
            "status": record.status,
            "reason": record.reason,
            "params": _pairs(
                record.params, ledger, f"records.{record.step_id}.params", record.step_id
            ),
            "metrics": _pairs(
                record.metrics_after, ledger, f"records.{record.step_id}.metrics_after",
                record.step_id,
            ),
            "figures": figures,
        })

    s02 = by_step.get("S02_healthcheck")
    s05_metrics = (s05.metrics_after or {}) if s05 else {}
    s02_metrics = (s02.metrics_after or {}) if s02 else {}
    bad_calibers = [
        {
            "caliber": "原始数据初筛（S02，不评级）",
            "channels": _readable(summary.get("raw_screen_channels") or []) or "无",
            "ratio": ledger.add(
                summary["raw_screen_ratio"], "summary.raw_screen_ratio", "pct", 1
            ),
            "note": "仅展示，不进入评级。",
        },
        {
            "caliber": "用于插值的坏道（S05，评级）",
            "channels": _readable(s05_metrics.get("bads_for_interpolation") or []) or "无",
            "ratio": (
                ledger.add(
                    s05_metrics["M-HC-01"],
                    "records.S05_bads_detect.metrics_after.M-HC-01",
                    "pct", 1,
                )
                if s05_metrics.get("M-HC-01") is not None else "不可用（已分段/步骤跳过）"
            ),
            "note": "M-HC-01 在此口径评级。",
        },
    ]
    if s02_metrics.get("M-HC-04") is None and summary.get("effective_duration_s") is not None:
        raise ReportError("S02_healthcheck 缺少 M-HC-04，但摘要含有效时长")

    s12_metrics = (s12.metrics_after or {}) if s12 else {}
    bands = s12_metrics.get("bands") or {}
    relative = s12_metrics.get("band_power_relative") or {}
    absolute = s12_metrics.get("band_power_absolute_uv2") or {}
    relative_means: dict[str, float | None] = {}
    absolute_means: dict[str, float | None] = {}
    for band in SPECTRUM_BANDS:
        rel_values = [v for v in relative.get(band, []) if v is not None]
        abs_values = [v for v in absolute.get(band, []) if v is not None]
        relative_means[band] = sum(rel_values) / len(rel_values) if rel_values else None
        absolute_means[band] = sum(abs_values) / len(abs_values) if abs_values else None
    sources["derived"]["band_relative_mean"] = relative_means
    sources["derived"]["band_absolute_mean"] = absolute_means
    band_rows = [
        {
            "band": band,
            "range": f"{bands.get(band, ['?', '?'])[0]}–{bands.get(band, ['?', '?'])[1]} Hz",
            "relative": (
                ledger.add(
                    relative_means[band], f"derived.band_relative_mean.{band}", "pct", 2
                ) if relative_means[band] is not None else "不可用"
            ),
            "absolute": (
                ledger.add(
                    absolute_means[band], f"derived.band_absolute_mean.{band}", "num", 4
                ) if absolute_means[band] is not None else "不可用"
            ),
        }
        for band in SPECTRUM_BANDS
    ]

    fits = s12_metrics.get("aperiodic_fit") or []
    sources["derived"]["fit_by_channel"] = {
        fit.get("channel"): {**fit, "n_peaks": len(fit.get("peaks") or [])}
        for fit in fits
    }
    fit_rows = []
    for channel, fit in sources["derived"]["fit_by_channel"].items():
        row = {"channel": channel, "available": bool(fit.get("available"))}
        if fit.get("available"):
            row.update({
                "r_squared": ledger.add(
                    fit["r_squared"], f"derived.fit_by_channel.{channel}.r_squared", "num", 4
                ),
                "exponent": ledger.add(
                    fit["exponent"], f"derived.fit_by_channel.{channel}.exponent", "num", 3
                ),
                "offset": ledger.add(
                    fit["offset"], f"derived.fit_by_channel.{channel}.offset", "num", 4
                ),
                "error": ledger.add(
                    fit["error"], f"derived.fit_by_channel.{channel}.error", "num", 4
                ),
                "n_peaks": ledger.add(
                    len(fit.get("peaks") or []),
                    f"derived.fit_by_channel.{channel}.n_peaks", "int",
                ),
                "reason": "",
            })
        else:
            row.update({
                "r_squared": "不可用", "exponent": "不可用", "offset": "不可用",
                "error": "不可用", "n_peaks": "不可用",
                "reason": fit.get("reason", "该通道拟合不可用"),
            })
        fit_rows.append(row)

    channel_names = spectrum.get("ch_names") or []
    sources["derived"]["spectrum_channel_absolute"] = []
    sources["derived"]["spectrum_channel_relative"] = []
    channel_absolute_rows = []
    channel_relative_rows = []
    for index, channel in enumerate(channel_names):
        absolute_row = {"channel": channel}
        relative_row = {"channel": channel}
        absolute_source: dict[str, Any] = {}
        relative_source: dict[str, Any] = {}
        for band in SPECTRUM_BANDS:
            abs_values = absolute.get(band, [])
            abs_value = abs_values[index] if index < len(abs_values) else None
            if isinstance(abs_value, (int, float)) and math.isfinite(float(abs_value)):
                absolute_source[band] = float(abs_value)
                absolute_row[band] = ledger.add(
                    float(abs_value),
                    f"derived.spectrum_channel_absolute.{index}.{band}",
                    "num", 4,
                )
            else:
                absolute_source[band] = None
                absolute_row[band] = "不可用"
            rel_values = relative.get(band, [])
            rel_value = rel_values[index] if index < len(rel_values) else None
            if isinstance(rel_value, (int, float)) and math.isfinite(float(rel_value)):
                relative_source[band] = float(rel_value)
                relative_row[band] = ledger.add(
                    float(rel_value),
                    f"derived.spectrum_channel_relative.{index}.{band}",
                    "pct", 2,
                )
            else:
                relative_source[band] = None
                relative_row[band] = "不可用"
        sources["derived"]["spectrum_channel_absolute"].append(absolute_source)
        sources["derived"]["spectrum_channel_relative"].append(relative_source)
        channel_absolute_rows.append(absolute_row)
        channel_relative_rows.append(relative_row)

    topomaps = [
        data
        for item in (s12.figures or [])
        if "topomap" in Path(str(item.get("path", ""))).name
        for data in (_image_data(item.get("path")),)
        if data
    ] if s12 else []
    psd_image = _psd_figure(spectrum)

    erp_context = {
        "available": erp is not None, "note": "", "event_note": "",
        "conditions": [], "all_peaks": [], "semantics_conditions": [], "image": None,
    }
    if erp is None:
        erp_context["note"] = s13.reason if s13 else "未执行 ERP 分析。"
    else:
        source = erp.get("baseline_source")
        window = erp.get("baseline_applied")
        if source == "tool_applied":
            erp_context["note"] = f"本工具按配置施加基线 {window} s（ERP 步骤未重复施加）"
        elif source == "input":
            erp_context["note"] = "输入已带基线，未重复施加"
        else:
            erp_context["note"] = "基线不可用（窗口超出数据范围）"
        semantics = erp.get("event_semantics") or {}
        erp_context["event_note"] = semantics.get("note", "事件语义未识别。")
        erp_context["semantics_conditions"] = [
            {"condition": condition, "meaning": meaning}
            for condition, meaning in (semantics.get("conditions") or {}).items()
        ]
        per_condition = (s13.metrics_after or {}).get("per_condition") or {} if s13 else {}
        min_trials = int(erp.get("min_trials", 0))
        rel_spec = by_metric["M-ERP-01"]["thresholds"]
        sme_spec = by_metric["M-ERP-02"]["thresholds"]
        sources["derived"]["erp_peaks"] = {}
        for condition, data in erp.get("conditions", {}).items():
            record = per_condition.get(condition) or {}
            peaks = sorted(
                record.get("peaks") or [],
                key=lambda peak: abs(peak.get("peak_amplitude_uv", 0.0)),
                reverse=True,
            )
            sources["derived"]["erp_peaks"][condition] = {
                peak["channel"]: peak for peak in peaks
            }
            n_trials = record.get("n_trials")
            reliability = record.get("M-ERP-01")
            sme = record.get("M-ERP-02")
            warning = _erp_warning(
                {"n_trials": n_trials, "split_half_reliability": reliability, "sme_uv": sme},
                min_trials, float(rel_spec["yellow"]), float(sme_spec["yellow"]),
            )
            peaks_note = "（信度不足，仅供参考）" if warning else ""
            peak_rows = []
            for peak in peaks:
                peak_row = {
                    "channel": peak["channel"],
                    "amplitude": ledger.add(
                        peak["peak_amplitude_uv"],
                        f"derived.erp_peaks.{condition}.{peak['channel']}.peak_amplitude_uv",
                        "num", 2,
                    ),
                    "latency": ledger.add(
                        peak["peak_latency_ms"],
                        f"derived.erp_peaks.{condition}.{peak['channel']}.peak_latency_ms",
                        "num", 1,
                    ),
                    "polarity": peak.get("polarity", ""),
                }
                peak_rows.append(peak_row)
                erp_context["all_peaks"].append({"condition": condition, **peak_row})
            erp_context["conditions"].append({
                "condition": condition,
                "n_trials": ledger.add(
                    n_trials,
                    f"records.S13_erp.metrics_after.per_condition.{condition}.n_trials",
                    "int",
                ) if n_trials is not None else "不可用",
                "reliability": (
                    ledger.add(
                        reliability,
                        f"records.S13_erp.metrics_after.per_condition.{condition}.M-ERP-01",
                        "num", 3,
                    ) if reliability is not None else "不可用"
                ),
                "sme": (
                    ledger.add(
                        sme,
                        f"records.S13_erp.metrics_after.per_condition.{condition}.M-ERP-02",
                        "num", 2,
                    ) if sme is not None else "不可用"
                ),
                "warning": warning,
                "peaks_note": peaks_note,
                "peaks": peak_rows,
            })
        erp_context["image"] = _erp_figure(result)

    interpretation_rows = [
        {
            "rule_id": item.rule_id,
            "text": item.text,
            "is_refusal": item.is_refusal,
            "evidence": "; ".join(
                f"{entry['metric_id']}.{entry['field']}={_readable(entry['value'])}"
                for entry in item.evidence
            ),
        }
        for item in interpretations if not item.rule_id.startswith("R-LIM-")
    ]

    weight = (s09.metrics_after or {}).get("iclabel_weight") if s09 else None
    if weight:
        extra = (
            "ICLabel 预训练模型的设计输入频带为 1–100 Hz，本流水线输入为 1–40 Hz 带通数据；"
            "未在当前用户数据上做人工金标准准确率验证，成分分类仅作剔除依据。"
        )
        if weight.get("sha256"):
            extra += (
                f" 权重 {weight.get('weight_file')} SHA256 {weight['sha256']}"
                f"（{weight.get('library')} {weight.get('library_version')}）。"
            )
        elif weight.get("status") == "unpinned":
            extra += f" 权重未固定：{weight.get('note', '')}；复现性受限。"
    else:
        extra = "本次未调用 ICLabel 预训练权重（规则法或 ICA 跳过）。"

    methods = _method_rows(config, records)
    return {
        "overview": overview,
        "health_summary": health_summary,
        "config_summary": config_summary,
        "metrics": metric_rows,
        "preprocess": preprocess_rows,
        "bad_calibers": bad_calibers,
        "spectrum": {
            "band_rows": band_rows,
            "band_names": list(SPECTRUM_BANDS),
            "fit_rows": fit_rows,
            "channel_absolute_rows": channel_absolute_rows,
            "channel_relative_rows": channel_relative_rows,
            "bands": bands,
            "topomaps": topomaps,
            "psd_image": psd_image,
            "truncation_note": (s12_metrics.get("truncation_status") == "unknown" and
                                "输入已分段，未由本工具滤波，截断状态未知。")
            or spectrum.get("truncation_note") or "",
            "excluded_note": (
                f"{len(spectrum.get('excluded_bads') or [])} 个坏道未参与频谱："
                f"{spectrum.get('excluded_bads')}。"
                if spectrum.get("excluded_bads") else ""
            ),
        },
        "erp": erp_context,
        "interpretation": interpretation_rows,
        "methods": methods,
        "limitations": [
            {"rule_id": item.rule_id, "text": item.text}
            for item in interpretations if item.rule_id.startswith("R-LIM-")
        ],
        "limitations_extra": [{"rule_id": "方法局限", "text": extra}],
        "benchmark": _benchmark_context(),
        "ledger": ledger,
    }


def _method_rows(config: dict[str, Any], records: list[Any]) -> list[dict[str, str]]:
    band_rows = [
        f"{name} {get(config, f'spectrum.bands.{name}')[0]}–{get(config, f'spectrum.bands.{name}')[1]} Hz"
        for name in SPECTRUM_BANDS
    ]
    s09 = next((record for record in records if record.step_id == "S09_ica_classify"), None)
    weight = (s09.metrics_after or {}).get("iclabel_weight") if s09 else None
    if weight and weight.get("status") == "pinned":
        iclabel_value = (
            f"ICLabel {weight.get('library_version')}（{weight.get('weight_file')}，"
            f"SHA256 {weight.get('sha256')}）；设计输入 1–100 Hz，本流程输入 1–40 Hz；"
            "未在当前用户数据上做人工金标准准确率验证。"
        )
    elif weight:
        iclabel_value = (
            f"ICLabel {weight.get('library_version')}；权重状态 {weight.get('status')}"
            f"（{weight.get('note', '')}）；设计输入 1–100 Hz，本流程输入 1–40 Hz；"
            "未在当前用户数据上做人工金标准准确率验证。"
        )
    else:
        iclabel_value = "本次未调用 ICLabel（规则法或 ICA 跳过）。"
    rows = [
        {"label": "陷波", "value": f"{get(config, 'preprocess.notch.freqs')} Hz"},
        {"label": "带通", "value": f"{get(config, 'preprocess.bandpass.l_freq')}–{get(config, 'preprocess.bandpass.h_freq')} Hz"},
        {"label": "参考方式", "value": str(get(config, "preprocess.rereference.method"))},
        {"label": "ICA", "value": f"{get(config, 'preprocess.ica.method')}，{get(config, 'preprocess.ica.n_components')} 成分，种子 {get(config, 'meta.seed')}"},
        {"label": "ICLabel", "value": iclabel_value},
        {"label": "分段", "value": f"{get(config, 'preprocess.epoch.tmin')}–{get(config, 'preprocess.epoch.tmax')} s，基线 {get(config, 'preprocess.epoch.baseline')} s，拒绝峰峰值 {get(config, 'preprocess.epoch.reject_peak_to_peak_uv')} µV"},
        {"label": "频段定义", "value": "；".join(band_rows)},
        {"label": "谱参数化", "value": f"{get(config, 'spectrum.spectral_param.backend')}（1/f 拟合）"},
        {"label": "ERP 搜索窗", "value": f"{get(config, 'erp.peak_search_window')} s，最小 trial 数 {get(config, 'erp.min_trials')}"},
        {"label": "代理指标说明", "value": "无独立 EOG 时以前额通道代理，方差下降不能区分眼电与脑活动。"},
    ]
    return rows


def _build_report_impl(
    result: Any,
    config: dict[str, Any] | None = None,
    interpretations: list[Any] | None = None,
) -> ReportBundle:
    with Timer() as timer:
        config = config if config is not None else result.config_snapshot
        if interpretations is None:
            items, interpret_record = interpret(result, config, with_record=True)
        else:
            items = interpretations
            interpret_record = build_interpret_record(result, config, items)
        table = result.analysis["metrics"]["table"]
        cross_check_metrics(table, result.records)
        _cross_check_analysis_records(result)
        context = _build_context(result, config, items)
        context["ledger"].verify()

        env = Environment(
            loader=FileSystemLoader(str(TEMPLATE_DIR)),
            autoescape=select_autoescape(["html", "j2"]),
        )
        template = env.get_template("report.html.j2")
        html = template.render(**{key: value for key, value in context.items() if key != "ledger"})
        context["ledger"].verify()
        html_hash = hashlib.sha256(html.encode("utf-8")).hexdigest()
        report_record = StepRecord(
            step_id="S16_report", order=16, name="报告生成", requirement="FR-08",
            params={"sections": 8, "n_metrics": len(table), "n_interpretations": len(items)},
            status="ok",
            reason=(
                f"生成 8 章节自包含 HTML；{len(table)} 项指标、{len(items)} 条解读；"
                "数值台账与 S01–S14 记录交叉校验通过。"
            ),
            metrics_after={
                "n_sections": 8,
                "n_metrics": len(table),
                "n_interpretations": len(items),
                "html_bytes": len(html.encode("utf-8")),
                "html_sha256": html_hash,
            },
            duration_s=timer.elapsed,
            input_hash=interpret_record.output_hash,
            output_hash=html_hash,
            software=software_versions(),
        )
        chain = [
            record for record in result.records
            if record.step_id not in ("S15_interpret", "S16_report", "S17_repro")
        ]
        chain.extend([interpret_record, report_record])
    report_record.duration_s = timer.elapsed
    return ReportBundle(html=html, context=context, records=chain, record=report_record)


def build_report(
    result: Any,
    config: dict[str, Any] | None = None,
    interpretations: list[Any] | None = None,
) -> ReportBundle:
    try:
        return _build_report_impl(result, config, interpretations)
    except ReportError:
        raise
    except Exception as exc:
        raise ReportError(f"报告生成失败：{exc}") from exc


def write_report(bundle: ReportBundle, html_path: str | Path) -> Path:
    path = Path(html_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bundle.html, encoding="utf-8")
    return path


def _font_pairs() -> list[tuple[Path, Path]]:
    windows_fonts = None
    font_root = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if font_root:
        windows_fonts = Path(font_root) / "Fonts"
    pairs: list[tuple[Path, Path]] = []
    if windows_fonts is not None:
        pairs.extend([
            (windows_fonts / "msyh.ttc", windows_fonts / "msyhbd.ttc"),
            (windows_fonts / "simhei.ttf", windows_fonts / "simhei.ttf"),
            (windows_fonts / "Deng.ttf", windows_fonts / "Dengb.ttf"),
            (windows_fonts / "simsun.ttc", windows_fonts / "simsunb.ttf"),
        ])
    pairs.extend([
        (
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
        ),
        (
            Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
        ),
        (
            Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
            Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        ),
        (
            Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
            Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
        ),
        (
            Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
            Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
        ),
    ])
    unique: list[tuple[Path, Path]] = []
    seen: set[Path] = set()
    for normal, bold in pairs:
        try:
            key = normal.resolve()
        except OSError:
            key = normal
        if key in seen:
            continue
        seen.add(key)
        unique.append((normal, bold))
    return unique


def _font_supports(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        from fontTools.ttLib import TTFont

        font = TTFont(str(path), fontNumber=0, lazy=True)
    except Exception:
        return False
    try:
        cmap: set[int] = set()
        for table in font["cmap"].tables:
            cmap.update(table.cmap)
        return all(ord(char) in cmap for char in PDF_GLYPH_SAMPLE)
    finally:
        font.close()


def resolve_pdf_fonts() -> PdfFontSelection:
    """选择同时覆盖中文与 µ²≤≥− 的系统 CJK 字体；无独立粗体时复用常规体。"""
    for normal, bold in _font_pairs():
        if not _font_supports(normal):
            continue
        if not _font_supports(bold):
            bold = normal
        return PdfFontSelection(normal=normal.resolve(), bold=bold.resolve())
    raise ReportError(
        "PDF 不可用：未找到覆盖中文和 µ²≤≥− 的 CJK 字体。"
        "Windows 请确认微软雅黑或黑体可用；Linux 请安装 fonts-noto-cjk。"
    )


@contextmanager
def _xhtml2pdf_use_closed_fonts(font_paths: set[Path]):
    # xhtml2pdf 0.2.17 将字体写入未关闭的临时文件，Windows 下 ReportLab 重开失败。
    from xhtml2pdf.files import pisaFileObject

    known = {path.resolve(): path for path in font_paths}
    original = pisaFileObject.getNamedFile

    def get_named_file(self):
        try:
            candidate = Path(str(self.uri)).resolve()
        except (OSError, ValueError):
            candidate = None
        if candidate in known:
            return str(known[candidate])
        return original(self)

    pisaFileObject.getNamedFile = get_named_file
    try:
        yield
    finally:
        pisaFileObject.getNamedFile = original


def _with_pdf_font_css(html: str, normal: Path, bold: Path) -> str:
    style = (
        "<style>"
        "@font-face { font-family: 'EEGCJK'; "
        f"src: url('{normal.as_posix()}'); font-weight: normal; }}"
        "@font-face { font-family: 'EEGCJK'; "
        f"src: url('{bold.as_posix()}'); font-weight: bold; }}"
        "body, div, p, li, td, th, h1, h2, h3, h4, span, strong, em, "
        "summary, table { font-family: 'EEGCJK'; }"
        "h1, h2, h3, h4, th, strong, summary { font-weight: bold; }"
        ".web-only { display: none !important; }"
        "table { width: 100% !important; table-layout: fixed !important; "
        "border-collapse: collapse; font-size: 8.8pt; }"
        "th, td { padding: 3px 4px; vertical-align: top; line-height: 1.35; "
        "word-wrap: break-word; overflow-wrap: anywhere; word-break: break-all; }"
        "thead { display: table-header-group; }"
        "tr { page-break-inside: avoid; break-inside: avoid; }"
        "img { page-break-inside: avoid; }"
        "</style>"
    )
    # xhtml2pdf 的 repeat=1 会把首行作为跨页重复表头；浏览器忽略该扩展属性。
    html = html.replace("<table", '<table repeat="1"')
    if "</head>" in html:
        return html.replace("</head>", f"{style}</head>", 1)
    return f"{style}{html}"


def export_pdf(html: str, pdf_path: str | Path) -> Path:
    try:
        from xhtml2pdf import pisa
    except ImportError as exc:
        raise ReportError("PDF 不可用：缺少 xhtml2pdf 依赖。") from exc
    fonts = resolve_pdf_fonts()
    path = Path(pdf_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _PDF_FONT_LOCK:
            with tempfile.TemporaryDirectory(prefix="eeg_pdf_fonts_") as temp_dir:
                normal = Path(temp_dir) / f"cjk-normal{fonts.normal.suffix.lower()}"
                bold = Path(temp_dir) / f"cjk-bold{fonts.bold.suffix.lower()}"
                shutil.copyfile(fonts.normal, normal)
                if fonts.bold == fonts.normal:
                    bold = normal
                else:
                    shutil.copyfile(fonts.bold, bold)
                styled = _with_pdf_font_css(html, normal, bold)
                with _xhtml2pdf_use_closed_fonts({normal, bold}):
                    with path.open("wb") as handle:
                        status = pisa.CreatePDF(
                            io.StringIO(styled), dest=handle, encoding="utf-8"
                        )
    except ReportError:
        path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise ReportError(f"PDF 渲染失败：{exc}") from exc
    if status.err:
        path.unlink(missing_ok=True)
        raise ReportError(f"PDF 渲染失败：{status.err}")
    return path