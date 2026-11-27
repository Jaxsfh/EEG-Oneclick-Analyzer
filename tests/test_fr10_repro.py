"""FR-10 复现包。规范：01-requirements.md FR-10、05-ui-report.md 第 3 节。"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from core.pipeline import run_pipeline
from export.repro import build_bundle
from interpret.engine import interpret

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FILES = {
    "config.yaml", "environment.txt", "seed.txt", "reproduce.py",
    "manifest.json", "README.md", "requirements.lock.txt",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@pytest.fixture(scope="module")
def repro_setup(short_edf, default_config, tmp_path_factory):
    result = run_pipeline(short_edf, default_config)
    directory = tmp_path_factory.mktemp("repro_bundle")
    bundle = build_bundle(result, short_edf, directory / "repro.zip")
    return result, bundle, directory


def test_fr10_repro_bundle_contents(repro_setup, short_edf, default_config):
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        names = set(archive.namelist())
        assert REQUIRED_FILES <= names
        assert not any(name.endswith((".edf", ".set", ".fdt")) for name in names)
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["input"]["name"] == Path(short_edf).name
        assert manifest["seed"] == default_config["meta"]["seed"]
        assert manifest["software"]["mne"]
        assert manifest["step_records"]
        assert manifest["tolerance_rel"] == default_config["repro"]["tolerance_rel"]
        assert archive.read("seed.txt").decode().strip() == str(default_config["meta"]["seed"])
        environment = archive.read("environment.txt").decode()
        assert "python:" in environment
        assert "requirements.lock.txt" in environment
        assert "原始数据不在包内" in archive.read("README.md").decode()


def test_fr10_input_hash_recorded(repro_setup, short_edf):
    _, bundle, _ = repro_setup
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["input"]["sha256"] == _sha256(Path(short_edf))
    assert manifest["input"]["size_bytes"] == Path(short_edf).stat().st_size


def test_fr10_dependency_mismatch_stops(repro_setup, short_edf, tmp_path):
    _, bundle, _ = repro_setup
    extract = tmp_path / "bundle"
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(extract)
    lock = extract / "requirements.lock.txt"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace("mne==1.13.2", "mne==0.0.1"),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable, str(extract / "reproduce.py"),
            "--input", str(short_edf), "--output", str(tmp_path / "out.json"),
        ],
        capture_output=True, text=True, timeout=300,
    )
    assert completed.returncode == 2
    assert "依赖版本与复现包不一致" in completed.stderr


@pytest.mark.slow
def test_fr10_clean_env_rerun_consistent(repro_setup, short_edf, default_config, tmp_path):
    result, bundle, _ = repro_setup
    if shutil.which("uv") is None:
        pytest.skip("uv 不可用，无法创建干净环境")
    extract = tmp_path / "bundle"
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(extract)

    venv = tmp_path / "venv"
    python = venv / "Scripts" / "python.exe"
    subprocess.run(
        ["uv", "venv", "--python", "3.12", str(venv)],
        check=True, capture_output=True, text=True, timeout=300,
    )
    subprocess.run(
        ["uv", "pip", "install", "-p", str(python), "-r", str(PROJECT_ROOT / "requirements.lock.txt")],
        check=True, capture_output=True, text=True, timeout=1200,
    )
    subprocess.run(
        ["uv", "pip", "install", "-p", str(python), "-e", str(PROJECT_ROOT)],
        check=True, capture_output=True, text=True, timeout=600,
    )

    output = tmp_path / "metrics.json"
    completed = subprocess.run(
        [
            str(python), str(extract / "reproduce.py"),
            "--input", str(short_edf), "--output", str(output),
        ],
        capture_output=True, text=True, timeout=1200,
    )
    assert completed.returncode == 0, completed.stderr[-1500:]
    payload = json.loads(output.read_text(encoding="utf-8"))

    expected_metrics = {
        row["metric_id"]: row["value"] for row in result.analysis["metrics"]["table"]
    }
    for metric_id, value in expected_metrics.items():
        actual = payload["metrics"].get(metric_id)
        if value is None:
            assert actual is None, metric_id
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            assert math.isclose(float(actual), float(value), rel_tol=1e-6), metric_id
        else:
            assert actual == value, metric_id

    expected_texts = [item.to_dict() for item in interpret(result, default_config)]
    assert payload["interpretation"] == expected_texts