"""FR-06 交互波形浏览器与图片灯箱回归。"""

from __future__ import annotations

import base64

import mne
import numpy as np

from core.pipeline import capture_step_raws
from reading.loader import eeg_names
from ui.interactive_eeg import (
    build_payload,
    component_html,
    estimate_payload_bytes,
)
from ui.lightbox import LIGHTBOX_HTML


def _raw(names, values, sfreq=100.0):
    data = np.asarray(values, dtype=float)
    if data.ndim == 1:
        data = data[None, :]
    info = mne.create_info(list(names), sfreq, "eeg")
    return mne.io.RawArray(data, info, verbose="ERROR")


def _decode(value):
    return np.frombuffer(base64.b64decode(value), dtype="<i2")


def test_fr06_interactive_alignment_uses_common_channel_names():
    t = np.linspace(0, 1, 100, endpoint=False)
    before = _raw(
        ["Fz", "Cz", "Oz", "Pz"],
        np.array([
            np.sin(2 * np.pi * 3 * t), np.sin(2 * np.pi * 5 * t),
            np.sin(2 * np.pi * 7 * t), np.sin(2 * np.pi * 9 * t),
        ]),
    )
    after = _raw(
        ["Oz", "Cz", "Fz"],
        np.array([
            np.sin(2 * np.pi * 7 * t), np.sin(2 * np.pi * 5 * t),
            np.sin(2 * np.pi * 3 * t),
        ]),
    )
    payload = build_payload(before, after, "S03_notch", buckets_per_second=60)
    assert payload is not None
    assert payload["channels"] == ["Fz", "Cz", "Oz"]
    encoded = _decode(payload["before"]).reshape(3, payload["n_buckets"], 2)
    encoded_after = _decode(payload["after"]).reshape(3, payload["n_buckets"], 2)
    # 按通道名对齐时，同一通道的前后波形应完全一致；按裸下标会把 Fz/Oz 换位。
    assert np.any(encoded != 0)
    assert np.array_equal(encoded, encoded_after)


def test_fr06_interactive_minmax_preserves_spikes():
    values = np.zeros((1, 100))
    values[0, 50] = 100.0
    values[0, 70] = -80.0
    before = _raw(["Fz"], values)
    after = _raw(["Fz"], values * 0.5)
    payload = build_payload(before, after, "S04_bandpass", buckets_per_second=60)
    assert payload is not None
    encoded = _decode(payload["before"])
    assert encoded.max() >= 30000
    assert encoded.min() <= -20000
    assert payload["n_buckets"] <= 100


def test_fr06_interactive_short_single_channel_does_not_crash():
    before = _raw(["Fz"], [1.0])
    after = _raw(["Fz"], [2.0])
    payload = build_payload(before, after, "S07_rereference", buckets_per_second=60)
    assert payload is not None
    assert payload["n_buckets"] == 1
    html = component_html(payload)
    assert "1 个公共 EEG 通道" in html or "eeg-wave-canvas" in html


def test_fr06_interactive_component_contract_and_no_external_assets():
    before = _raw(["Fz", "Cz"], np.ones((2, 200)))
    after = _raw(["Cz", "Fz"], np.ones((2, 200)))
    payload = build_payload(before, after, "S10_ica_apply", buckets_per_second=60)
    assert payload is not None
    html = component_html(payload)
    for token in (
        "eeg-wave-canvas", "scroll", "requestAnimationFrame", "Int16Array",
        "overlay", "difference", "dual", "before", "after", "5 s", "30 s",
        "0.10×", "256.00×", "逐通道自适应", "统一刻度", "ctx.clip",
        "drawDifference", "eeg-wave-scale", "overlay-offset", "微偏移", "24 通道",
    ):
        assert token in html, token
    assert "https://" not in html.lower()
    assert "__EEG_DATA__" not in html
    assert "__STEP__" not in html


def test_fr06_interactive_dc_removal_and_difference_metadata():
    t = np.linspace(0, 2, 200, endpoint=False)
    before = _raw(
        ["Fz", "Cz"],
        np.array([1000.0 + np.sin(2 * np.pi * 5 * t),
                  500.0 + 0.5 * np.sin(2 * np.pi * 7 * t)]),
    )
    after = _raw(["Fz", "Cz"], np.array([np.sin(2 * np.pi * 5 * t) * 0.2,
                                        0.2 * np.sin(2 * np.pi * 7 * t)]))
    payload = build_payload(before, after, "S04_bandpass", buckets_per_second=60)
    assert payload is not None
    assert all(value > 0 for value in payload["robust_scales"])
    assert all(value > 0 for value in payload["diff_scales"])
    assert abs(float(payload["global_robust"])) > 0
    encoded = _decode(payload["before"]).reshape(2, payload["n_buckets"], 2)
    # 去直流后每通道 min/max 的中位应接近 0，而不是整段被 1000/500 µV 偏置顶住。
    assert np.abs(encoded.mean(axis=(1, 2))).max() < 10


def test_fr06_interactive_payload_estimate_62x440():
    estimate = estimate_payload_bytes(62, 440, buckets_per_second=60)
    assert estimate["buckets"] == 26400
    assert estimate["raw_int16_bytes"] == 13_094_400
    assert 16 <= estimate["base64_mib"] <= 18


def test_fr06_interactive_capture_step_raws(short_edf, default_config):
    captured = capture_step_raws(short_edf, default_config, "S03_notch")
    assert captured is not None
    before, after = captured
    assert eeg_names(before) == eeg_names(after)
    payload = build_payload(before, after, "S03_notch")
    assert payload is not None
    assert payload["channels"] == eeg_names(after)


def test_fr06_image_lightbox_contract():
    for token in (
        "eeg-lightbox", "wheel", "pointerdown", "dblclick", "Escape",
        "0.5", "8", "stImage", "draggable=\"false\"", "zoom-in",
    ):
        assert token in LIGHTBOX_HTML, token
    assert "https://" not in LIGHTBOX_HTML.lower()
    assert "http://" not in LIGHTBOX_HTML.lower()
