from workshop_case import WorkshopCase
from meridian.values import Refusal


class TestRequisition(WorkshopCase):
    def test_limits_are_applied_per_material(self):
        self.load('split')
        self.job(folio='split')
        with self.assertRaises(Refusal) as raised:
            self.release(product='overlay')
        self.assertEqual(raised.exception.reason, 'tolerance-not-met')
        self.assertTrue(self.release(product='register')['token'])

    def test_one_permit_even_with_two_eligible_products(self):
        self.load()
        self.job()
        created = self.release()
        self.assertEqual(self.release(clock=10), created)
        with self.assertRaisesRegex(Refusal, 'other-permit-already-issued'):
            self.release(product='overlay')
        self.assertEqual(created['layout']['origin'], 'registered')

    def test_permit_cannot_precede_receipt_of_every_shard(self):
        self.send('folio', folio='routine', run='winter-pass', early=20, late=70, shards=['left'])
        self.job()
        with self.assertRaisesRegex(Refusal, 'awaiting-shards'):
            self.release()
        self.assertFalse(self.send('proof', job='night-class')['released'])

    def test_attestation_cannot_be_imported_into_other_run(self):
        self.load()
        self.load('split')
        other = self.measured('split')
        self.send('attest', stamp='only-split', folio='split', run='winter-pass', reviewer='mai', digest=other['digest'],
                  matrix={'early': 10, 'late': 10, 'cross': 0})
        self.job()
        with self.assertRaisesRegex(Refusal, 'attestation-for-other-evidence'):
            self.release(stamp='only-split')

    def test_expired_jobs_are_not_reported_ready_for_review(self):
        self.load()
        self.job(expires=3)
        with self.assertRaisesRegex(Refusal, 'requisition-expired'):
            self.release(clock=4)
        entry = self.send('deadlines', teacher='mei', clock=4)[0]
        self.assertEqual((entry['until'], entry['ready_for_review']), (-1, False))

    def test_preview_rejects_reference_overlaid_on_named_line(self):
        self.load()
        self.job(reference=20)
        with self.assertRaisesRegex(Refusal, 'reference-overlaps-line'):
            self.release()
        overlay = self.release(product='overlay')
        self.assertEqual(overlay['layout']['working_span'], '50')

    def test_post_issue_proof_identifies_new_conflicting_evidence(self):
        self.load()
        self.job()
        self.release()
        self.assertTrue(self.send('signed-proof', job='night-class')['matches_current_evidence'])
        self.send('fragment', folio='routine', run='winter-pass', shard='left-bed', slots=[])
        proof = self.send('signed-proof', job='night-class')
        self.assertEqual(proof['evidence_state'], 'conflicting-evidence')
        self.assertFalse(proof['matches_current_evidence'])
