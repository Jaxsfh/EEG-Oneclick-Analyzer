"""FR-08 HTML 报告与 PDF 导出。

规范来源：specs/05-ui-report.md 第 2 节。
- 8 个必需章节；自包含 HTML（图片 base64）；
- 报告数值与步骤记录交叉校验，不一致则 ReportError（不输出可疑报告）；
- PDF 由 xhtml2pdf 渲染，缺失依赖/字体时抛 ReportError（HTML 仍可用）。
"""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mne
from jinja2 import Environment, FileSystemLoader, select_autoescape

from core.config import get
from interpret.engine import interpret

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
FONT_PATH = Path("C:/Windows/Fonts/simhei.ttf")


class ReportError(RuntimeError):
    """报告生成失败（数值不一致、PDF 不可用等）。"""


# --- 数值台账：每个展示数值登记来源，渲染后复核 ---

class NumberLedger:
    def __init__(self, sources: dict[str, Any]):
        self.sources = sources
        self.entries: list[dict[str, Any]] = []

    def add(self, value: Any, source_path: str, kind: str = "num", digits: int = 2) -> str:
        text = _format(value, kind, digits)
        self.entries.append({"value": value, "source_path": source_path, "text": text})
        return text

    def verify(self) -> None:
        for entry in self.entries:
            actual = _resolve(self.sources, entry["source_path"])
            if not _close(actual, entry["value"]):
                raise ReportError(
                    f"报告数值与来源不一致：{entry['source_path']} 期望 {entry['value']}，实际 {actual}"
                )


def _resolve(sources: Any, path: str) -> Any:
    node = sources
    for part in path.split("."):
        if isinstance(node, dict):
            if part not in node:
                return None
            node = node[part]
        else:
            return None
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
    return f"{float(value):.{digits}f}"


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
    """指标表取值必须与对应步骤记录一致；不一致即报告生成失败。"""
    by_step = {record.step_id: record for record in records}
    for row in table:
        if row.get("value") is None:
            continue
        record = by_step.get(row["step_id"])
        if record is None:
            continue
        actual = _metric_from_record(record, row["metric_id"])
        if actual is None:
            continue
        if isinstance(actual, dict) and isinstance(row["value"], dict):
            if actual != row["value"]:
                raise ReportError(f"{row['metric_id']} 与 {row['step_id']} 记录不一致")
            continue
        if not _close(row["value"], actual):
            raise ReportError(
                f"{row['metric_id']} 表值 {row['value']} 与 {row['step_id']} 记录 {actual} 不一致"
            )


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
    figure.savefig(buffer, format="png", dpi=90, bbox_inches="tight")
    return base64.b64encode(buffer.getvalue()).decode()


def _psd_figure(spectrum: dict[str, Any]) -> str | None:
    freqs = spectrum.get("freqs") or []
    psd = spectrum.get("mean_psd") or []
    if not freqs or not psd:
        return None
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(7, 3))
    axis.semilogy(freqs, psd, linewidth=1.0)
    axis.set_xlabel("frequency (Hz)")
    axis.set_ylabel("PSD (V^2/Hz)")
    axis.set_title("mean PSD")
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
    for condition in epochs.event_id:
        evoked = epochs[condition].average()
        times = evoked.times * 1000
        axis.plot(times, evoked.data.mean(axis=0) * 1e6, linewidth=1.0, label=str(condition))
    axis.axvline(0.0, color="gray", linewidth=0.6, linestyle="--")
    axis.set_xlabel("time (ms)")
    axis.set_ylabel("amplitude (uV, channel mean)")
    axis.set_title("condition averages")
    axis.legend(fontsize=7)
    data = _figure_to_data(figure)
    plt.close(figure)
    return data


# --- 报告上下文 ---

@dataclass
class ReportBundle:
    html: str
    context: dict[str, Any]


