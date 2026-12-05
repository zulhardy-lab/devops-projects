"""Compare a learner's typed answer with a question's accepted answers (spec §8.1).

Pure text processing: what a learner types is never executed, only compared.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Sequence

MAX_ANSWER_LEN = 200

# C0 and C1 control characters except tab, which normalize() turns into a space, and the invisible zero-width
# characters (U+200B-U+200D, U+2060, U+FEFF) that copying from chat apps and web pages can add.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f​-‍⁠﻿]")
# Phones and word processors replace straight quotes with typographic ones; a pasted line break
# separates words, so it becomes a space instead of being dropped with the other control characters.
_QUOTE_MAP = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "\r": " ", "\n": " "})
_WHITESPACE = re.compile(r"\s+")
# A prompt or `sudo` followed by a space or the end: "$", "sudo" and "$ sudo" alone normalise to empty.
# A `sudo` followed by one of its own options ("sudo -l", "sudo -u x cmd") is the command itself and stays.
_LEADING_PROMPT_AND_SUDO = re.compile(r"^(?:[$#](?: |$))?(?:sudo(?: (?!-)|$))*")


class AnswerTooLong(ValueError):
    pass


@dataclass(frozen=True)
class AnswerSpec:
    id: int | None
    kind: Literal["exact", "regex"]
    value: str
    display: str


@dataclass(frozen=True)
class Alias:
    pattern: str
    replacement: str

    @property
    def compiled(self) -> re.Pattern[str]:
        return _compile(self.pattern)


@dataclass(frozen=True)
class MatchResult:
    normalized: str
    matched: AnswerSpec | None


@lru_cache(maxsize=1024)
def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def clean(raw: str) -> str:
    text = _CONTROL_CHARS.sub("", raw.translate(_QUOTE_MAP))
    if len(text) > MAX_ANSWER_LEN:
        raise AnswerTooLong(f"answer is longer than {MAX_ANSWER_LEN} characters")
    return text


def normalize(raw: str) -> str:
    text = _WHITESPACE.sub(" ", clean(raw)).strip().lower()
    text = _LEADING_PROMPT_AND_SUDO.sub("", text, count=1)
    return text.rstrip("; ")


def apply_aliases(text: str, aliases: Sequence[Alias]) -> str:
    for alias in aliases:
        found = alias.compiled.fullmatch(text)
        if found:
            text = found.expand(alias.replacement)
    return text


def match(raw: str, answers: Sequence[AnswerSpec], aliases: Sequence[Alias]) -> MatchResult:
    normalized = apply_aliases(normalize(raw), aliases)
    # An empty answer is not a guess; it must never match a permissive regex.
    if not normalized:
        return MatchResult(normalized=normalized, matched=None)

    for answer in answers:
        if answer.kind == "exact" and apply_aliases(normalize(answer.value), aliases) == normalized:
            return MatchResult(normalized=normalized, matched=answer)
    for answer in answers:
        if answer.kind == "regex" and _compile(answer.value).fullmatch(normalized):
            return MatchResult(normalized=normalized, matched=answer)
    return MatchResult(normalized=normalized, matched=None)
