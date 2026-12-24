import re


_FIELDS = {'request_id', 'goal', 'criteria', 'grant_id'}


def normalize(data):
    if type(data) is not dict or data.keys() != _FIELDS:
        raise ValueError('invalid fields')
    if any(type(value) is not str for value in data.values()):
        raise ValueError('invalid type')

    request_id = data['request_id']
    grant_id = data['grant_id']
    if not re.fullmatch(r'[a-zA-Z0-9_-]{8,64}', request_id):
        raise ValueError('invalid request identifier')
    if grant_id and not re.fullmatch(r'[a-f0-9]{32}', grant_id):
        raise ValueError('invalid grant identifier')

    goal = data['goal']
    criteria = data['criteria']
    for text, limit in ((goal, 512), (criteria, 3000)):
        if len(text) > limit or any(c != '\n' and not c.isprintable() for c in text):
            raise ValueError('invalid text')
    goal = goal.strip()
    if not goal:
        raise ValueError('empty goal')

    lines = []
    for raw in criteria.split('\n'):
        line = raw.strip()
        if not line:
            continue
        if len(lines) >= 10 or len(line) > 300 or line in lines:
            raise ValueError('invalid criteria')
        lines.append(line)
    return dict(request_id=request_id, goal=goal, criteria='\n'.join(lines),
                grant_id=grant_id)


def replay(previous, current):
    if previous is None or previous['request_id'] != current['request_id']:
        return False
    if previous != current:
        raise ValueError('request conflict')
    return True
