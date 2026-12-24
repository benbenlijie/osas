"""OSAS 8.5: runway85.py"""


DAY_MINUTES = 1440
LONG_CALL_LIMIT = 4800


def budget(extended):
    """Return a fresh project budget for the selected mode."""
    if type(extended) is not bool:
        raise ValueError('extended must be bool')
    return {
        'minutes': DAY_MINUTES if extended else 480,
        'maxCalls': DAY_MINUTES if extended else 80,
        'interval': 15,
        'callCeiling': LONG_CALL_LIMIT if extended else 80,
    }


def needed(n, paced, due):
    """Return the requests required from PLAN for n items."""
    if type(n) is not int or not 1 <= n <= 10:
        raise ValueError('n must be an integer from 1 to 10')
    if type(paced) is not bool or type(due) is not bool:
        raise ValueError('paced and due must be bool')
    return 6 * n + 1 + int(due) + (n - 1 if paced else 0)


def capacity(left, n, paced, due):
    """Return the largest affordable item count, capped at n."""
    if type(left) is not int or not 0 <= left <= LONG_CALL_LIMIT:
        raise ValueError(f'left must be an integer from 0 to {LONG_CALL_LIMIT}')
    if needed(n, paced, due) <= left:
        return n
    for k in range(n - 1, 0, -1):
        if needed(k, paced, due) <= left:
            return k
    return 0
