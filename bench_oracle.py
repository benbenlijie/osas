"""Offline exact-JSON acceptance checks for candidate artifacts."""

import hashlib
import json
import math


_MAX_BYTES = 65536


def _validate_value(value):
    kind = type(value)
    if value is None or kind in (str, bool, int):
        return
    if kind is float and math.isfinite(value):
        return
    if kind is list:
        for item in value:
            _validate_value(item)
        return
    if kind is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError('JSON object keys must be strings')
            _validate_value(item)
        return
    raise ValueError('Invalid JSON value')


def _validate_checks(checks):
    if type(checks) is not dict or not checks:
        raise ValueError('Checks must be a nonempty object')
    for ac, fields in checks.items():
        if type(ac) is not str or not ac:
            raise ValueError('AC identifiers must be nonempty strings')
        if type(fields) is not dict or not fields:
            raise ValueError('Each AC must specify a nonempty object')
        try:
            _validate_value(fields)
        except RecursionError:
            raise ValueError('Cyclic or excessively nested checks') from None


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate JSON object key')
        obj[key] = value
    return obj


def _finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError('Non-finite JSON number')
    return value


def _equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        if actual.keys() != expected.keys():
            return False
        for key, value in expected.items():
            if not _equal(actual[key], value):
                return False
        return True
    if type(expected) is list:
        if len(actual) != len(expected):
            return False
        for left, right in zip(actual, expected):
            if not _equal(left, right):
                return False
        return True
    return actual == expected


def evaluate_json(data: bytes, checks):
    """Score an artifact, raising ValueError only for invalid private checks."""
    _validate_checks(checks)
    digest = hashlib.sha256(data).hexdigest()
    try:
        if len(data) > _MAX_BYTES:
            raise ValueError('Artifact exceeds size limit')
        candidate = json.loads(
            data.decode('utf-8'),
            object_pairs_hook=_unique_object,
            parse_constant=_finite_float,
            parse_float=_finite_float,
        )
        if type(candidate) is not dict:
            raise ValueError('Artifact must be a JSON object')
        results = {
            ac: all(key in candidate and _equal(candidate[key], value)
                    for key, value in fields.items())
            for ac, fields in checks.items()
        }
    except (ValueError, RecursionError, OverflowError):
        return {'artifact_sha': digest, 'ac_results': dict.fromkeys(checks, False),
                'invalid': True}
    return {'artifact_sha': digest, 'ac_results': results, 'invalid': False}
