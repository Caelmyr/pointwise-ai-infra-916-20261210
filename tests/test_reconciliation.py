from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from meridian.dispatch.desk import connect, import_folio, initialize, invoke, seed_lots
from meridian.values import Refusal
from workshop_case import WorkshopCase, fixture


class TestCalibrationLifecycle(WorkshopCase):
    def test_next_calibration_run_preserves_closed_readback(self):
        self.prepare()
        original = self.pickup()
        old_view = self.measure_mount(original)
        newer = fixture('routine')
        newer['header']['run'] = 'next-pass'
        newer['header']['late'] = 90
        import_folio(self.db, newer)
        self.assertEqual(self.measure_mount(original), old_view)
        self.job(job='next-lesson', run='next-pass')
        current = self.release(job='next-lesson')
        self.assertEqual(current['nominal']['late'], '90')
        self.assertEqual(current['layout']['working_span'], '80')
        self.assertEqual(self.send('receipt', job='night-class'), original)

    def test_review_for_partial_folio_is_not_durable(self):
        data = fixture('routine')
        self.send('folio', **data['header'])
        self.send('fragment', folio='routine', run='winter-pass', **data['fragments'][0])
        partial = self.measured()
        self.assertIsNone(partial['matrix'])
        params = {'stamp': 'first-review', 'folio': 'routine', 'run': 'winter-pass', 'digest': partial['digest'],
                  'reviewer': 'jin', 'matrix': {'early': '2', 'late': '2', 'cross': '0'}}
        with self.assertRaisesRegex(Refusal, 'awaiting-shards'):
            self.send('attest', **params)
        self.send('fragment', folio='routine', run='winter-pass', **data['fragments'][1])
        after = self.measured()
        self.assertNotEqual(after['digest'], partial['digest'])
        with self.assertRaisesRegex(Refusal, 'attestation-for-other-evidence'):
            self.send('attest', **params)
        self.send('attest', **{**params, 'digest': after['digest']})
        self.assertEqual(self.measured(stamp='first-review')['matrix'], after['matrix'])

    def test_pickup_log_only_reports_requested_class_window(self):
        self.prepare()
        first = self.pickup()
        self.job(job='light-lesson', recipient='an')
        self.expose(self.release(job='light-lesson', product='overlay'), clock=6)
        other = self.pickup(job='light-lesson', teacher='an', clock=7)
        zero = self.send('pickup-log', teacher='an', start=1, stop=6)
        self.assertEqual(zero['claimed'], [])
        self.assertEqual(self.send('pickup-log', teacher='mei', start=1, stop=10)['claimed'], [first])
        self.assertEqual(self.send('pickup-log', teacher='an', start=7, stop=7)['claimed'], [other])
        self.assertEqual(self.send('incoming', teacher='an'), [])

    def test_fractional_marks_remain_readable_when_drive_grid_does_not_fit(self):
        data = fixture('routine')
        data['header']['early'] = '41/2'
        import_folio(self.db, data)
        seed_lots(self.db)
        self.job()
        plate = self.expose(self.release())
        with self.assertRaises(Refusal) as mismatch:
            self.send('journey', label=plate['label'], step=1)
        self.assertEqual(mismatch.exception.reason, 'needle-off-drive-grid')
        self.assertEqual(self.measure_mount(self.pickup())['ordinates']['early'], '41/2')

    def test_transparent_sizing_and_stock_between_completed_exposures(self):
        first = self.prepare(product='overlay')
        self.assertEqual(first['material']['serial'], 1)
        self.send('enroll', lot='extra-film', kind='film', count=2, deadline=40)
        self.job(job='second')
        second = self.expose(self.release(job='second', product='overlay'))
        self.job(job='third')
        third = self.expose(self.release(job='third', product='overlay'))
        self.assertEqual((second['material']['lot'], third['material']['lot']), ('extra-film', 'extra-film'))
        self.assertEqual((second['material']['serial'], third['material']['serial']), (1, 2))
        self.assertEqual(self.send('paper-plan', kind='film', clock=4, requested=1)['missing'], 1)
        self.assertEqual(self.send('stock', clock=4)['totals']['card']['available'], 1)

    def test_witness_numbers_do_not_overflow_binary_float_storage(self):
        data = fixture('routine')
        for part in data['fragments']:
            for row in part['slots']:
                if row:
                    row['sigma'] = '1000000'
                    row['sense'] = '1000000'
        import_folio(self.db, data)
        result = self.measured()
        self.assertEqual(result['matrix']['early'], str(2 * 10**24))
        self.assertEqual(result['matrix']['separation'], str(4 * 10**24))
        self.assertFalse(any(result['permitted'].values()))


