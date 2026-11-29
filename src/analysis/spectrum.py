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
from core.figures import FIGURE_DPI, FIGURE_PAD_INCHES, save_figure
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from preprocess.filters import ParamError

BAND_ORDER = ("delta", "theta", "alpha", "beta", "gamma")


def _psd(
    data: Any, config: dict[str, Any], picks: np.ndarray
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    fmin = float(get(config, "spectrum.fmin"))
    fmax = float(get(config, "spectrum.fmax"))
    window_s = float(get(config, "spectrum.window_s"))
    sfreq = float(data.info["sfreq"])
    n_times = len(data.times) if hasattr(data, "times") else data.get_data().shape[-1]
    n_fft = int(max(16, min(window_s * sfreq, n_times)))
    spectrum = data.compute_psd(
        method="welch", fmin=fmin, fmax=min(fmax, sfreq / 2 - 1),
        n_fft=n_fft, picks=picks, verbose="ERROR",
    )
    psd = np.asarray(spectrum.get_data())
    if psd.ndim == 3:
        psd = psd.mean(axis=0)
    names = [data.ch_names[index] for index in picks]
    return np.asarray(spectrum.freqs), psd, names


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
        name: np.divide(
            absolute[name], total, out=np.full_like(absolute[name], np.nan), where=total > 0
        )
        for name in BAND_ORDER
    }
    return {"absolute": absolute, "relative": relative, "total": total}


def _save_topomap(
    values: np.ndarray, names: list[str], data: Any, title: str, out_dir: Path, slug: str
) -> str | None:
    if data.get_montage() is None:
        return None
    values = np.asarray(values, dtype=float)
    if not np.isfinite(values).all():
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
    figure.savefig(path, dpi=FIGURE_DPI, bbox_inches="tight", pad_inches=FIGURE_PAD_INCHES)
    plt.close(figure)
    return str(path)


def _save_psd_figure(
    freqs: np.ndarray, psd: np.ndarray, out_dir: str | Path | None
) -> list[dict[str, str]]:
    if out_dir is None:
        return []
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(8, 3))
    axis.semilogy(freqs, psd, linewidth=1.0)
    axis.set_xlabel("frequency (Hz)")
    axis.set_ylabel("PSD (V^2/Hz)")
    axis.set_title("平均 PSD")
    return save_figure(figure, out_dir, "S12_psd.png", "平均 PSD（V²/Hz）")


def _save_band_figure(
    relative: dict[str, np.ndarray], out_dir: str | Path | None
) -> list[dict[str, str]]:
    if out_dir is None:
        return []
    import matplotlib.pyplot as plt

    means = []
    for band in BAND_ORDER:
        values = np.asarray(relative[band], dtype=float)
        finite = values[np.isfinite(values)]
        means.append(float(np.mean(finite)) if finite.size else np.nan)
    if not any(np.isfinite(means)):
        return []
    figure, axis = plt.subplots(figsize=(7, 3))
    axis.bar(BAND_ORDER, means, color="#4a7ebb")
    axis.set_xlabel("band")
    axis.set_ylabel("relative power")
    axis.set_title("五频段平均相对功率")
    return save_figure(figure, out_dir, "S12_band_power.png", "五频段平均相对功率")


