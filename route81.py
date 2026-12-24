"""OSAS 8.1: route81.py"""
import re


def _require(ok):
    if not ok:
        raise ValueError('invalid route')


def _text(x):
    return isinstance(x, str) and bool(x.strip())


def _issue(x):
    return _text(x) and re.fullmatch(r'[a-z][a-z0-9-]{0,47}', x)


def validate_route(goal, acs, route, deferred):
    _require(_text(goal) and isinstance(acs, dict) and acs)
    _require(isinstance(deferred, list) and all(map(_issue, deferred)))
    _require(isinstance(route, dict) and set(route) == {'goal', 'steps'})
    _require(route['goal'] == goal)
    steps = route['steps']
    _require(isinstance(steps, list) and len(steps) == len(acs))
    fields = {'ac', 'criterion', 'actor', 'issue', 'depends',
              'deliverable', 'verify', 'stop'}
    prior = set()
    blocked = set(deferred)
    for (ac, criterion), step in zip(acs.items(), steps):
        _require(_text(ac) and _text(criterion))
        _require(isinstance(step, dict) and set(step) == fields)
        _require(step['ac'] == ac and step['criterion'] == criterion)
        _require(step['actor'] == 'main')
        issue = step['issue']
        _require(_issue(issue) and issue not in blocked)
        deps = step['depends']
        _require(isinstance(deps, list) and all(map(_text, deps)))
        _require(len(set(deps)) == len(deps) and set(deps) <= prior)
        for key in ('deliverable', 'verify', 'stop'):
            _require(_text(step[key]) and len(step[key]) <= 500)
        prior.add(ac)
        blocked.add(issue)
