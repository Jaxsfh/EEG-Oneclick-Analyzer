"""谱参数化适配器（OI-08 裁决：fooof 1.1.1 稳定版 + 适配器封装）。

规范来源：specs/02-pipeline.md 第 4 节。
对外暴露与后端无关的接口；更换后端只改本模块，不影响 FR-04 与指标计算。
"""

from __future__ import annotations

from typing import Any

import numpy as np

from core.config import get

BACKEND_NAME = "fooof"


def _backend_version() -> str:
    import fooof

    return getattr(fooof, "__version__", "unknown")


def fit_aperiodic(
    freqs: np.ndarray,
    power: np.ndarray,
    f_range: tuple[float, float],
    config: dict[str, Any],
) -> dict[str, Any]:
    """拟合 1/f 背景 + 谱峰。失败时返回 available=False 与原因，不抛异常、不填假值。"""
    unavailable = {
        "available": False,
        "backend": BACKEND_NAME,
        "backend_version": _backend_version(),
        "r_squared": None,
        "error": None,
        "exponent": None,
        "offset": None,
        "peaks": [],
    }
    freqs = np.asarray(freqs, dtype=float)
    power = np.asarray(power, dtype=float)
    if freqs.size == 0 or power.size == 0 or freqs.size != power.size:
        return {**unavailable, "reason": "频率轴或功率谱为空或长度不一致。"}
    if not np.all(np.isfinite(power)) or float(np.max(power)) <= 0:
        return {**unavailable, "reason": "功率谱非有限值或全为非正数，无法拟合。"}
    if float(np.std(power)) == 0.0:
        return {**unavailable, "reason": "功率谱为常数（无 1/f 结构），拟合无意义。"}

    from fooof import FOOOF

    settings = config["spectrum"]["spectral_param"]
    model = FOOOF(
        peak_width_limits=list(settings["peak_width_limits"]),
        max_n_peaks=int(settings["max_n_peaks"]),
        peak_threshold=float(settings["peak_threshold"]),
        verbose=False,
    )
    try:
        model.fit(freqs, power, list(f_range))
    except Exception as exc:
        return {**unavailable, "reason": f"谱参数化拟合失败：{exc}"}

    peaks = [
        {"center_freq": float(row[0]), "height": float(row[1]), "width": float(row[2])}
        for row in np.asarray(model.peak_params_).reshape(-1, 3)
    ]
    return {
        "available": True,
        "backend": BACKEND_NAME,
        "backend_version": _backend_version(),
        "r_squared": float(model.r_squared_),
        "error": float(model.error_),
        "exponent": float(model.aperiodic_params_[1]),
        "offset": float(model.aperiodic_params_[0]),
        "peaks": peaks,
        "reason": "",
    }