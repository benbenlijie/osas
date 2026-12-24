"""只读核验已抽取的对话轮次。"""


def tail(rows):
    """核验完整历史，返回末轮标识和开始轮数。"""
    if not isinstance(rows, list) or not rows:
        raise ValueError('expected a non-empty list')

    seen = set()
    active = None
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {'kind', 'id'}:
            raise ValueError('invalid row')
        kind, turn_id = row['kind'], row['id']
        if not isinstance(kind, str) or kind not in ('start', 'done', 'abort'):
            raise ValueError('invalid kind')
        if not isinstance(turn_id, str) or not turn_id.strip():
            raise ValueError('invalid id')

        if kind == 'start':
            if active is not None or turn_id in seen:
                raise ValueError('overlapping or reused turn')
            seen.add(turn_id)
            active = turn_id
        else:
            if active != turn_id:
                raise ValueError('unmatched turn end')
            active = None

    if kind != 'done':
        raise ValueError('last turn must be done')
    return turn_id, len(seen)
