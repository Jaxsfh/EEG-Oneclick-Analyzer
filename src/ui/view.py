"""FR-06 界面渲染决策与参数编辑（纯函数，便于测试）。

规范来源：specs/05-ui-report.md 第 1 节。
- 两个开关关闭时对应内容不进入视图模型（界面不渲染）；
- 初学者隐藏参数控件，专家可编辑并触发重跑；
- 开关只影响界面，不影响步骤记录、报告与复现包（OI-07）。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any

from core.config import get
from reading.companions import is_neuracle_event_filename
from reading.loader import InputError, parse_drop_channels

SPECTRUM_BANDS = ("delta", "theta", "alpha", "beta", "gamma")
UPLOAD_TYPES = (
    "edf", "bdf", "set", "fdt", "vhdr", "vmrk", "eeg", "gdf", "fif", "cnt",
)
_PRIMARY_SUFFIXES = (".vhdr", ".set", ".edf", ".bdf", ".gdf", ".fif", ".cnt")


def select_upload_entry(paths: list[Path]) -> Path:
    """从一批上传文件识别唯一主入口，并校验 BrainVision/EEGLAB/Neuracle 配套提示。"""
    files = [Path(path) for path in paths]
    bdf_files = [path for path in files if path.suffix.lower() == ".bdf"]
    event_bdfs = [
        path for path in bdf_files if is_neuracle_event_filename(path.name)
    ]
    primaries = [
        path for path in files
        if path.suffix.lower() in _PRIMARY_SUFFIXES
        and not (
            path.suffix.lower() == ".bdf"
            and is_neuracle_event_filename(path.name)
        )
    ]
    if not primaries and event_bdfs:
        event = event_bdfs[0]
        raise InputError(
            f"检测到事件文件 {event.name}，请同时选中对应的脑电数据文件"
            "（如 data.bdf）一起上传。"
        )
    if len(primaries) > 1:
        names = "、".join(path.name for path in primaries)
        raise InputError(
            f"检测到多个主文件：{names}。一次只能分析一个主文件，请只保留一个。"
        )
    if primaries:
        entry = primaries[0]
        if entry.suffix.lower() == ".vhdr" and not entry.with_suffix(".eeg").is_file():
            raise InputError(
                f"BrainVision 缺少数据文件 {entry.with_suffix('.eeg').name}。"
                "请同时上传同名 .vhdr、.eeg 与可选 .vmrk 文件。"
            )
        return entry
    suffixes = {path.suffix.lower() for path in files}
    if ".eeg" in suffixes:
        raise InputError(
            "BrainVision 的 .eeg 文件不含头信息，请同时上传对应的 .vhdr 与 .vmrk 文件；"
            "若为其他设备专有 .eeg 格式，请先导出为 EDF/BDF/SET。"
        )
    if ".fdt" in suffixes:
        raise InputError("检测到孤立的 .fdt 文件，请同时上传同名的 .set 与 .fdt。")
    if ".vmrk" in suffixes:
        raise InputError(
            "检测到孤立的 .vmrk 文件，请同时上传同名的 .vhdr、.eeg 与 .vmrk。"
        )
    raise InputError(
        "未找到可分析的主文件。请上传 EDF、BDF、SET、BrainVision（.vhdr）、FIF、GDF 或 CNT 文件。"
    )


AUTO_DROP_TOKENS = (
    "ECG", "EKG", "EOG", "HEO", "HEOR", "HEOL", "VEO", "VEOU", "VEOL",
    "EMG", "M1", "M2", "A1", "A2", "CB1", "CB2", "STATUS", "STI",
)


def auto_drop_candidates(channels: list[str]) -> list[str]:
    """返回当前文件中匹配常见非脑电/辅助通道命名的通道，保持原顺序。"""
    candidates = []
    for channel in channels:
        upper = channel.upper().replace(" ", "")
        if any(upper == token or upper.startswith(token) for token in AUTO_DROP_TOKENS):
            candidates.append(channel)
    return candidates


def with_drop_channels(config: dict[str, Any], channels: Any) -> dict[str, Any]:
    """写入 preprocess.drop_channels 的配置副本，供分析/重跑/复现快照使用。"""
    updated = deepcopy(config)
    updated.setdefault("preprocess", {})["drop_channels"] = parse_drop_channels(channels)
    return updated


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _number_text(value: Any, digits: int = 4, suffix: str = "") -> str:
    number = _finite(value)
    return f"{number:.{digits}f}{suffix}" if number is not None else "不可用"


def spectrum_band_rows(spectrum: dict[str, Any]) -> list[dict[str, str]]:
    bands = spectrum.get("bands") or {}
    absolute = spectrum.get("band_power_absolute_uv2") or {}
    relative = spectrum.get("band_power_relative") or {}
    rows = []
    for band in SPECTRUM_BANDS:
        abs_values = [v for v in (absolute.get(band) or []) if _finite(v) is not None]
        rel_values = [v for v in (relative.get(band) or []) if _finite(v) is not None]
        low, high = (bands.get(band) or ["?", "?"])[:2]
        rows.append({
            "频段": band,
            "范围": f"{low}–{high} Hz",
            "平均绝对功率 (µV²)": (
                _number_text(sum(abs_values) / len(abs_values), 4)
                if abs_values else "不可用"
            ),
            "平均相对功率 (%)": (
                _number_text(sum(rel_values) / len(rel_values) * 100, 2, "%")
                if rel_values else "不可用"
            ),
        })
    return rows


def spectrum_channel_rows(
    spectrum: dict[str, Any], *, relative: bool
) -> list[dict[str, str]]:
    names = spectrum.get("ch_names") or []
    values = spectrum.get(
        "band_power_relative" if relative else "band_power_absolute_uv2"
    ) or {}
    rows = []
    for index, name in enumerate(names):
        row = {"通道": name}
        for band in SPECTRUM_BANDS:
            series = values.get(band) or []
            value = series[index] if index < len(series) else None
            row[f"{band} {'相对' if relative else '绝对'}功率{' (%)' if relative else ' (µV²)'}"] = (
                _number_text(float(value) * 100, 2, "%")
                if relative and _finite(value) is not None
                else _number_text(value, 4)
            )
        rows.append(row)
    return rows


def spectrum_fit_rows(spectrum: dict[str, Any]) -> list[dict[str, str]]:
    rows = []
    for fit in spectrum.get("aperiodic_fit") or []:
        available = bool(fit.get("available"))
        rows.append({
            "通道": fit.get("channel", "未知"),
            "可用": "是" if available else "否",
            "offset": _number_text(fit.get("offset"), 4) if available else "不可用",
            "exponent": _number_text(fit.get("exponent"), 3) if available else "不可用",
            "R²": _number_text(fit.get("r_squared"), 4) if available else "不可用",
            "error": _number_text(fit.get("error"), 4) if available else "不可用",
            "峰数": str(len(fit.get("peaks") or [])) if available else "不可用",
            "不可用原因": "" if available else (fit.get("reason") or "该通道拟合不可用"),
        })
    return rows


def _erp_warning(
    n_trials: Any, reliability: Any, sme: Any, min_trials: int,
    reliability_limit: float, sme_limit: float,
) -> str:
    if n_trials == 0:
        return "无保留 epoch，不予解读"
    if n_trials is not None and n_trials < min_trials:
        return "数据不足，不予解读"
    if reliability is None or sme is None:
        return "指标不可用，不予解读"
    if reliability < reliability_limit:
        return "信度不足，仅供参考"
    if sme > sme_limit:
        return "测量误差过高，不予解读"
    return ""


def erp_condition_rows(erp: dict[str, Any], config: dict[str, Any]) -> list[dict[str, str]]:
    per_condition = erp.get("per_condition") or {}
    min_trials = int(erp.get("min_trials", 0))
    rel_spec = get(config, "metrics.thresholds.M-ERP-01")
    sme_spec = get(config, "metrics.thresholds.M-ERP-02")
    rows = []
    for condition, data in (erp.get("conditions") or {}).items():
        record = per_condition.get(condition) or data
        n_trials = record.get("n_trials")
        reliability = record.get("M-ERP-01")
        sme = record.get("M-ERP-02")
        warning = _erp_warning(
            n_trials, reliability, sme, min_trials,
            float(rel_spec["yellow"]), float(sme_spec["yellow"]),
        )
        rows.append({
            "条件": condition,
            "trial 数": "不可用" if n_trials is None else str(int(n_trials)),
            "分半信度": _number_text(reliability, 4),
            "SME (µV)": _number_text(sme, 4),
            "达到最小 trial": "是" if record.get("meets_min_trials") else "否",
            "空条件": "是" if record.get("empty_condition") else "否",
            "解读状态": warning or "可解读",
        })
    return rows


def erp_peak_rows(erp: dict[str, Any], config: dict[str, Any]) -> list[dict[str, str]]:
    per_condition = erp.get("per_condition") or {}
    min_trials = int(erp.get("min_trials", 0))
    rel_spec = get(config, "metrics.thresholds.M-ERP-01")
    sme_spec = get(config, "metrics.thresholds.M-ERP-02")
    rows = []
    for condition, data in (erp.get("conditions") or {}).items():
        record = per_condition.get(condition) or data
        warning = _erp_warning(
            record.get("n_trials"), record.get("M-ERP-01"), record.get("M-ERP-02"),
            min_trials, float(rel_spec["yellow"]), float(sme_spec["yellow"]),
        )
        note = "（信度不足，仅供参考）" if warning == "信度不足，仅供参考" else ""
        for peak in record.get("peaks") or []:
            rows.append({
                "条件": condition,
                "通道": peak.get("channel", ""),
                "幅度 (µV)": _number_text(peak.get("peak_amplitude_uv"), 2),
                "潜伏期 (ms)": _number_text(peak.get("peak_latency_ms"), 1),
                "极性": peak.get("polarity", ""),
                "备注": note,
            })
    return rows


def interpretation_rows(items: list[Any]) -> list[dict[str, Any]]:
    rows = []
    for item in items:
        evidence = "; ".join(
            f"{entry['metric_id']}.{entry['field']}={_number_text(entry['value'], 4)}"
            for entry in item.evidence
        )
        rows.append({
            "规则编号": item.rule_id,
            "类型": "拒绝解读" if item.is_refusal else "描述性解读",
            "文本": item.text,
            "证据": evidence,
        })
    return rows


def limitation_rows(items: list[Any]) -> list[dict[str, Any]]:
    return [
        {"规则编号": item.rule_id, "局限性说明": item.text}
        for item in items if item.rule_id.startswith("R-LIM-")
    ]


PARAM_GROUPS = (
    {
        "group": "S03 陷波", "controls": (
            {"key": "preprocess.notch.enabled", "label": "启用陷波", "kind": "bool", "step_id": "S03_notch"},
            {"key": "preprocess.notch.freqs", "label": "工频频率 (Hz)", "kind": "choice_list",
             "options": [50.0, 60.0], "step_id": "S03_notch"},
            {"key": "preprocess.notch.width_hz", "label": "陷波带宽 (Hz)", "kind": "float",
             "min": 0.1, "max": 10.0, "step": 0.1, "step_id": "S03_notch"},
        ),
    },
    {
        "group": "S04 带通", "controls": (
            {"key": "preprocess.bandpass.l_freq", "label": "带通下限 (Hz)", "kind": "float",
             "min": 0.1, "max": 100.0, "step": 0.1, "step_id": "S04_bandpass"},
            {"key": "preprocess.bandpass.h_freq", "label": "带通上限 (Hz)", "kind": "float",
             "min": 0.1, "max": 200.0, "step": 0.1, "step_id": "S04_bandpass"},
        ),
    },
    {
        "group": "S05 坏道检测", "controls": (
            {"key": "preprocess.bads.corr_threshold", "label": "邻域相关阈值", "kind": "float",
             "min": 0.0, "max": 1.0, "step": 0.05, "step_id": "S05_bads_detect"},
            {"key": "healthcheck.noisy_z_threshold", "label": "高噪声 z 阈值", "kind": "float",
             "min": 0.5, "max": 20.0, "step": 0.5, "step_id": "S05_bads_detect"},
        ),
    },
    {
        "group": "S06 插值", "controls": (
            {"key": "preprocess.bads.interpolate", "label": "启用插值", "kind": "bool", "step_id": "S06_bads_interpolate"},
            {"key": "preprocess.bads.interpolate_method", "label": "插值方法", "kind": "choice",
             "options": ["spline", "MNE"], "step_id": "S06_bads_interpolate"},
            {"key": "preprocess.bads.min_neighbors", "label": "最少邻域数", "kind": "int",
             "min": 0, "max": 10, "step": 1, "step_id": "S06_bads_interpolate"},
            {"key": "preprocess.bads.n_neighbors_for_metric", "label": "邻域通道数", "kind": "int",
             "min": 1, "max": 10, "step": 1, "step_id": "S06_bads_interpolate"},
        ),
    },
    {
        "group": "S07 重参考", "controls": (
            {"key": "preprocess.rereference.method", "label": "重参考方式", "kind": "choice",
             "options": ["average"], "step_id": "S07_rereference"},
        ),
    },
    {
        "group": "S08 ICA", "controls": (
            {"key": "preprocess.ica.enabled", "label": "启用 ICA", "kind": "bool", "step_id": "S08_ica_fit"},
            {"key": "preprocess.ica.n_components", "label": "ICA 成分数", "kind": "int",
             "min": 1, "max": 64, "step": 1, "step_id": "S08_ica_fit"},
            {"key": "preprocess.ica.method", "label": "ICA 方法", "kind": "choice",
             "options": ["infomax", "fastica", "picard"], "step_id": "S08_ica_fit"},
            {"key": "preprocess.ica.max_iter", "label": "最大迭代次数", "kind": "int",
             "min": 10, "max": 5000, "step": 10, "step_id": "S08_ica_fit"},
            {"key": "preprocess.ica.fit_highpass_hz", "label": "拟合高通 (Hz)", "kind": "float",
             "min": 0.0, "max": 10.0, "step": 0.1, "step_id": "S08_ica_fit"},
            {"key": "preprocess.ica.min_channels", "label": "ICA 最低通道数", "kind": "int",
             "min": 1, "max": 64, "step": 1, "step_id": "S08_ica_fit"},
        ),
    },
    {
        "group": "S09 分类", "controls": (
            {"key": "dl.ic_method", "label": "分类方法", "kind": "choice",
             "options": ["iclabel", "rule"], "step_id": "S09_ica_classify"},
            {"key": "dl.ic_threshold", "label": "ICLabel 剔除阈值", "kind": "float",
             "min": 0.0, "max": 1.0, "step": 0.05, "step_id": "S09_ica_classify"},
            {"key": "dl.iclabel_min_channels", "label": "ICLabel 最低通道数", "kind": "int",
             "min": 1, "max": 64, "step": 1, "step_id": "S09_ica_classify"},
            {"key": "dl.rule_corr_threshold", "label": "规则法相关阈值", "kind": "float",
             "min": 0.0, "max": 1.0, "step": 0.05, "step_id": "S09_ica_classify"},
            {"key": "dl.rule_kurtosis_threshold", "label": "规则法峰度阈值", "kind": "float",
             "min": 0.0, "max": 20.0, "step": 0.5, "step_id": "S09_ica_classify"},
        ),
    },
    {
        "group": "S11 分段", "controls": (
            {"key": "preprocess.epoch.enabled", "label": "启用分段", "kind": "bool", "step_id": "S11_epoch"},
            {"key": "preprocess.epoch.tmin", "label": "tmin (s)", "kind": "float",
             "min": -2.0, "max": 2.0, "step": 0.1, "step_id": "S11_epoch"},
            {"key": "preprocess.epoch.tmax", "label": "tmax (s)", "kind": "float",
             "min": -1.0, "max": 5.0, "step": 0.1, "step_id": "S11_epoch"},
            {"key": "preprocess.epoch.baseline", "label": "基线区间 (s)", "kind": "range",
             "min": -2.0, "max": 5.0, "step": 0.1, "step_id": "S11_epoch"},
            {"key": "preprocess.epoch.reject_peak_to_peak_uv", "label": "峰峰值拒绝阈值 (µV)",
             "kind": "float", "min": 0.0, "max": 1000.0, "step": 10.0, "step_id": "S11_epoch"},
            {"key": "preprocess.epoch.event_repeated", "label": "同采样点重复事件策略（drop 保留首个 / merge 合并 / error 报错）",
             "kind": "choice", "options": ["drop", "merge", "error"], "step_id": "S11_epoch"},
        ),
    },
    {
        "group": "S12 频谱", "controls": (
            {"key": "spectrum.fmin", "label": "fmin (Hz)", "kind": "float",
             "min": 0.1, "max": 20.0, "step": 0.5, "step_id": "S12_spectrum"},
            {"key": "spectrum.fmax", "label": "fmax (Hz)", "kind": "float",
             "min": 1.0, "max": 100.0, "step": 1.0, "step_id": "S12_spectrum"},
            {"key": "spectrum.window_s", "label": "Welch 窗长 (s)", "kind": "float",
             "min": 0.5, "max": 20.0, "step": 0.5, "step_id": "S12_spectrum"},
            {"key": "spectrum.spectral_param.enabled", "label": "启用 1/f 拟合", "kind": "bool",
             "step_id": "S12_spectrum"},
            {"key": "spectrum.spectral_param.peak_threshold", "label": "1/f 峰阈值",
             "kind": "float", "min": 0.0, "max": 20.0, "step": 0.5, "step_id": "S12_spectrum"},
            {"key": "spectrum.spectral_param.max_n_peaks", "label": "1/f 最大峰数", "kind": "int",
             "min": 1, "max": 20, "step": 1, "step_id": "S12_spectrum"},
            {"key": "spectrum.spectral_param.peak_width_limits", "label": "峰宽范围 (Hz)",
             "kind": "range", "min": 0.1, "max": 40.0, "step": 0.5, "step_id": "S12_spectrum"},
            {"key": "spectrum.spectral_param.alpha_peak_search", "label": "alpha 峰搜索 (Hz)",
             "kind": "range", "min": 0.1, "max": 40.0, "step": 0.5, "step_id": "S12_spectrum"},
        ),
    },
    {
        "group": "S13 ERP", "controls": (
            {"key": "erp.baseline", "label": "ERP 基线区间 (s)", "kind": "range",
             "min": -2.0, "max": 2.0, "step": 0.1, "step_id": "S13_erp"},
            {"key": "erp.peak_search_window", "label": "峰值搜索窗 (s)", "kind": "range",
             "min": -1.0, "max": 3.0, "step": 0.05, "step_id": "S13_erp"},
            {"key": "erp.min_trials", "label": "最小 trial 数", "kind": "int",
             "min": 1, "max": 200, "step": 1, "step_id": "S13_erp"},
        ),
    },
)

PARAM_CONTROLS = tuple(
    {**control, "group": group["group"]}
    for group in PARAM_GROUPS
    for control in group["controls"]
)


@dataclass
class StepSection:
    step_id: str
    name: str
    status: str
    reason: str
    figures: list[dict[str, Any]] = field(default_factory=list)

    @property
    def show_figure(self) -> bool:
        return bool(self.figures)


@dataclass
class ViewModel:
    step_sections: list[StepSection]
    log_rows: list[dict[str, Any]]
    param_controls: list[dict[str, Any]]


def build_param_controls(config: dict[str, Any], mode: str) -> list[dict[str, Any]]:
    if mode != "expert":
        return []
    controls = []
    for control in PARAM_CONTROLS:
        item = dict(control)
        item["value"] = get(config, control["key"])
        controls.append(item)
    return controls


def build_view(
    result: Any,
    show_steps: bool,
    show_log: bool,
    mode: str,
    config: dict[str, Any] | None = None,
    records: list[Any] | None = None,
) -> ViewModel:
    selected_records = records if records is not None else result.records
    sections: list[StepSection] = []
    if show_steps:
        for record in selected_records:
            sections.append(StepSection(
                step_id=record.step_id,
                name=record.name,
                status=record.status,
                reason=record.reason,
                figures=list(record.figures or []),
            ))
    log_rows: list[dict[str, Any]] = []
    if show_log:
        log_rows = [
            {
                "step_id": record.step_id,
                "name": record.name,
                "params": record.params,
                "metrics_before": record.metrics_before,
                "metrics_after": record.metrics_after,
                "reason": record.reason,
            }
            for record in selected_records
        ]
    controls = build_param_controls(config if config is not None else result.config_snapshot, mode)
    return ViewModel(step_sections=sections, log_rows=log_rows, param_controls=controls)


def apply_param_overrides(config: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """把专家模式修改写入配置副本；键不存在时抛 KeyError（不静默忽略）。"""
    updated = deepcopy(config)
    for dotted, value in overrides.items():
        parts = dotted.split(".")
        node = updated
        for part in parts[:-1]:
            node = node[part]
        if parts[-1] not in node:
            raise KeyError(f"配置键不存在：{dotted}")
        node[parts[-1]] = value
    return updated