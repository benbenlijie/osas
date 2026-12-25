"""Validate goal contracts, independent reviews, and supervision decisions."""

import hashlib
import json
import math
import re
from copy import deepcopy


DECIDABILITY_KINDS = ('executable_oracle', 'environment_probe', 'independent_rubric')
REVIEW_DIMENSIONS = ('coverage', 'measurability', 'ambiguity', 'contradiction', 'gaming', 'scope')
VERDICTS = ('APPROVE', 'REVISE', 'REJECT')


def _check_keys(value, keys, name):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f'Invalid fields for {name}')


def _check_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be a nonempty string')


def _check_text_list(value, name):
    if not isinstance(value, list):
        raise ValueError(f'{name} must be a list')
    for item in value:
        _check_text(item, name)


def validate_criteria(criteria):
    """Validate ordered acceptance criteria and return an independent copy."""
    if not isinstance(criteria, list) or not criteria:
        raise ValueError('criteria must be a nonempty list')
    fields = ('id', 'text', 'decidability', 'oracle', 'evidence_source')
    seen = set()
    for criterion in criteria:
        _check_keys(criterion, fields, 'criterion')
        for field in fields:
            _check_text(criterion[field], field)
        if criterion['decidability'] not in DECIDABILITY_KINDS:
            raise ValueError('Invalid decidability kind')
        if criterion['id'] in seen:
            raise ValueError('Duplicate criterion id')
        seen.add(criterion['id'])
    return deepcopy(criteria)


def validate_review(review):
    """Check review independence, evidence, and verdict consistency."""
    identity_fields = ('reviewer', 'drafter', 'executor', 'model')
    _check_keys(review, identity_fields + (
        'verdict', 'dimensions', 'counterexample', 'patches', 'contract_sha',
    ), 'review')
    for field in identity_fields:
        _check_text(review[field], field)
    if review['reviewer'] in (review['drafter'], review['executor']):
        raise ValueError('Reviewer must be independent')

    verdict = review['verdict']
    if verdict not in VERDICTS:
        raise ValueError('Invalid verdict')
    dimensions = review['dimensions']
    _check_keys(dimensions, REVIEW_DIMENSIONS, 'dimensions')
    has_failure = False
    for name in REVIEW_DIMENSIONS:
        dimension = dimensions[name]
        _check_keys(dimension, ('status', 'note'), name)
        _check_text(dimension['note'], 'note')
        if dimension['status'] not in ('pass', 'fail'):
            raise ValueError(f'Invalid status for {name}')
        if dimension['status'] == 'fail':
            has_failure = True

    example = review['counterexample']
    _check_keys(example, ('scenario', 'fix'), 'counterexample')
    for field in ('scenario', 'fix'):
        _check_text(example[field], field)
    _check_text_list(review['patches'], 'patches')
    digest = review['contract_sha']
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('Invalid contract_sha')

    if verdict == 'APPROVE' and has_failure:
        raise ValueError('APPROVE requires all dimensions to pass')
    if verdict in ('REVISE', 'REJECT') and not has_failure:
        raise ValueError('REVISE and REJECT require a failed dimension')
    if verdict == 'REVISE' and not review['patches']:
        raise ValueError('REVISE requires at least one patch')
    return deepcopy(review)


def contract_sha(contract):
    """Hash canonical UTF-8 JSON while preserving criterion order."""
    _check_keys(contract, ('goal', 'criteria'), 'contract')
    _check_text(contract['goal'], 'goal')
    validated = {'goal': contract['goal'], 'criteria': validate_criteria(contract['criteria'])}
    canonical = json.dumps(validated, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def authorize_contract_change(old, new, approval):
    """Require explicit owner approval bound to both hashes for any change."""
    old_sha = contract_sha(old)
    new_sha = contract_sha(new)
    changed = old_sha != new_sha
    if changed:
        _check_keys(approval, ('actor', 'role', 'old_sha', 'new_sha', 'approved'), 'approval')
        _check_text(approval['actor'], 'actor')
        if approval['role'] != 'owner' or approval['approved'] is not True:
            raise ValueError('Explicit owner approval required')
        if approval['old_sha'] != old_sha or approval['new_sha'] != new_sha:
            raise ValueError('Approval does not match the contract change')
    return {'changed': changed, 'authorized': True, 'old_sha': old_sha, 'new_sha': new_sha}


def detect_drift(signals, criteria):
    """Report drift reasons from validated, observable signals."""
    validate_criteria(criteria)
    _check_keys(signals, (
        'out_of_scope_changes', 'unmapped_ac_ids', 'changed_acceptance',
        'empty_rounds', 'budget_used_ratio',
    ), 'signals')
    for field in ('out_of_scope_changes', 'unmapped_ac_ids'):
        _check_text_list(signals[field], field)
    if not isinstance(signals['changed_acceptance'], bool):
        raise ValueError('changed_acceptance must be boolean')
    rounds = signals['empty_rounds']
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 0:
        raise ValueError('empty_rounds must be a nonnegative integer')
    ratio = signals['budget_used_ratio']
    if (isinstance(ratio, bool) or not isinstance(ratio, (int, float))
            or not 0 <= ratio <= 1 or not math.isfinite(ratio)):
        raise ValueError('budget_used_ratio must be a finite number between 0 and 1')

    reasons = []
    if signals['changed_acceptance']:
        reasons.append('acceptance_changed')
    if ratio >= 0.9:
        reasons.append('budget_pressure')
    if rounds >= 4:
        reasons.append('loop_stall')
    if signals['out_of_scope_changes']:
        reasons.append('out_of_scope')
    if signals['unmapped_ac_ids']:
        reasons.append('unmapped_work')
    return {'drift': bool(reasons), 'reasons': sorted(reasons)}


def resolve_disagreement(opinions, supplement_used=False):
    """Allow one supplement for conflicting known opinions before escalation."""
    if not isinstance(supplement_used, bool):
        raise ValueError('supplement_used must be boolean')
    roles = {'supervisor', 'reviewer', 'verifier'}
    if (not isinstance(opinions, dict) or not set(opinions) <= roles
            or 'supervisor' not in opinions or len(opinions) < 2):
        raise ValueError('Expected supervisor and at least one reviewer or verifier')
    for opinion in opinions.values():
        if opinion not in ('pass', 'fail', 'unknown'):
            raise ValueError('Invalid opinion')

    values = set(opinions.values())
    if 'unknown' in values:
        decision = 'escalate'
    elif len(values) == 1:
        decision = opinions['supervisor']
    elif supplement_used:
        decision = 'escalate'
    else:
        decision = 'supplement'
    return {'decision': decision, 'escalate': decision == 'escalate'}
