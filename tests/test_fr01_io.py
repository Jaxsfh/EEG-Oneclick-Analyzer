"""FR-01 读取 EDF 与 SET。规范：specs/01-requirements.md#FR-01、02-pipeline.md 第 1 节。"""

from __future__ import annotations

import shutil

import pytest

from reading.loader import InputError, load

pytestmark = pytest.mark.requires_data


def test_fr01_read_physionet_edf(physionet_r04, default_config):
    raw, meta, record = load(physionet_r04, default_config)
    assert meta["format"] == "edf"
    assert meta["reader_used"] == "read_raw_edf"
    assert meta["n_channels"] == 64
    assert meta["sfreq"] == 160.0
    assert meta["is_epoched"] is False
    assert record.step_id == "S01_read"
    assert record.requirement == "FR-01"


def test_fr01_read_eeglab_set(eeglab_set, default_config):
    raw, meta, record = load(eeglab_set, default_config)
    assert meta["format"] == "set"
    assert meta["reader_used"] == "read_raw_eeglab"
    assert meta["n_channels"] == 32
    assert meta["sfreq"] == 128.0
    assert meta["is_epoched"] is False
    assert meta["n_events"] == 154


def test_fr01_unsupported_format_message(unsupported_file, default_config):
    with pytest.raises(InputError) as excinfo:
        load(unsupported_file, default_config)
    message = str(excinfo.value)
    assert "不支持的格式" in message
    assert ".edf" in message and ".set" in message


def test_fr01_set_missing_fdt_message(tmp_path, eeglab_set, default_config):
    lonely = tmp_path / "lonely.set"
    shutil.copy(eeglab_set, lonely)
    with pytest.raises(InputError) as excinfo:
        load(lonely, default_config)
    assert ".fdt" in str(excinfo.value)


def test_fr01_epoched_set_flag(epoched_set, default_config):
    data, meta, record = load(epoched_set, default_config)
    assert meta["is_epoched"] is True
    assert meta["reader_used"] == "read_epochs_eeglab"
    assert len(data) == 20


def test_fr01_channel_name_normalization(physionet_r04, default_config):
    raw, meta, record = load(physionet_r04, default_config)
    assert meta["ch_name_mapping"], "PhysioNet 通道名应被规范化"
    assert not any(name.endswith(".") for name in meta["ch_names"])
    assert "FC5" in meta["ch_names"]
    assert meta["ch_names_unmatched"] == []


def test_fr01_montage_after_normalization(physionet_r04, default_config):
    raw, meta, record = load(physionet_r04, default_config)
    assert meta["montage_available"] is True
    assert raw.get_montage() is not None
    assert len(raw.get_montage().get_positions()["ch_pos"]) == 64


def test_fr01_eog_channels_identified(eeglab_set, default_config):
    raw, meta, record = load(eeglab_set, default_config)
    assert set(meta["eog_channels"]) == {"EOG1", "EOG2"}
    types = raw.get_channel_types()
    assert types.count("eog") == 2
    assert types.count("eeg") == 30