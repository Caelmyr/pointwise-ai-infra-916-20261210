"""A read head consumes physical needle positions on a claimed impression."""
from dataclasses import dataclass
from fractions import Fraction

from meridian.values import Refusal, integer, object_keys, tag


@dataclass(frozen=True)
class Mount:
    job: str
    claim: str
    fixture: str
    shift: int

    @classmethod
    def parse(cls, data):
        object_keys(data, ('job', 'claim', 'fixture'), ('shift',))
        fixture = data['fixture']
        if fixture not in ('jig', 'stage'):
            raise Refusal('unknown-reading-fixture')
        claim = data['claim']
        if not isinstance(claim, str) or len(claim) != 64:
            raise Refusal('invalid-claim-token')
        shift = integer(data.get('shift', 0), -2000, 2000, 'shift')
        return cls(tag(data['job']), claim, fixture, shift)


def project(artifact):
    direction = -1 if artifact['face'] == 'reverse' else 1
    datum = artifact['axis']
    names = [point['mark'] for point in artifact['marks']]
    if set(names) != set(expected_names(artifact['product'])) or len(set(names)) != len(names):
        raise Refusal('impression-mark-set-changed')
    return {point['mark']: direction * (Fraction(point['needle']) - datum) for point in artifact['marks']}



def aperture(positions, low, high):
    visible = []
    outside = []
    for name, coordinate in positions.items():
        if low <= coordinate <= high:
            visible.append({'mark': name, 'coordinate': str(coordinate)})
        else:
            outside.append(name)
    visible.sort(key=lambda mark: Fraction(mark['coordinate']))
    return {'range': [str(low), str(high)], 'visible': visible, 'outside': outside}


def expected_names(product):
    if product == 'register':
        return ('early', 'late', 'reference')
    if product == 'overlay':
        return ('early', 'late')
    raise Refusal('unknown-impression-product')


def read_jig(positions, shift):
    if shift:
        raise Refusal('register-jig-is-fixed')
    return {'ordinates': {name: str(positions[name]) for name in ('early', 'late')},
            'registration': str(positions['reference'])}


def read_stage(positions, shift):
    return {'observed_marks': {name: str(positions[name] + shift) for name in ('early', 'late')},
            'separation': str(positions['late'] - positions['early']), 'registration': None}


def read_fixture(artifact, request):
    expected = {'register': 'jig', 'overlay': 'stage'}[artifact['product']]
    if request.fixture != expected:
        raise Refusal('fixture-cannot-use-that-product')
    positions = project(artifact)
    readings = read_jig(positions, request.shift) if request.fixture == 'jig' else read_stage(positions, request.shift)
    return {'label': artifact['label'], 'job': artifact['job'], 'fixture': request.fixture,
            'product': artifact['product'], 'face': artifact['face'], **readings}


def compare_views(initial, repeat):
    if initial['product'] != repeat['product']:
        raise Refusal('incomparable-impressions')
    if initial['product'] == 'overlay':
        a = Fraction(initial['separation'])
        b = Fraction(repeat['separation'])
        return {'same_scale': a == b, 'distance_drift': str(b - a), 'common_origin': False}
    delta = {name: Fraction(repeat['ordinates'][name]) - Fraction(initial['ordinates'][name]) for name in ('early', 'late')}
    zero_drift = Fraction(repeat['registration']) - Fraction(initial['registration'])
    return {'same_scale': delta['early'] == delta['late'], 'ordinate_drift': {k: str(v) for k, v in delta.items()},
            'reference_drift': str(zero_drift), 'common_origin': zero_drift == 0}
