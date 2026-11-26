from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from core.config import load_config  # noqa: E402

DATA_ROOT = PROJECT_ROOT / "data" / "raw"
PHY_R01 = DATA_ROOT / "physionet_eegmmidb" / "S001R01.edf"
PHY_R04 = DATA_ROOT / "physionet_eegmmidb" / "S001R04.edf"
EEGLAB_SET = DATA_ROOT / "eeglab_sample" / "eeglab_data.set"
EEGLAB_EPOCHS = DATA_ROOT / "eeglab_sample" / "eeglab_data_epochs_ica.set"


@pytest.fixture(scope="session")
def default_config() -> dict:
    return load_config()


def _require(path: Path) -> Path:
    if not path.exists():
        pytest.skip(f"测试数据缺失：{path}。先运行 scripts/fetch_test_data.py")
    return path


@pytest.fixture(scope="session")
def physionet_r01() -> Path:
    return _require(PHY_R01)


@pytest.fixture(scope="session")
def physionet_r04() -> Path:
    return _require(PHY_R04)


@pytest.fixture(scope="session")
def eeglab_set() -> Path:
    return _require(EEGLAB_SET)


@pytest.fixture(scope="session")
def physionet_raw(physionet_r04):
    import mne

    mne.set_log_level("ERROR")
    from reading.loader import load

    raw, meta, _ = load(physionet_r04, load_config())
    return raw, meta


@pytest.fixture(scope="session")
def eeglab_raw(eeglab_set):
    import mne

    mne.set_log_level("ERROR")
    from reading.loader import load

    raw, meta, _ = load(eeglab_set, load_config())
    return raw, meta


@pytest.fixture
def no_events_raw(physionet_r04, default_config):
    """从真实数据派生：只清除事件标记，不改动信号（OI-22）。

    在内存中构造而非导出 EDF：实测 mne.export.export_raw 到 EDF 会注入
    BAD_ACQ_SKIP 标注，导致「无事件」夹具被污染。
    """
    import mne

    from reading.loader import load

    mne.set_log_level("ERROR")
    raw, meta, _ = load(physionet_r04, default_config)
    raw.crop(0, 30).load_data()
    raw.set_annotations(mne.Annotations([], [], []))
    meta = {
        **meta,
        "n_events": 0,
        "event_types": {},
        "duration_s": float(raw.times[-1]),
    }
    return raw, meta


@pytest.fixture
def epoched_set(tmp_path, eeglab_set):
    """从真实数据派生：只做分段，不改动信号（OI-22）。"""
    import mne

    mne.set_log_level("ERROR")
    raw = mne.io.read_raw_eeglab(eeglab_set, preload=True, eog="auto", verbose="ERROR")
    raw.crop(0, 40).load_data()
    events, event_id = mne.events_from_annotations(raw, verbose="ERROR")
    epochs = mne.Epochs(
        raw, events[:20], event_id=event_id, tmin=-0.2, tmax=0.5,
        baseline=None, preload=True, verbose="ERROR",
    )
    out = tmp_path / "epoched.set"
    mne.export.export_epochs(out, epochs, fmt="eeglab", overwrite=True)
    return out


@pytest.fixture
def corrupt_edf(tmp_path):
    out = tmp_path / "corrupt.edf"
    out.write_bytes(b"this is not a valid EDF file" * 40)
    return out


@pytest.fixture
def empty_edf(tmp_path):
    out = tmp_path / "empty.edf"
    out.write_bytes(b"")
    return out


@pytest.fixture
def unsupported_file(tmp_path):
    out = tmp_path / "data.bdf"
    out.write_bytes(b"placeholder")
    return out


@pytest.fixture(scope="session")
def real_epoched_set() -> Path:
    """EEGLAB 自带的真实已分段+已ICA数据（非派生夹具），覆盖 OI-22。"""
    if not EEGLAB_EPOCHS.exists():
        pytest.skip("真实已分段数据缺失，先运行 scripts/add_local_eeglab_samples.py")
    return EEGLAB_EPOCHS


@pytest.fixture(scope="session")
def short_edf(tmp_path_factory, physionet_r04):
    """真实数据的 20 s 截取，用于耗时测试（总则：测试用短片段）。"""
    import mne

    mne.set_log_level("ERROR")
    raw = mne.io.read_raw_edf(physionet_r04, preload=True, verbose="ERROR")
    raw.crop(0, 20).load_data()
    out = tmp_path_factory.mktemp("short") / "short.edf"
    mne.export.export_raw(out, raw, fmt="edf", overwrite=True)
    return out


@pytest.fixture(scope="session")
def eeglab_pipeline(eeglab_set):
    from core.pipeline import run_pipeline

    return run_pipeline(eeglab_set)


@pytest.fixture(scope="session")
def physionet_pipeline(physionet_r04):
    from core.pipeline import run_pipeline

    return run_pipeline(physionet_r04)