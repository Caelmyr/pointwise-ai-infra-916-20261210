"""Adoptable variance statements and the two teaching tolerances."""
from dataclasses import dataclass
from fractions import Fraction

from meridian.values import Refusal, object_keys, ratio, tag


@dataclass(frozen=True)
class Variance:
    early: Fraction
    late: Fraction
    cross: Fraction

    @classmethod
    def from_review(cls, raw):
        object_keys(raw, ('early', 'late', 'cross'))
        matrix = cls(*(ratio(raw[key]) for key in ('early', 'late', 'cross')))
        return matrix.validate()

    def validate(self):
        if self.early < 0 or self.late < 0 or self.cross ** 2 > self.early * self.late:
            raise Refusal('inconsistent-variance-statement')
        return self

    @property
    def separation(self):
        return self.early + self.late - 2 * self.cross

    def document(self):
        return {'early': str(self.early), 'late': str(self.late), 'cross': str(self.cross), 'separation': str(self.separation)}


@dataclass(frozen=True)
class Limits:
    ordinate: Fraction
    separation: Fraction

    @classmethod
    def parse(cls, raw):
        object_keys(raw, ('ordinate', 'separation'))
        first, second = ratio(raw['ordinate']), ratio(raw['separation'])
        if min(first, second) < 0:
            raise Refusal('negative-tolerance')
        return cls(first, second)

    def document(self):
        return {'ordinate': str(self.ordinate), 'separation': str(self.separation)}

    def permits(self, variance):
        return {
            'register': max(variance.early, variance.late) <= self.ordinate,
            'overlay': variance.separation <= self.separation,
        }


@dataclass(frozen=True)
class Attestation:
    stamp: str
    folio: str
    run: str
    digest: str
    reviewer: str
    variance: Variance

    @classmethod
    def parse(cls, raw):
        object_keys(raw, ('stamp', 'folio', 'run', 'digest', 'reviewer', 'matrix'))
        digest = raw['digest']
        if not isinstance(digest, str) or len(digest) != 64 or set(digest) - set('0123456789abcdef'):
            raise Refusal('invalid-evidence-digest')
        return cls(tag(raw['stamp']), tag(raw['folio']), tag(raw['run']), digest, tag(raw['reviewer']), Variance.from_review(raw['matrix']))

    def document(self):
        return {'stamp': self.stamp, 'folio': self.folio, 'run': self.run, 'digest': self.digest,
                'reviewer': self.reviewer, 'matrix': self.variance.document()}
