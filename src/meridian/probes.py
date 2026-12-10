"""Run the ordinary press route and timing or replay probes on scratch folios."""
from contextlib import closing
from fractions import Fraction
import random
from time import perf_counter_ns
import tracemalloc

from meridian.dispatch.desk import connect, import_folio, initialize, invoke, seed_lots
from meridian.values import integer


LIMITS = {'ordinate': '10', 'separation': '4'}


def witnesses(count):
    return [{'record': f'line-{index}', 'line': 'early' if index % 2 == 0 else 'late',
             'source': f'probe-{index}', 'sigma': '1/2', 'sense': '-1' if index % 3 == 0 else '1'}
            for index in range(count)]


def trial(folio, rows, width, shuffle=None):
    parts = [{'shard': f'slab-{index}', 'slots': block}
             for index, block in enumerate(rows[start:start + width] for start in range(0, len(rows), width))]
    header = {'folio': folio, 'run': 'current', 'early': '20', 'late': '70', 'shards': [part['shard'] for part in parts]}
    if shuffle is not None:
        for part in parts:
            shuffle.shuffle(part['slots'])
        shuffle.shuffle(parts)
        parts.append(parts[0])
    return {'header': header, 'fragments': parts}


def evaluate(db, folio, rows, width, shuffle=None):
    data = trial(folio, rows, width, shuffle)
    import_folio(db, data)
    return invoke(db, 'report', {'folio': folio, 'run': data['header']['run'], 'limits': LIMITS})


def demo(db):
    seed_lots(db)
    evaluated = evaluate(db, 'ordinary-folio', [{**row, 'sigma': '1'} for row in witnesses(4)], 3)
    job = 'morning-lesson'
    invoke(db, 'requisition', {'job': job, 'folio': evaluated['folio'], 'run': evaluated['run'], 'recipient': 'mei', 'axis': 100,
                                'reference': '10', 'limits': LIMITS, 'expires': 30})
    permit = invoke(db, 'permit', {'job': job, 'product': 'register', 'face': 'face', 'clock': 3})
    plate = invoke(db, 'expose', {'job': job, 'token': permit['token'], 'station': 'bed-one', 'clock': 4})
    receipt = invoke(db, 'pickup', {'job': job, 'teacher': 'mei', 'clock': 5})
    readout = invoke(db, 'read', {'job': job, 'claim': receipt['claim'], 'fixture': 'jig'})
    return {'report': evaluated, 'plate': plate, 'receipt': receipt, 'readout': readout, 'stock': invoke(db, 'stock', {'clock': 5})}


def bench(runs, size):
    integer(runs, 1, 500, 'runs')
    integer(size, 2, 4000, 'rows')
    samples = []
    rows = witnesses(size)
    tracemalloc.start()
    try:
        with closing(connect(':memory:')) as db:
            initialize(db)
            for index in range(runs):
                start = perf_counter_ns()
                report = evaluate(db, f'load-{index}', rows, 31)
                samples.append((perf_counter_ns() - start) / 1e6)
                assert report['witnesses'] == size
            _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {'folios': runs, 'witnesses': size * runs, 'grid': size, 'peak_bytes': peak,
            'witnesses_per_second': round(size * runs * 1000 / sum(samples), 2),
            'p95_ms': sorted(samples)[(95 * len(samples) + 99) // 100 - 1]}


def fuzz(seed, rounds):
    integer(rounds, 1, 5000, 'rounds')
    generator = random.Random(seed)
    longest = 0
    with closing(connect(':memory:')) as db:
        initialize(db)
        for i in range(rounds):
            count = generator.randrange(2, 36)
            width = generator.randrange(1, count + 3)
            rows = witnesses(count)
            longest = max(longest, count)
            generator.shuffle(rows)
            tight = evaluate(db, f'full-{i}', rows, count)
            split = evaluate(db, f'split-{i}', rows + [None] * generator.randrange(4), width, generator)
            expected = str(Fraction(count, 4))
            if tight['matrix'] != split['matrix'] or split['matrix']['separation'] != expected:
                raise AssertionError(f'repartition disagreement at round {i}')
    return {'seed': seed, 'rounds': rounds, 'max_witnesses': longest, 'disagreements': 0}
