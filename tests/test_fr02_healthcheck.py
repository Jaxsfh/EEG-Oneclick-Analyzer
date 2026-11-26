"""FR-02 数据体检。规范：specs/01-requirements.md#FR-02、02-pipeline.md 第 2 节。"""

from __future__ import annotations

import mne
import numpy as np
import pytest

from healthcheck.checks import detect_bad_channels, run
from reading.loader import eeg_names, load

REQUIRED_FIELDS = [
    "n_channels", "sfreq", "duration_s", "n_events", "event_types",
    "flat_channels", "noisy_channels", "bad_channels", "bad_channel_ratio",
    "max_variance_z", "effective_duration_s", "montage_available",
    "is_epoched", "eog_channels",
]


def test_fr02_healthcheck_fields_complete(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    summary, record = run(raw, meta, default_config, order=2)
    missing = [field for field in REQUIRED_FIELDS if field not in summary]
    assert missing == []
    assert record.requirement == "FR-02"
    assert record.step_id == "S02_healthcheck"
    for metric in ("M-HC-01", "M-HC-02", "M-HC-03", "M-HC-04"):
        assert metric in record.metrics_after


def test_fr02_healthcheck_does_not_modify_data(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    before = raw.get_data().copy()
    run(raw, meta, default_config, order=2)
    assert np.array_equal(before, raw.get_data())


def test_fr02_detect_flat_channel(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    data = raw.get_data().copy()
    names = eeg_names(raw)
    target = names[5]
    data[raw.ch_names.index(target)] = 0.0
    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    detection = detect_bad_channels(injected, default_config)
    assert target in detection["flat_channels"]
    assert target in detection["bad_channels"]


def test_fr02_detect_noisy_channel(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    data = raw.get_data().copy()
    names = eeg_names(raw)
    target = names[10]
    data[raw.ch_names.index(target)] *= 200.0
    injected = mne.io.RawArray(data, raw.info.copy(), verbose="ERROR")
    detection = detect_bad_channels(injected, default_config)
    assert target in detection["noisy_channels"]
    assert detection["max_variance_z"] > default_config["healthcheck"]["noisy_z_threshold"]


def test_fr02_no_events_summary(no_events_raw, default_config):
    raw, meta = no_events_raw
    summary, record = run(raw, meta, default_config, order=2)
    assert summary["n_events"] == 0
    assert summary["event_types"] == {}


def test_fr02_few_channels_degraded(eeglab_raw, default_config):
    raw, meta = eeglab_raw
    picks = eeg_names(raw)[:3]
    few = raw.copy().pick(picks)
    few_meta = {**meta, "n_channels": len(picks)}
    summary, record = run(few, few_meta, default_config, order=2)
    assert record.status == "degraded"
    assert "通道数" in record.reason