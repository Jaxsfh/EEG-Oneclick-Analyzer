"""FR-05 ERP 分析。规范：specs/01-requirements.md#FR-05、03-validation.md 1.7。"""

from __future__ import annotations

import mne
import numpy as np
import pytest

from analysis.erp import run, sme_mean_amplitude, split_half_reliability
from core.config import load_config


def test_fr05_condition_average_and_baseline(eeglab_pipeline):
    erp = eeglab_pipeline.analysis["erp"]
    assert set(erp["conditions"]) == {"rt", "square"}
    assert erp["baseline"] == [-0.2, 0.0]
    assert erp["baseline_applied"] == [-0.2, 0.0]
    for condition in erp["conditions"].values():
        assert condition["n_trials"] > 0
        assert condition["peaks"]


def test_fr05_peak_and_latency(eeglab_pipeline):
    erp = eeglab_pipeline.analysis["erp"]
    window = erp["peak_search_window"]
    for condition in erp["conditions"].values():
        for peak in condition["peaks"]:
            assert window[0] * 1000 <= peak["peak_latency_ms"] <= window[1] * 1000
            assert np.isfinite(peak["peak_amplitude_uv"])
            assert peak["polarity"] in ("positive", "negative")


def test_fr05_disabled_when_no_events(no_events_raw, default_config):
    raw, meta = no_events_raw
    result, record = run(raw, default_config, order=13, meta=meta)
    assert result is None
    assert record.status == "skipped"
    assert "不是分段数据" in record.reason
    assert record.metrics_after["M-ERP-01"] is None


def test_fr05_refuse_when_trials_below_min(eeglab_pipeline):
    config = load_config()
    config["erp"]["min_trials"] = 1000
    result, record = run(eeglab_pipeline.data, config, order=13, meta=eeglab_pipeline.meta)
    assert record.status == "degraded"
    assert set(result["interpretation_allowed"].values()) == {False}
    assert "拒绝解读" in record.reason
    assert set(record.metrics_after["insufficient_conditions"]) == {"rt", "square"}


def test_fr05_sme_matches_standard_error_definition(eeglab_pipeline):
    """M-ERP-02 口径核验：SME = 单 trial 窗内均值的标准误，独立用 numpy 复算比对。"""
    epochs = eeglab_pipeline.data["square"]
    window = (0.05, 0.6)
    mask = (epochs.times >= window[0]) & (epochs.times <= window[1])
    data = epochs.get_data(picks="eeg")
    trial_means = data[:, :, mask].mean(axis=2) * 1e6
    expected = float(np.mean(trial_means.std(axis=0, ddof=1) / np.sqrt(len(epochs))))
    actual = sme_mean_amplitude(epochs, window)
    assert actual == pytest.approx(expected, rel=1e-12)


def test_fr05_split_half_needs_four_trials(eeglab_pipeline):
    epochs = eeglab_pipeline.data["square"]
    few = epochs[:3]
    assert split_half_reliability(few, (0.05, 0.6)) is None
    assert split_half_reliability(epochs, (0.05, 0.6)) is not None


def test_fr05_split_half_is_uncentered_correlation(eeglab_pipeline):
    epochs = eeglab_pipeline.data["square"]
    window = (0.05, 0.6)
    mask = (epochs.times >= window[0]) & (epochs.times <= window[1])
    data = epochs.get_data(picks="eeg")
    odd = data[0::2][:, :, mask].mean(axis=0)
    even = data[1::2][:, :, mask].mean(axis=0)
    expected = float(np.mean([
        np.corrcoef(odd[c], even[c])[0, 1] for c in range(odd.shape[0])
    ]))
    assert split_half_reliability(epochs, window) == pytest.approx(expected, rel=1e-12)


def test_fr05_metrics_present(eeglab_pipeline):
    metrics = eeglab_pipeline.record("S13_erp").metrics_after
    assert metrics["M-ERP-01"] is not None
    assert metrics["M-ERP-02"] is not None
    assert metrics["M-ERP-02"] > 0
    assert set(metrics["per_condition"]) == {"rt", "square"}