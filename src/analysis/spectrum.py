"""S12 频谱分析（FR-04）：PSD、五频段功率、频段拓扑图、1/f 谱参数化。

规范来源：specs/02-pipeline.md 第 4 节、specs/03-validation.md 1.6。
支持 Raw 与 Epochs 两种输入（OI-24 裁决要求）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne
import numpy as np

from analysis.spectral_param import fit_aperiodic
from core.config import get
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from reading.loader import eeg_names

BAND_ORDER = ("delta", "theta", "alpha", "beta", "gamma")


def _psd(data: Any, config: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    fmin = float(get(config, "spectrum.fmin"))
    fmax = float(get(config, "spectrum.fmax"))
    window_s = float(get(config, "spectrum.window_s"))
    sfreq = float(data.info["sfreq"])
    n_times = len(data.times) if hasattr(data, "times") else data.get_data().shape[-1]
    n_fft = int(max(16, min(window_s * sfreq, n_times)))
    spectrum = data.compute_psd(
        method="welch", fmin=fmin, fmax=min(fmax, sfreq / 2 - 1),
        n_fft=n_fft, picks="eeg", verbose="ERROR",
    )
    psd = np.asarray(spectrum.get_data())
    if psd.ndim == 3:
        psd = psd.mean(axis=0)
    return np.asarray(spectrum.freqs), psd


def _band_powers(
    freqs: np.ndarray, psd: np.ndarray, bands: dict[str, list[float]]
) -> dict[str, dict[str, np.ndarray]]:
    """绝对功率 = 频段内 PSD 梯形积分；相对功率 = 该频段 / 五频段绝对功率之和。

    分母用五频段之和而非 1–40 Hz 全积分：频率栅格未必与频段边界对齐，
    相邻频段掩码之间会留下未被任何频段覆盖的缝隙，用全积分作分母会使相对功率之和 < 1。
    """
    absolute: dict[str, np.ndarray] = {}
    for name in BAND_ORDER:
        low, high = bands[name]
        mask = (freqs >= low) & (freqs <= high)
        absolute[name] = (
            np.trapezoid(psd[:, mask], freqs[mask], axis=1)
            if mask.any() else np.zeros(psd.shape[0])
        )
    total = np.sum([absolute[name] for name in BAND_ORDER], axis=0)
    relative = {
        name: np.divide(absolute[name], total, out=np.zeros_like(absolute[name]), where=total > 0)
        for name in BAND_ORDER
    }
    return {"absolute": absolute, "relative": relative}


def _save_topomap(
    values: np.ndarray, names: list[str], data: Any, title: str, out_dir: Path, slug: str
) -> str | None:
    if data.get_montage() is None:
        return None
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    picks = [data.ch_names.index(name) for name in names if name in data.ch_names]
    info = mne.pick_info(data.info, picks)
    figure, axis = plt.subplots(figsize=(4, 4))
    mne.viz.plot_topomap(values, info, axes=axis, show=False, cmap="RdBu_r")
    axis.set_title(title, fontsize=9)
    path = out_dir / f"S12_topomap_{slug}.png"
    figure.savefig(path, dpi=90, bbox_inches="tight")
    plt.close(figure)
    return str(path)


def run(
    data: Any,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
    figures_dir: str | Path | None = None,
) -> tuple[dict[str, Any], StepRecord]:
    with Timer() as timer:
        if isinstance(data, mne.BaseEpochs) and len(data) == 0:
            record = StepRecord(
                step_id="S12_spectrum", order=order, name="频谱分析", requirement="FR-04",
                params={"input_kind": "epochs"}, status="degraded",
                reason="分段后无保留 epoch，无法计算 PSD 与频段功率；指标标为不可用。",
                metrics_after={"M-PSD-01": None, "M-PSD-02": None, "n_epochs": 0},
                duration_s=timer.elapsed, input_hash=fingerprint(data),
                output_hash=fingerprint(data), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return {"available": False, "reason": "无保留 epoch"}, record
        if len(mne.pick_types(data.info, eeg=True, exclude="bads")) == 0:
            record = StepRecord(
                step_id="S12_spectrum", order=order, name="频谱分析", requirement="FR-04",
                params={"input_kind": "epochs" if isinstance(data, mne.BaseEpochs) else "raw"},
                status="degraded",
                reason=(
                    "全部 EEG 通道被标记为坏道，无可用通道计算 PSD 与频段功率；"
                    "M-PSD-01/02 标为不可用。"
                ),
                metrics_after={
                    "M-PSD-01": None, "M-PSD-02": None, "n_fit_available": 0,
                    "truncated_bands": [], "topomap_available": False,
                },
                duration_s=timer.elapsed, input_hash=fingerprint(data),
                output_hash=fingerprint(data), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return {"available": False, "reason": "无可用 EEG 通道"}, record
        freqs, psd = _psd(data, config)
        names = eeg_names(data)
        psd_eeg = psd
        bands = {name: list(get(config, f"spectrum.bands.{name}")) for name in BAND_ORDER}
        powers = _band_powers(freqs, psd_eeg, bands)

        h_freq = float(get(config, "preprocess.bandpass.h_freq"))
        input_is_epoched = bool(meta.get("is_epoched", isinstance(data, mne.BaseEpochs)))
        if input_is_epoched:
            truncated: list[str] | None = None
            truncation_status = "unknown"
            truncation_note = "输入已分段，未由本工具滤波，截断状态未知。"
        else:
            truncated = [name for name in BAND_ORDER if bands[name][1] >= h_freq]
            truncation_status = "flagged" if truncated else "none"
            truncation_note = (
                f"gamma 等频段受 {h_freq} Hz 低通截断：{truncated}。" if truncated else ""
            )

        fits = []
        for index, name in enumerate(names):
            fit = fit_aperiodic(freqs, psd_eeg[index], (freqs[0], freqs[-1]), config)
            fits.append({**fit, "channel": name})
        available = [f for f in fits if f["available"]]
        r2_values = [f["r_squared"] for f in available]
        median_r2 = float(np.median(r2_values)) if r2_values else None

        alpha_low, alpha_high = get(config, "spectrum.spectral_param.alpha_peak_search")
        alpha_heights = []
        alpha_peaks = []
        for fit in available:
            in_window = [
                p for p in fit["peaks"] if alpha_low <= p["center_freq"] <= alpha_high
            ]
            if in_window:
                best = max(in_window, key=lambda p: p["height"])
                alpha_heights.append(best["height"])
                alpha_peaks.append({"channel": fit.get("channel"), **best})
        max_alpha_height = float(max(alpha_heights)) if alpha_heights else None

        figures: list[dict[str, str]] = []
        if figures_dir is not None:
            directory = Path(figures_dir)
            directory.mkdir(parents=True, exist_ok=True)
            for name in BAND_ORDER:
                mean_power = powers["relative"][name].mean(axis=0) if powers["relative"][name].size else None
                per_channel = powers["relative"][name]
                path = _save_topomap(
                    per_channel, names, data, f"{name} relative power", directory, name
                )
                if path:
                    figures.append({"kind": "topomap", "path": path, "caption": f"{name} 频段相对功率拓扑图"})

        result = {
            "freqs": freqs.tolist(),
            "psd_shape": list(psd_eeg.shape),
            "mean_psd": psd_eeg.mean(axis=0).tolist(),
            "ch_names": names,
            "bands": bands,
            "band_power_absolute_uv2": {
                name: (powers["absolute"][name] * 1e12).tolist() for name in BAND_ORDER
            },
            "band_power_relative": {
                name: powers["relative"][name].tolist() for name in BAND_ORDER
            },
            "truncated_bands": truncated,
            "truncation_status": truncation_status,
            "truncation_note": truncation_note,
            "aperiodic_fit": fits,
            "backend": fits[0]["backend"] if fits else None,
            "backend_version": fits[0]["backend_version"] if fits else None,
            "alpha_peaks": alpha_peaks,
            "input_kind": "epochs" if isinstance(data, mne.BaseEpochs) else "raw",
        }
        status = "ok" if median_r2 is not None else "degraded"
        reason = (
            f"PSD 与五频段功率已输出；1/f 拟合后端 {result['backend']} {result['backend_version']}，"
            f"{len(available)}/{len(fits)} 通道拟合可用。"
            + (f" {truncation_note}" if truncation_note else "")
        )
        if median_r2 is None:
            reason = "全部通道 1/f 拟合不可用，M-PSD-01/02 标为不可用。"
        record = StepRecord(
            step_id="S12_spectrum", order=order, name="频谱分析", requirement="FR-04",
            params={
                "method": get(config, "spectrum.method"),
                "fmin": get(config, "spectrum.fmin"),
                "fmax": get(config, "spectrum.fmax"),
                "window_s": get(config, "spectrum.window_s"),
                "bands": bands,
                "backend": result["backend"],
            },
            status=status, reason=reason,
            metrics_after={
                "M-PSD-01": median_r2,
                "M-PSD-02": max_alpha_height,
                "n_fit_available": len(available),
                "truncated_bands": truncated,
                "truncation_status": truncation_status,
                "topomap_available": bool(figures),
            },
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(data), output_hash=fingerprint(data),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return result, record