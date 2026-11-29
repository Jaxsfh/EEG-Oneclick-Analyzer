"""FR-01 扩展读取格式回归（v1.0 前）。

夹具由仓库内真实 EEGLAB 数据派生，仅用于格式读取测试，不作指标基准。
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import mne
import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from core.config import load_config
from core.pipeline import run_pipeline
from export.report import build_report
from export.repro import build_bundle
from interpret.engine import interpret
from preprocess.filters import ParamError
from reading.loader import InputError, load, read_channel_names
from ui.view import select_upload_entry

pytestmark = pytest.mark.requires_data
APP = Path(__file__).resolve().parents[1] / "src" / "ui" / "app.py"


def _derived_raw(eeglab_set, duration: float = 6.0):
    mne.set_log_level("ERROR")
    raw = mne.io.read_raw_eeglab(
        eeglab_set, preload=True, eog="auto", verbose="ERROR"
    )
    raw.crop(0, duration).load_data()
    eeg = [ch for ch, kind in zip(raw.ch_names, raw.get_channel_types()) if kind == "eeg"]
    raw.pick(eeg[:16])
    raw.resample(500, verbose="ERROR")
    raw.set_annotations(mne.Annotations(
        onset=[1.0, 3.0], duration=[0.0, 0.0], description=["T0", "T1"]
    ))
    return raw


def _write_brainvision(raw, stem: Path) -> Path:
    """按 BrainVision 1.0 最小头/二进制/标记格式写测试夹具。"""
    names = raw.ch_names
    sfreq = float(raw.info["sfreq"])
    values = np.rint(raw.get_data() * 1e6 / 0.1).astype("<i2")
    stem.with_suffix(".eeg").write_bytes(np.ascontiguousarray(values.T).tobytes())
    header = [
        "Brain Vision Core Data Format 1.0",
        "",
        "[Common Infos]",
        "Codepage=UTF-8",
        f"DataFile={stem.name}.eeg",
        f"MarkerFile={stem.name}.vmrk",
        "DataFormat=BINARY",
        "DataOrientation=MULTIPLEXED",
        f"NumberOfChannels={len(names)}",
        f"SamplingInterval={1000000 / sfreq:.1f}",
        "",
        "[Binary Infos]",
        "BinaryFormat=INT_16",
        "",
        "[Channel Infos]",
    ]
    header.extend(f"Ch{index}={name},,0.1,µV" for index, name in enumerate(names, 1))
    stem.with_suffix(".vhdr").write_text("\n".join(header) + "\n", encoding="utf-8")
    markers = [
        "Brain Vision Data Exchange Marker File, Version 1.0",
        "",
        "[Common Infos]",
        "Codepage=UTF-8",
        f"DataFile={stem.name}.eeg",
        "",
        "[Marker Infos]",
    ]
    for index, (onset, description) in enumerate(
        zip(raw.annotations.onset, raw.annotations.description), 1
    ):
        sample = int(round(float(onset) * sfreq))
        markers.append(f"Mk{index}=Stimulus,{description},{sample},1,0")
    stem.with_suffix(".vmrk").write_text("\n".join(markers) + "\n", encoding="utf-8")
    return stem.with_suffix(".vhdr")


@pytest.fixture(scope="module")
def format_fixtures(tmp_path_factory, eeglab_set):
    directory = tmp_path_factory.mktemp("format_fixtures")
    raw = _derived_raw(eeglab_set)
    raw_path = directory / "derived_raw.fif"
    raw.save(raw_path, overwrite=True)
    events, event_id = mne.events_from_annotations(raw, verbose="ERROR")
    epochs = mne.Epochs(
        raw, events, event_id=event_id, tmin=-0.2, tmax=0.8,
        baseline=None, preload=True, verbose="ERROR",
    )
    epochs_path = directory / "derived_epo.fif"
    epochs.save(epochs_path, overwrite=True)
    bdf_path = directory / "derived.bdf"
    mne.export.export_raw(bdf_path, raw, fmt="bdf", overwrite=True, verbose="ERROR")
    vhdr_path = _write_brainvision(raw, directory / "derived_bv")
    return {
        "raw_fif": raw_path,
        "epochs_fif": epochs_path,
        "bdf": bdf_path,
        "vhdr": vhdr_path,
        "vhdr_companions": [vhdr_path.with_suffix(".eeg"), vhdr_path.with_suffix(".vmrk")],
    }


def _nonterminal_eog_brainvision(eeglab_set, directory: Path) -> Path:
    """64 通道 BrainVision：EOG 位于索引 10，63 个 EEG 的最大全局索引为 63。"""
    base = _derived_raw(eeglab_set, duration=4.0)
    standard = list(mne.channels.make_standard_montage("standard_1020").ch_names[:63])
    names = standard[:]
    names.insert(10, "EOG1")
    data = np.vstack([base.get_data()[i % base.info["nchan"]] for i in range(64)])
    info = mne.create_info(names, float(base.info["sfreq"]), ["eeg"] * 64)
    raw = mne.io.RawArray(data, info, verbose="ERROR")
    raw.set_annotations(base.annotations.copy())
    return _write_brainvision(raw, directory / "nonterminal_eog")


def _status_bdf(path: Path) -> Path:
    sfreq = 100.0
    info = mne.create_info(
        ["F3", "F4", "C3", "C4", "Status"], sfreq,
        ["eeg", "eeg", "eeg", "eeg", "stim"],
    )
    data = np.random.default_rng(42).normal(size=(5, 1000)) * 5e-6
    raw = mne.io.RawArray(data, info, verbose="ERROR")
    raw._data[4, 200] = 1.0
    raw._data[4, 500] = 2.0
    raw.set_annotations(mne.Annotations([], [], []))
    mne.export.export_raw(path, raw, fmt="bdf", overwrite=True, verbose="ERROR")
    return path


def _neuracle_bdf_pair(
    directory: Path,
    *,
    shift_s: float = 0.0,
    duration_s: float = 120.0,
    sfreq: float = 100.0,
) -> tuple[Path, Path, int]:
    """最小 Neuracle 风格双 BDF：data.bdf 无事件，evt.bdf 含 60 个标注。"""
    names = ["F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2"]
    info = mne.create_info(names, sfreq, "eeg")
    main = mne.io.RawArray(
        np.random.default_rng(20261129).normal(
            size=(len(names), int(sfreq * duration_s))
        ) * 1e-6,
        info,
        verbose="ERROR",
    )
    t0 = datetime(2026, 3, 4, 5, 6, 7, tzinfo=timezone.utc)
    main.set_meas_date(t0)
    data_path = directory / "data.bdf"
    mne.export.export_raw(data_path, main, fmt="bdf", overwrite=True, verbose="ERROR")

    event = mne.io.RawArray(
        np.zeros((2, int(sfreq * duration_s))),
        mne.create_info(names[:2], sfreq, "eeg"),
        verbose="ERROR",
    )
    event_time = t0 + timedelta(seconds=shift_s)
    event.set_meas_date(event_time)
    onsets = [1.0 + 2.0 * index for index in range(60)]
    descriptions = ["T1" if index % 2 == 0 else "T2" for index in range(60)]
    event.set_annotations(mne.Annotations(
        onset=onsets,
        duration=[0.0] * len(onsets),
        description=descriptions,
        orig_time=event_time,
    ))
    event_path = directory / "evt.bdf"
    mne.export.export_raw(event_path, event, fmt="bdf", overwrite=True, verbose="ERROR")
    return data_path, event_path, len(onsets)


@pytest.mark.parametrize("key", ["bdf", "vhdr", "raw_fif", "epochs_fif"])
def test_fr01_extended_formats_full_flow(format_fixtures, tmp_path, default_config, key):
    path = format_fixtures[key]
    result = run_pipeline(path, default_config)
    assert not any(record.status == "failed" for record in result.records)
    assert result.record("S01_read").status in ("ok", "degraded")
    assert interpret(result, default_config)
    bundle = build_report(result, default_config)
    assert bundle.html
    repro = build_bundle(result, path, tmp_path / f"{key}.zip")
    assert repro.path.is_file()
    assert repro.record.step_id == "S17_repro"


def test_fr01_nonterminal_eog_full_flow(
    eeglab_set, tmp_path, default_config
):
    """EOG 不在末尾时，读取、绘图、频谱、报告、复现包均不得越界。"""
    path = _nonterminal_eog_brainvision(eeglab_set, tmp_path)
    result = run_pipeline(path, default_config, figures_dir=tmp_path / "figures")
    assert not any(record.status == "failed" for record in result.records)
    assert result.meta["eog_channels"] == ["EOG1"]
    assert len(result.analysis["spectrum"]["ch_names"]) == 63
    assert result.record("S04_bandpass").figures
    assert interpret(result, default_config)
    assert build_report(result, default_config).html
    assert build_bundle(result, path, tmp_path / "brainvision.zip").path.is_file()


def test_fr01_brainvision_eeg_auto_switch(format_fixtures, default_config):
    vhdr = format_fixtures["vhdr"]
    eeg = vhdr.with_suffix(".eeg")
    data, meta, record = load(eeg, default_config)
    assert data is not None
    assert meta["format"] == "vhdr"
    assert meta["requested_path"] == str(eeg)
    assert "自动切换" in meta["entry_switch"]
    assert "自动切换" in record.reason


def test_fr01_bdf_status_channel_events(tmp_path, default_config):
    path = _status_bdf(tmp_path / "status_events.bdf")
    data, meta, record = load(path, default_config)
    assert meta["reader_used"] == "read_raw_bdf"
    assert meta["n_events"] > 0
    assert meta["event_source"].startswith("刺激通道")
    assert "刺激通道" in record.reason


def test_fr01_neuracle_bdf_pair_upload_and_merge(tmp_path, default_config):
    data, event, count = _neuracle_bdf_pair(tmp_path)
    assert select_upload_entry([data, event]) == data
    with pytest.raises(InputError) as excinfo:
        select_upload_entry([event])
    assert "检测到事件文件 evt.bdf" in str(excinfo.value)
    assert "data.bdf" in str(excinfo.value)

    loaded, meta, record = load(data, default_config)
    assert meta["event_file"] == "evt.bdf"
    assert meta["event_file_events"] == count
    assert meta["n_events"] == count
    assert meta["event_shift_s"] == 0.0
    assert record.params["event_file"] == "evt.bdf"
    assert record.params["event_file_events"] == count
    assert "evt.bdf" in record.reason and f"{count} 个事件" in record.reason
    assert len(loaded.annotations) == count

    _, explicit_meta, _ = load(data, default_config, event_path=event)
    assert explicit_meta["event_file"] == "evt.bdf"
    assert explicit_meta["event_file_events"] == count


def test_fr01_neuracle_bdf_event_time_alignment(tmp_path, default_config):
    data, event, count = _neuracle_bdf_pair(tmp_path, shift_s=10.0)
    loaded, meta, record = load(data, default_config, event_path=event)
    assert meta["event_shift_s"] == 10.0
    assert meta["n_events"] == count - 5
    onsets = sorted(float(value) for value in loaded.annotations.onset)
    assert onsets[0] == pytest.approx(11.0)
    assert onsets[1] == pytest.approx(13.0)
    assert "时间偏移 +10.000 s" in record.reason


def test_fr01_neuracle_bdf_full_flow_report_bundle(tmp_path, default_config):
    data, event, count = _neuracle_bdf_pair(tmp_path)
    result = run_pipeline(data, default_config, figures_dir=tmp_path / "figures")
    assert not any(record.status == "failed" for record in result.records)
    s01 = result.record("S01_read")
    assert s01.params["event_file"] == "evt.bdf"
    assert s01.params["event_file_events"] == count
    assert result.analysis.get("erp")
    assert result.record("S13_erp").status in ("ok", "degraded")

    items = interpret(result, default_config)
    assert items
    bundle = build_report(result, default_config, interpretations=items)
    assert bundle.html
    repro = build_bundle(
        result, data, tmp_path / "neuracle_repro.zip", records=bundle.records
    )
    assert repro.path.is_file()
    with zipfile.ZipFile(repro.path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    companions = {item["name"]: item for item in manifest["input"]["companions"]}
    assert "evt.bdf" in companions
    assert companions["evt.bdf"]["sha256"] == hashlib.sha256(
        event.read_bytes()
    ).hexdigest()
    assert companions["evt.bdf"]["size_bytes"] == event.stat().st_size


def test_fr01_drop_channels_applied_missing_and_report(
    make_synthetic_raw, tmp_path, default_config
):
    raw = make_synthetic_raw(n_channels=8)
    path = tmp_path / "drop_channels.edf"
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="ERROR")
    config = deepcopy(default_config)
    config["preprocess"]["drop_channels"] = ["C3", "NOT_A_CHANNEL"]

    assert read_channel_names(path, config) == raw.ch_names
    result = run_pipeline(path, config)
    assert result.meta["n_channels"] == 7
    assert result.meta["drop_channels_applied"] == ["C3"]
    assert result.meta["drop_channels_missing"] == ["NOT_A_CHANNEL"]
    record = result.record("S01_read")
    assert record.params["drop_channels_applied"] == ["C3"]
    assert record.params["drop_channels_missing"] == ["NOT_A_CHANNEL"]
    assert record.metrics_after["n_channels_before_drop"] == 8
    assert record.metrics_after["n_dropped_channels"] == 1
    assert "用户手动剔除电极" in record.reason
    assert "未在数据中找到的忽略项" in record.reason

    bundle = build_report(result, config)
    assert "用户手动剔除电极" in bundle.html
    assert "C3" in bundle.html and "NOT_A_CHANNEL" in bundle.html
    repro = build_bundle(
        result, path, tmp_path / "drop_channels_repro.zip", records=bundle.records
    )
    with zipfile.ZipFile(repro.path) as archive:
        config_yaml = archive.read("config.yaml").decode("utf-8")
    assert "drop_channels" in config_yaml
    assert "C3" in config_yaml and "NOT_A_CHANNEL" in config_yaml


def test_fr01_drop_channels_too_few_raises(
    make_synthetic_raw, tmp_path, default_config
):
    raw = make_synthetic_raw(n_channels=8)
    path = tmp_path / "too_few.edf"
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="ERROR")
    config = deepcopy(default_config)
    config["preprocess"]["drop_channels"] = [
        "F3", "F4", "C3", "C4", "P3", "P4", "O1",
    ]
    with pytest.raises(ParamError) as excinfo:
        load(path, config)
    message = str(excinfo.value)
    assert "不足 2 个" in message
    assert "至少保留 2 个 EEG 通道" in message


def test_fr01_drop_channels_empty_is_noop(
    make_synthetic_raw, tmp_path, default_config
):
    raw = make_synthetic_raw(n_channels=8)
    path = tmp_path / "no_drop.edf"
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="ERROR")
    data, meta, record = load(path, default_config)
    assert data.ch_names == raw.ch_names
    assert "drop_channels_requested" not in meta
    assert "drop_channels_applied" not in record.params
    assert "drop_channels_missing" not in record.metrics_after


def test_fr01_drop_channels_missing_is_ignored(
    make_synthetic_raw, tmp_path, default_config
):
    raw = make_synthetic_raw(n_channels=8)
    path = tmp_path / "missing_drop.edf"
    mne.export.export_raw(path, raw, fmt="edf", overwrite=True, verbose="ERROR")
    config = deepcopy(default_config)
    config["preprocess"]["drop_channels"] = ["NOT_A_CHANNEL"]
    data, meta, record = load(path, config)
    assert data.ch_names == raw.ch_names
    assert meta["drop_channels_applied"] == []
    assert meta["drop_channels_missing"] == ["NOT_A_CHANNEL"]
    assert "未在数据中找到的忽略项" in record.reason
    assert record.metrics_after["n_dropped_channels"] == 0


def test_fr01_brainvision_companions_in_manifest(
    format_fixtures, tmp_path, default_config
):
    vhdr = format_fixtures["vhdr"]
    result = run_pipeline(vhdr, default_config)
    bundle = build_bundle(result, vhdr, tmp_path / "brainvision.zip")
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    companions = {item["name"]: item for item in manifest["input"]["companions"]}
    assert companions.keys() >= {"derived_bv.eeg", "derived_bv.vmrk"}
    for companion in companions.values():
        assert companion["sha256"]
        assert companion["size_bytes"] > 0


def test_fr01_corrupt_bdf_readable_error(tmp_path, default_config):
    path = tmp_path / "broken.bdf"
    path.write_bytes(b"not a bdf file" * 20)
    with pytest.raises(InputError) as excinfo:
        load(path, default_config)
    message = str(excinfo.value)
    assert "BDF 读取失败" in message
    assert "Traceback" not in message


@pytest.mark.parametrize(
    ("suffix", "reader_name"),
    [(".gdf", "read_raw_gdf"), (".cnt", "read_raw_cnt")],
)
def test_fr01_gdf_cnt_dispatch_pipeline(
    eeglab_set, tmp_path, monkeypatch, default_config, suffix, reader_name
):
    """MNE 1.13.2 无 GDF/CNT 写出器；此测试验证读取分发与全流程接线。"""
    raw = _derived_raw(eeglab_set)
    path = tmp_path / f"derived{suffix}"
    path.write_bytes(b"format fixture placeholder")
    monkeypatch.setattr(
        mne.io, reader_name, lambda *args, **kwargs: raw.copy()
    )
    result = run_pipeline(path, default_config)
    assert result.record("S01_read").params["reader"] == reader_name
    assert not any(record.status == "failed" for record in result.records)
    assert interpret(result, default_config)
    assert build_report(result, default_config).html
    assert build_bundle(result, path, tmp_path / f"derived{suffix}.zip").path.is_file()


def test_fr01_streamlit_brainvision_multiupload(format_fixtures):
    vhdr = format_fixtures["vhdr"]
    app = AppTest.from_file(str(APP), default_timeout=240)
    app.run()
    for path in [vhdr, *format_fixtures["vhdr_companions"]]:
        app.file_uploader[0].upload(path.name, path.read_bytes())
    app.run()
    next(button for button in app.button if button.label == "一键分析").click()
    app.run()
    assert not app.exception
    assert not app.error
    assert "体检概览" in [item.value for item in app.subheader]
    labels = {button.label for button in app.download_button}
    assert {"下载 HTML 报告", "下载复现包 (.zip)"} <= labels
    assert "下载 PDF 报告" not in labels