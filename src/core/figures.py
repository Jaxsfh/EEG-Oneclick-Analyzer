"""步骤前后对比图。图路径写入步骤记录，供界面与报告使用（FR-06 / FR-08）。"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import mne  # noqa: E402
import numpy as np  # noqa: E402

from reading.loader import eeg_data, eeg_names  # noqa: E402

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

MAX_POINTS = 2000


def _downsample(data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n_times = data.shape[1]
    step = max(1, n_times // MAX_POINTS)
    return data[:, ::step], np.arange(n_times)[::step]


def save_figure(
    figure: "plt.Figure",
    out_dir: str | Path | None,
    filename: str,
    caption: str,
    kind: str = "diagnostic",
) -> list[dict[str, str]]:
    """保存一张诊断图并返回 StepRecord.figures 条目。"""
    if out_dir is None:
        return []
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    figure.savefig(path, dpi=90, bbox_inches="tight")
    plt.close(figure)
    return [{"kind": kind, "path": str(path), "caption": caption}]


def save_comparison(
    before: mne.io.BaseRaw,
    after: mne.io.BaseRaw,
    step_id: str,
    out_dir: str | Path | None,
    caption: str,
    n_channels: int = 6,
) -> list[dict[str, str]]:
    """保存一张前后对比图（ traces + 平均 PSD）。out_dir 为 None 时不生成。"""
    if out_dir is None:
        return []
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{step_id}.png"

    data_b = eeg_data(before)[:n_channels]
    data_a = eeg_data(after)[:n_channels]
    names = eeg_names(before)[:n_channels]
    times_b, idx_b = _downsample(data_b)
    times_a, idx_a = _downsample(data_a)
    sfreq = float(before.info["sfreq"])

    figure, axes = plt.subplots(2, 1, figsize=(9, 5), constrained_layout=True)
    offset = 0.0
    scale = max(float(np.abs(data_b).max()), 1e-12)
    for row in range(times_b.shape[0]):
        axes[0].plot(idx_b / sfreq, times_b[row] / scale + offset, linewidth=0.5)
        axes[0].plot(idx_a / sfreq, times_a[row] / scale + offset + 0.0, linewidth=0.5, alpha=0.6)
        offset += 2.0
    axes[0].set_title(f"{step_id} before/after (scaled traces)")
    axes[0].set_xlabel("time (s)")
    axes[0].set_yticks([])

    for raw, label in ((before, "before"), (after, "after")):
        spectrum = raw.compute_psd(method="welch", fmin=0.5, fmax=min(60.0, sfreq / 2 - 1), verbose="ERROR")
        freqs = np.asarray(spectrum.freqs)
        psd = np.asarray(spectrum.get_data()).mean(axis=0)
        axes[1].plot(freqs, 10 * np.log10(np.maximum(psd, 1e-30)), label=label, linewidth=0.9)
    axes[1].set_title("mean PSD (dB)")
    axes[1].set_xlabel("frequency (Hz)")
    axes[1].legend(loc="upper right", fontsize=8)
    figure.suptitle(caption, fontsize=10)
    figure.savefig(path, dpi=90)
    plt.close(figure)
    return [{"kind": "comparison", "path": str(path), "caption": caption}]