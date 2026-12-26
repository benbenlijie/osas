"""Owner acceptance for offline exact-JSON candidate checks."""

import hashlib

import pytest

from bench_oracle import evaluate_json


def test_scores_public_candidate_against_private_expectations():
    data = b'{"total":3,"items":["a","b"]}'
    result = evaluate_json(data, {'AC01': {'total': 3}, 'AC02': {'items': ['b', 'a']}})
    assert result == {'artifact_sha': hashlib.sha256(data).hexdigest(),
                      'ac_results': {'AC01': True, 'AC02': False}, 'invalid': False}


def test_requires_all_expected_fields_and_preserves_json_types():
    result = evaluate_json(b'{"a":1,"b":null,"c":{"flag":true}}', {
        'AC1': {'a': True}, 'AC2': {'x': None}, 'AC3': {'b': None},
        'AC4': {'a': 1.0}, 'AC5': {'c': {'flag': 1}},
    })
    assert result['ac_results'] == {'AC1': False, 'AC2': False, 'AC3': True,
                                    'AC4': False, 'AC5': False}


@pytest.mark.parametrize('data', [b'[]', b'\xff', b'{"a":1,"a":2}',
    b'{"a": {"b":1,"b":2}}', b'{"a":NaN}', b'{"a":1e999}',
    b' ' * 65537, b'[' * 2000 + b']' * 2000, b'{"a":3} trailing'])
def test_invalid_candidate_is_observed_failure(data):
    assert evaluate_json(data, {'AC01': {'a': 3}}) == {
        'artifact_sha': hashlib.sha256(data).hexdigest(),
        'ac_results': {'AC01': False}, 'invalid': True}


@pytest.mark.parametrize('checks', [{}, {'': {'x': 1}}, {'AC01': {}},
    {'AC01': {1: 'bad'}}, {'AC01': {'x': float('inf')}}, {'AC01': {'x': {2: 1}}},
    {'AC01': {'x': (1, 2)}}, {'AC01': {'x': object()}}])
def test_invalid_private_checks_raise(checks):
    with pytest.raises(ValueError):
        evaluate_json(b'{}', checks)
