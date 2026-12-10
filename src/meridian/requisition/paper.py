"""A requisition binds a teaching activity to a folio and variance limits."""
from dataclasses import dataclass

from meridian.budget.contracts import Limits
from meridian.values import Refusal, integer, object_keys, ratio, tag


PRODUCTS = ('register', 'overlay')
FACES = ('face', 'reverse')


@dataclass(frozen=True)
class Job:
    job: str
    folio: str
    run: str
    recipient: str
    axis: int
    reference: str
    limits: Limits
    expires: int

    @classmethod
    def parse(cls, data):
        object_keys(data, ('job', 'folio', 'run', 'recipient', 'axis', 'reference', 'limits', 'expires'))
        axis = integer(data['axis'], -1000, 1000, 'axis')
        reference = ratio(data['reference'])
        if not -500 <= reference <= 500:
            raise Refusal('invalid-reference')
        return cls(tag(data['job']), tag(data['folio']), tag(data['run']), tag(data['recipient']), axis,
                   str(reference), Limits.parse(data['limits']), integer(data['expires'], 1, 10**9, 'expires'))

    def document(self):
        return {'job': self.job, 'folio': self.folio, 'run': self.run, 'recipient': self.recipient, 'axis': self.axis,
                'reference': self.reference, 'limits': self.limits.document(), 'expires': self.expires}


@dataclass(frozen=True)
class PermitRequest:
    job: str
    product: str
    face: str
    clock: int
    stamp: str | None

    @classmethod
    def parse(cls, data):
        object_keys(data, ('job', 'product', 'face', 'clock'), ('stamp',))
        product, face = data['product'], data['face']
        if product not in PRODUCTS or face not in FACES:
            raise Refusal('unsupported-impression')
        stamp = tag(data['stamp']) if 'stamp' in data else None
        return cls(tag(data['job']), product, face, integer(data['clock'], 1, 10**9, 'clock'), stamp)

    def coordinates(self):
        return {'axis_sign': -1 if self.face == 'reverse' else 1, 'product': self.product}


def checked_layout(job, product, nominal):
    if product not in PRODUCTS:
        raise Refusal('unsupported-impression')
    low, high = (ratio(nominal[key]) for key in ('early', 'late'))
    if product == 'overlay':
        return {'origin': 'relative', 'working_span': str(high - low), 'needs_reference': False}
    offset = ratio(job.reference)
    if offset in (low, high):
        raise Refusal('reference-overlaps-line')
    return {'origin': 'registered', 'working_span': str(max(offset, high) - min(offset, low)), 'needs_reference': True}
