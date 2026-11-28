"""Reading a JavaScript object literal from a web page (Miruro's pages carry their data that way:
unquoted keys, and sometimes a variable name where a value was hoisted elsewhere).

Values come back as Python: dict, list, str, int/float, True/False/None. A bare name (a
variable) comes back as Ref("e") so the caller can look it up if it matters. Nothing is
evaluated; anything unexpected raises ValueError.
"""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Ref:
    name: str


_IDENT_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$")
_IDENT = _IDENT_START | set("0123456789")
_NUMBER = set("0123456789+-.eE")
_MAX_DEPTH = 64


def parse_at(text: str, start: int) -> tuple[object, int]:
    """Parse the value that begins at text[start] ('{' or '['); returns (value, end index)."""
    return _Parser(text).value(start, 0)


class _Parser:
    def __init__(self, text: str) -> None:
        self.s = text
        self.n = len(text)

    def _ws(self, i: int) -> int:
        while i < self.n and self.s[i] in " \t\r\n":
            i += 1
        return i

    def value(self, i: int, depth: int) -> tuple[object, int]:
        if depth > _MAX_DEPTH:
            raise ValueError("too deeply nested")
        i = self._ws(i)
        if i >= self.n:
            raise ValueError("unexpected end")
        c = self.s[i]
        if c == "{":
            return self._object(i + 1, depth)
        if c == "[":
            return self._array(i + 1, depth)
        if c in "\"'":
            return self._string(i)
        if c in "0123456789-+.":
            j = i
            while j < self.n and self.s[j] in _NUMBER:
                j += 1
            raw = self.s[i:j]
            try:
                return (int(raw) if raw.lstrip("-+").isdigit() else float(raw)), j
            except ValueError as exc:
                raise ValueError(f"bad number {raw!r}") from exc
        if c in _IDENT_START:
            j = i
            while j < self.n and self.s[j] in _IDENT:
                j += 1
            word = self.s[i:j]
            if word in ("true", "false", "null", "undefined", "void"):
                if word == "void":                       # `void 0` = undefined
                    k = self._ws(j)
                    while k < self.n and self.s[k] in "0123456789":
                        k += 1
                    return None, k
                return {"true": True, "false": False}.get(word), j
            return Ref(word), j
        raise ValueError(f"unexpected {c!r} at {i}")

    def _string(self, i: int) -> tuple[str, int]:
        quote = self.s[i]
        j = i + 1
        out = []
        while j < self.n:
            c = self.s[j]
            if c == "\\" and j + 1 < self.n:
                out.append(self.s[j:j + 2])
                j += 2
                continue
            if c == quote:
                raw = "".join(out)
                if quote == "'":
                    raw = raw.replace("\\'", "'").replace('"', '\\"')
                try:
                    return json.loads(f'"{raw}"'), j + 1
                except ValueError:
                    return raw.replace("\\/", "/"), j + 1
            out.append(c)
            j += 1
        raise ValueError("unterminated string")

    def _key(self, i: int) -> tuple[str, int]:
        i = self._ws(i)
        c = self.s[i] if i < self.n else ""
        if c in "\"'":
            return self._string(i)
        j = i
        while j < self.n and self.s[j] in _IDENT:
            j += 1
        if j == i:
            raise ValueError(f"expected a key at {i}")
        return self.s[i:j], j

    def _object(self, i: int, depth: int) -> tuple[dict, int]:
        out: dict = {}
        i = self._ws(i)
        if i < self.n and self.s[i] == "}":
            return out, i + 1
        while True:
            key, i = self._key(i)
            i = self._ws(i)
            if i >= self.n or self.s[i] != ":":
                raise ValueError(f"expected ':' at {i}")
            out[key], i = self.value(i + 1, depth + 1)
            i = self._ws(i)
            if i < self.n and self.s[i] == ",":
                i = self._ws(i + 1)
                if i < self.n and self.s[i] == "}":
                    return out, i + 1
                continue
            if i < self.n and self.s[i] == "}":
                return out, i + 1
            raise ValueError(f"expected ',' or '}}' at {i}")

    def _array(self, i: int, depth: int) -> tuple[list, int]:
        out: list = []
        i = self._ws(i)
        if i < self.n and self.s[i] == "]":
            return out, i + 1
        while True:
            v, i = self.value(i, depth + 1)
            out.append(v)
            i = self._ws(i)
            if i < self.n and self.s[i] == ",":
                i = self._ws(i + 1)
                if i < self.n and self.s[i] == "]":
                    return out, i + 1
                continue
            if i < self.n and self.s[i] == "]":
                return out, i + 1
            raise ValueError(f"expected ',' or ']' at {i}")
