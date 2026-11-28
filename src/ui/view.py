"""FR-06 界面渲染决策与参数编辑（纯函数，便于测试）。

规范来源：specs/05-ui-report.md 第 1 节。
- 两个开关关闭时对应内容不进入视图模型（界面不渲染）；
- 初学者隐藏参数控件，专家可编辑并触发重跑；
- 开关只影响界面，不影响步骤记录、报告与复现包（OI-07）。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from core.config import get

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
) -> ViewModel:
    sections: list[StepSection] = []
    if show_steps:
        for record in result.records:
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
                "reason": record.reason,
            }
            for record in result.records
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