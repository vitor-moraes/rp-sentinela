"""Mask CPF numbers of private individuals before text reaches storage or an LLM.

The gazette usually publishes CPFs already partially hidden, in many shapes
(``259.***.***-78``, ``***.532.188-**``, ``xxx.641.218-xx``, ``326******44``).
The visible digits still narrow a person down, so those are masked too.
Full CPFs are masked only when their check digits are valid, so process and
protocol numbers of the same length are left alone. CNPJs (company IDs) are
public information and are never touched.
"""

from __future__ import annotations

import re

CPF_MASK = "[CPF]"

_D = r"[\d*xX]"  # a digit, or a character the publisher used to hide one
_GROUP3 = rf"{_D}(?:\s?{_D}){{2}}"  # stray spaces show up inside groups: "** *"
_SEP = r"\s?\.?\s?"
_CPF_SHAPE = re.compile(
    rf"(?<![\w*/.]){_GROUP3}{_SEP}{_GROUP3}{_SEP}{_GROUP3}\s?(?:[-.]\s?)*{_D}{{1,2}}(?![\w*])"
)
# 11 bare digits are only a CPF when the text says so (e.g. "CPF 12345678909").
_BARE_AFTER_LABEL = re.compile(r"(C\.?P\.?F\.?(?:/MF)?\s*(?:n[º°.]*\s*)?:?\s*)(\d{11})\b", re.I)


def is_valid_cpf(digits: str) -> bool:
    if len(digits) != 11 or not digits.isdigit() or digits == digits[0] * 11:
        return False
    for size in (9, 10):
        total = sum(int(d) * w for d, w in zip(digits[:size], range(size + 1, 1, -1)))
        check = (total * 10) % 11 % 10
        if check != int(digits[size]):
            return False
    return True


def _replace_shape(match: re.Match[str]) -> str:
    token = match.group()
    digits = re.sub(r"\D", "", token)
    hidden = re.sub(r"[^*xX]", "", token)
    if hidden and digits:
        return CPF_MASK  # partially hidden CPF
    if not hidden and "." in token and is_valid_cpf(digits):
        return CPF_MASK  # full, punctuated CPF
    return token


def mask_cpf(text: str) -> str:
    text = _CPF_SHAPE.sub(_replace_shape, text)
    return _BARE_AFTER_LABEL.sub(
        lambda m: m.group(1) + CPF_MASK if is_valid_cpf(m.group(2)) else m.group(), text
    )
