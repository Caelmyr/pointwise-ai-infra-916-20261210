"""Impression layout and bed-range checks at the exposure station."""
from dataclasses import dataclass
from fractions import Fraction

from meridian.values import Refusal, integer, object_keys, tag


BED_LIMIT = 1600


def named_marks(permit):
    early = Fraction(permit['nominal']['early'])
    late = Fraction(permit['nominal']['late'])
    if permit['product'] == 'overlay':
        return [('early', Fraction(0)), ('late', late - early)]
    ref = Fraction(permit['reference'])
    if ref in (early, late):
        raise Refusal('reference-overlaps-line')
    return [('early', early), ('late', late), ('reference', ref)]


def check_bed(positions):
    clocks = [value for _, value in positions]
    if len(clocks) != len(set(clocks)) or any(abs(value) > BED_LIMIT for value in clocks):
        raise Refusal('marks-outside-platen')


def layout(permit):
    axis = permit['axis']
    # A reverse impression is needled from the back of the same flip frame.
    # Mirroring every offset about the flip axis keeps the frame direction
    # (early toward late, reference on the same side) so a front read-through
    # sees exactly the normal coordinates: read = -(needle - axis).
    direction = -1 if permit['face'] == 'reverse' else 1
    positions = [(name, axis + direction * offset) for name, offset in named_marks(permit)]
    check_bed(positions)
    return [{'mark': name, 'needle': str(value)} for name, value in positions]


@dataclass(frozen=True)
class Exposure:
    job: str
    token: str
    clock: int
    station: str

    @classmethod
    def parse(cls, data):
        object_keys(data, ('job', 'token', 'clock', 'station'))
        token = data['token']
        if not isinstance(token, str) or len(token) != 64:
            raise Refusal('invalid-permit-token')
        return cls(tag(data['job']), token, integer(data['clock'], 1, 10**9, 'clock'), tag(data['station']))


def machine_pass(artifact, step):
    step = integer(step, 1, 100, 'step')
    points = sorted(((Fraction(item['needle']), item['mark']) for item in artifact['marks']))
    if not points:
        raise Refusal('empty-impression')
    check_bed([(name, position) for position, name in points])
    moves = []
    counts = []
    origin = -BED_LIMIT
    for position, name in points:
        gap = position - origin
        pulses = gap / step
        if pulses.denominator != 1:
            raise Refusal('needle-off-drive-grid', name)
        count = pulses.numerator
        counts.append(count)
        moves.append({'mark': name, 'advance': count, 'needle': str(position)})
        origin = position
    return {'job': artifact['job'], 'label': artifact['label'], 'step': step,
            'home': -BED_LIMIT, 'commands': moves, 'total_pulses': sum(counts)}
