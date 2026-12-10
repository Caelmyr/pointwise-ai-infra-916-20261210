from meridian.dispatch.desk import seed_lots
from meridian.values import Refusal
from workshop_case import WorkshopCase


class TestPlaten(WorkshopCase):
    def set_up_press(self):
        self.load()
        seed_lots(self.db)
        self.job()
        return self.release()

    def test_preview_physical_print_positions(self):
        self.set_up_press()
        pre = self.send('preview', job='night-class')
        self.assertEqual({m['mark']: m['needle'] for m in pre['marks']}, {'early': '120', 'late': '170', 'reference': '110'})
        self.assertEqual(pre['max_reach'], '170')
        self.assertEqual(self.send('stock', clock=3)['totals']['card']['used'], 0)

    def test_press_protects_against_new_shard_conflict(self):
        permit = self.set_up_press()
        self.send('fragment', folio='routine', run='winter-pass', shard='left-bed', slots=[])
        with self.assertRaisesRegex(Refusal, 'calibration-no-longer-adoptable'):
            self.expose(permit)
        self.assertEqual(self.send('stock', clock=4)['totals']['card']['used'], 0)

    def test_exposure_before_issue_is_blocked(self):
        permit = self.set_up_press()
        with self.assertRaisesRegex(Refusal, 'exposure-outside-permit-window'):
            self.expose(permit, clock=2)
        self.assertEqual(self.send('press-journal', first=1, last=30)['passes'], [])

    def test_repeat_consume_once_and_same_station(self):
        permit = self.set_up_press()
        printed = self.expose(permit)
        self.assertEqual(self.expose(permit, clock=100), printed)
        with self.assertRaisesRegex(Refusal, 'other-station-exposed'):
            self.expose(permit, station='other')
        history = self.send('press-journal', first=1, last=5)['passes']
        self.assertEqual([(x['job'], x['exposed_at'], x['serial']) for x in history], [('night-class', 4, 1)])

    def test_manifest_preserves_needle_drive_coordinates(self):
        printed = self.prepare('register')
        artifact = self.send('manifest', label=printed['label'])
        self.assertEqual(artifact['marks'], printed['marks'])
        travel = self.send('journey', label=printed['label'], step=10)
        self.assertEqual([x['mark'] for x in travel['commands']], ['reference', 'early', 'late'])
        self.assertEqual(travel['total_pulses'], 177)
        with self.assertRaises(Refusal) as raised:
            self.send('journey', label=printed['label'], step=7)
        self.assertEqual(raised.exception.reason, 'needle-off-drive-grid')

    def test_unauthorized_token_never_reserves_material(self):
        permit = self.set_up_press()
        with self.assertRaisesRegex(Refusal, 'permit-mismatch'):
            self.expose(permit, token='x' * 64)
        self.assertEqual(self.send('lot-history', lot='heavy-white'), [])

    def test_reverse_frame_mirrors_needles_about_flip_axis(self):
        self.load('common')
        seed_lots(self.db)
        self.job(folio='common')
        permit = self.release(face='reverse')
        pre = self.send('preview', job='night-class')
        # printer needles the back: 2*axis - face coordinate, frame direction kept
        self.assertEqual({m['mark']: m['needle'] for m in pre['marks']},
                         {'early': '80', 'late': '30', 'reference': '90'})
        plate = self.expose(permit)
        self.assertEqual(plate['face'], 'reverse')
        self.assertEqual({m['mark']: m['needle'] for m in plate['marks']},
                         {'early': '80', 'late': '30', 'reference': '90'})

    def test_reverse_and_face_plates_share_frame_orientation(self):
        self.load('common')
        seed_lots(self.db)
        self.job(folio='common')
        face = self.expose(self.release())
        self.job(job='rear-class', folio='common')
        self.send('enroll', lot='more-card', kind='card', count=1, deadline=40)
        rear = self.expose(self.release(job='rear-class', face='reverse'))
        # every mark keeps its distance from the axis on the same side of the frame
        face_offsets = sorted(int(m['needle']) - face['axis'] for m in face['marks'])
        rear_offsets = sorted(-(int(m['needle']) - rear['axis']) for m in rear['marks'])
        self.assertEqual(face_offsets, rear_offsets)
