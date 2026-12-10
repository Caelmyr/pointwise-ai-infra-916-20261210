from meridian.dispatch.desk import seed_lots
from meridian.values import Refusal
from workshop_case import WorkshopCase


class TestLightbox(WorkshopCase):
    def test_walk_up_ordinary_teacher_reads_actual_ticks(self):
        self.prepare()
        waiting = self.send('incoming', teacher='mei')
        self.assertEqual(waiting[0]['job'], 'night-class')
        claim = self.pickup()
        read = self.measure_mount(claim)
        self.assertEqual(read['ordinates'], {'early': '20', 'late': '70'})
        self.assertEqual(read['registration'], '10')
        self.assertEqual(self.send('incoming', teacher='mei'), [])

    def test_overlay_mount_reads_relocated_marks(self):
        self.prepare('overlay')
        claim = self.pickup()
        first = self.measure_mount(claim, 'stage')
        moved = self.measure_mount(claim, 'stage', shift=30)
        self.assertEqual(first['separation'], moved['separation'])
        self.assertEqual(moved['observed_marks'], {'early': '30', 'late': '80'})
        self.assertIsNone(moved['registration'])

    def test_wrong_fixture_does_not_read_ordinate_from_overlay(self):
        self.prepare('overlay')
        claim = self.pickup()
        with self.assertRaisesRegex(Refusal, 'fixture-cannot-use-that-product'):
            self.measure_mount(claim, 'jig')
        self.assertEqual(self.measure_mount(claim, 'stage')['separation'], '50')

    def test_issued_label_is_not_a_teacher_claim(self):
        plate = self.prepare()
        with self.assertRaisesRegex(Refusal, 'claim-cannot-mount-impression'):
            self.send('read', job=plate['job'], claim=plate['label'], fixture='jig')
        with self.assertRaisesRegex(Refusal, 'requisition-recipient-mismatch'):
            self.pickup(teacher='an')

    def test_aperture_keeps_named_cutoff_inside(self):
        self.prepare()
        claim = self.pickup()
        part = self.send('aperture', job=claim['job'], claim=claim['claim'], low=10, high=20)
        self.assertEqual(part['visible'], [{'mark': 'reference', 'coordinate': '10'}, {'mark': 'early', 'coordinate': '20'}])
        self.assertEqual(part['outside'], ['late'])

    def test_repeated_pickup_keeps_original_teacher_and_time(self):
        self.prepare()
        with self.assertRaisesRegex(Refusal, 'pickup-before-exposure'):
            self.pickup(clock=3)
        issued = self.pickup()
        self.assertEqual(self.pickup(clock=7), issued)
        log = self.send('pickup-log', teacher='mei', start=1, stop=5)
        self.assertEqual(log['totals'], {'register': 1, 'overlay': 0})

    def test_comparing_overlay_after_shift_keeps_only_relative_scale(self):
        self.prepare('overlay')
        claim = self.pickup()
        query = {'job': claim['job'], 'claim': claim['claim'], 'fixture': 'stage'}
        result = self.send('compare-prints', first=query, second={**query, 'shift': -20})
        self.assertEqual((result['same_scale'], result['distance_drift'], result['common_origin']), (True, '0', False))

    def test_reverse_plate_reads_through_to_normal_ordinates(self):
        self.load('common')
        seed_lots(self.db)
        self.job(folio='common')
        self.expose(self.release(face='reverse'))
        claim = self.pickup()
        read = self.measure_mount(claim)
        # teacher reads the back-needled plate from the front: identical to a face plate
        self.assertEqual(read['ordinates'], {'early': '20', 'late': '70'})
        self.assertEqual(read['registration'], '10')
        part = self.send('aperture', job=claim['job'], claim=claim['claim'], low=0, high=20)
        self.assertEqual([v['mark'] for v in part['visible']], ['reference', 'early'])
