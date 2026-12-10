from copy import deepcopy

from meridian.dispatch.desk import import_folio
from meridian.values import Refusal
from workshop_case import WorkshopCase, fixture


class TestFolio(WorkshopCase):
    def test_reordered_header_replay(self):
        data = fixture('routine')
        other = deepcopy(data['header'])
        other['shards'].reverse()
        self.assertEqual(self.send('folio', **data['header']), self.send('folio', **other))

    def test_nondivisible_tail_and_holes_are_collected(self):
        data = fixture('routine')
        data['header']['shards'] = ['full', 'tail']
        rows = [x for part in data['fragments'] for x in part['slots'] if x is not None]
        data['fragments'] = [{'shard': 'tail', 'slots': [None, rows[-1]]}, {'shard': 'full', 'slots': rows[:-1]}]
        import_folio(self.db, data)
        result = self.measured()
        self.assertEqual(result['witnesses'], 4)
        self.assertEqual(result['received'], 2)

    def test_padding_and_repeat_are_inert(self):
        first = self.load()
        saved = self.measured()['digest']
        data = fixture('routine')['fragments'][0]
        data['slots'] = [None] + data['slots'][::-1] + [None, None]
        repeat = self.send('fragment', folio='routine', run='winter-pass', **data)
        self.assertEqual(repeat['state'], 'repeat')
        self.assertEqual(self.measured()['digest'], saved)
        self.assertEqual(first['fragments'][0]['active'], repeat['active'])

    def test_conflicting_same_shard_retains_original_and_blocks(self):
        self.load()
        original = self.measured()['digest']
        part = fixture('routine')['fragments'][0]
        part['slots'][0]['sense'] = 2
        result = self.send('fragment', folio='routine', run='winter-pass', **part)
        self.assertEqual(result['state'], 'conflict')
        report = self.measured()
        self.assertEqual((report['digest'], report['state']), (original, 'conflicting-evidence'))
        self.assertEqual(report['shards_in_conflict'], ['right-bed'])

    def test_distinct_shards_with_conflicting_record(self):
        data = fixture('routine')
        data['fragments'][1]['slots'][-1]['sense'] = 4
        import_folio(self.db, data)
        report = self.measured()
        self.assertEqual(report['records_in_conflict'], ['early-zero'])
        self.assertFalse(any(report['permitted'].values()))

    def test_old_calibration_cannot_fill_current_register(self):
        self.load()
        data = fixture('routine')['header']
        self.send('folio', **{**data, 'run': 'new-run'})
        last = fixture('routine')['fragments'][-1]
        self.send('fragment', **last, folio='routine', run='new-run')
        status = self.send('report', folio='routine', run='new-run', limits={'ordinate': 10, 'separation': 4})
        self.assertEqual(status['missing'], ['right-bed'])
        self.assertEqual(status['state'], 'awaiting-shards')
        self.assertEqual(self.measured()['state'], 'calculated')

    def test_atomic_manifest_checks_late_registration_error(self):
        data = fixture('routine')
        data['fragments'][-1]['shard'] = 'other-bed'
        with self.assertRaisesRegex(Refusal, 'unregistered-shard'):
            import_folio(self.db, data)
        self.assertEqual(self.send('folios', limit=10), [])
