"""OSAS Alpha 7.1 · drift71.py · 自动纠偏返工"""


def try_rework(s, now, gap=None) -> bool:
    try:
        cfg, check, draft = s['config'], s['check'], s['draft']
        action = check['action']
        ok = (
            s['status'] == 'RUNNING' and s['phase'] in ('REVIEW', 'GATE')
            and cfg['target']['kind'] == 'patch' and cfg['authority'] == 'auto'
            and cfg['autoRework'] is True and check['verdict'] == 'DRIFT'
            and isinstance(cfg['goal'], str) and cfg['goal'].strip()
            and check['goal'] == cfg['goal']
            and isinstance(action, str) and action.strip()
            and isinstance(draft, dict) and draft
            and all(s.get(k) is None for k in ('pending', 'ticket', 'result'))
            and 'rework' not in s and now < s['deadline']
            and cfg['maxCalls'] - s['calls'] >= 6
        )
    except (KeyError, TypeError):
        return False
    if not ok:
        return False

    rework = {'at': now, 'action': action}
    review = {}
    if gap is not None:
        if (s['phase'] != 'GATE' or cfg.get('continuous') is not True
                or cfg.get('treeWrite') is not True):
            return False
        if (type(gap) is not dict or gap.keys() != {'ac', 'path', 'quote'}
                or not all(type(v) is str for v in gap.values())):
            return False
        ac, path, quote = gap['ac'], gap['path'], gap['quote']
        acs, records = cfg.get('acs'), s.get('review')
        if (not isinstance(acs, dict) or ac not in acs
                or not isinstance(records, dict) or records.keys() != acs.keys()
                or not all(isinstance(r, dict) and r.get('verdict') == 'PASS'
                           for r in records.values())):
            return False
        text = draft.get(path)
        if (not isinstance(text, str) or len(quote) > 300
                or not quote.strip() or quote not in text):
            return False
        review = records.copy()
        del review[ac]
        rework['gap'] = gap.copy()

    s.update(rework=rework, phase='PLAN',
             assignment=None, review=review, evidence={}, preview='')
    s.pop('waitingForCheck', None)
    return True
