"""NFR-04 可维护：S02–S13 步骤函数均为不修改输入的独立函数。"""

from __future__ import annotations

import numpy as np

from analysis.erp import run as run_erp
from analysis.spectrum import run as run_spectrum
from healthcheck.checks import run as run_healthcheck
from preprocess.bads import run_detect, run_interpolate
from preprocess.epoch import run_epoch
from preprocess.filters import run_bandpass, run_notch
from preprocess.ica.run import run_apply, run_classify, run_fit
from preprocess.reference import run_rereference
from reading.loader import load


def _assert_unchanged(data, before):
    assert np.array_equal(data.get_data(), before)


def test_nfr04_steps_are_pure_functions(short_edf, default_config):
    raw0, meta, _ = load(short_edf, default_config)
    before0 = raw0.get_data().copy()

    run_healthcheck(raw0, meta, default_config, order=2)
    _assert_unchanged(raw0, before0)

    raw1, _ = run_notch(raw0, default_config, order=3)
    before1 = raw1.get_data().copy()
    _assert_unchanged(raw0, before0)

    raw2, _ = run_bandpass(raw1, default_config, order=4, reference_raw=raw0)
    before2 = raw2.get_data().copy()
    _assert_unchanged(raw1, before1)

    raw3, _, bads = run_detect(raw2, default_config, order=5)
    before3 = raw3.get_data().copy()
    _assert_unchanged(raw2, before2)

    raw4, _ = run_interpolate(raw3, default_config, order=6, bads=bads)
    before4 = raw4.get_data().copy()
    _assert_unchanged(raw3, before3)

    raw5, _ = run_rereference(raw4, default_config, order=7)
    before5 = raw5.get_data().copy()
    _assert_unchanged(raw4, before4)

    raw6, ica, _ = run_fit(raw5, default_config, order=8)
    before6 = raw6.get_data().copy()
    _assert_unchanged(raw5, before5)

    classification, _ = run_classify(raw6, ica, default_config, order=9, meta=meta)
    _assert_unchanged(raw6, before6)

    raw7, _ = run_apply(raw6, ica, classification, default_config, order=10, meta=meta)
    _assert_unchanged(raw6, before6)

    after_apply = raw7.get_data().copy()
    data, _ = run_epoch(raw7, default_config, order=11, meta=meta)
    _assert_unchanged(raw7, after_apply)

    before_data = data.get_data().copy()
    run_spectrum(data, default_config, order=12, meta=meta)
    _assert_unchanged(data, before_data)

    run_erp(data, default_config, order=13, meta=meta)
    _assert_unchanged(data, before_data)