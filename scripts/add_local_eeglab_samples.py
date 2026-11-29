"""把本机 EEGLAB 安装自带的示例数据纳入测试数据缓存（不入库，只入库哈希）。

用途：`eeglab_data_epochs_ica.set` 是**真实已分段 + 已 ICA** 的数据，
用于覆盖 OI-22 的「已分段输入」路径，替代从连续数据派生的夹具。

来源是 EEGLAB 安装自带的 sample_data，与已下载的 eeglab_data.set 同源同许可。
用法：先设置环境变量 EEGLAB_SAMPLE_DIR 指向 sample_data 目录，再运行
.venv/Scripts/python.exe scripts/add_local_eeglab_samples.py
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_sample_dir = os.environ.get("EEGLAB_SAMPLE_DIR", "").strip()
EEGLAB_SAMPLE = Path(_sample_dir) if _sample_dir else None
DEST = PROJECT_ROOT / "data" / "raw" / "eeglab_sample"
MANIFEST = PROJECT_ROOT / "scripts" / "test_data_manifest.json"
FILES = ("eeglab_data_epochs_ica.set", "eeglab_data_epochs_ica.fdt")
SOURCE_LABEL = "local EEGLAB sample_data (MATLAB toolbox)"


def main() -> int:
    if EEGLAB_SAMPLE is None:
        print("[FAIL] 请设置环境变量 EEGLAB_SAMPLE_DIR 指向 EEGLAB sample_data 目录")
        return 1
    if not EEGLAB_SAMPLE.exists():
        print(f"[FAIL] 未找到 EEGLAB sample_data：{EEGLAB_SAMPLE}")
        return 1
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"files": {}}
    DEST.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        source = EEGLAB_SAMPLE / name
        if not source.exists():
            print(f"[FAIL] 缺失 {source}")
            return 1
        target = DEST / name
        shutil.copy(source, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        size = target.stat().st_size
        key = target.relative_to(PROJECT_ROOT).as_posix()
        manifest["files"][key] = {
            "dataset": "eeglab_sample_epoched",
            "local_path": key,
            "sha256": digest,
            "size_bytes": size,
            "url": "local: EEGLAB sample_data (MATLAB toolbox)",
            "source": SOURCE_LABEL,
            "downloaded_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": "真实已分段+已ICA数据，覆盖 OI-22 已分段路径，非派生夹具",
        }
        print(f"[ok] {name} sha256={digest[:16]}... size={size}")
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(f"manifest updated: {MANIFEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())