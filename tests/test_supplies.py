from meridian.dispatch.desk import seed_lots
from meridian.values import Refusal
from workshop_case import WorkshopCase


class TestSupplies(WorkshopCase):
    def test_default_stock_seed_is_safe_on_restart(self):
        seed_lots(self.db)
        self.assertEqual(seed_lots(self.db)[0]['count'], 1)
        state = self.send('stock', clock=1)
        self.assertEqual(state['totals']['film'], {'available': 1, 'expired': 0, 'used': 0})
        self.assertEqual(len(state['lots']), 2)

    def test_earliest_expiry_allocated_at_boundary(self):
        seed_lots(self.db)
        self.send('enroll', lot='card-early', kind='card', count=3, deadline=4)
        self.load()
        self.job()
        plate = self.expose(self.release())
        self.assertEqual(plate['material']['lot'], 'card-early')
        result = self.send('paper-trace', lot='card-early', clock=5)
        self.assertEqual((result['first_unused'], result['usable_blanks']), (2, 0))
        self.assertEqual(result['history'][0], {'job': 'night-class', 'serial': 1, 'taken_at': 4})

    def test_preview_reports_shortfall_without_taking_material(self):
        seed_lots(self.db)
        self.send('enroll', lot='spare-film', kind='film', count=2, deadline=30)
        planned = self.send('paper-plan', kind='film', clock=9, requested=4)
        self.assertEqual([(item['lot'], item['quantity']) for item in planned['lots']], [('spare-film', 2), ('clear-matte', 1)])
        self.assertEqual(planned['missing'], 1)
        self.assertEqual(self.send('stock', clock=9)['totals']['film']['used'], 0)

    def test_used_material_is_not_classified_expired_again(self):
        self.prepare('overlay')
        ledger = self.send('stock', clock=51)
        self.assertEqual(ledger['totals']['card'], {'available': 0, 'expired': 1, 'used': 0})
        self.assertEqual(ledger['totals']['film'], {'available': 0, 'expired': 0, 'used': 1})

    def test_wrong_material_does_not_substitute_for_missing_lot(self):
        self.send('enroll', lot='prefer-card', kind='card', count=3, deadline=5)
        self.load()
        self.job()
        permit = self.release(product='overlay')
        with self.assertRaisesRegex(Refusal, 'film'):
            self.expose(permit)
        state = self.send('stock', clock=4)
        self.assertEqual(state['totals']['card']['available'], 3)
        self.assertEqual(self.send('queue')[0]['state'], 'awaiting-exposure')

    def test_lot_identity_cannot_be_rewritten(self):
        self.send('enroll', lot='lot-a', kind='card', count=1, deadline=4)
        with self.assertRaisesRegex(Refusal, 'lot-details-changed'):
            self.send('enroll', lot='lot-a', kind='film', count=1, deadline=4)
        self.assertEqual(self.send('paper-trace', lot='lot-a', clock=4)['kind'], 'card')

    def test_known_lot_must_have_gapless_recorded_serials(self):
        seed_lots(self.db)
        self.db.execute('INSERT INTO blank_use VALUES (?,?,?,?)', ('invalid-old', 'heavy-white', 3, 4))
        with self.assertRaisesRegex(Refusal, 'heavy-white'):
            self.send('paper-trace', lot='heavy-white', clock=4)
