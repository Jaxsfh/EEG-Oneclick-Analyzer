"""步骤前后对比图。图路径写入步骤记录，供界面与报告使用（FR-06 / FR-08）。"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import mne  # noqa: E402
import numpy as np  # noqa: E402

from reading.loader import eeg_data, eeg_names  # noqa: E402

plt.rcParams["font.sans-serif"] = [
    "Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "DejaVu Sans"
]
plt.rcParams["axes.unicode_minus"] = False

MAX_POINTS = 2000
FIGURE_DPI = 200
FIGURE_PAD_INCHES = 0.18


def _downsample(data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n_times = data.shape[1]
    step = max(1, n_times // MAX_POINTS)
    return data[:, ::step], np.arange(n_times)[::step]


def select_channel_indices(n_channels: int, limit: int = 6) -> list[int]:
    """跨全脑区均匀抽样通道索引，避免只取前几个通道。"""
    if n_channels <= 0 or limit <= 0:
        return []
    count = min(n_channels, limit)
    if count == n_channels:
        return list(range(n_channels))
    positions = np.linspace(0, n_channels - 1, count)
    return sorted({int(round(position)) for position in positions})


def comparison_display(
    step_id: str, n_total: int, n_shown: int, start_s: float, end_s: float
) -> str:
    shown = (
        f"示意展示 {n_shown} / {n_total} 通道"
        if n_shown < n_total else f"展示全部 {n_total} 通道"
    )
    return (
        f"{step_id} 时域前后对比：{shown}"
        f"（全部 {n_total} 通道均已处理，展示 {start_s:.1f}–{end_s:.1f} s 波形）"
    )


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
    figure.savefig(path, dpi=FIGURE_DPI, bbox_inches="tight", pad_inches=FIGURE_PAD_INCHES)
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

    all_data_b = eeg_data(before)
    all_data_a = eeg_data(after)
    names_b = eeg_names(before)
    names_a = eeg_names(after)
    common = [name for name in names_b if name in set(names_a)]
    selected = select_channel_indices(len(common), n_channels)
    if not selected:
        plt.close("all")
        return []
    selected_names = [common[index] for index in selected]
    rows_b = {name: index for index, name in enumerate(names_b)}
    rows_a = {name: index for index, name in enumerate(names_a)}
    data_b = all_data_b[[rows_b[name] for name in selected_names]]
    data_a = all_data_a[[rows_a[name] for name in selected_names]]
    times = np.asarray(before.times, dtype=float)
    n_times = min(data_b.shape[1], data_a.shape[1], len(times))
    data_b = data_b[:, :n_times]
    data_a = data_a[:, :n_times]
    times = times[:n_times]
    total_s = float(times[-1] - times[0]) if n_times else 0.0
    start_s = 0.0
    window_s = min(10.0, total_s) if total_s > 15.0 else total_s
    end_s = min(start_s + window_s, total_s)
    mask = (times >= start_s) & (times <= end_s)
    window_indices = np.where(mask)[0]
    if window_indices.size == 0:
        window_indices = np.arange(n_times)
    step = max(1, window_indices.size // MAX_POINTS)
    window_indices = window_indices[::step]

    figure, axes = plt.subplots(2, 1, figsize=(11, 6))
    offsets = np.arange(len(selected), dtype=float) * 2.0
    # 仅用于可视化：逐通道去直流，并以 98% 分位稳健归一化，避免未高通数据压成直线。
    window_b = data_b[:, window_indices]
    window_a = data_a[:, window_indices]
    centered_b = window_b - np.median(window_b, axis=1, keepdims=True)
    centered_a = window_a - np.median(window_a, axis=1, keepdims=True)
    combined = np.concatenate([centered_b, centered_a], axis=1)
    robust_scale = np.percentile(np.abs(combined), 98, axis=1)
    robust_scale = np.where(robust_scale > 0, robust_scale, 1e-12)
    for row in range(len(selected)):
        before_label = "处理前" if row == 0 else None
        after_label = "处理后" if row == 0 else None
        axes[0].plot(
            times[window_indices], centered_b[row] / robust_scale[row] + offsets[row],
            linewidth=1.25, color="#64748B", alpha=0.55,
            label=before_label, zorder=1,
        )
        axes[0].plot(
            times[window_indices], centered_a[row] / robust_scale[row] + offsets[row],
            linewidth=0.95, color="#EA580C", alpha=0.95,
            label=after_label, zorder=2,
        )
    axes[0].set_yticks(offsets)
    axes[0].set_yticklabels(selected_names, fontsize=7)
    axes[0].set_title(
        comparison_display(step_id, len(common), len(selected), start_s, end_s)
        + "；已逐通道去直流居中显示",
        fontsize=9,
    )
    axes[0].set_xlabel("time (s)")
    axes[0].legend(loc="upper right", fontsize=8)

    sfreq = float(before.info["sfreq"])
    psd_curves = []
    for raw, label in ((before, "处理前"), (after, "处理后")):
        picks = mne.pick_types(raw.info, eeg=True, exclude="bads")
        if len(picks) == 0:
            psd_curves.append(([], np.asarray([]), np.empty((0, 0)), label))
            continue
        spectrum = raw.compute_psd(
            method="welch", fmin=0.5, fmax=min(60.0, sfreq / 2 - 1),
            picks=picks, verbose="ERROR",
        )
        psd_curves.append((
            [raw.ch_names[index] for index in picks],
            np.asarray(spectrum.freqs), np.asarray(spectrum.get_data()), label,
        ))
    psd_names = [
        name for name in psd_curves[0][0]
        if all(name in set(curve[0]) for curve in psd_curves[1:])
    ]
    if psd_names:
        for names, freqs, psd, label in psd_curves:
            positions = [names.index(name) for name in psd_names]
            before_curve = label == "处理前"
            axes[1].plot(
                freqs, 10 * np.log10(np.maximum(psd[positions].mean(axis=0), 1e-30)),
                label=label,
                color="#64748B" if before_curve else "#EA580C",
                alpha=0.75 if before_curve else 0.95,
                linewidth=1.1 if before_curve else 1.0,
                zorder=1 if before_curve else 2,
            )
        excluded_psd = len(common) - len(psd_names)
        note = f"；{excluded_psd} 个坏道未参与" if excluded_psd else ""
        axes[1].set_title(
            f"全 {len(psd_names)} 个可用 EEG 通道均值 PSD（全时长 {total_s:.1f} s{note}）"
        )
        axes[1].legend(loc="upper right", fontsize=8)
    else:
        axes[1].text(
            0.5, 0.5, "无可用 EEG 通道计算 PSD", ha="center", va="center",
            transform=axes[1].transAxes,
        )
        axes[1].set_title("PSD 不可用")
    axes[1].set_xlabel("frequency (Hz)")
    figure.subplots_adjust(left=0.08, right=0.98, top=0.88, bottom=0.08, hspace=0.34)
    figure.suptitle(caption, fontsize=10, y=0.995)
    figure.savefig(
        path, dpi=FIGURE_DPI, bbox_inches="tight", pad_inches=FIGURE_PAD_INCHES
    )
    plt.close(figure)
    return [{"kind": "comparison", "path": str(path), "caption": caption}]