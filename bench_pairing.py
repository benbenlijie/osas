"""Paired V0/V1 coverage and exact inference for the Phase 1 pilot."""

from collections.abc import Mapping
from math import comb


def _pair_key(task_id, seed):
    if not isinstance(task_id, str) or not task_id:
        raise ValueError('task_id must be a nonempty string')
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError('seed must be a nonnegative integer')
    return task_id, seed


def paired_summary(plan, rows):
    """Summarize complete pairs and report effects only at full coverage."""
    if not isinstance(plan, list) or not plan:
        raise ValueError('plan must be a nonempty list')
    if not isinstance(rows, list):
        raise ValueError('rows must be a list')

    pairs = {}
    for entry in plan:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValueError('each plan entry must be a (task_id, seed) tuple')
        key = _pair_key(*entry)
        if key in pairs:
            raise ValueError('duplicate planned pair')
        pairs[key] = {}

    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError('each row must be a mapping')
        key = _pair_key(row.get('task_id'), row.get('seed'))
        variant = row.get('variant')
        success = row.get('success')
        if not isinstance(variant, str) or variant not in ('V0', 'V1'):
            raise ValueError('variant must be V0 or V1')
        if not isinstance(success, bool):
            raise ValueError('success must be a boolean')
        if key not in pairs:
            raise ValueError('unplanned pair')
        if variant in pairs[key]:
            raise ValueError('duplicate result for planned variant')
        pairs[key][variant] = success

    missing = []
    both_pass = both_fail = v0_only = v1_only = 0
    for (task_id, seed), results in pairs.items():
        if len(results) < 2:
            for variant in ('V0', 'V1'):
                if variant not in results:
                    missing.append((task_id, seed, variant))
            continue
        v0, v1 = results['V0'], results['V1']
        if v0 and v1:
            both_pass += 1
        elif v0:
            v0_only += 1
        elif v1:
            v1_only += 1
        else:
            both_fail += 1

    planned = len(pairs)
    complete = both_pass + both_fail + v0_only + v1_only
    delta = exact_p = None
    if not missing:
        delta = (v0_only - v1_only) / planned
        d = v0_only + v1_only
        if d == 0:
            exact_p = 1.0
        else:
            tail = sum(comb(d, i) for i in range(min(v0_only, v1_only) + 1))
            exact_p = min(1.0, 2 * tail / 2**d)

    return dict(
        planned=planned, complete=complete, missing=missing,
        both_pass=both_pass, both_fail=both_fail,
        v0_only=v0_only, v1_only=v1_only, delta=delta, exact_p=exact_p,
    )