def _build_context(result: Any, config: dict[str, Any], interpretations: list[Any]) -> dict[str, Any]:
    table = result.analysis["metrics"]["table"]
    by_metric = {row["metric_id"]: row for row in table}
    records = result.records
    summary = result.summary
    meta = result.meta
    spectrum = result.analysis.get("spectrum") or {}
    erp = result.analysis.get("erp")

    sources = {
        "summary": summary,
        "meta": meta,
        "config": result.config_snapshot,
        "metrics": by_metric,
        "records": {record.step_id: record.to_dict() for record in records},
        "spectrum": spectrum,
        "erp": erp,
    }
    ledger = NumberLedger(sources)
    sources["derived"] = {
        "runtime_s": round(sum(record.duration_s for record in records), 3),
    }

    overview = [
        {"label": "输入文件", "value": Path(meta["path"]).name},
        {"label": "输入哈希", "value": meta["input_hash"]},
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

    rating_text = {"green": "绿", "yellow": "黄", "red": "红", "info": "信息", "unavailable": "不可用"}
    metric_rows = []
    for row in table:
        thresholds = row.get("thresholds") or {}
        threshold_text = "不评级"
        if thresholds:
            threshold_text = (
                f"绿 {thresholds['direction']} {thresholds['green']} / "
                f"黄 {thresholds['yellow']}"
            )
        value = row.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value_text = ledger.add(value, f"metrics.{row['metric_id']}.value", "num", 4)
        elif value is None:
            value_text = "不可用"
        else:
            value_text = str(value)
        metric_rows.append({
            "metric_id": row["metric_id"],
            "name": row["name"],
            "unit": row["unit"],
            "value": value_text,
            "thresholds": threshold_text,
            "rating": rating_text.get(row["rating"], row["rating"]),
            "calibrated": "已校准" if row["calibrated"] else "占位，未校准",
            "note": row.get("unavailable_reason") or "",
        })

    preprocess_rows = []
    figure_sections = []
    for record in records:
        if record.step_id in ("S01_read", "S02_healthcheck", "S12_spectrum", "S13_erp", "S14_metrics"):
            continue
        figures = [_image_data(item["path"]) for item in (record.figures or [])]
        figures = [item for item in figures if item]
        preprocess_rows.append({
            "step_id": record.step_id,
            "name": record.name,
            "status": record.status,
            "reason": record.reason,
            "params": str(record.params),
            "metrics": str(record.metrics_after),
            "figures": figures,
        })
        figure_sections.extend(figures)

    bands = spectrum.get("bands") or {}
    relative = spectrum.get("band_power_relative") or {}
    band_means: dict[str, float | None] = {}
    for band in ("delta", "theta", "alpha", "beta", "gamma"):
        values = [v for v in relative.get(band, []) if v is not None]
        band_means[band] = sum(values) / len(values) if values else None
    sources["derived"]["band_mean"] = band_means
    band_rows = [
        {
            "band": band,
            "range": f"{bands.get(band, ['?', '?'])[0]}–{bands.get(band, ['?', '?'])[1]} Hz",
            "relative": (
                ledger.add(band_means[band], f"derived.band_mean.{band}", "pct", 2)
                if band_means[band] is not None else "不可用"
            ),
        }
        for band in band_means
    ]

    sources["derived"]["fit_by_channel"] = {
        fit.get("channel"): fit for fit in spectrum.get("aperiodic_fit") or []
    }
    fit_rows = []
    for channel, fit in sources["derived"]["fit_by_channel"].items():
        if not fit.get("available"):
            continue
        fit_rows.append({
            "channel": channel,
            "r_squared": ledger.add(
                fit["r_squared"], f"derived.fit_by_channel.{channel}.r_squared", "num", 4
            ),
            "exponent": f"{fit['exponent']:.3f}" if fit.get("exponent") is not None else "不可用",
            "n_peaks": len(fit.get("peaks") or []),
        })

    s12 = next((record for record in records if record.step_id == "S12_spectrum"), None)
    topomaps = [
        data for data in (_image_data(item.get("path")) for item in (s12.figures or [])) if data
    ] if s12 else []
    psd_image = _psd_figure(spectrum)

    erp_context = {"available": erp is not None, "note": "", "conditions": [], "image": None}
    if erp is None:
        s13 = next((record for record in records if record.step_id == "S13_erp"), None)
        erp_context["note"] = s13.reason if s13 else "未执行 ERP 分析。"
    else:
        erp_context["note"] = (
            "已按配置施加基线" if erp.get("baseline_source") == "config"
            else "输入已带基线，未重复施加" if erp.get("baseline_source") == "input"
            else "基线不可用（窗口超出数据范围）"
        )
        for condition, data in erp.get("conditions", {}).items():
            peaks = sorted(
                data.get("peaks") or [],
                key=lambda peak: abs(peak.get("peak_amplitude_uv", 0.0)),
                reverse=True,
            )[:5]
            erp_context["conditions"].append({
                "condition": condition,
                "n_trials": data.get("n_trials"),
                "reliability": (
                    ledger.add(data["split_half_reliability"], f"erp.conditions.{condition}.split_half_reliability", "num", 3)
                    if data.get("split_half_reliability") is not None else "不可用"
                ),
                "sme": (
                    ledger.add(data["sme_uv"], f"erp.conditions.{condition}.sme_uv", "num", 2)
                    if data.get("sme_uv") is not None else "不可用"
                ),
                "peaks": [
                    {
                        "channel": peak.get("channel"),
                        "amplitude": f"{peak.get('peak_amplitude_uv', 0.0):.2f}",
                        "latency": f"{peak.get('peak_latency_ms', 0.0):.1f}",
                    }
                    for peak in peaks
                ],
            })
        erp_context["image"] = _erp_figure(result)

    interpretation_rows = [
        {
            "rule_id": item.rule_id,
            "text": item.text,
            "is_refusal": item.is_refusal,
            "evidence": "; ".join(
                f"{entry['metric_id']}.{entry['field']}={entry['value']}"
                for entry in item.evidence
            ),
        }
        for item in interpretations
    ]

    methods = _method_rows(config, records)

    return {
        "overview": overview,
        "metrics": metric_rows,
        "preprocess": preprocess_rows,
        "spectrum": {
            "band_rows": band_rows,
            "fit_rows": fit_rows,
            "bands": bands,
            "topomaps": topomaps,
            "psd_image": psd_image,
            "truncation_note": spectrum.get("truncation_note") or "",
        },
        "erp": erp_context,
        "interpretation": interpretation_rows,
        "methods": methods,
        "limitations": [
            {"rule_id": item.rule_id, "text": item.text}
            for item in interpretations if item.rule_id.startswith("R-LIM-")
        ],
        "ledger": ledger,
    }


def _method_rows(config: dict[str, Any], records: list[Any]) -> list[dict[str, str]]:
    band_rows = [
        f"{name} {get(config, f'spectrum.bands.{name}')[0]}–{get(config, f'spectrum.bands.{name}')[1]} Hz"
        for name in ("delta", "theta", "alpha", "beta", "gamma")
    ]
    rows = [
        {"label": "陷波", "value": f"{get(config, 'preprocess.notch.freqs')} Hz"},
        {"label": "带通", "value": f"{get(config, 'preprocess.bandpass.l_freq')}–{get(config, 'preprocess.bandpass.h_freq')} Hz"},
        {"label": "参考方式", "value": str(get(config, "preprocess.rereference.method"))},
        {"label": "ICA", "value": f"{get(config, 'preprocess.ica.method')}，{get(config, 'preprocess.ica.n_components')} 成分，种子 {get(config, 'meta.seed')}"},
        {"label": "分段", "value": f"{get(config, 'preprocess.epoch.tmin')}–{get(config, 'preprocess.epoch.tmax')} s，基线 {get(config, 'preprocess.epoch.baseline')} s，拒绝峰峰值 {get(config, 'preprocess.epoch.reject_peak_to_peak_uv')} µV"},
        {"label": "频段定义", "value": "；".join(band_rows)},
        {"label": "谱参数化", "value": f"{get(config, 'spectrum.spectral_param.backend')}（1/f 拟合）"},
        {"label": "ERP 搜索窗", "value": f"{get(config, 'erp.peak_search_window')} s，最小 trial 数 {get(config, 'erp.min_trials')}"},
        {"label": "代理指标说明", "value": "无独立 EOG 时以前额通道代理，方差下降不能区分眼电与脑活动。"},
    ]
    return rows


def build_report(
    result: Any,
    config: dict[str, Any] | None = None,
    interpretations: list[Any] | None = None,
) -> ReportBundle:
    config = config if config is not None else result.config_snapshot
    items = interpretations if interpretations is not None else interpret(result, config)
    table = result.analysis["metrics"]["table"]
    cross_check_metrics(table, result.records)
    context = _build_context(result, config, items)
    context["ledger"].verify()

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    template = env.get_template("report.html.j2")
    html = template.render(**{key: value for key, value in context.items() if key != "ledger"})
    context["ledger"].verify()
    return ReportBundle(html=html, context=context)


def write_report(bundle: ReportBundle, html_path: str | Path) -> Path:
    path = Path(html_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bundle.html, encoding="utf-8")
    return path


def export_pdf(html: str, pdf_path: str | Path) -> Path:
    try:
        from xhtml2pdf import pisa
    except ImportError as exc:
        raise ReportError("PDF 不可用：缺少 xhtml2pdf 依赖。") from exc
    if not FONT_PATH.exists():
        raise ReportError(f"PDF 不可用：未找到中文字体 {FONT_PATH}。")
    font_url = FONT_PATH.as_posix()
    styled = html.replace(
        "<head>",
        "<head><style>"
        f"@font-face {{ font-family: cjk; src: url('file:///{font_url}'); }}"
        "body, table, h1, h2, h3, p, li, td, th { font-family: cjk; }"
        "</style>",
        1,
    )
    path = Path(pdf_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        status = pisa.CreatePDF(io.StringIO(styled), dest=handle, encoding="utf-8")
    if status.err:
        raise ReportError(f"PDF 渲染失败：{status.err}")
    return path