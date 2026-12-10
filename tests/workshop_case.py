import json
from pathlib import Path
import unittest

from meridian.dispatch.desk import connect, import_folio, initialize, invoke, seed_lots
from meridian.probes import LIMITS


FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


def fixture(name):
    return json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        self.db = connect(':memory:')
        self.addCleanup(self.db.close)
        initialize(self.db)

    def send(self, action, **message):
        return invoke(self.db, action, message)

    def load(self, name='routine'):
        return import_folio(self.db, fixture(name))

    def measured(self, folio='routine', **extra):
        return self.send('report', folio=folio, run='winter-pass', limits=LIMITS, **extra)

    def job(self, **changes):
        info = {**fixture('lesson-job'), 'folio': 'routine', **changes}
        return invoke(self.db, 'requisition', info)

    def release(self, **changes):
        info = {'job': 'night-class', 'product': 'register', 'face': 'face', 'clock': 3, **changes}
        return invoke(self.db, 'permit', info)

    def expose(self, permit, **changes):
        info = {'job': permit['job'], 'token': permit['token'], 'station': 'bed-one', 'clock': 4, **changes}
        return invoke(self.db, 'expose', info)

    def prepare(self, product='register', **job):
        self.load()
        seed_lots(self.db)
        request = self.job(**job)
        permit = self.release(product=product, job=request['job'])
        return self.expose(permit)

    def pickup(self, **changes):
        info = {'job': 'night-class', 'teacher': 'mei', 'clock': 5, **changes}
        return invoke(self.db, 'pickup', info)

    def measure_mount(self, claim, fixture='jig', **changes):
        return self.send('read', job=claim['job'], claim=claim['claim'], fixture=fixture, **changes)
