def reserve(uses, now, until, minutes, max_calls):
    if any(type(value) is not int for value in (uses, now, until, minutes, max_calls)):
        raise ValueError('Expected integers')
    if not 1 <= uses <= 10:
        raise ValueError('Invalid remaining uses')
    if not 0 <= now < until:
        raise ValueError('Invalid authorization window')
    if not 1 <= minutes <= 1440:
        raise ValueError('Invalid project duration')
    if not 5 <= max_calls <= 4800:
        raise ValueError('Invalid request limit')
    latest_start = until - 60 * minutes
    if now > latest_start:
        raise ValueError('Insufficient authorization time')
    return dict(remaining=uses - 1, latestStart=latest_start, reservedCalls=max_calls)
