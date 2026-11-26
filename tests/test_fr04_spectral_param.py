"""FR-04 谱参数化适配器（OI-08 裁决：fooof 1.1.1 + 适配器封装）。

规范：specs/02-pipeline.md 第 4 节。适配器隔离后端，更换后端只改适配器。
本阶段只交付适配器与其测试；完整频谱分析属阶段 2。
"""

from __future__ import annotations

import numpy as np
import pytest

from analysis.spectral_param import BACKEND_NAME, fit_aperiodic
from metrics.values import welch_psd


def test_fr04_spectral_param_backend_is_fooof():
    assert BACKEND_NAME == "fooof"


def test_fr04_spectral_param_adapter_fits_real_psd(eeglab_raw, default_config):
    raw, _ = eeglab_raw
    crop = raw.copy().crop(0, 30).load_data()
    freqs, psd = welch_psd(crop, 1.0, 40.0, 4.0)
    result = fit_aperiodic(freqs, psd.mean(axis=0), (1.0, 40.0), default_config)
    assert result["available"] is True
    assert 0.0 <= result["r_squared"] <= 1.0
    assert result["error"] >= 0.0
    assert isinstance(result["peaks"], list)
    assert result["backend"] == "fooof"
    assert result["backend_version"]


def test_fr04_spectral_param_adapter_reports_unavailable_on_flat_spectrum(default_config):
    freqs = np.linspace(1.0, 40.0, 200)
    flat = np.ones_like(freqs)
    result = fit_aperiodic(freqs, flat, (1.0, 40.0), default_config)
    assert result["available"] is False
    assert result["reason"]


def test_fr04_spectral_param_adapter_rejects_empty_input(default_config):
    result = fit_aperiodic(np.array([]), np.array([]), (1.0, 40.0), default_config)
    assert result["available"] is False