class TestExposureRace(WorkshopCase):
    def test_competing_jobs_cannot_both_take_final_transparency(self):
        with TemporaryDirectory() as work:
            db_path = Path(work) / 'race.sqlite'
            with closing(connect(db_path)) as db:
                initialize(db)
                import_folio(db, fixture('routine'))
                seed_lots(db)
                permits = []
                for job in ('open-a', 'open-b'):
                    invoke(db, 'requisition', {**fixture('lesson-job'), 'job': job, 'folio': 'routine'})
                    permit = invoke(db, 'permit', {'job': job, 'product': 'overlay', 'face': 'face', 'clock': 4})
                    permits.append(permit)
            barrier = Barrier(2)

            def exposure(permit):
                with closing(connect(db_path)) as db:
                    barrier.wait(timeout=2)
                    try:
                        return invoke(db, 'expose', {'job': permit['job'], 'token': permit['token'], 'station': 'bed', 'clock': 5})
                    except Refusal as err:
                        return {'error': err.reason}

            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(exposure, permits))
            completed = [result for result in outcomes if 'label' in result]
            self.assertEqual(len(completed), 1)
            self.assertIn({'error': 'no-usable-stock'}, outcomes)
            with closing(connect(db_path)) as db:
                stock = invoke(db, 'stock', {'clock': 5})
                self.assertEqual(stock['totals']['film']['used'], 1)
                self.assertEqual(stock['totals']['card']['used'], 0)


class TestEvidenceTransitions(WorkshopCase):
    def test_source_conflict_names_both_records_after_parts_swap(self):
        data = fixture('common')
        data['fragments'][0]['slots'][0]['sigma'] = 4
        import_folio(self.db, data)
        original = self.measured('common')
        self.assertEqual(original['records_in_conflict'], ['early-zero', 'late-zero'])
        renamed = fixture('common')
        renamed['header']['run'] = 'remounted'
        renamed['fragments'] = [
            {'shard': 'left-bed', 'slots': data['fragments'][0]['slots']},
            {'shard': 'right-bed', 'slots': data['fragments'][1]['slots']},
        ]
        import_folio(self.db, renamed)
        swapped = self.send('report', folio='common', run='remounted', limits={'ordinate': 10, 'separation': 4})
        self.assertEqual(swapped['records_in_conflict'], original['records_in_conflict'])
        self.assertEqual(swapped['matrix'], original['matrix'])

    def test_consume_skips_expired_lot_and_preserves_audit_rows(self):
        self.load()
        self.job()
        self.send('enroll', lot='short', kind='card', count=1, deadline=3)
        self.send('enroll', lot='full', kind='card', count=1, deadline=20)
        permit = self.release()
        plate = self.expose(permit)
        self.assertEqual(plate['material']['lot'], 'full')
        self.assertEqual(self.send('lot-history', lot='short'), [])
        self.assertEqual(self.send('stock', clock=4)['totals']['card'], {'used': 1, 'available': 0, 'expired': 1})

    def test_claim_reopens_when_source_has_later_report_conflict(self):
        plate = self.prepare()
        claim = self.pickup()
        good = self.measure_mount(claim)
        changed_shard = {'folio': 'routine', 'run': 'winter-pass', 'shard': 'left-bed', 'slots': [None]}
        self.send('fragment', **changed_shard)
        self.assertFalse(self.send('signed-proof', job='night-class')['matches_current_evidence'])
        self.assertEqual(good, self.measure_mount(claim))
        self.assertEqual(plate['label'], self.send('manifest', label=claim['label'])['label'])
        self.assertEqual(self.send('stock', clock=6)['totals']['card']['used'], 1)
