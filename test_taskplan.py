import hashlib
import json
import unittest

from taskplan import authorized


def seal(plan):
    return hashlib.sha256(json.dumps(plan, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


class TaskPlan(unittest.TestCase):
    def test_exact_plan(self):
        plan = dict(issued=1.5, expires=5, task={'goal': '修复'}, allowed=False)
        pin = seal(plan)
        self.assertTrue(authorized(plan, pin, 1.5))
        self.assertTrue(authorized(dict(reversed(list(plan.items()))), pin, 4))
        for other in [dict(plan, allowed=True), dict(plan, task={'goal': '扩权'}), dict(plan, extra=1)]:
            self.assertFalse(authorized(other, pin, 2))
        for bad in [pin.upper(), None, '']:
            self.assertFalse(authorized(plan, bad, 2))

    def test_window(self):
        for bad in [0, True, 5, 6, float('nan'), '2', None]:
            plan = dict(issued=1, expires=5)
            self.assertFalse(authorized(plan, seal(plan), bad))
        for plan in [{}, dict(issued=True, expires=5), dict(issued=1, expires=float('inf')),
                     dict(issued=1, expires=5, value=float('nan'))]:
            self.assertFalse(authorized(plan, seal(plan), 2))
