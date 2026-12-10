"""An irrevocable impression consumes one blank in the common transaction."""
from fractions import Fraction
import json

from meridian.budget.service import report
from meridian.platen.marks import Exposure, layout, machine_pass
from meridian.requisition.service import get_permit, required_permit
from meridian.supplies.service import take
from meridian.values import Refusal, fingerprint, integer, same_record, tag, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS impressions (
  job TEXT PRIMARY KEY REFERENCES permits(job), label TEXT UNIQUE NOT NULL, body TEXT NOT NULL
);
'''


def impression(db, job):
    row = db.execute('SELECT body FROM impressions WHERE job=?', (tag(job),)).fetchone()
    return json.loads(row[0]) if row else None


def by_label(db, label):
    if not isinstance(label, str) or len(label) != 64:
        raise Refusal('invalid-plate-serial')
    row = db.execute('SELECT body FROM impressions WHERE label=?', (label,)).fetchone()
    if not row:
        raise Refusal('unknown-impression')
    return json.loads(row[0])


def expose(db, data):
    attempt = Exposure.parse(data)
    permit = required_permit(db, attempt.job, attempt.token)
    old = impression(db, attempt.job)
    if old:
        same_record(old['station'], attempt.station, 'other-station-exposed')
        return old
    if not permit['issued_at'] <= attempt.clock <= permit['expires']:
        raise Refusal('exposure-outside-permit-window')
    latest = report(db, permit['folio'], permit['run'], permit['limits'], permit['stamp'])
    if (latest['state'] != 'calculated' or latest['digest'] != permit['digest']
            or latest['matrix'] != permit['matrix']):
        raise Refusal('calibration-no-longer-adoptable')
    path = layout(permit)
    selected = permit['layout']
    if selected['needs_reference'] != any(item['mark'] == 'reference' for item in path):
        raise Refusal('impression-reference-does-not-match-permit')
    blank = take(db, attempt.job, permit['product'], attempt.clock)
    artifact = {'job': attempt.job, 'station': attempt.station, 'exposed_at': attempt.clock, 'token': attempt.token,
                'product': permit['product'], 'recipient': permit['recipient'], 'face': permit['face'],
                'axis': permit['axis'], 'marks': path, 'material': blank}
    artifact['label'] = fingerprint(artifact)
    db.execute('INSERT INTO impressions VALUES (?,?,?)', (attempt.job, artifact['label'], text(artifact)))
    return artifact


def read_manifest(db, label):
    artifact = by_label(db, label)
    return {key: artifact[key] for key in ('label', 'job', 'product', 'face', 'axis', 'marks', 'material')}


def press_queue(db):
    rows = db.execute('''
        SELECT p.body, i.label FROM permits AS p LEFT JOIN impressions AS i ON i.job=p.job
        ORDER BY p.job
    ''')
    result = []
    for record, label in rows:
        permit = json.loads(record)
        result.append({'job': permit['job'], 'issued_at': permit['issued_at'], 'expires': permit['expires'],
                       'product': permit['product'], 'state': 'exposed' if label else 'awaiting-exposure', 'label': label})
    return result


def journal(db, first, last):
    first = integer(first, 1, 10**9, 'first')
    last = integer(last, first, 10**9, 'last')
    items = []
    rows = db.execute('''
        SELECT i.body,u.lot,u.blank,u.taken_at FROM impressions AS i JOIN blank_use AS u ON i.job=u.job
        WHERE u.taken_at BETWEEN ? AND ? ORDER BY u.taken_at,i.job
    ''', (first, last))
    for body, lot, serial, clock in rows:
        artifact = json.loads(body)
        actual = artifact['material']
        if (lot, serial, clock) != (actual['lot'], actual['serial'], artifact['exposed_at']):
            raise Refusal('print-journal-out-of-balance', artifact['job'])
        items.append({'job': artifact['job'], 'label': artifact['label'], 'station': artifact['station'],
                      'lot': lot, 'serial': serial, 'exposed_at': clock, 'face': artifact['face']})
    return {'first': first, 'last': last, 'passes': items}


def machine_record(db, label, step):
    return machine_pass(by_label(db, label), step)


def inspection_preview(db, job):
    permit = get_permit(db, job)
    if not permit:
        raise Refusal('permit-not-issued')
    marks = layout(permit)
    return {'job': permit['job'], 'face': permit['face'], 'marks': marks,
            'max_reach': str(max(abs(Fraction(item['needle'])) for item in marks))}
