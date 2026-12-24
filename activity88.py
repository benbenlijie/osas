"""Classify elapsed seconds without double-counting overlapping activity."""

from math import isfinite


def _validate_span(start, end):
    for value in (start, end):
        if type(value) not in (int, float) or (type(value) is float and not isfinite(value)):
            raise ValueError('expected finite seconds')
    if start > end:
        raise ValueError('reversed time span')


def measure(created, now, requests, tests, waits):
    """Assign each time segment to its highest-priority active category."""
    _validate_span(created, now)
    events = []
    for category, intervals in enumerate((requests, tests, waits)):
        if not isinstance(intervals, list):
            raise ValueError('expected a list of intervals')
        for interval in intervals:
            if not isinstance(interval, list) or len(interval) != 2:
                raise ValueError('expected [start, end]')
            start, end = interval
            _validate_span(start, end)
            start, end = max(created, start), min(now, end)
            if start < end:
                events.append((start, category, 1))
                events.append((end, category, -1))

    active = [0, 0, 0]
    seconds = [0, 0, 0, 0]
    previous = created
    for time, category, delta in sorted(events):
        # Counts preserve coverage when nested intervals end.
        winner = next((i for i, count in enumerate(active) if count), 3)
        seconds[winner] += time - previous
        active[category] += delta
        previous = time
    seconds[3] += now - previous
    return {
        'wallSeconds': now - created,
        'requestSeconds': seconds[0],
        'testSeconds': seconds[1],
        'waitSeconds': seconds[2],
        'otherSeconds': seconds[3],
    }
