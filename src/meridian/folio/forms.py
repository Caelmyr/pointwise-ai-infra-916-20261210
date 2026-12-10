"""Folio registration and records reported by the calibration groups."""
from dataclasses import dataclass
from fractions import Fraction

from meridian.values import Refusal, fingerprint, integer, object_keys, ratio, tag


LINES = ('early', 'late')
MAX_SLOTS = 8192


@dataclass(frozen=True)
class Header:
    folio: str
    run: str
    shards: tuple
    early: Fraction
    late: Fraction

    @classmethod
    def parse(cls, data):
        object_keys(data, ('folio', 'run', 'shards', 'early', 'late'))
        slots = data['shards']
        if not isinstance(slots, list) or not 1 <= len(slots) <= 2048:
            raise Refusal('invalid-shard-register')
        names = tuple(sorted(tag(slot, 'shard') for slot in slots))
        if len(names) != len(set(names)):
            raise Refusal('duplicate-shard-register')
        early, late = ratio(data['early']), ratio(data['late'])
        if not 0 <= early < late <= 500:
            raise Refusal('invalid-nominal-lines')
        return cls(tag(data['folio']), tag(data['run']), names, early, late)

    def document(self):
        return {'folio': self.folio, 'run': self.run, 'shards': list(self.shards), 'early': str(self.early), 'late': str(self.late)}


@dataclass(frozen=True)
class Witness:
    record: str
    line: str
    source: str
    sigma: Fraction
    sense: Fraction

    @classmethod
    def parse(cls, data):
        object_keys(data, ('record', 'line', 'source', 'sigma', 'sense'))
        sigma, sense = ratio(data['sigma']), ratio(data['sense'])
        line = data['line']
        if line not in LINES or not 0 <= sigma <= 10**6 or abs(sense) > 10**6:
            raise Refusal('invalid-witness')
        return cls(tag(data['record']), line, tag(data['source']), sigma, sense)

    def document(self):
        return {'record': self.record, 'line': self.line, 'source': self.source, 'sigma': str(self.sigma), 'sense': str(self.sense)}


@dataclass(frozen=True)
class Shard:
    folio: str
    run: str
    name: str
    slots: tuple

    @classmethod
    def parse(cls, data):
        object_keys(data, ('folio', 'run', 'shard', 'slots'))
        slots = data['slots']
        if not isinstance(slots, list) or len(slots) > MAX_SLOTS:
            raise Refusal('invalid-slot-count')
        active = tuple(Witness.parse(entry) for entry in slots if entry is not None)
        return cls(tag(data['folio']), tag(data['run']), tag(data['shard']), active)

    def document(self):
        return sorted((row.document() for row in self.slots), key=fingerprint)


def brief_limit(data):
    return integer(data, 1, 1000, 'limit')
