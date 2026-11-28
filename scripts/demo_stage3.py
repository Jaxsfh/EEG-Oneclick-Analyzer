"""阶段 3 演示：为 EDF 与 SET 各生成一份 HTML/PDF 报告与复现包示例。

产物写入 outputs/demo/（运行产物，不入库）。用法：
.venv/Scripts/python.exe scripts/demo_stage3.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import mne  # noqa: E402

from core.config import load_config  # noqa: E402
from core.pipeline import run_pipeline  # noqa: E402
from export.report import build_report, export_pdf, write_report  # noqa: E402
from export.repro import build_bundle  # noqa: E402

DATASETS = {
    "eeglab": PROJECT_ROOT / "data/raw/eeglab_sample/eeglab_data.set",
    "physionet": PROJECT_ROOT / "data/raw/physionet_eegmmidb/S001R04.edf",
}
OUTPUT = PROJECT_ROOT / "outputs" / "demo"


def main() -> int:
    mne.set_log_level("ERROR")
    config = load_config()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for label, path in DATASETS.items():
        if not path.exists():
            print(f"[skip] {label}: 数据缺失，先运行 scripts/fetch_test_data.py")
            continue
        start = time.perf_counter()
        result = run_pipeline(path, config, figures_dir=OUTPUT / f"figures_{label}")
        bundle = build_report(result, config)
        html_path = write_report(bundle, OUTPUT / f"{label}_report.html")
        pdf_path = export_pdf(bundle.html, OUTPUT / f"{label}_report.pdf")
        zip_bundle = build_bundle(
            result, path, OUTPUT / f"{label}_repro.zip", records=bundle.records
        )
        elapsed = time.perf_counter() - start
        print(
            f"[ok] {label}: HTML {html_path.stat().st_size / 1024:.0f} KB, "
            f"PDF {pdf_path.stat().st_size / 1024:.0f} KB, "
            f"复现包 {zip_bundle.path.stat().st_size / 1024:.0f} KB, "
            f"审计链 {len(zip_bundle.records)} 步, {elapsed:.1f} s"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())