"""FR-09 规则化解读引擎（26 条规则）。

规范来源：specs/04-interpretation.md。
- 数值只从步骤记录 / 指标表取，模板不手写数值；
- 严格禁用词渲染后扫描，不设豁免；条件式禁用词按 04 §2 的临床谓语规则判定；
- 拒绝优先于肯定：同主题拒绝条件满足时抑制肯定句。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from core.config import get
from core.step_record import StepRecord, Timer, software_versions
from interpret.evidence import EvidenceError, resolve_evidence, values_match


class InterpretationError(RuntimeError):
    """解读或报告生成失败（禁用词、证据缺失等）。"""


@dataclass
class Interpretation:
    rule_id: str
    text: str
    evidence: list[dict[str, Any]]
    is_refusal: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "text": self.text,
            "evidence": self.evidence,
            "is_refusal": self.is_refusal,
        }


def _ev(metric_id: str, field: str, value: Any) -> dict[str, Any]:
    return {"metric_id": metric_id, "field": field, "value": value}


def _pct(value: float | None, digits: int = 1) -> str:
    return "不可用" if value is None else f"{value * 100:.{digits}f}%"


def _num(value: float | None, digits: int = 3) -> str:
    return "不可用" if value is None else f"{value:.{digits}f}"


def _sci(value: float | None) -> str:
    return "不可用" if value is None else f"{value:.3e}"


class Facts:
    """从 PipelineResult 中读取规则所需的事实，不自行计算指标。"""

    def __init__(self, result: Any, config: dict[str, Any]):
        self.result = result
        self.config = config
        self.records = {record.step_id: record for record in result.records}
        self.table = {
            row["metric_id"]: row
            for row in result.analysis.get("metrics", {}).get("table", [])
        }
        self.summary = result.summary
        self.meta = result.meta
        self.spectrum = result.analysis.get("spectrum") or {}
        self.erp = result.analysis.get("erp")

    def metric(self, metric_id: str) -> Any:
        row = self.table.get(metric_id)
        return row["value"] if row else None

    def threshold(self, metric_id: str, key: str = "yellow") -> float | None:
        row = self.table.get(metric_id)
        spec = (row or {}).get("thresholds") or {}
        value = spec.get(key)
        return None if value is None else float(value)

    def record(self, step_id: str):
        return self.records.get(step_id)

    def step_value(self, step_id: str, key: str, default: Any = None) -> Any:
        record = self.records.get(step_id)
        if record is None:
            return default
        return (record.metrics_after or {}).get(key, default)


# --- 规则实现 ---

def _rule_hc(facts: Facts) -> list[Interpretation]:
    items: list[Interpretation] = []
    ratio = facts.metric("M-HC-01")
    n_total = int(facts.summary.get("n_channels", 0) or 0)
    n_bad = facts.step_value("S05_bads_detect", "n_bad")
    threshold = facts.threshold("M-HC-01")
    if n_total == 0:
        items.append(Interpretation(
            "R-HC-01", "总通道数为 0，无法计算坏道比例，不提供相关解读。",
            [_ev("summary.n_channels", "value", 0)], True,
        ))
    elif ratio is not None and threshold is not None and ratio > threshold:
        items.append(Interpretation(
            "R-HC-01",
            f"本次数据中被判定为坏道的通道占比为 {_pct(ratio)}（{n_bad}/{n_total}），"
            f"高于 {_pct(threshold)}，后续结果受通道覆盖不足影响。",
            [
                _ev("M-HC-01", "value", ratio),
                _ev("M-HC-01", "n_bad", n_bad),
                _ev("summary.n_channels", "value", n_total),
            ],
        ))

    duration = facts.metric("M-HC-04")
    limit = facts.threshold("M-HC-04")
    if duration is None:
        items.append(Interpretation(
            "R-HC-02", "有效时长不可用，不提供时长稳定性解读。",
            [_ev("M-HC-04", "value", None)], True,
        ))
    elif limit is not None and duration < limit:
        items.append(Interpretation(
            "R-HC-02",
            f"有效数据时长为 {_num(duration, 1)} s，低于 {_num(limit, 1)} s，"
            "频谱与 ERP 估计的稳定性有限。",
            [_ev("M-HC-04", "value", duration), _ev("M-HC-04", "threshold", limit)],
        ))
    return items


def _rule_filter(facts: Facts) -> list[Interpretation]:
    record = facts.record("S04_bandpass")
    attenuation = facts.metric("M-FIL-01")
    correlation = facts.metric("M-FIL-02")
    if record is None or record.status != "ok" or attenuation is None or correlation is None:
        reason = record.reason if record is not None else "无滤波步骤记录"
        return [Interpretation(
            "R-FIL-01", f"滤波指标不可用，不提供滤波效果解读：{reason}",
            [
                _ev("M-FIL-01", "value", attenuation),
                _ev("M-FIL-02", "value", correlation),
            ], True,
        )]
    low = record.params.get("l_freq")
    high = record.params.get("h_freq")
    applied = (facts.record("S03_notch").metrics_after or {}).get("applied_freqs", []) if facts.record("S03_notch") else []
    if applied:
        text = (
            f"在 {applied[0]} Hz 处观察到 {_num(attenuation, 2)} dB 的功率衰减"
            f"（陷波与 {low}–{high} Hz 带通的联合效果）；"
            f"通带内谱形保留相关为 {_num(correlation, 4)}。"
        )
    else:
        text = (
            f"工频陷波未启用（频率 ≥ Nyquist）；{low}–{high} Hz 带通下工频峰衰减 "
            f"{_num(attenuation, 2)} dB，通带内谱形保留相关为 {_num(correlation, 4)}。"
        )
    return [Interpretation(
        "R-FIL-01", text,
        [_ev("M-FIL-01", "value", attenuation), _ev("M-FIL-02", "value", correlation)],
    )]


def _rule_bad(facts: Facts) -> list[Interpretation]:
    record = facts.record("S06_bads_interpolate")
    correlation = facts.metric("M-BAD-01")
    interpolated = (record.metrics_after or {}).get("interpolated_channels", []) if record else []
    threshold = facts.threshold("M-BAD-01")
    if not interpolated or correlation is None:
        reason = record.reason if record is not None else "无插值步骤记录"
        return [Interpretation(
            "R-BAD-01", f"未执行插值或指标不可用，不提供插值可靠性解读：{reason}",
            [_ev("M-BAD-01", "value", correlation)], True,
        )]
    if threshold is not None and correlation < threshold:
        return [Interpretation(
            "R-BAD-01",
            f"插值通道与邻近通道的最小相关为 {_num(correlation, 3)}，"
            f"低于 {_num(threshold, 2)}，提示这些通道的空间插值可靠性有限。",
            [_ev("M-BAD-01", "value", correlation), _ev("M-BAD-01", "threshold", threshold)],
        )]
    return []


def _rule_ica(facts: Facts) -> list[Interpretation]:
    items: list[Interpretation] = []
    apply_record = facts.record("S10_ica_apply")
    n_rejected = facts.metric("M-ICA-01")
    var_ratio = facts.metric("M-ICA-05")
    if apply_record is None or apply_record.status in ("skipped", "disabled") or n_rejected is None:
        reason = apply_record.reason if apply_record is not None else "无 ICA 步骤记录"
        items.append(Interpretation(
            "R-ICA-01", f"ICA 未执行，不提供成分剔除解读：{reason}",
            [_ev("M-ICA-01", "value", n_rejected), _ev("M-ICA-05", "value", var_ratio)], True,
        ))
    else:
        detail = facts.step_value("S10_ica_apply", "M-ICA-02") or []
        probabilities = [
            float(item["proba"]) for item in detail
            if isinstance(item, dict) and item.get("proba") is not None
        ]
        prob_text = " / ".join(f"{value:.3f}" for value in probabilities) if probabilities else "无分类概率"
        items.append(Interpretation(
            "R-ICA-01",
            f"ICA 共剔除 {int(n_rejected)} 个成分，分类概率分别为 {prob_text}；"
            f"剩余方差保留率为 {_pct(var_ratio)}。",
            [
                _ev("M-ICA-01", "value", n_rejected),
                _ev("M-ICA-02", "detail", detail),
                _ev("M-ICA-05", "value", var_ratio),
            ],
        ))

    threshold = facts.threshold("M-ICA-05")
    if var_ratio is None:
        items.append(Interpretation(
            "R-ICA-02", "剩余方差保留率不可用，不提供剔除强度解读。",
            [_ev("M-ICA-05", "value", None)], True,
        ))
    elif threshold is not None and var_ratio < threshold:
        items.append(Interpretation(
            "R-ICA-02",
            f"剩余方差保留率为 {_pct(var_ratio)}，低于 {_pct(threshold)}，"
            "提示剔除成分可能带走了较多信号，结果需谨慎看待。",
            [_ev("M-ICA-05", "value", var_ratio), _ev("M-ICA-05", "threshold", threshold)],
        ))

    ratio = facts.metric("M-ICA-03")
    before = facts.step_value("S10_ica_apply", "frontal_variance_before")
    after = facts.step_value("S10_ica_apply", "frontal_variance_after")
    if ratio is None or before is None or after is None:
        items.append(Interpretation(
            "R-ICA-03", "无前额通道或 ICA 未执行，不提供前额方差变化解读。",
            [_ev("M-ICA-03", "value", ratio)], True,
        ))
    else:
        note = facts.step_value("S10_ica_apply", "no_eog_limitation_note") or "眼电参考为独立 EOG 导联"
        items.append(Interpretation(
            "R-ICA-03",
            f"前额通道平均信号方差由 {_sci(before)} 降至 {_sci(after)}，"
            f"下降比 {_num(ratio, 3)}。{note}。",
            [
                _ev("M-ICA-03", "value", ratio),
                _ev("M-ICA-03", "frontal_variance_before", before),
                _ev("M-ICA-03", "frontal_variance_after", after),
            ],
        ))

    removed = facts.metric("M-ICA-04")
    if removed is not None:
        proj_before = facts.step_value("S10_ica_apply", "eog_projected_variance_before")
        proj_after = facts.step_value("S10_ica_apply", "eog_projected_variance_after")
        items.append(Interpretation(
            "R-ICA-04",
            f"前额信号在眼电参考上的投影方差由 {_sci(proj_before)} 降至 {_sci(proj_after)}，"
            f"被剔除的 EOG 相关方差为 {_sci(removed)}。",
            [
                _ev("M-ICA-04", "value", removed),
                _ev("M-ICA-04", "eog_projected_variance_before", proj_before),
                _ev("M-ICA-04", "eog_projected_variance_after", proj_after),
            ],
        ))
    return items


def _rule_epoch(facts: Facts) -> list[Interpretation]:
    record = facts.record("S11_epoch")
    ratio = facts.metric("M-EPO-01")
    if record is None or record.status == "skipped" or ratio is None:
        reason = record.reason if record is not None else "无分段步骤记录"
        return [Interpretation(
            "R-EPO-01", f"未执行分段，不提供 epoch 保留率解读：{reason}",
            [_ev("M-EPO-01", "value", ratio)], True,
        )]
    threshold = facts.threshold("M-EPO-01")
    if threshold is not None and ratio < threshold:
        n_keep = record.metrics_after.get("n_keep")
        n_total = record.metrics_after.get("n_total")
        reasons = record.metrics_after.get("M-EPO-02") or {}
        reason_text = "、".join(f"{key} {value}" for key, value in reasons.items()) or "无"
        return [Interpretation(
            "R-EPO-01",
            f"epoch 保留率为 {_pct(ratio)}（{n_keep}/{n_total}），低于 {_pct(threshold)}；"
            f"拒绝原因分布为 {reason_text}。",
            [
                _ev("M-EPO-01", "value", ratio),
                _ev("M-EPO-01", "n_keep", n_keep),
                _ev("M-EPO-01", "n_total", n_total),
                _ev("M-EPO-02", "value", reasons),
            ],
        )]
    return []


def _rule_psd(facts: Facts) -> list[Interpretation]:
    items: list[Interpretation] = []
    r2 = facts.metric("M-PSD-01")
    peak_height = facts.metric("M-PSD-02")
    r2_limit = facts.threshold("M-PSD-01")
    peak_limit = facts.threshold("M-PSD-02")
    record = facts.record("S12_spectrum")
    peaks = facts.spectrum.get("alpha_peaks") or []

    if r2 is None:
        reason = record.reason if record is not None else "无频谱步骤记录"
        items.append(Interpretation(
            "R-PSD-02", f"1/f 拟合不可用，不提供基于谱峰的解读：{reason}",
            [_ev("M-PSD-01", "value", None)], True,
        ))
    elif r2_limit is not None and r2 < r2_limit:
        items.append(Interpretation(
            "R-PSD-02",
            f"1/f 拟合优度中位数为 {_num(r2, 3)}，低于 {_num(r2_limit, 2)}，"
            "本报告不提供基于谱峰的解读。",
            [_ev("M-PSD-01", "value", r2), _ev("M-PSD-01", "threshold", r2_limit)], True,
        ))
    elif peak_height is not None and peak_limit is not None and peak_height >= peak_limit:
        best = max(peaks, key=lambda peak: peak.get("height", 0.0)) if peaks else None
        if best is not None:
            items.append(Interpretation(
                "R-PSD-01",
                f"在 {best.get('channel')} 观察到位于 {_num(best.get('center_freq'), 2)} Hz、"
                f"高于 1/f 背景 {_num(best.get('height'), 2)} dB 的谱峰，处于 alpha 频段范围内。",
                [
                    _ev("M-PSD-02", "value", peak_height),
                    _ev(f"spectrum.alpha_peaks.{best.get('channel')}", "center_freq", best.get("center_freq")),
                    _ev(f"spectrum.alpha_peaks.{best.get('channel')}", "height", best.get("height")),
                ],
            ))

    relative = facts.spectrum.get("band_power_relative") or {}
    bands = ("delta", "theta", "alpha", "beta", "gamma")
    means: dict[str, float | None] = {}
    for band in bands:
        values = [v for v in relative.get(band, []) if v is not None]
        means[band] = sum(values) / len(values) if values else None
    if all(value is not None for value in means.values()):
        h_freq = float(get(facts.config, "preprocess.bandpass.h_freq"))
        status = facts.spectrum.get("truncation_status")
        if status == "unknown":
            gamma_note = "gamma 上限的截断状态未知（输入已分段，未由本工具滤波）。"
        elif "gamma" in (facts.spectrum.get("truncated_bands") or []):
            gamma_note = f"gamma 上限受 {h_freq} Hz 低通截断。"
        else:
            gamma_note = "gamma 未受本工具低通截断。"
        items.append(Interpretation(
            "R-PSD-03",
            "各频段相对功率为："
            + "、".join(f"{band} {_pct(means[band])}" for band in bands)
            + f"。频段定义见方法描述；{gamma_note}",
            [
                _ev(f"spectrum.band_power_relative.{band}", "mean", means[band])
                for band in bands
            ],
        ))
    else:
        reason = record.reason if record is not None else "无频谱步骤记录"
        evidence = (
            [
                _ev("record.S12_spectrum.status", "value", record.status),
                _ev("record.S12_spectrum.reason", "value", record.reason),
            ]
            if record is not None else []
        )
        items.append(Interpretation(
            "R-PSD-03",
            f"频段相对功率不可用，不提供完整频段功率解读：{reason}",
            evidence, True,
        ))
    return items


def _rule_erp(facts: Facts) -> list[Interpretation]:
    record = facts.record("S13_erp")
    if facts.erp is None:
        reason = record.reason if record is not None else "无 ERP 步骤记录"
        evidence = (
            [
                _ev("record.S13_erp.status", "value", record.status),
                _ev("record.S13_erp.reason", "value", record.reason),
            ]
            if record is not None else []
        )
        return [Interpretation(
            "R-ERP-04", f"未执行 ERP 分析：{reason}", evidence, True,
        )]
    min_trials = int(facts.erp.get("min_trials", 0))
    sme_limit = facts.threshold("M-ERP-02")
    reliability_limit = facts.threshold("M-ERP-01")
    items: list[Interpretation] = []
    for condition, data in facts.erp.get("conditions", {}).items():
        reliability_id = f"per_condition.{condition}.M-ERP-01"
        sme_id = f"per_condition.{condition}.M-ERP-02"
        n_trials = data.get("n_trials")
        if n_trials is not None and n_trials < min_trials:
            items.append(Interpretation(
                "R-ERP-01",
                f"在 {condition} 条件下，可用 trial 数为 {n_trials}，低于 {min_trials}，"
                "ERP 结果不稳定，本报告不提供该条件的 ERP 解读。",
                [
                    _ev(f"erp.conditions.{condition}.n_trials", "value", n_trials),
                    _ev("erp.min_trials", "value", min_trials),
                ],
                True,
            ))
            continue
        sme = data.get("sme_uv")
        if sme is None or sme_limit is None:
            items.append(Interpretation(
                "R-ERP-02", f"在 {condition} 条件下，标准化测量误差不可用，不予解读。",
                [_ev(sme_id, "value", sme)], True,
            ))
            continue
        if sme > sme_limit:
            items.append(Interpretation(
                "R-ERP-02",
                f"在 {condition} 条件下，标准化测量误差为 {_num(sme, 2)} µV，"
                f"高于 {_num(sme_limit, 1)} µV，数据不足，不予解读。",
                [
                    _ev(sme_id, "value", sme),
                    _ev("config.metrics.thresholds.M-ERP-02.yellow", "value", sme_limit),
                ],
                True,
            ))
            continue
        reliability = data.get("split_half_reliability")
        if reliability is not None and reliability_limit is not None and reliability < reliability_limit:
            items.append(Interpretation(
                "R-ERP-05",
                f"在 {condition} 条件下，奇偶分半信度为 {_num(reliability, 3)}，"
                f"低于红档阈值 {_num(reliability_limit, 2)}，峰值结果不稳定，"
                "本报告不提供该条件的肯定性峰值解读。",
                [
                    _ev(reliability_id, "value", reliability),
                    _ev("config.metrics.thresholds.M-ERP-01.yellow", "value", reliability_limit),
                ],
                True,
            ))
            continue
        peaks = data.get("peaks") or []
        best = max(peaks, key=lambda peak: abs(peak.get("peak_amplitude_uv", 0.0))) if peaks else None
        if reliability is None or best is None:
            items.append(Interpretation(
                "R-ERP-03",
                f"在 {condition} 条件下，分半信度或峰值不可用，不提供该条件的 ERP 解读。",
                [_ev(reliability_id, "value", reliability)], True,
            ))
            continue
        window = facts.erp.get("peak_search_window", [0.0, 0.0])
        peak_id = f"erp.conditions.{condition}.peaks.{best.get('channel')}"
        items.append(Interpretation(
            "R-ERP-03",
            f"在 {condition} 条件下，{best.get('channel')} 的峰值幅度为 "
            f"{_num(best.get('peak_amplitude_uv'), 2)} µV，潜伏期为 "
            f"{_num(best.get('peak_latency_ms'), 1)} ms（搜索窗 "
            f"{_num(window[0] * 1000, 0)}–{_num(window[1] * 1000, 0)} ms）；"
            f"奇偶分半信度为 {_num(reliability, 3)}。",
            [
                _ev(reliability_id, "value", reliability),
                _ev(sme_id, "value", sme),
                _ev(peak_id, "peak_amplitude_uv", best.get("peak_amplitude_uv")),
                _ev(peak_id, "peak_latency_ms", best.get("peak_latency_ms")),
                _ev("erp.peak_search_window", "value", window),
            ],
        ))
    return items


def _rule_limitations(facts: Facts) -> list[Interpretation]:
    items: list[Interpretation] = [
        Interpretation(
            "R-LIM-01",
            "本报告基于单被试单次记录，未做被试间或组间统计检验，不用于临床判断。",
            [],
        )
    ]
    n_channels = int(facts.summary.get("n_channels", 0) or 0)
    channel_limit = int(get(facts.config, "interpret.min_channels_limitation"))
    if n_channels < channel_limit:
        items.append(Interpretation(
            "R-LIM-02",
            f"通道数为 {n_channels}，空间覆盖有限，拓扑与源定位相关结论受限。",
            [_ev("summary.n_channels", "value", n_channels)],
        ))
    uncalibrated = (facts.result.analysis.get("metrics") or {}).get(
        "uncalibrated_threshold_count"
    )
    if uncalibrated:
        items.append(Interpretation(
            "R-LIM-03",
            f"质量评级阈值中有 {uncalibrated} 项为占位经验值，尚未在测试数据上校准，评级仅供参考。",
            [_ev("metrics.uncalibrated_threshold_count", "value", uncalibrated)],
        ))
    if not facts.meta.get("montage_available", True):
        items.append(Interpretation(
            "R-LIM-04", "电极位置信息缺失，拓扑图与空间插值不可用，已按降级策略处理。",
            [_ev("meta.montage_available", "value", False)],
        ))
    denoise_record = facts.record("S18_denoise")
    if denoise_record is not None and denoise_record.status in ("ok", "degraded"):
        items.append(Interpretation(
            "R-LIM-05", "深度学习模块仅在半合成基准上验证，对真实数据的泛化能力未知。",
            [
                _ev("record.S18_denoise.status", "value", denoise_record.status),
                _ev("record.S18_denoise.reason", "value", denoise_record.reason),
            ],
        ))
    if facts.meta.get("is_epoched"):
        items.append(Interpretation(
            "R-LIM-06", "输入已是分段数据，本工具未对其做预处理，因此无法评价其预处理质量。",
            [_ev("meta.is_epoched", "value", True)],
        ))
    ica_record = facts.record("S10_ica_apply")
    if not facts.meta.get("eog_channels") and ica_record is not None and ica_record.status == "ok":
        items.append(Interpretation(
            "R-LIM-07", "前额方差下降不能区分眼电与脑活动。",
            [_ev("meta.eog_channels", "value", [])],
        ))
    return items


def _rule_dl(facts: Facts) -> list[Interpretation]:
    # FR-12/13 在阶段 5 启用；规则已注册，当前不触发。
    return []


RULES = (
    _rule_hc,
    _rule_filter,
    _rule_bad,
    _rule_ica,
    _rule_epoch,
    _rule_psd,
    _rule_erp,
    _rule_dl,
    _rule_limitations,
)

_CLINICAL_PATTERN = re.compile(
    r"(被试|患者|认知|临床|病情)[^。；;\n]{0,12}(正常|异常)"
    r"|(正常|异常)[^。；;\n]{0,12}(被试|患者|认知|临床|病情)"
)


def conditional_violation(text: str) -> str | None:
    """条件式禁用词判定：仅临床谓语/定语用法违规，描述性用法允许。"""
    match = _CLINICAL_PATTERN.search(text)
    return match.group(0) if match else None


def check_forbidden(text: str, config: dict[str, Any]) -> None:
    """严格禁用词 + 条件式禁用词的渲染后扫描；不设豁免。"""
    for word in get(config, "interpret.forbidden_words"):
        if word in text:
            raise InterpretationError(f"解读文本含严格禁用词「{word}」：{text}")
    violation = conditional_violation(text)
    if violation:
        raise InterpretationError(f"解读文本含条件式禁用表达「{violation}」：{text}")


def _digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_interpret_record(
    result: Any,
    config: dict[str, Any],
    items: list[Interpretation],
    duration_s: float = 0.0,
) -> StepRecord:
    """构造 S15_interpret 审计记录（供 interpret / build_report 共用）。"""
    record = StepRecord(
        step_id="S15_interpret", order=15, name="解读生成", requirement="FR-09",
        params={
            "n_rules": len({item.rule_id for item in items}),
            "forbidden_words": list(get(config, "interpret.forbidden_words")),
        },
        status="ok",
        reason=(
            f"生成 {len(items)} 条解读（拒绝 {sum(item.is_refusal for item in items)} 条），"
            "全部证据已解析并与结果一致。"
        ),
        metrics_after={
            "n_interpretations": len(items),
            "n_refusals": sum(item.is_refusal for item in items),
            "rule_ids": sorted({item.rule_id for item in items}),
        },
        duration_s=duration_s,
        input_hash=_digest(result.analysis.get("metrics", {}).get("table", [])),
        output_hash=_digest([item.to_dict() for item in items]),
        software=software_versions(),
    )
    return record


def interpret(
    result: Any,
    config: dict[str, Any],
    with_record: bool = False,
) -> list[Interpretation] | tuple[list[Interpretation], StepRecord]:
    """对一次流水线结果生成解读句列表（确定性）；with_record=True 时附 S15 记录。"""
    with Timer() as timer:
        facts = Facts(result, config)
        items: list[Interpretation] = []
        for rule in RULES:
            items.extend(rule(facts) or [])
        for item in items:
            if not item.text:
                raise InterpretationError(f"规则 {item.rule_id} 生成了空句")
            check_forbidden(item.text, config)
            for entry in item.evidence:
                try:
                    actual = resolve_evidence(result, config, entry)
                except EvidenceError as err:
                    raise InterpretationError(
                        f"规则 {item.rule_id} 的证据无法解析：{err}"
                    ) from err
                if not values_match(actual, entry["value"]):
                    raise InterpretationError(
                        f"规则 {item.rule_id} 的证据 {entry['metric_id']}.{entry['field']} "
                        f"期望 {entry['value']}，实际 {actual}"
                    )
        if not with_record:
            return items
        record = build_interpret_record(result, config, items, timer.elapsed)
    record.duration_s = timer.elapsed
    return items, record