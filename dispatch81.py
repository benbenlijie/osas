"""OSAS 8.1: dispatch81.py"""
import re


def validate_dispatch(order, step, closed, evidence, failed):
    fields = {'ac', 'issue', 'actor', 'method', 'basis', 'impact'}
    if type(order) is not dict or order.keys() != fields:
        raise ValueError('invalid order fields')
    for key in fields - {'basis'}:
        if type(order[key]) is not str:
            raise ValueError(key)
    issue = order['issue']
    if order['ac'] != step['ac'] or issue != step['issue']:
        raise ValueError('step mismatch')
    if order['actor'] != 'main':
        raise ValueError('invalid actor')
    method = order['method']
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,47}', method):
        raise ValueError('invalid method')
    if failed.count(method) >= 2:
        raise ValueError('change method')
    basis = order['basis']
    if type(basis) is not list or not basis:
        raise ValueError('invalid basis')
    if any(type(item) is not str or item not in evidence for item in basis):
        raise ValueError('unverified evidence')
    ids = set(basis)
    if len(ids) != len(basis):
        raise ValueError('duplicate evidence')
    if issue in closed and ids.issubset(closed[issue]):
        raise ValueError('no new evidence')
    impact = order['impact']
    if not impact.strip() or len(impact) > 500:
        raise ValueError('invalid impact')
    return None
