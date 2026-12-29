import os
import re
import unittest

_MODULE = r'[A-Za-z_][A-Za-z0-9_]*\.py'
_NESTED = r'(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}' + _MODULE
_WORK = os.environ.get('OSAS_WORK', '/work')
_TYPES = (AssertionError, TypeError, ValueError, IndexError, KeyError,
          NameError, AttributeError, ZeroDivisionError, ImportError, SyntaxError)
_KINDS = {t.__name__ for t in _TYPES} | {'Other'}


class TraceResult(unittest.TestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = []

    def _record(self, err):
        if err is None or len(self.rows) >= 4:
            return
        cls, _, tb = err
        row = None
        while tb is not None:
            path = tb.tb_frame.f_code.co_filename
            line = tb.tb_lineno
            if (type(line) is int and line > 0 and
                    re.fullmatch(re.escape(_WORK) + '/' + _MODULE, path)):
                row = dict(path=path[len(_WORK) + 1:], line=line)
            tb = tb.tb_next
        if row is not None:
            row['kind'] = next((t.__name__ for t in _TYPES if cls is t), 'Other')
            self.rows.append(row)

    def addFailure(self, test, err):
        self._record(err)
        super().addFailure(test, err)

    def addError(self, test, err):
        self._record(err)
        super().addError(test, err)

    def addSubTest(self, test, subtest, err):
        self._record(err)
        super().addSubTest(test, subtest, err)


def validate(rows, files, *, nested=False):
    if type(rows) is not list or not 1 <= len(rows) <= 4:
        raise ValueError
    for row in rows:
        if type(row) is not dict or row.keys() != {'path', 'line', 'kind'}:
            raise ValueError
        p, n, k = row['path'], row['line'], row['kind']
        if not (type(p) is str and re.fullmatch(_NESTED if nested else _MODULE, p) and p in files
                and type(n) is int and 1 <= n <= len(files[p].splitlines())
                and type(k) is str and k in _KINDS):
            raise ValueError
