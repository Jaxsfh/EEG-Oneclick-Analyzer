"""阶段 1 落地所需的质量指标取值计算。

规范来源：specs/03-validation.md 第 1 节。
范围说明：本模块只计算**指标取值**，红黄绿评级与 17 项覆盖性验收属 FR-07，留阶段 2。
"""

from __future__ import annotations

from typing import Any

import mne
import numpy as np

from reading.loader import eeg_data, eeg_names


def welch_psd(
    raw: mne.io.BaseRaw, fmin: float, fmax: float, window_s: float
) -> tuple[np.ndarray, np.ndarray]:
    """返回 (freqs, psd)。窗长不超过数据长度，避免短数据报错。"""
    n_times = len(raw.times)
    sfreq = float(raw.info["sfreq"])
    n_fft = int(min(window_s * sfreq, n_times))
    n_fft = max(16, min(n_fft, n_times))
    spectrum = raw.compute_psd(
        method="welch", fmin=fmin, fmax=fmax, n_fft=n_fft, verbose="ERROR"
    )
    return np.asarray(spectrum.freqs), np.asarray(spectrum.get_data())


def _power_at(freqs: np.ndarray, psd: np.ndarray, target: float) -> float:
    if freqs.size == 0:
        return float("nan")
    idx = int(np.argmin(np.abs(freqs - target)))
    return float(np.mean(psd[:, idx]))


def line_peak_attenuation_db(
    before: mne.io.BaseRaw,
    after: mne.io.BaseRaw,
    notch_freq: float,
    window_s: float,
) -> float | None:
    """M-FIL-01：原始谱与滤波后谱在陷波频率处的 dB 差（联合效果口径，OI-01）。"""
    sfreq = float(before.info["sfreq"])
    if notch_freq >= sfreq / 2:
        return None
    fmax = min(sfreq / 2 - 1, notch_freq + 5)
    freqs_b, psd_b = welch_psd(before, max(0.5, notch_freq - 5), fmax, window_s)
    freqs_a, psd_a = welch_psd(after, max(0.5, notch_freq - 5), fmax, window_s)
    power_b = _power_at(freqs_b, psd_b, notch_freq)
    power_a = _power_at(freqs_a, psd_a, notch_freq)
    if not np.isfinite(power_b) or not np.isfinite(power_a) or power_b <= 0 or power_a <= 0:
        return None
    return float(10 * np.log10(power_b / power_a))


def band_shape_correlation(
    before: mne.io.BaseRaw,
    after: mne.io.BaseRaw,
    band: tuple[float, float],
    window_s: float,
) -> float | None:
    """M-FIL-02：通带内滤波前后 PSD 的 Pearson 相关（全通道平均）。"""
    freqs_b, psd_b = welch_psd(before, band[0], band[1], window_s)
    freqs_a, psd_a = welch_psd(after, band[0], band[1], window_s)
    if freqs_b.size < 5 or psd_b.shape != psd_a.shape:
        return None
    correlations = []
    for row_b, row_a in zip(psd_b, psd_a):
        if row_b.std() == 0 or row_a.std() == 0:
            continue
        correlations.append(float(np.corrcoef(row_b, row_a)[0, 1]))
    return float(np.mean(correlations)) if correlations else None


def neighbor_correlation(
    raw: mne.io.BaseRaw, channel: str, n_neighbors: int
) -> float | None:
    """M-BAD-01：某通道与空间最近邻通道的平均 Pearson 相关。需电极位置。"""
    montage = raw.get_montage()
    if montage is None or channel not in raw.ch_names:
        return None
    positions = montage.get_positions()["ch_pos"]
    if channel not in positions:
        return None
    names = eeg_names(raw)
    others = [ch for ch in names if ch != channel and ch in positions]
    if not others:
        return None
    target = positions[channel]
    distances = sorted(others, key=lambda ch: float(np.linalg.norm(positions[ch] - target)))
    neighbors = distances[:n_neighbors]
    data = eeg_data(raw)
    index = {name: i for i, name in enumerate(names)}
    values = []
    for neighbor in neighbors:
        a, b = data[index[channel]], data[index[neighbor]]
        if a.std() == 0 or b.std() == 0:
            continue
        values.append(float(np.corrcoef(a, b)[0, 1]))
    return float(np.mean(values)) if values else None


