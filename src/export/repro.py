"""FR-10 复现包：配置、环境、种子、复现脚本、manifest 与说明。

规范来源：specs/05-ui-report.md 第 3 节。
原始数据不入包，只记录 SHA256 与获取说明；reproduce.py 先校验依赖再运行。
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import zipfile
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = PROJECT_ROOT / "requirements.lock.txt"

REPRODUCE_SCRIPT = r'''"""复现脚本：校验依赖版本 → 校验输入哈希 → 运行流水线 → 输出指标与解读 JSON。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from importlib import metadata
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def lock_pins(lock_path: Path) -> dict[str, str]:
    pins = {}
    for line in lock_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if "==" not in line or line.startswith("-"):
            continue
        name, version = line.split("==", 1)
        pins[name.split("[")[0].strip().lower()] = version.strip()
    return pins


def check_dependencies(lock_path: Path) -> bool:
    mismatches = []
    for name, expected in lock_pins(lock_path).items():
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            mismatches.append(f"{name}: 未安装（期望 {expected}）")
            continue
        if actual != expected:
            mismatches.append(f"{name}: 实际 {actual}，期望 {expected}")
    if mismatches:
        print("[STOP] 依赖版本与复现包不一致，停止运行：", file=sys.stderr)
        for item in mismatches:
            print("  - " + item, file=sys.stderr)
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="EEG 分析复现脚本")
    parser.add_argument("--input", required=True, help="原始 EDF/SET 文件路径")
    parser.add_argument("--output", default="reproduced_metrics.json")
    parser.add_argument("--skip-dependency-check", action="store_true")
    args = parser.parse_args()

    base = Path(__file__).resolve().parent
    if not args.skip_dependency_check and not check_dependencies(base / "requirements.lock.txt"):
        return 2

    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[STOP] 输入文件不存在：{input_path}", file=sys.stderr)
        return 3
    actual_hash = sha256_file(input_path)
    if actual_hash != manifest["input"]["sha256"]:
        print("[STOP] 输入文件哈希与 manifest 不一致。", file=sys.stderr)
        return 4

    import yaml
    from core.pipeline import run_pipeline
    from interpret.engine import interpret

    config = yaml.safe_load((base / "config.yaml").read_text(encoding="utf-8"))
    result = run_pipeline(input_path, config)
    metrics = {row["metric_id"]: row["value"] for row in result.analysis["metrics"]["table"]}
    interpretations = [item.to_dict() for item in interpret(result, config)]
    payload = {
        "input_hash": result.meta["input_hash"],
        "seed": config["meta"]["seed"],
        "n_records": len(result.records),
        "metrics": metrics,
        "interpretation": interpretations,
    }
    Path(args.output).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(f"saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

README_TEMPLATE = """# EEG 分析复现包

## 内容

- `config.yaml`：本次运行的完整配置快照
- `environment.txt`：Python / 平台 / 依赖锁文件
- `seed.txt`：随机种子
- `reproduce.py`：复现脚本（依赖校验 → 输入哈希校验 → 流水线 → 指标与解读 JSON）
- `manifest.json`：输入 SHA256、软件版本、步骤记录摘要
- `requirements.lock.txt`：依赖锁定文件（复现脚本据此校验版本）

原始数据不在包内。请把输入文件放回本机，用 `--input` 指定。

## 干净环境重跑

```bash
uv venv --python 3.12 .venv-repro
uv pip install -p .venv-repro/Scripts/python.exe -r requirements.lock.txt
uv pip install -p .venv-repro/Scripts/python.exe -e {project_root}
.venv-repro/Scripts/python.exe reproduce.py --input <原始文件路径> --output metrics.json
```

Linux / macOS 把 `Scripts/python.exe` 换成 `bin/python`。

依赖版本与 `requirements.lock.txt` 不一致时脚本会停止并列出差异。
指标一致性的占位容差为相对误差 ≤ {tolerance}（见 config.yaml 的 `repro.tolerance_rel`）。
"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_bundle(result: Any, input_path: str | Path, output_zip: str | Path) -> Path:
    """生成复现包 zip；原始数据不入包。"""
    source = Path(input_path)
    if not source.exists():
        raise FileNotFoundError(f"输入文件不存在：{source}")
    output = Path(output_zip)
    output.parent.mkdir(parents=True, exist_ok=True)

    seed = result.config_snapshot["meta"]["seed"]
    tolerance = result.config_snapshot["repro"]["tolerance_rel"]
    environment = "\n".join([
        f"python: {sys.version.split()[0]}",
        f"platform: {platform.platform()}",
        f"machine: {platform.machine()}",
        "",
        "# requirements.lock.txt",
        LOCK_PATH.read_text(encoding="utf-8"),
    ])
    manifest = {
        "input": {
            "name": source.name,
            "sha256": _sha256(source),
            "size_bytes": source.stat().st_size,
            "note": "原始数据不入包；请把同名文件放回本机后用 --input 指定。",
        },
        "software": result.records[0].software if result.records else {},
        "seed": seed,
        "tolerance_rel": tolerance,
        "step_records": [
            {
                "step_id": record.step_id,
                "status": record.status,
                "params": record.params,
                "metrics_after": record.metrics_after,
            }
            for record in result.records
        ],
        "dl_weights": None,
    }
    files = {
        "config.yaml": yaml.safe_dump(
            result.config_snapshot, allow_unicode=True, sort_keys=False
        ),
        "environment.txt": environment,
        "seed.txt": f"{seed}\n",
        "reproduce.py": REPRODUCE_SCRIPT,
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
        "README.md": README_TEMPLATE.format(project_root=PROJECT_ROOT, tolerance=tolerance),
        "requirements.lock.txt": LOCK_PATH.read_text(encoding="utf-8"),
    }
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output