"""Source-keyed tolerance budget and separately witnessed calculations."""
import json
from fractions import Fraction

from meridian.budget.contracts import Attestation, Limits, Variance
from meridian.folio.service import evidence
from meridian.values import Refusal, same_record, tag, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS attestations (
  stamp TEXT PRIMARY KEY, name TEXT NOT NULL, run TEXT NOT NULL,
  digest TEXT NOT NULL, body TEXT NOT NULL,
  FOREIGN KEY(name,run) REFERENCES folios(name,run)
);
'''


def source_ledger(rows):
    """Aggregate signed influences by uncertainty source.

    Each named source is one shared error variable with standard uncertainty
    sigma. Witnesses for the same source on the same line add their signed
    coefficients; a source witnessed on both lines contributes a covariance
    term because both line errors carry the same random quantity. Different
    source names stay independent.
    """
    buckets = {}
    for row in rows:
        bucket = buckets.setdefault(row.source, {'sigma': row.sigma, 'early': Fraction(0), 'late': Fraction(0)})
        if bucket['sigma'] != row.sigma:
            # evidence() should already have parked this as a conflict, but
            # never silently average incompatible standard uncertainties.
            raise Refusal('conflicting-evidence', row.source)
        bucket[row.line] += row.sense
    ledger = []
    for source in sorted(buckets):
        bucket = buckets[source]
        early_coef, late_coef, sigma = bucket['early'], bucket['late'], bucket['sigma']
        variance = sigma ** 2
        ledger.append({
            'source': source, 'sigma': str(sigma),
            'early_coefficient': str(early_coef), 'late_coefficient': str(late_coef),
            'contribution': {
                'early': str(early_coef ** 2 * variance),
                'late': str(late_coef ** 2 * variance),
                'cross': str(early_coef * late_coef * variance),
            },
        })
    return ledger


def calculate(rows):
    early = late = cross = Fraction(0)
    for entry in source_ledger(rows):
        part = entry['contribution']
        early += Fraction(part['early'])
        late += Fraction(part['late'])
        cross += Fraction(part['cross'])
    return Variance(early, late, cross)


def obstacles(batch):
    if batch['shard_conflicts'] or batch['record_conflicts']:
        return 'conflicting-evidence'
    if batch['missing']:
        return 'awaiting-shards'
    if {row.line for row in batch['rows']} != {'early', 'late'}:
        return 'awaiting-line-support'
    return None


def _review(db, stamp, batch):
    raw = db.execute('SELECT body FROM attestations WHERE stamp=?', (tag(stamp),)).fetchone()
    if not raw:
        raise Refusal('unknown-attestation')
    report = json.loads(raw[0])
    header = batch['header']
    current = (header.folio, header.run, batch['digest'])
    if (report['folio'], report['run'], report['digest']) != current:
        raise Refusal('attestation-for-other-evidence')
    matrix = report['matrix']
    return Variance.from_review({k: matrix[k] for k in ('early', 'late', 'cross')})


def report(db, folio, run, limits, stamp=None):
    batch = evidence(db, folio, run)
    header = batch['header']
    limits = Limits.parse(limits)
    block = obstacles(batch)
    if not block:
        ledger = source_ledger(batch['rows'])
        variance = calculate(batch['rows']) if stamp is None else _review(db, stamp, batch)
        permitted = limits.permits(variance)
    else:
        ledger = None
        variance = None
        permitted = {'register': False, 'overlay': False}
    return {
        'folio': header.folio, 'run': header.run, 'nominal': {'early': str(header.early), 'late': str(header.late)},
        'digest': batch['digest'], 'received': batch['received'], 'witnesses': len(batch['rows']), 'state': block or 'calculated',
        'missing': batch['missing'], 'records_in_conflict': batch['record_conflicts'], 'shards_in_conflict': batch['shard_conflicts'],
        'limits': limits.document(), 'matrix': variance.document() if variance else None,
        'sources': ledger,
        'permitted': permitted, 'method': 'attested' if stamp else 'source-budget', 'stamp': stamp,
    }


def attest(db, raw):
    review = Attestation.parse(raw)
    batch = evidence(db, review.folio, review.run)
    problem = obstacles(batch)
    if problem:
        raise Refusal(problem)
    if batch['digest'] != review.digest:
        raise Refusal('attestation-for-other-evidence')
    body = text(review.document())
    matched = db.execute('SELECT body FROM attestations WHERE stamp=?', (review.stamp,)).fetchone()
    if matched:
        same_record(matched[0], body, 'attestation-already-signed')
    else:
        db.execute('INSERT INTO attestations VALUES (?,?,?,?,?)', (review.stamp, review.folio, review.run, review.digest, body))
    return review.document()


def stamps(db, folio, run):
    batch = evidence(db, folio, run)
    entries = db.execute('SELECT body FROM attestations WHERE name=? AND run=? AND digest=? ORDER BY stamp', (folio, run, batch['digest']))
    return [json.loads(body) for (body,) in entries]


def describe_sources(db, folio, run, source):
    batch = evidence(db, folio, run)
    matches = [row for row in batch['rows'] if row.source == tag(source)]
    if not matches:
        raise Refusal('unknown-uncertainty-source')
    by_line = {key: [] for key in ('early', 'late')}
    for row in matches:
        by_line[row.line].append(row.document())
    return {'folio': folio, 'run': run, 'digest': batch['digest'], 'source': source,
            'state': obstacles(batch) or 'collected', 'readings': by_line}