def run(
    data: Any,
    config: dict[str, Any],
    order: int,
    meta: dict[str, Any],
    figures_dir: str | Path | None = None,
) -> tuple[dict[str, Any], StepRecord]:
    with Timer() as timer:
        fmin = float(get(config, "spectrum.fmin"))
        fmax = float(get(config, "spectrum.fmax"))
        window_s = float(get(config, "spectrum.window_s"))
        nyquist = float(data.info["sfreq"]) / 2
        if not 0 < fmin < fmax <= nyquist:
            raise ParamError(
                f"频谱参数非法：要求 0 < fmin < fmax ≤ Nyquist({nyquist:.1f} Hz)，"
                f"当前 fmin={fmin}, fmax={fmax}。请修改后重试。"
            )
        if window_s <= 0:
            raise ParamError(
                f"频谱 Welch 窗长必须大于 0 s，当前为 {window_s}。请修改后重试。"
            )
        bands = {name: list(get(config, f"spectrum.bands.{name}")) for name in BAND_ORDER}
        for name, (low, high) in bands.items():
            if not low < high:
                raise ParamError(
                    f"频段 {name} 范围非法：{low}–{high} Hz，要求 low < high。"
                )
        spectral_enabled = bool(get(config, "spectrum.spectral_param.enabled"))
        peak_threshold = float(get(config, "spectrum.spectral_param.peak_threshold"))
        max_n_peaks = int(get(config, "spectrum.spectral_param.max_n_peaks"))
        width_limits = list(get(config, "spectrum.spectral_param.peak_width_limits"))
        alpha_low, alpha_high = get(config, "spectrum.spectral_param.alpha_peak_search")
        if peak_threshold < 0:
            raise ParamError("1/f 拟合峰阈值必须 ≥ 0。")
        if max_n_peaks < 1:
            raise ParamError("1/f 拟合最大峰数必须 ≥ 1。")
        if len(width_limits) != 2 or not width_limits[0] < width_limits[1]:
            raise ParamError(f"峰宽范围非法：{width_limits}，要求 low < high。")
        if not (fmin <= alpha_low < alpha_high <= fmax):
            raise ParamError(
                f"alpha 峰搜索范围 {alpha_low}–{alpha_high} Hz 必须落在 "
                f"频谱范围 {fmin}–{fmax} Hz 内。"
            )

        if isinstance(data, mne.BaseEpochs) and len(data) == 0:
            record = StepRecord(
                step_id="S12_spectrum", order=order, name="频谱分析", requirement="FR-04",
                params={"input_kind": "epochs"}, status="degraded",
                reason="分段后无保留 epoch，无法计算 PSD 与频段功率；指标标为不可用。",
                metrics_after={
                    "M-PSD-01": None, "M-PSD-02": None, "n_epochs": 0,
                    "band_power_absolute_uv2": {}, "band_power_relative": {},
                    "aperiodic_fit": [], "alpha_peaks": [], "bands": bands,
                },
                duration_s=timer.elapsed, input_hash=fingerprint(data),
                output_hash=fingerprint(data), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return {"available": False, "reason": "无保留 epoch", "bands": bands}, record
        all_eeg_picks = mne.pick_types(data.info, eeg=True, exclude=[])
        usable_picks = mne.pick_types(data.info, eeg=True, exclude="bads")
        all_eeg_names = [data.ch_names[index] for index in all_eeg_picks]
        if len(usable_picks) == 0:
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
                    "band_power_absolute_uv2": {}, "band_power_relative": {},
                    "aperiodic_fit": [], "alpha_peaks": [], "bands": bands,
                    "excluded_bads": all_eeg_names,
                    "n_excluded_bads": len(all_eeg_names),
                },
                duration_s=timer.elapsed, input_hash=fingerprint(data),
                output_hash=fingerprint(data), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return {
                "available": False, "reason": "无可用 EEG 通道", "bands": bands,
                "ch_names": [], "excluded_bads": all_eeg_names,
                "n_excluded_bads": len(all_eeg_names),
            }, record
        freqs, psd, names = _psd(data, config, usable_picks)
        excluded_bads = [name for name in all_eeg_names if name not in set(names)]
        excluded_note = (
            f" {len(excluded_bads)} 个坏道未参与频谱：{excluded_bads}。"
            if excluded_bads else ""
        )
        psd_eeg = psd
        powers = _band_powers(freqs, psd_eeg, bands)
        relative_values = {
            name: [
                float(value) if np.isfinite(value) else None
                for value in powers["relative"][name]
            ]
            for name in BAND_ORDER
        }
        relative_available = any(
            value is not None
            for values in relative_values.values()
            for value in values
        )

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
        available = []
        alpha_heights = []
        alpha_peaks = []
        if spectral_enabled:
            for index, name in enumerate(names):
                fit = fit_aperiodic(freqs, psd_eeg[index], (freqs[0], freqs[-1]), config)
                fits.append({**fit, "channel": name})
            available = [f for f in fits if f["available"]]
            for fit in available:
                in_window = [
                    p for p in fit["peaks"] if alpha_low <= p["center_freq"] <= alpha_high
                ]
                if in_window:
                    best = max(in_window, key=lambda p: p["height"])
                    alpha_heights.append(best["height"])
                    alpha_peaks.append({"channel": fit.get("channel"), **best})
        r2_values = [f["r_squared"] for f in available]
        median_r2 = float(np.median(r2_values)) if r2_values else None
        max_alpha_height = float(max(alpha_heights)) if alpha_heights else None

        figures: list[dict[str, str]] = []
        if figures_dir is not None:
            figures.extend(_save_psd_figure(freqs, psd_eeg.mean(axis=0), figures_dir))
            if relative_available:
                figures.extend(_save_band_figure(powers["relative"], figures_dir))
                directory = Path(figures_dir)
                directory.mkdir(parents=True, exist_ok=True)
                for name in BAND_ORDER:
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
            "band_power_relative": relative_values,
            "truncated_bands": truncated,
            "truncation_status": truncation_status,
            "truncation_note": truncation_note,
            "aperiodic_fit": fits,
            "backend": fits[0]["backend"] if fits else None,
            "backend_version": fits[0]["backend_version"] if fits else None,
            "alpha_peaks": alpha_peaks,
            "excluded_bads": excluded_bads,
            "n_excluded_bads": len(excluded_bads),
            "input_kind": "epochs" if isinstance(data, mne.BaseEpochs) else "raw",
        }
        status = "ok" if median_r2 is not None and relative_available else "degraded"
        reason = (
            f"PSD 与五频段功率已输出；1/f 拟合后端 {result['backend']} {result['backend_version']}，"
            f"{len(available)}/{len(fits)} 通道拟合可用。"
            + (f" {truncation_note}" if truncation_note else "")
        )
        if not spectral_enabled:
            reason = "1/f 拟合按配置禁用；M-PSD-01/02 标为不可用。"
        elif median_r2 is None:
            reason = "全部通道 1/f 拟合不可用，M-PSD-01/02 标为不可用。"
        if not relative_available:
            reason += " 五频段总功率为 0 或 PSD 无正值，相对功率不可用。"
        reason += excluded_note
        record = StepRecord(
            step_id="S12_spectrum", order=order, name="频谱分析", requirement="FR-04",
            params={
                "method": get(config, "spectrum.method"),
                "fmin": fmin,
                "fmax": fmax,
                "window_s": window_s,
                "bands": bands,
                "backend": result["backend"],
                "spectral_param_enabled": get(config, "spectrum.spectral_param.enabled"),
                "peak_threshold": peak_threshold,
                "max_n_peaks": max_n_peaks,
                "peak_width_limits": width_limits,
                "alpha_peak_search": [alpha_low, alpha_high],
            },
            status=status, reason=reason,
            metrics_after={
                "M-PSD-01": median_r2,
                "M-PSD-02": max_alpha_height,
                "band_power_absolute_uv2": result["band_power_absolute_uv2"],
                "band_power_relative": result["band_power_relative"],
                "aperiodic_fit": fits,
                "alpha_peaks": alpha_peaks,
                "bands": bands,
                "n_fit_available": len(available),
                "truncated_bands": truncated,
                "truncation_status": truncation_status,
                "topomap_available": any(item["kind"] == "topomap" for item in figures),
                "excluded_bads": excluded_bads,
                "n_excluded_bads": len(excluded_bads),
            },
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(data), output_hash=fingerprint(data),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return result, record