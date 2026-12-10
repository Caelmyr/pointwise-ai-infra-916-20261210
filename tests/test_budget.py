from copy import deepcopy

from meridian.dispatch.desk import import_folio
from meridian.values import Refusal
from workshop_case import WorkshopCase, fixture


class TestBudget(WorkshopCase):
    def test_exact_fraction_and_inclusive_limits(self):
        self.load()
        result = self.measured()
        self.assertEqual(result['matrix'], {'early': '2', 'late': '2', 'cross': '0', 'separation': '4'})
        self.assertEqual(result['permitted'], {'register': True, 'overlay': True})
        self.assertEqual(result['nominal'], {'early': '20', 'late': '70'})

    def test_empty_masked_evidence_has_no_fake_zero_budget(self):
        data = fixture('routine')
        for part in data['fragments']:
            part['slots'] = [None, None]
        import_folio(self.db, data)
        result = self.measured()
        self.assertEqual(result['state'], 'awaiting-line-support')
        self.assertIsNone(result['matrix'])
        self.assertFalse(result['permitted']['register'])

    def test_conflicting_source_uncertainty_blocks_attestation(self):
        data = fixture('common')
        data['fragments'][0]['slots'][0]['sigma'] = '4'
        import_folio(self.db, data)
        result = self.measured('common')
        self.assertEqual(result['state'], 'conflicting-evidence')
        self.assertTrue(result['records_in_conflict'])
        with self.assertRaisesRegex(Refusal, 'conflicting-evidence'):
            self.send('attest', stamp='test-sign', reviewer='dai', folio='common', run='winter-pass', digest=result['digest'], matrix={'early': 10, 'late': 10, 'cross': 9})

    def test_rank_one_review_and_negative_cross_term(self):
        self.load()
        original = self.measured()
        matrix = {'early': 9, 'late': 9, 'cross': -9}
        review = self.send('attest', stamp='signed', reviewer='dai', folio='routine', run='winter-pass', digest=original['digest'], matrix=matrix)
        self.assertEqual(review['matrix']['separation'], '36')
        state = self.measured(stamp='signed')
        self.assertEqual(state['permitted'], {'register': True, 'overlay': False})
        self.assertEqual(state['method'], 'attested')

    def test_reject_indefinite_review(self):
        self.load()
        original = self.measured()
        with self.assertRaisesRegex(Refusal, 'inconsistent-variance-statement'):
            self.send('attest', stamp='signed', reviewer='dai', folio='routine', run='winter-pass', digest=original['digest'], matrix={'early': 1, 'late': 2, 'cross': 3})

    def test_reshard_duplicate_and_oracle_invariance_for_independent_rows(self):
        data = fixture('routine')
        import_folio(self.db, data)
        all_rows = [row for part in data['fragments'] for row in part['slots']]
        other = deepcopy(data)
        other['header']['shards'] = ['all']
        other['header']['folio'] = 'reshard'
        other['fragments'] = [{'shard': 'all', 'slots': all_rows[::-1]}] * 2
        import_folio(self.db, other)
        self.assertEqual(self.measured('reshard')['matrix'], self.measured()['matrix'])
        self.assertEqual(self.measured('reshard')['witnesses'], 4)

    def test_source_drilldown_keeps_line_support(self):
        self.load('common')
        item = self.send('source', folio='common', run='winter-pass', source='zero-shared')
        self.assertEqual([r['record'] for r in item['readings']['early']], ['early-zero'])
        self.assertEqual([r['record'] for r in item['readings']['late']], ['late-zero'])

    def test_all_zero_witnesses_are_defined(self):
        data = fixture('routine')
        for part in data['fragments']:
            for row in part['slots']:
                if row is not None:
                    row['sigma'] = 0
        import_folio(self.db, data)
        result = self.measured()
        self.assertEqual(set(result['matrix'].values()), {'0'})
        self.assertTrue(result['permitted']['overlay'])
