"""Requisition admission, proof capture, and one-per-job release."""
import json

from meridian.budget.service import report
from meridian.folio.service import header_for
from meridian.requisition.paper import Job, PermitRequest, checked_layout
from meridian.values import Refusal, fingerprint, integer, same_record, tag, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS jobs (
  job TEXT PRIMARY KEY, folio TEXT NOT NULL, run TEXT NOT NULL, body TEXT NOT NULL,
  FOREIGN KEY(folio,run) REFERENCES folios(name,run)
);
CREATE TABLE IF NOT EXISTS permits (
  job TEXT PRIMARY KEY REFERENCES jobs(job), token TEXT UNIQUE NOT NULL, body TEXT NOT NULL
);
'''


def submit(db, data):
    job = Job.parse(data)
    header_for(db, job.folio, job.run)
    body = text(job.document())
    old = db.execute('SELECT body FROM jobs WHERE job=?', (job.job,)).fetchone()
    if old:
        same_record(old[0], body, 'requisition-changed')
    else:
        db.execute('INSERT INTO jobs VALUES (?,?,?,?)', (job.job, job.folio, job.run, body))
    return job.document()


def job_for(db, job):
    old = db.execute('SELECT body FROM jobs WHERE job=?', (tag(job),)).fetchone()
    if not old:
        raise Refusal('unknown-requisition')
    return Job.parse(json.loads(old[0]))


def get_permit(db, job):
    row = db.execute('SELECT body FROM permits WHERE job=?', (tag(job),)).fetchone()
    return json.loads(row[0]) if row else None


def review_status(db, job, stamp=None):
    job = job_for(db, job)
    result = report(db, job.folio, job.run, job.limits.document(), stamp)
    return {'job': job.job, 'expires': job.expires, 'report': result, 'released': get_permit(db, job.job) is not None}


def authorize(db, raw):
    parsed = PermitRequest.parse(raw)
    job = job_for(db, parsed.job)
    old = get_permit(db, job.job)
    if old:
        same_record((old['product'], old['face'], old['stamp']), (parsed.product, parsed.face, parsed.stamp), 'other-permit-already-issued')
        return old
    if parsed.clock > job.expires:
        raise Refusal('requisition-expired')
    result = report(db, job.folio, job.run, job.limits.document(), parsed.stamp)
    if result['state'] != 'calculated':
        raise Refusal(result['state'])
    if not result['permitted'][parsed.product]:
        raise Refusal('tolerance-not-met', parsed.product)
    permit = {'job': job.job, 'recipient': job.recipient, 'product': parsed.product, 'face': parsed.face,
              'folio': job.folio, 'run': job.run, 'digest': result['digest'], 'nominal': result['nominal'],
              'matrix': result['matrix'], 'limits': result['limits'], 'stamp': parsed.stamp,
              'axis': job.axis, 'reference': job.reference, 'issued_at': parsed.clock, 'expires': job.expires}
    permit['layout'] = checked_layout(job, parsed.product, result['nominal'])
    permit['token'] = fingerprint(permit)
    db.execute('INSERT INTO permits VALUES (?,?,?)', (job.job, permit['token'], text(permit)))
    return permit


def required_permit(db, job, token):
    found = get_permit(db, job)
    if not found or found['token'] != token:
        raise Refusal('permit-mismatch')
    return found


def evidence_sheet(db, job):
    permit = get_permit(db, job)
    if not permit:
        raise Refusal('permit-not-issued')
    latest = report(db, permit['folio'], permit['run'], permit['limits'], permit['stamp'])
    evidence_current = latest['state'] == 'calculated' and latest['digest'] == permit['digest']
    matrix_current = latest['matrix'] == permit['matrix'] if evidence_current else False
    return {'job': permit['job'], 'product': permit['product'], 'face': permit['face'],
            'limits': permit['limits'], 'used_matrix': permit['matrix'], 'certificate': permit['stamp'],
            'evidence_state': latest['state'], 'matches_current_evidence': evidence_current and matrix_current}


def deadline_sheet(db, teacher, clock):
    teacher = tag(teacher)
    clock = integer(clock, 1, 10**9, 'clock')
    rows = db.execute('''
        SELECT j.body,p.body FROM jobs AS j LEFT JOIN permits AS p ON p.job=j.job ORDER BY j.job
    ''')
    result = []
    for request, release in rows:
        job = Job.parse(json.loads(request))
        if job.recipient != teacher:
            continue
        waiting = job.expires >= clock and release is None
        result.append({'job': job.job, 'run': job.run, 'until': job.expires - clock,
                       'ready_for_review': waiting, 'release': json.loads(release)['product'] if release else None})
    return result
