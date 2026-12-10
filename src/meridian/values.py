"""Wire types common to the print bench and teaching counter."""
import hashlib
import json
import re
from fractions import Fraction


class Refusal(ValueError):
    def __init__(self, reason, context=''):
        super().__init__(context or reason)
        self.reason = reason


def object_keys(value, required, extra=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or not value.keys() <= set(required) | set(extra):
        raise Refusal('invalid-fields', ', '.join(required))


def tag(value, field='id'):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,55}', value):
        raise Refusal('invalid-id', field)
    return value


def integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise Refusal('integer-out-of-range', field)
    return value


def ratio(value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r'-?\d{1,13}(?:/[1-9]\d{0,12})?', value):
        raise Refusal('invalid-fraction')
    return Fraction(value)


def text(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(text(value).encode('ascii')).hexdigest()


def same_record(old, new, reason):
    if old != new:
        raise Refusal(reason)
