"""FR-04 频谱分析。规范：specs/01-requirements.md#FR-04、02-pipeline.md 第 4 节。"""

from __future__ import annotations

import mne
import numpy as np
import pytest

from analysis.spectrum import BAND_ORDER, run


def test_fr04_psd_shape_and_values(eeglab_pipeline):
    spectrum = eeglab_pipeline.analysis["spectrum"]
    freqs = np.asarray(spectrum["freqs"])
    assert freqs.size > 0
    assert spectrum["psd_shape"][0] == 30
    assert spectrum["psd_shape"][1] == freqs.size
    assert np.all(np.isfinite(freqs))


def test_fr04_five_band_power_table(eeglab_pipeline):
    spectrum = eeglab_pipeline.analysis["spectrum"]
    assert set(spectrum["band_power_relative"]) == set(BAND_ORDER)
    assert set(spectrum["band_power_absolute_uv2"]) == set(BAND_ORDER)
    relative = np.asarray([spectrum["band_power_relative"][b] for b in BAND_ORDER])
    sums = relative.sum(axis=0)
    assert np.allclose(sums, 1.0, atol=1e-6)


def test_fr04_band_definitions_in_report(eeglab_pipeline):
    record = eeglab_pipeline.record("S12_spectrum")
    bands = record.params["bands"]
    assert bands["alpha"] == [8.0, 12.0]
    assert bands["gamma"] == [30.0, 40.0]
    assert set(bands) == set(BAND_ORDER)


def test_fr04_gamma_truncation_flagged(eeglab_pipeline):
    spectrum = eeglab_pipeline.analysis["spectrum"]
    assert "gamma" in spectrum["truncated_bands"]
    assert spectrum["truncation_status"] == "flagged"
    assert "截断" in eeglab_pipeline.record("S12_spectrum").reason


def test_fr04_epoched_input_truncation_unknown(epoched_set, default_config):
    """审查 01 L10：已分段输入未由本工具滤波，不得套用 config 低通截断结论。"""
    from core.pipeline import run_pipeline

    result = run_pipeline(epoched_set, default_config)
    spectrum = result.analysis["spectrum"]
    assert spectrum["truncation_status"] == "unknown"
    assert spectrum["truncated_bands"] is None
    assert "输入已分段，未由本工具滤波，截断状态未知" in result.record("S12_spectrum").reason


def test_fr04_s12_record_contains_report_sources(eeglab_pipeline):
    """审查 02 批次 3 打底：S12 metrics_after 必须承载报告所用数值。"""
    record = eeglab_pipeline.record("S12_spectrum")
    spectrum = eeglab_pipeline.analysis["spectrum"]
    assert record.metrics_after["band_power_absolute_uv2"] == spectrum["band_power_absolute_uv2"]
    assert record.metrics_after["band_power_relative"] == spectrum["band_power_relative"]
    assert record.metrics_after["aperiodic_fit"] == spectrum["aperiodic_fit"]
    assert record.metrics_after["alpha_peaks"] == spectrum["alpha_peaks"]
    assert record.metrics_after["bands"] == spectrum["bands"]


def test_fr04_band_topomap(eeglab_pipeline, tmp_path):
    from core.config import load_config

    raw = eeglab_pipeline.data
    result, record = run(
        raw, load_config(), order=12, meta=eeglab_pipeline.meta, figures_dir=tmp_path
    )
    assert record.metrics_after["topomap_available"] is True
    topomaps = [f for f in record.figures if f["kind"] == "topomap"]
    assert len(topomaps) == 5
    for figure in topomaps:
        from pathlib import Path

        assert Path(figure["path"]).exists()


def test_fr04_topomap_unavailable_without_montage(eeglab_raw, default_config, tmp_path):
    raw, meta = eeglab_raw
    stripped = raw.copy()
    stripped.set_montage(None)
    result, record = run(stripped, default_config, order=12, meta=meta, figures_dir=tmp_path)
    assert record.metrics_after["topomap_available"] is False
    assert not any(figure["kind"] == "topomap" for figure in record.figures)
    assert any(figure["kind"] == "diagnostic" for figure in record.figures)
    assert result["band_power_relative"]["alpha"]


def test_fr04_supports_epochs_input(eeglab_pipeline, default_config):
    """OI-24 裁决：频谱须支持 Epochs 输入。"""
    epochs = eeglab_pipeline.data
    assert isinstance(epochs, mne.BaseEpochs)
    result, record = run(epochs, default_config, order=12, meta=eeglab_pipeline.meta)
    assert record.status in ("ok", "degraded")
    assert result["input_kind"] == "epochs"
    assert result["psd_shape"][0] == 30


def test_fr04_aperiodic_fit_uses_adapter_backend(eeglab_pipeline):
    spectrum = eeglab_pipeline.analysis["spectrum"]
    assert spectrum["backend"] == "fooof"
    assert spectrum["backend_version"] == "1.1.1"
    fits = spectrum["aperiodic_fit"]
    assert len(fits) == 30
    assert all(f["available"] for f in fits)
    r2 = [f["r_squared"] for f in fits]
    assert 0.0 <= float(np.median(r2)) <= 1.0

def test_fr04_remaining_bad_channel_psd_alignment(
    make_synthetic_raw, default_config, tmp_path
):
    """残留坏道被 PSD 排除后，通道名/功率/拟合/拓扑必须使用同一 picks。"""
    raw = make_synthetic_raw(n_channels=8, duration=10.0)
    bad = "C4"
    raw.info["bads"] = [bad]
    result, record = run(
        raw, default_config, order=12,
        meta={"is_epoched": False}, figures_dir=tmp_path,
    )
    expected = [name for name in raw.ch_names if name != bad]
    assert result["ch_names"] == expected
    assert result["psd_shape"][0] == len(expected)
    assert record.metrics_after["excluded_bads"] == [bad]
    assert record.metrics_after["n_excluded_bads"] == 1
    assert len(record.metrics_after["aperiodic_fit"]) == len(expected)
    assert all(
        len(values) == len(expected)
        for values in result["band_power_absolute_uv2"].values()
    )
    topomaps = [figure for figure in record.figures if figure["kind"] == "topomap"]
    assert topomaps


def test_fr04_zero_total_relative_unavailable(default_config):
    """M4：总功率为 0 时相对功率必须为 None，不得填 0.0。"""
    info = mne.create_info(["F3"], 160.0, "eeg")
    raw = mne.io.RawArray(np.zeros((1, 1600)), info, verbose="ERROR")
    result, record = run(raw, default_config, order=12, meta={"is_epoched": False})
    assert record.status == "degraded"
    assert "总功率为 0" in record.reason
    assert all(
        value is None
        for band in BAND_ORDER
        for value in result["band_power_relative"][band]
    )
