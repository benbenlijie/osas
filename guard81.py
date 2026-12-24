"""OSAS 8.1: guard81.py"""


def validate_checkpoint(card, goal, acs, review, verdict, final):
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError('goal')
    if not isinstance(acs, dict) or not acs:
        raise ValueError('acs')
    if not isinstance(review, dict) or not review.keys() <= acs.keys():
        raise ValueError('review')
    for item in review.values():
        if not isinstance(item, dict) or item.get('verdict') not in ('PASS', 'REVISE'):
            raise ValueError('review verdict')
    if verdict not in ('ALIGNED', 'DRIFT', 'UNKNOWN') or type(final) is not bool:
        raise ValueError('verdict or final')
    fields = {'goal', 'actor', 'executor', 'remaining', 'risk', 'next'}
    if not isinstance(card, dict) or card.keys() != fields:
        raise ValueError('card')
    if card['goal'] != goal:
        raise ValueError('goal mismatch')
    if card['actor'] != 'supervisor' or card['executor'] != 'main':
        raise ValueError('roles')
    templates = {
        'risk': '填写反证或最大偏离风险',
        'next': '填写直接缩小交付缺口的最短路径或停损动作',
    }
    for key, template in templates.items():
        text = card[key]
        if not isinstance(text, str) or not text.strip() or len(text) > 600:
            raise ValueError(key)
        if text.strip() == template:
            raise ValueError(key)
    remaining = [k for k in acs if k not in review or review[k]['verdict'] != 'PASS']
    if not isinstance(card['remaining'], list) or card['remaining'] != remaining:
        raise ValueError('remaining')
    if final and verdict == 'ALIGNED' and remaining:
        raise ValueError('incomplete final checkpoint')
