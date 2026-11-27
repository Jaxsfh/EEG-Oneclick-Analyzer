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

PARAM_CONTROLS = (
    {"key": "preprocess.bandpass.l_freq", "label": "带通下限 (Hz)", "kind": "float", "step_id": "S04_bandpass"},
    {"key": "preprocess.bandpass.h_freq", "label": "带通上限 (Hz)", "kind": "float", "step_id": "S04_bandpass"},
    {"key": "preprocess.bads.corr_threshold", "label": "邻域相关阈值", "kind": "float", "step_id": "S05_bads_detect"},
    {"key": "preprocess.ica.n_components", "label": "ICA 成分数", "kind": "int", "step_id": "S08_ica_fit"},
    {"key": "dl.ic_threshold", "label": "ICLabel 剔除阈值", "kind": "float", "step_id": "S09_ica_classify"},
    {"key": "preprocess.epoch.reject_peak_to_peak_uv", "label": "epoch 峰峰值拒绝阈值 (µV)", "kind": "float", "step_id": "S11_epoch"},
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