def eeg_reference_signal(raw: mne.io.BaseRaw, eog_channels: list[str]) -> tuple[np.ndarray | None, str]:
    """眼电参考：优先真实 EOG，否则前额通道代理（OI-10）。返回 (信号, 口径说明)。"""
    if eog_channels:
        picks = [raw.ch_names.index(ch) for ch in eog_channels if ch in raw.ch_names]
        if picks:
            return raw.get_data(picks=picks).mean(axis=0), "real_eog"
    frontal = [ch for ch in eeg_names(raw) if ch.upper().startswith("FP")]
    if frontal:
        picks = [raw.ch_names.index(ch) for ch in frontal]
        return raw.get_data(picks=picks).mean(axis=0), "frontal_proxy"
    return None, "unavailable"


def frontal_eog_correlation(raw: mne.io.BaseRaw, eog_channels: list[str]) -> float | None:
    """M-ICA-03：前额通道平均与**真实眼电参考**的相关。

    无独立 EOG 时返回 None：前额代理与目标同源，相关系数恒为 1，差值恒为 0，
    不构成有效指标（阶段 1 实测缺陷，OI-23）。此时改用 frontal_variance 诊断量。
    """
    if not eog_channels:
        return None
    reference, kind = eeg_reference_signal(raw, eog_channels)
    frontal = [ch for ch in eeg_names(raw) if ch.upper().startswith("FP")]
    if reference is None or kind != "real_eog" or not frontal:
        return None
    picks = [raw.ch_names.index(ch) for ch in frontal]
    frontal_mean = raw.get_data(picks=picks).mean(axis=0)
    if frontal_mean.std() == 0 or reference.std() == 0:
        return None
    return float(np.corrcoef(frontal_mean, reference)[0, 1])


def frontal_variance(raw: mne.io.BaseRaw) -> float | None:
    """诊断量（非 6.1 指标）：前额通道平均信号的方差。无 EOG 时替代反映伪迹功率变化。"""
    frontal = [ch for ch in eeg_names(raw) if ch.upper().startswith("FP")]
    if not frontal:
        return None
    picks = [raw.ch_names.index(ch) for ch in frontal]
    return float(raw.get_data(picks=picks).mean(axis=0).var())


def eog_projected_variance(raw: mne.io.BaseRaw, eog_channels: list[str]) -> float | None:
    """诊断量（非 6.1 指标）：前额信号在眼电参考上的线性投影方差。

    相关系数是尺度无关的，剔除无关方差会让 M-ICA-03 反而上升（阶段 1 实测，OI-23）。
    本量补充反映眼电相关成分的**绝对功率**变化，供报告如实并列展示。
    """
    reference, kind = eeg_reference_signal(raw, eog_channels)
    frontal = [ch for ch in eeg_names(raw) if ch.upper().startswith("FP")]
    if reference is None or kind != "real_eog" or not frontal or reference.var() <= 0:
        return None
    picks = [raw.ch_names.index(ch) for ch in frontal]
    frontal_mean = raw.get_data(picks=picks).mean(axis=0)
    covariance = float(np.cov(frontal_mean, reference)[0, 1])
    return covariance**2 / float(reference.var())


def variance_retention(before: mne.io.BaseRaw, after: mne.io.BaseRaw) -> float | None:
    """M-ICA-04：剔除后信号方差 / 剔除前信号方差。"""
    var_before = float(eeg_data(before).var())
    var_after = float(eeg_data(after).var())
    if var_before <= 0:
        return None
    return var_after / var_before


def epoch_retention(n_keep: int, n_total: int) -> float | None:
    """M-EPO-01：epoch 保留率。"""
    if n_total <= 0:
        return None
    return n_keep / n_total


def rejection_distribution(drop_log: Any) -> dict[str, int]:
    """M-EPO-02：拒绝原因分布。"""
    counts: dict[str, int] = {}
    for entry in drop_log:
        for reason in entry:
            counts[str(reason)] = counts.get(str(reason), 0) + 1
    return counts