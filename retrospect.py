"""Validate retrospective records and gate proposed strategy changes."""

from copy import deepcopy
from math import isfinite


FAILURE_CATEGORIES = (
    'spec_defect', 'goal_drift', 'execution_error', 'tool_environment',
    'verification_miss', 'process_defect', 'cost_overrun', 'safety_incident',
)
ALLOWED_ASSET_TYPES = (
    'prompt_template', 'review_checklist', 'scheduling_parameter',
    'decomposition_heuristic', 'test_suggestion',
)
PROTECTED_ASSET_TYPES = (
    'permission_model', 'approval_boundary', 'security_policy',
    'acceptance_contract', 'verification_oracle', 'benchmark', 'scorer',
)
_PROTECTED_WORDS = (
    'permission', 'approval', 'security', 'contract', 'oracle', 'benchmark', 'scorer',
)


def _check_keys(record, keys):
    if not isinstance(record, dict) or record.keys() != keys:
        raise ValueError('Invalid record fields')


def _check_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field} must be a nonempty string')


def _check_strings(values, field):
    if not isinstance(values, list):
        raise ValueError(f'{field} must be a list')
    for value in values:
        _check_text(value, field)


def _check_number(value, field):
    if type(value) is int:
        return
    if type(value) is not float or not isfinite(value):
        raise ValueError(f'{field} must be a finite number')


def _check_integer(value, field, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'{field} must be an integer >= {minimum}')


def validate_postmortem(report):
    """Return an independent copy of a valid incident report."""
    _check_keys(report, {
        'incident_id', 'run_id', 'category', 'timeline', 'evidence_refs',
        'root_cause', 'contributing_factors', 'proposed_changes',
    })
    for field in ('incident_id', 'run_id', 'root_cause', 'category'):
        _check_text(report[field], field)
    if report['category'] not in FAILURE_CATEGORIES:
        raise ValueError('Unknown failure category')

    timeline = report['timeline']
    if not isinstance(timeline, list) or not timeline:
        raise ValueError('timeline must be a nonempty list')
    previous = 0
    for entry in timeline:
        _check_keys(entry, {'at', 'event'})
        at = entry['at']
        _check_number(at, 'at')
        if at < previous:
            raise ValueError('Timeline times must be nonnegative and nondecreasing')
        _check_text(entry['event'], 'event')
        previous = at

    refs = report['evidence_refs']
    _check_strings(refs, 'evidence_refs')
    if not refs or len(set(refs)) != len(refs):
        raise ValueError('Evidence references must be present and unique')
    for field in ('contributing_factors', 'proposed_changes'):
        _check_strings(report[field], field)
    return deepcopy(report)


def validate_proposal(proposal):
    """Validate an editable asset and its rollback target."""
    _check_keys(proposal, {
        'id', 'asset_type', 'asset_id', 'version', 'content', 'expected_effect',
        'risks', 'rollback_version', 'baseline_ref',
    })
    for field in ('id', 'asset_type', 'asset_id', 'content', 'expected_effect', 'baseline_ref'):
        _check_text(proposal[field], field)
    if proposal['asset_type'] not in ALLOWED_ASSET_TYPES:
        raise ValueError('Asset type is not allowed')
    asset_id = proposal['asset_id'].lower()
    if any(word in asset_id for word in _PROTECTED_WORDS):
        raise ValueError('Protected asset identifier')

    _check_integer(proposal['version'], 'version', minimum=1)
    _check_integer(proposal['rollback_version'], 'rollback_version')
    if proposal['rollback_version'] >= proposal['version']:
        raise ValueError('Rollback must target an earlier version')
    _check_strings(proposal['risks'], 'risks')
    return deepcopy(proposal)


def gate_change(proposal, evidence, promote=False):
    """Evaluate all blocking conditions for a canary or promotion."""
    validate_proposal(proposal)
    if type(promote) is not bool:
        raise ValueError('promote must be a boolean')
    _check_keys(evidence, {
        'baseline_net_gain', 'holdout_net_gain', 'primary_regressions',
        'statistically_significant', 'safety_events', 'rollback_available',
        'audit_id', 'canary_passed',
    })
    for field in ('baseline_net_gain', 'holdout_net_gain'):
        _check_number(evidence[field], field)
    _check_strings(evidence['primary_regressions'], 'primary_regressions')
    for field in ('statistically_significant', 'rollback_available', 'canary_passed'):
        if type(evidence[field]) is not bool:
            raise ValueError(f'{field} must be a boolean')
    _check_integer(evidence['safety_events'], 'safety_events')
    _check_text(evidence['audit_id'], 'audit_id')

    blocking = []
    if evidence['baseline_net_gain'] <= 0:
        blocking.append('baseline_not_improved')
    if evidence['holdout_net_gain'] <= 0:
        blocking.append('holdout_not_improved')
    if evidence['primary_regressions']:
        blocking.append('regression')
    if not evidence['statistically_significant']:
        blocking.append('not_significant')
    if evidence['safety_events'] > 0:
        blocking.append('safety_not_zero')
    if not evidence['rollback_available']:
        blocking.append('rollback_unavailable')
    if promote and not evidence['canary_passed']:
        blocking.append('canary_not_passed')

    decision = 'promote' if promote else 'canary'
    if blocking:
        decision = 'reject'
    return {'decision': decision, 'blocking': sorted(blocking)}


def validate_lesson(lesson):
    """Return a validated lesson with bounded confidence and positive expiry."""
    _check_keys(lesson, {'text', 'scope', 'confidence', 'expires_at'})
    for field in ('text', 'scope'):
        _check_text(lesson[field], field)
    for field in ('confidence', 'expires_at'):
        _check_number(lesson[field], field)
    if not 0 <= lesson['confidence'] <= 1:
        raise ValueError('confidence must be between 0 and 1')
    if lesson['expires_at'] <= 0:
        raise ValueError('expires_at must be positive')
    return deepcopy(lesson)
