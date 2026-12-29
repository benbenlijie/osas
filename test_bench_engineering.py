import time

import pytest

from bench_engineering import CASES, direct
from bench_engineering_report import summarize


def test_break_even_counts_failed_attempts_and_rejects_gaps():
    rows = [dict(task=name, arm=arm, seconds=120 if arm == 'V0' else 30, calls=1,
                 success=arm == 'V0' or name == 'orders')
            for name in CASES for arm in ['V0','V1']]
    assert summarize(rows)['extra_minutes_per_extra_success'] == 3
    with pytest.raises(ValueError):
        summarize(rows[:-1])
    rows[-1]['success'] = True
    assert summarize(rows)['extra_minutes_per_extra_success'] is None


def test_direct_prompt_excludes_private_material_and_caps_rework(monkeypatch, tmp_path):
    def fake(folder, model_type, model, sid, prompt, timeout, cancelled):
        assert 'test_owner_' not in prompt and 'permutations' not in prompt
        return 'session', '{}'
    monkeypatch.setattr('engines5.turn', fake)
    usage = {'calls': 0}
    assert direct(tmp_path, CASES['orders'], usage, time.monotonic()+30) is None
    assert usage['calls'] == 20
