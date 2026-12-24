"""Decide the next Main action from one AC's full-draft digests."""

import re


_DIGEST = re.compile(r'[0-9a-f]{64}')


def _valid_digest(value):
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def decide(history, snapshot, edited, stalls, dirty):
    """Validate a batch and return its action without changing history."""
    if not isinstance(history, list) or not history:
        raise ValueError('history must be a nonempty list')
    if not _valid_digest(snapshot) or not all(map(_valid_digest, history)):
        raise ValueError('expected 64 lowercase hexadecimal characters')
    if type(edited) is not bool or type(dirty) is not bool:
        raise ValueError('edited and dirty must be bool')
    if edited and not dirty:
        raise ValueError('a write requires dirty')
    if not isinstance(stalls, int) or isinstance(stalls, bool) or stalls < 0:
        raise ValueError('stalls must be a nonnegative integer')
    if not edited and snapshot != history[-1]:
        raise ValueError('a read-only batch cannot change the digest')

    if edited and snapshot in history:
        return 'CYCLE'

    # Four unchanged batches span four prior digests and the current one.
    if history[-4:] == [snapshot] * 4:
        if dirty:
            return 'HOLD'
        return 'ESCALATE' if stalls >= 1 else 'REPLAN'
    return 'CONTINUE'
