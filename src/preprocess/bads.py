"""S05 坏道检测 / S06 坏道插值（FR-03）。

规范来源：specs/02-pipeline.md 3.3。检测判据与体检共用（OI-05）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne
import numpy as np

from core.config import get
from core.figures import save_comparison
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from healthcheck.checks import detect_bad_channels
from metrics.values import neighbor_correlation
from reading.loader import eeg_names


def _neighbor_counts(raw: mne.io.BaseRaw, bads: list[str], n_neighbors: int) -> dict[str, int]:
    montage = raw.get_montage()
    if montage is None:
        return {ch: 0 for ch in bads}
    positions = montage.get_positions()["ch_pos"]
    good = [ch for ch in eeg_names(raw) if ch not in bads and ch in positions]
    counts: dict[str, int] = {}
    for ch in bads:
        if ch not in positions:
            counts[ch] = 0
            continue
        distances = sorted(
            good, key=lambda other: float(np.linalg.norm(positions[other] - positions[ch]))
        )
        counts[ch] = len(distances[:n_neighbors])
    return counts


def run_detect(
    raw: mne.io.BaseRaw, config: dict[str, Any], order: int
) -> tuple[mne.io.BaseRaw, StepRecord, list[str]]:
    with Timer() as timer:
        detection = detect_bad_channels(raw, config)
        bads = list(detection["bad_channels"])
        corr_threshold = float(get(config, "preprocess.bads.corr_threshold"))
        n_neighbors = int(get(config, "preprocess.bads.n_neighbors_for_metric"))
        low_corr: list[str] = []
        if raw.get_montage() is not None:
            for ch in eeg_names(raw):
                if ch in bads:
                    continue
                value = neighbor_correlation(raw, ch, n_neighbors)
                if value is not None and value < corr_threshold:
                    low_corr.append(ch)
        bads = sorted(set(bads) | set(low_corr))
        n_eeg = len(eeg_names(raw))
        all_bad = n_eeg > 0 and len(bads) >= n_eeg
        working = raw.copy()
        working.info["bads"] = [ch for ch in bads if ch in working.ch_names]
        record = StepRecord(
            step_id="S05_bads_detect",
            order=order,
            name="坏道检测",
            requirement="FR-03",
            params={
                "z_threshold": get(config, "healthcheck.noisy_z_threshold"),
                "z_threshold_source": "healthcheck.noisy_z_threshold",
                "corr_threshold": corr_threshold,
                "flat_std_uv": get(config, "healthcheck.flat_std_uv"),
            },
            status="degraded" if all_bad else "ok",
            reason=(
                f"判定坏道 {len(bads)} 个：平坦 {len(detection['flat_channels'])}、"
                f"高噪声 {len(detection['noisy_channels'])}、低邻域相关 {len(low_corr)}。"
                + ("全部 EEG 通道被判为坏道，无可用 EEG 通道；后续依赖通道的步骤降级或跳过。"
                   if all_bad else "")
            ),
            metrics_before={"M-HC-01": detection["bad_ratio"]},
            metrics_after={
                "bads_kind": "用于插值的坏道",
                "bads_for_interpolation": bads,
                "M-HC-01": len(bads) / max(1, n_eeg),
                "n_bad": len(bads),
                "low_correlation_channels": low_corr,
                "all_channels_bad": all_bad,
            },
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record, bads


def run_interpolate(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    bads: list[str],
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord]:
    with Timer() as timer:
        working = raw.copy()
        n_neighbors = int(get(config, "preprocess.bads.n_neighbors_for_metric"))
        min_neighbors = int(get(config, "preprocess.bads.min_neighbors"))
        interpolate_enabled = bool(get(config, "preprocess.bads.interpolate"))
        montage_available = working.get_montage() is not None
        usable = [ch for ch in eeg_names(raw) if ch not in bads]

        if not bads:
            status, reason = "skipped", "未检出坏道，无需插值。"
            skipped: list[str] = []
        elif not usable:
            status, reason = "degraded", (
                f"全部 {len(eeg_names(raw))} 个 EEG 通道均为坏道，无可用邻近通道，未执行插值。"
            )
            skipped = list(bads)
        elif not interpolate_enabled:
            status, reason = "disabled", "配置 preprocess.bads.interpolate=false，仅标记坏道不插值。"
            skipped = list(bads)
        elif not montage_available:
            status, reason = "degraded", (
                "电极位置缺失（规范化后仍无 montage），无法球面样条插值；"
                "仅标记坏道并在后续步骤排除。"
            )
            skipped = list(bads)
        else:
            counts = _neighbor_counts(working, bads, n_neighbors)
            eligible = [ch for ch in bads if counts.get(ch, 0) >= min_neighbors]
            skipped = [ch for ch in bads if ch not in eligible]
            if eligible:
                working.info["bads"] = eligible
                working.interpolate_bads(reset_bads=True, verbose="ERROR")
            working.info["bads"] = skipped
            if skipped and eligible:
                status, reason = "degraded", (
                    f"已插值 {len(eligible)} 个坏道；{skipped} 邻近可用通道不足 "
                    f"{min_neighbors} 个，未插值仅标记。"
                )
            elif skipped:
                status, reason = "degraded", (
                    f"坏道 {skipped} 邻近可用通道不足 {min_neighbors} 个，未插值仅标记。"
                )
            else:
                status, reason = "ok", f"已对 {len(eligible)} 个坏道执行球面样条插值。"

        correlations = {
            ch: neighbor_correlation(working, ch, n_neighbors)
            for ch in bads
            if ch not in skipped
        }
        valid = [v for v in correlations.values() if v is not None]
        figures = save_comparison(raw, working, "S06_bads_interpolate", figures_dir, "坏道插值前后")
        record = StepRecord(
            step_id="S06_bads_interpolate",
            order=order,
            name="坏道插值",
            requirement="FR-03",
            params={
                "interpolate": interpolate_enabled,
                "min_neighbors": min_neighbors,
                "n_neighbors_for_metric": n_neighbors,
            },
            status=status,
            reason=reason,
            metrics_before={"bad_channels": list(bads)},
            metrics_after={
                "M-BAD-01": min(valid) if valid else None,
                "interpolated_channels": [ch for ch in bads if ch not in skipped],
                "not_interpolated": skipped,
                "neighbor_correlations": correlations,
            },
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record