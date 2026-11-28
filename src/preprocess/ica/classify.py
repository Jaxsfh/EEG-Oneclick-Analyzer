"""ICA 成分分类：ICLabel（默认）与规则法（降级）。

规范来源：specs/02-pipeline.md 3.5.1 / 3.5.2，specs/06-deep-learning.md 第 1 节。
OI-02 已裁决：默认 iclabel，电极位置缺失或通道太少退回规则法。
"""

from __future__ import annotations

import hashlib
import importlib.util
from importlib.resources import files
from typing import Any

import mne
import numpy as np
import scipy.stats

from core.config import get
from metrics.values import eeg_reference_signal
from reading.loader import eeg_names

ARTIFACT_CLASSES = (
    "muscle artifact",
    "eye blink",
    "heart beat",
    "line noise",
    "channel noise",
)


def choose_method(
    raw: mne.io.BaseRaw, montage_available: bool, config: dict[str, Any]
) -> tuple[str, str]:
    """返回 (方法, 理由)。降级判据见 02-pipeline 3.5。"""
    requested = str(get(config, "dl.ic_method"))
    n_eeg = len(eeg_names(raw))
    min_channels = int(get(config, "dl.iclabel_min_channels"))
    if requested == "rule":
        return "rule", "配置指定规则法（dl.ic_method=rule）。"
    if not montage_available:
        return "rule", (
            "电极位置缺失（规范化后仍无 montage），ICLabel 依赖电极布局，自动退回规则法。"
        )
    if n_eeg < min_channels:
        return "rule", (
            f"EEG 通道数 {n_eeg} 少于 ICLabel 最低要求 {min_channels}，自动退回规则法。"
        )
    return "iclabel", "默认使用 ICLabel（电极位置可用且通道数充足）。"


def iclabel_weight_info() -> dict[str, Any]:
    """定位 mne-icalabel 实际后端加载的权重文件并计算 SHA256（审查 02 M14）。"""
    import mne_icalabel

    backend = None
    if importlib.util.find_spec("torch") is not None:
        backend, filename = "torch", "ICLabelNet.pt"
    elif importlib.util.find_spec("onnxruntime") is not None:
        backend, filename = "onnx", "ICLabelNet.onnx"
    else:
        return {
            "status": "unpinned",
            "library": "mne-icalabel",
            "library_version": mne_icalabel.__version__,
            "model_name": "ICLabel",
            "backend": None,
            "weight_file": None,
            "sha256": None,
            "input_band_assumption": "设计输入频带 1–100 Hz；当前流水线输入 1–40 Hz 带通数据（不一致）。",
            "validation_scope": "未在当前用户数据上做人工金标准准确率验证；概率仅作剔除依据。",
            "note": "未找到 onnxruntime/torch 后端，权重无法固定。",
        }
    try:
        resource = files("mne_icalabel.iclabel.network") / "assets" / filename
        digest = hashlib.sha256(resource.read_bytes()).hexdigest()
        status, note = "pinned", "权重随 mne-icalabel 安装包固定。"
    except Exception as err:  # noqa: BLE001 - 无法定位时如实标 unpinned
        return {
            "status": "unpinned",
            "library": "mne-icalabel",
            "library_version": mne_icalabel.__version__,
            "model_name": "ICLabel",
            "backend": backend,
            "weight_file": filename,
            "sha256": None,
            "input_band_assumption": "设计输入频带 1–100 Hz；当前流水线输入 1–40 Hz 带通数据（不一致）。",
            "validation_scope": "未在当前用户数据上做人工金标准准确率验证；概率仅作剔除依据。",
            "note": f"权重不可定位：{type(err).__name__}: {err}；复现性受限。",
        }
    return {
        "status": status,
        "library": "mne-icalabel",
        "library_version": mne_icalabel.__version__,
        "model_name": "ICLabel",
        "backend": backend,
        "weight_file": filename,
        "sha256": digest,
        "input_band_assumption": "设计输入频带 1–100 Hz；当前流水线输入 1–40 Hz 带通数据（不一致）。",
        "validation_scope": "未在当前用户数据上做人工金标准准确率验证；概率仅作剔除依据。",
        "note": note,
    }


def classify_iclabel(
    raw: mne.io.BaseRaw, ica: mne.preprocessing.ICA, config: dict[str, Any]
) -> dict[str, Any]:
    import mne_icalabel

    weight_info = iclabel_weight_info()
    result = mne_icalabel.label_components(raw, ica, method="iclabel")
    labels = list(result["labels"])
    proba = np.asarray(result["y_pred_proba"], dtype=float)
    scores = np.asarray(ica.labels_scores_, dtype=float)
    threshold = float(get(config, "dl.ic_threshold"))
    reject_classes = set(get(config, "dl.reject_classes"))
    rejected = [
        i
        for i, (label, p) in enumerate(zip(labels, proba))
        if label in reject_classes and p >= threshold
    ]
    return {
        "method": "iclabel",
        "model_name": "ICLabel",
        "model_version": mne_icalabel.__version__,
        "labels": labels,
        "proba": proba.tolist(),
        "scores": scores.tolist(),
        "threshold": threshold,
        "reject_classes": sorted(reject_classes),
        "rejected": rejected,
        "rejected_detail": [
            {"index": i, "label": labels[i], "proba": float(proba[i])} for i in rejected
        ],
        "weight_info": weight_info,
    }


def classify_rule(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA,
    config: dict[str, Any],
    eog_channels: list[str],
) -> dict[str, Any]:
    """规则法：成分与眼电参考的相关 + 峰度阈值。阈值为占位，待校准。"""
    sources = ica.get_sources(raw).get_data()
    reference, reference_kind = eeg_reference_signal(raw, eog_channels)
    corr_threshold = float(get(config, "dl.rule_corr_threshold"))
    kurtosis_threshold = float(get(config, "dl.rule_kurtosis_threshold"))
    correlations: list[float | None] = []
    kurtoses: list[float] = []
    rejected: list[int] = []
    for index in range(sources.shape[0]):
        component = sources[index]
        kurtosis = float(scipy.stats.kurtosis(component, fisher=True, bias=False))
        kurtoses.append(kurtosis)
        correlation = None
        if reference is not None and component.std() > 0 and reference.std() > 0:
            correlation = float(np.corrcoef(component, reference)[0, 1])
        correlations.append(correlation)
        by_corr = correlation is not None and abs(correlation) > corr_threshold
        by_kurtosis = kurtosis > kurtosis_threshold
        if by_corr or by_kurtosis:
            rejected.append(index)
    return {
        "method": "rule",
        "model_name": "rule-based (EOG correlation + kurtosis)",
        "model_version": "1.0",
        "labels": ["rule_rejected" if i in rejected else "rule_kept" for i in range(len(kurtoses))],
        "proba": [None] * len(kurtoses),
        "scores": [],
        "threshold": corr_threshold,
        "kurtosis_threshold": kurtosis_threshold,
        "eog_reference_kind": reference_kind,
        "correlations": correlations,
        "kurtoses": kurtoses,
        "rejected": rejected,
        "rejected_detail": [
            {
                "index": i,
                "correlation": correlations[i],
                "kurtosis": kurtoses[i],
            }
            for i in rejected
        ],
    }