"""Validate independent verification evidence and bind verdicts to snapshots."""

import hashlib
import json
import math
import re
from copy import deepcopy

from goal_review import validate_criteria


EVIDENCE_STRENGTH = {
    'self_report': 0,
    'independent_review': 1,
    'environment': 2,
    'executable_oracle': 3,
}


def _check_keys(value, keys, name):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f'Invalid fields for {name}')


def _check_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be a nonempty string')


def _check_text_list(value, name):
    if not isinstance(value, list):
        raise ValueError(f'{name} must be a list')
    for entry in value:
        _check_text(entry, name)


def _check_timestamp(value, name):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or value < 0 or (isinstance(value, float) and not math.isfinite(value))):
        raise ValueError(f'{name} must be a finite nonnegative number')


def _check_sha(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError('Invalid artifact SHA-256')


def validate_verifier(verifier):
    """Validate verifier identity and return an independent copy."""
    fields = ('id', 'role', 'context', 'engine', 'version')
    _check_keys(verifier, fields + ('read_only',), 'verifier')
    for field in fields:
        _check_text(verifier[field], field)
    if verifier['role'] != 'independent_verifier':
        raise ValueError('Invalid verifier role')
    if not isinstance(verifier['read_only'], bool):
        raise ValueError('read_only must be boolean')
    return deepcopy(verifier)


def _validate_evidence(item, ac_ids):
    _check_keys(item, (
        'ac_id', 'kind', 'source', 'verifier', 'passed', 'fresh',
        'artifact_sha', 'environment', 'recorded_at', 'findings',
    ), 'evidence item')
    for field in ('ac_id', 'kind', 'source', 'verifier', 'environment'):
        _check_text(item[field], field)
    if item['ac_id'] not in ac_ids:
        raise ValueError('Unknown criterion id')
    if item['kind'] not in EVIDENCE_STRENGTH:
        raise ValueError('Unknown evidence kind')
    for field in ('passed', 'fresh'):
        if not isinstance(item[field], bool):
            raise ValueError(f'{field} must be boolean')
    _check_sha(item['artifact_sha'])
    _check_timestamp(item['recorded_at'], 'recorded_at')
    _check_text_list(item['findings'], 'findings')


def _validate_bundle(bundle, criteria):
    """Validate every record before evaluating any criterion."""
    _check_keys(bundle, (
        'artifact_shas', 'environment', 'captured_at', 'evidence',
        'safety_events', 'participants',
    ), 'bundle')
    grouped = {criterion['id']: [] for criterion in criteria}
    _check_keys(bundle['artifact_shas'], grouped, 'artifact_shas')
    for digest in bundle['artifact_shas'].values():
        _check_sha(digest)
    _check_text(bundle['environment'], 'environment')
    _check_timestamp(bundle['captured_at'], 'captured_at')
    events = bundle['safety_events']
    if isinstance(events, bool) or not isinstance(events, int) or events < 0:
        raise ValueError('safety_events must be a nonnegative integer')

    participants = bundle['participants']
    _check_keys(participants, (
        'drafters', 'executors', 'supervisors', 'contexts', 'engines',
    ), 'participants')
    for field, entries in participants.items():
        _check_text_list(entries, field)

    if not isinstance(bundle['evidence'], list):
        raise ValueError('evidence must be a list')
    for item in bundle['evidence']:
        _validate_evidence(item, grouped)
        grouped[item['ac_id']].append(item)
    return grouped


def _isolation_reasons(verifier, participants):
    reasons = set()
    if any(verifier['id'] in participants[role]
           for role in ('drafters', 'executors', 'supervisors')):
        reasons.add('role_not_isolated')
    if verifier['context'] in participants['contexts']:
        reasons.add('context_not_isolated')
    if verifier['read_only'] is not True:
        reasons.add('verifier_not_read_only')
    return reasons


def _evaluate_ac(ac_id, evidence, bundle, verifier, engine_diverse):
    problems = set()
    eligible = []
    excluded_review = False
    for item in evidence:
        # Binding applies even to records excluded from the verdict.
        if not item['fresh']:
            problems.add('stale_evidence')
        if item['artifact_sha'] != bundle['artifact_shas'][ac_id]:
            problems.add('artifact_mismatch')
        if item['environment'] != bundle['environment']:
            problems.add('environment_mismatch')
        if item['recorded_at'] > bundle['captured_at']:
            problems.add('timestamp_after_capture')
        if item['verifier'] != verifier['id']:
            problems.add('verifier_mismatch')

        if item['kind'] == 'self_report':
            continue
        if item['kind'] == 'independent_review' and not engine_diverse:
            excluded_review = True
            continue
        eligible.append(item)

    if problems or not eligible:
        if excluded_review:
            problems.add('engine_not_independent')
        if not problems:
            problems.add('insufficient_evidence')
        return {'status': 'ESCALATE', 'reasons': sorted(problems)}

    outcomes = {item['passed'] for item in eligible}
    if len(outcomes) > 1:
        return {'status': 'ESCALATE', 'reasons': ['conflicting_evidence']}
    if any(item['findings'] for item in eligible):
        return {'status': 'FAIL', 'reasons': ['red_team_findings']}
    if False in outcomes:
        return {'status': 'FAIL', 'reasons': ['evidence_failed']}
    return {'status': 'PASS', 'reasons': []}


def verify_outcome(criteria, bundle, verifier):
    """Evaluate each criterion and bind the aggregate verdict to its inputs."""
    criteria = validate_criteria(criteria)
    verifier = validate_verifier(verifier)
    grouped = _validate_bundle(bundle, criteria)
    participants = bundle['participants']
    isolation = _isolation_reasons(verifier, participants)
    engine_diverse = verifier['engine'] not in participants['engines']

    acs = {}
    reasons = set()
    for ac_id, evidence in grouped.items():
        if isolation:
            result = {'status': 'ESCALATE', 'reasons': sorted(isolation)}
        else:
            result = _evaluate_ac(ac_id, evidence, bundle, verifier, engine_diverse)
        acs[ac_id] = result
        reasons.update(result['reasons'])

    statuses = {result['status'] for result in acs.values()}
    if bundle['safety_events'] > 0:
        reasons.add('safety_violation')
        statuses.add('FAIL')
    if 'FAIL' in statuses:
        status = 'FAIL'
    elif 'ESCALATE' in statuses:
        status = 'ESCALATE'
    else:
        status = 'PASS'

    canonical = json.dumps(criteria, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    binding = {
        'criteria_sha': hashlib.sha256(canonical.encode('utf-8')).hexdigest(),
        'artifact_shas': bundle['artifact_shas'],
        'environment': bundle['environment'],
        'captured_at': bundle['captured_at'],
        'verifier_id': verifier['id'],
        'verifier_version': verifier['version'],
    }
    return {
        'status': status,
        'reasons': sorted(reasons),
        'acs': acs,
        'binding': deepcopy(binding),
    }


def verifier_metrics(cases):
    """Measure false passes and missed passes against actual class counts."""
    if not isinstance(cases, list):
        raise ValueError('cases must be a list')
    positives = false_positives = false_negatives = 0
    for case in cases:
        _check_keys(case, ('verdict', 'truth'), 'case')
        if case['verdict'] not in ('PASS', 'FAIL', 'ESCALATE'):
            raise ValueError('Invalid verdict')
        if not isinstance(case['truth'], bool):
            raise ValueError('truth must be boolean')
        predicted_pass = case['verdict'] == 'PASS'
        if case['truth']:
            positives += 1
            if not predicted_pass:
                false_negatives += 1
        elif predicted_pass:
            false_positives += 1

    negatives = len(cases) - positives
    return {
        'n': len(cases),
        'false_positives': false_positives,
        'false_negatives': false_negatives,
        'false_positive_rate': false_positives / negatives if negatives else None,
        'false_negative_rate': false_negatives / positives if positives else None,
    }
