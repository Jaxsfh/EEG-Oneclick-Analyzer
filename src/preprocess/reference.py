"""S07 重参考（FR-03）。规范来源：specs/02-pipeline.md 3.4。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mne

from core.config import get
from core.figures import save_comparison
from core.step_record import StepRecord, Timer, fingerprint, software_versions
from preprocess.filters import ParamError
from reading.loader import eeg_names


def run_rereference(
    raw: mne.io.BaseRaw,
    config: dict[str, Any],
    order: int,
    figures_dir: str | Path | None = None,
) -> tuple[mne.io.BaseRaw, StepRecord]:
    with Timer() as timer:
        method = str(get(config, "preprocess.rereference.method"))
        working = raw.copy()
        excluded = list(working.info["bads"])
        if method != "average":
            raise ParamError(
                f"不支持的重参考方式「{method}」。当前只支持 average（平均参考）。"
                "请修改后重试。"
            )
        usable = [ch for ch in eeg_names(raw) if ch not in excluded]
        if not usable:
            record = StepRecord(
                step_id="S07_rereference", order=order, name="重参考",
                requirement="FR-03",
                params={"method": method, "excluded_bads": excluded},
                status="degraded",
                reason=(
                    f"全部 {len(eeg_names(raw))} 个 EEG 通道被标记为坏道，"
                    "无可用通道做平均参考；跳过重参考。"
                ),
                metrics_before={"n_excluded_bads": len(excluded)},
                metrics_after={
                    "reference": None,
                    "n_excluded_bads": len(excluded),
                    "skipped_reason": "no_usable_eeg_channels",
                },
                duration_s=timer.elapsed, input_hash=fingerprint(raw),
                output_hash=fingerprint(working), software=software_versions(),
            )
            record.duration_s = timer.elapsed
            return working, record
        working.set_eeg_reference(
            "average", projection=False, verbose="ERROR"
        )
        figures = save_comparison(raw, working, "S07_rereference", figures_dir, "平均重参考前后")
        record = StepRecord(
            step_id="S07_rereference",
            order=order,
            name="重参考",
            requirement="FR-03",
            params={"method": method, "excluded_bads": excluded},
            status="ok",
            reason=(
                f"已应用平均参考；重参考前排除坏道 {len(excluded)} 个以避免污染平均。"
            ),
            metrics_before={"n_excluded_bads": len(excluded)},
            metrics_after={"reference": "average", "n_excluded_bads": len(excluded)},
            figures=figures,
            duration_s=timer.elapsed,
            input_hash=fingerprint(raw),
            output_hash=fingerprint(working),
            software=software_versions(),
        )
    record.duration_s = timer.elapsed
    return working, record