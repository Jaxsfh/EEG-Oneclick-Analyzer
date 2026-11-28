"""S03 工频陷波 / S04 带通滤波（FR-03）。

规范来源：specs/02-pipeline.md 3.1 / 3.2。
顺序：陷波先于带通（OI-01）。M-FIL-01/02 在 S04 记录，口径为 S03+S04 联合效果。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne

from core.config import get
from core.figures import save_comparison
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from metrics.values import band_shape_correlation, line_peak_attenuation_db


class ParamError(ValueError):
    """专家模式参数非法。不静默纠正（FR-03）。"""


def run_notch(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord]:
    with Timer() as timer:
        working = raw.copy()
        freqs = [float(f) for f in get(config, "preprocess.notch.freqs")]
        width = float(get(config, "preprocess.notch.width_hz"))
        if width <= 0:
            raise ParamError(
                f"陷波带宽必须大于 0 Hz，当前为 {width}。请修改后重试。"
            )
        if any(freq <= 0 for freq in freqs):
            raise ParamError(
                f"陷波频率必须大于 0 Hz，当前为 {freqs}。请修改后重试。"
            )
        nyquist = float(working.info["sfreq"]) / 2
        applicable = [f for f in freqs if f < nyquist]
        disabled = [f for f in freqs if f >= nyquist]
        enabled = bool(get(config, "preprocess.notch.enabled"))

        if not enabled:
            status, reason = "disabled", "配置中 preprocess.notch.enabled=false，未执行陷波。"
        elif not applicable:
            status, reason = "disabled", (
                f"陷波频率 {freqs} 均不低于 Nyquist {nyquist:.1f} Hz，自动禁用。"
            )
        else:
            working.notch_filter(
                applicable, method="fir", notch_widths=width, verbose="ERROR"
            )
            status = "degraded" if disabled else "ok"
            reason = (
                f"已对 {applicable} Hz 陷波；{disabled} Hz 不低于 Nyquist {nyquist:.1f} Hz，自动禁用。"
                if disabled
                else f"已对 {applicable} Hz 执行工频陷波（先于带通）。"
            )
        figures = save_comparison(raw, working, "S03_notch", figures_dir, "工频陷波前后")
        record = StepRecord(
            step_id="S03_notch",
            order=order,
            name="工频陷波",
            requirement="FR-03",
            params={"freqs": freqs, "width_hz": width, "enabled": enabled, "nyquist": nyquist},
            status=status,
            reason=reason,
            metrics_before={"notch_target_freqs": freqs},
            metrics_after={"applied_freqs": applicable, "disabled_freqs": disabled},
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record


def run_bandpass(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    reference_raw: mne.io.BaseRaw,
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord]:
    """reference_raw 是滤波阶段前的原始数据，用于 M-FIL-01/02 的联合效果口径。"""
    with Timer() as timer:
        l_freq = float(get(config, "preprocess.bandpass.l_freq"))
        h_freq = float(get(config, "preprocess.bandpass.h_freq"))
        method = str(get(config, "preprocess.bandpass.method"))
        fir_design = str(get(config, "preprocess.bandpass.fir_design"))
        nyquist = float(raw.info["sfreq"]) / 2
        if not (0 < l_freq < h_freq < nyquist):
            raise ParamError(
                f"带通参数非法：要求 0 < l_freq < h_freq < Nyquist({nyquist:.1f} Hz)，"
                f"当前 l_freq={l_freq}, h_freq={h_freq}。请修改后重试。"
            )
        working = raw.copy()
        working.filter(
            l_freq, h_freq, method=method, fir_design=fir_design, verbose="ERROR"
        )
        window_s = float(get(config, "spectrum.window_s"))
        notch_freqs = [float(f) for f in get(config, "preprocess.notch.freqs")]
        attenuation = None
        if notch_freqs:
            attenuation = line_peak_attenuation_db(
                reference_raw, working, notch_freqs[0], window_s
            )
        preservation_band = tuple(get(config, "spectrum.bandpass_preservation_range"))
        preservation = band_shape_correlation(
            reference_raw, working, preservation_band, window_s
        )
        figures = save_comparison(raw, working, "S04_bandpass", figures_dir, "带通滤波前后")
        record = StepRecord(
            step_id="S04_bandpass",
            order=order,
            name="带通滤波",
            requirement="FR-03",
            params={
                "l_freq": l_freq,
                "h_freq": h_freq,
                "method": method,
                "fir_design": fir_design,
            },
            status="ok",
            reason=f"已执行 {l_freq}–{h_freq} Hz 带通；M-FIL-01 为陷波与带通的联合效果口径。",
            metrics_before={"M-FIL-01": None, "M-FIL-02": None},
            metrics_after={"M-FIL-01": attenuation, "M-FIL-02": preservation},
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record