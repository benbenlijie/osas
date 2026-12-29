"""Project Codex catalog JSON onto direct model fields without retaining metadata."""

import codecs
import json
import re

from channel import check
from modelids812 import add_model


# Model IDs are ASCII and at most 120 characters, including after JSON unescaping.
_STRING_LIMIT = 120 * 6
_STRING = re.compile(r'(?:[^"\\\x00-\x1f]+|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*')
_SPACE = re.compile(r'[ \r\n\t]+')
_ATOM = re.compile(r'[a-z0-9E+.\-]+')
_FIELDS = {"slug", "visibility", "supported_in_api"}


def _tokens(chunks):
    """Yield punctuation or scalar pairs. Validate escapes even in discarded strings."""
    tail = ""
    string = None
    for block in codecs.iterdecode(chunks, "utf-8"):
        text, tail = tail + block, ""
        i = 0
        while i < len(text):
            if string is not None:
                end = _STRING.match(text, i).end()
                if len(string) <= _STRING_LIMIT:
                    string += text[i:min(end, i + _STRING_LIMIT + 1)]
                if end == len(text):
                    break
                if text[end] == "\\" and len(text) - end < 6:
                    tail = text[end:]
                    break
                check(text[end] == '"', "invalid catalog string")
                yield "string", json.loads('"' + string + '"') if len(string) <= _STRING_LIMIT else ""
                string = None
                i = end + 1
            elif text[i] == '"':
                string = ""
                i += 1
            elif text[i] in "{}[],:":
                yield text[i], None
                i += 1
            elif text[i] in " \r\n\t":
                i = _SPACE.match(text, i).end()
            else:
                atom = _ATOM.match(text, i)
                check(atom and atom.end() - i <= 1024, "invalid catalog scalar")
                i = atom.end()
                if i == len(text):
                    tail = atom[0]
                    break
                yield "atom", json.loads(atom[0])
    # A catalog is a complete root object, so no scalar can end at EOF.
    check(string is None and not tail, "truncated catalog")


def codex_models(chunks):
    """Consume and validate the whole document, retaining only bounded candidate IDs."""
    tokens = _tokens(chunks)
    models = {}
    found = False

    def take():
        token = next(tokens, None)
        check(token is not None, "truncated catalog")
        return token

    def value(token, scope=None):
        nonlocal found
        kind, data = token
        if kind in ("string", "atom"):
            return data
        check(kind in ("{", "["), "invalid catalog value")
        obj = kind == "{"
        close = "}" if obj else "]"
        fields = {}
        item = take()
        if item[0] == close:
            return
        while True:
            if obj:
                key = item[1]
                check(item[0] == "string" and take()[0] == ":", "invalid catalog key")
                child = take()
                if scope == "root" and key == "models":
                    check(not found and child[0] == "[", "invalid models array")
                    found = True
                    value(child, "models")
                elif scope == "model" and key in _FIELDS:
                    check(key not in fields, "duplicate model field")
                    fields[key] = value(child)
                else:
                    value(child)
            else:
                value(item, "model" if scope == "models" else None)
            separator = take()[0]
            if separator == close:
                break
            check(separator == ",", "invalid catalog separator")
            item = take()
        if (scope == "model" and fields.get("visibility") == "list"
                and fields.get("supported_in_api") is not False):
            add_model(models, "codex", fields.get("slug"))

    root = take()
    check(root[0] == "{", "invalid catalog root")
    value(root, "root")
    check(found and next(tokens, None) is None, "invalid catalog")
    return list(models)
