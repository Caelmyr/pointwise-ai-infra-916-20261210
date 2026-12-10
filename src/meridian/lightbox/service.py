"""The teaching counter issues repeatable pickup evidence for finished plates."""
import json

from meridian.lightbox.grid import Mount, aperture, compare_views, project, read_fixture
from meridian.platen.service import by_label, impression
from meridian.values import Refusal, fingerprint, integer, object_keys, ratio, same_record, tag, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS claims (
  job TEXT PRIMARY KEY REFERENCES impressions(job), handle TEXT UNIQUE NOT NULL,
  claim TEXT NOT NULL
);
'''


def receipt(db, job):
    row = db.execute('SELECT claim FROM claims WHERE job=?', (tag(job),)).fetchone()
    return json.loads(row[0]) if row else None


def collect(db, raw):
    object_keys(raw, ('job', 'teacher', 'clock'))
    job, teacher = tag(raw['job']), tag(raw['teacher'])
    when = integer(raw['clock'], 1, 10**9, 'clock')
    artifact = impression(db, job)
    if not artifact:
        raise Refusal('nothing-ready-for-pickup')
    if artifact['recipient'] != teacher:
        raise Refusal('requisition-recipient-mismatch')
    old = receipt(db, job)
    if old:
        same_record(old['teacher'], teacher, 'another-teacher-has-plate')
        return old
    if when < artifact['exposed_at']:
        raise Refusal('pickup-before-exposure')
    result = {'job': job, 'teacher': teacher, 'label': artifact['label'], 'product': artifact['product'],
              'face': artifact['face'], 'picked_up_at': when, 'lot': artifact['material']['lot']}
    result['claim'] = fingerprint(result)
    db.execute('INSERT INTO claims VALUES (?,?,?)', (job, result['claim'], text(result)))
    return result


def read(db, raw):
    request = Mount.parse(raw)
    existing = receipt(db, request.job)
    if not existing or existing['claim'] != request.claim:
        raise Refusal('claim-cannot-mount-impression')
    payload = by_label(db, existing['label'])
    result = read_fixture(payload, request)
    result['teacher'] = existing['teacher']
    return result


def awaiting(db, teacher):
    teacher = tag(teacher)
    rows = db.execute('''
        SELECT i.body FROM impressions AS i
        LEFT JOIN claims AS c ON c.job=i.job WHERE c.job IS NULL ORDER BY i.job
    ''')
    documents = (json.loads(item) for (item,) in rows)
    return [{'job': doc['job'], 'product': doc['product'], 'label': doc['label']}
            for doc in documents if doc['recipient'] == teacher]


def compare_prints(db, first, second):
    first_view = read(db, first)
    second_view = read(db, second)
    return {'first': first_view['label'], 'second': second_view['label'], **compare_views(first_view, second_view)}


def closeout(db, teacher, start, stop):
    teacher = tag(teacher)
    start = integer(start, 1, 10**9, 'start')
    stop = integer(stop, start, 10**9, 'stop')
    delivered = []
    counts = {'register': 0, 'overlay': 0}
    for (body,) in db.execute('SELECT claim FROM claims ORDER BY job'):
        item = json.loads(body)
        if item['teacher'] == teacher and start <= item['picked_up_at'] <= stop:
            counts[item['product']] += 1
            delivered.append(item)
    delivered.sort(key=lambda item: (item['picked_up_at'], item['job']))
    return {'teacher': teacher, 'start': start, 'stop': stop, 'totals': counts, 'claimed': delivered}


def aperture_read(db, job, claim, low, high):
    existing = receipt(db, job)
    if not existing or existing['claim'] != claim:
        raise Refusal('claim-cannot-mount-impression')
    low, high = ratio(low), ratio(high)
    if low > high:
        raise Refusal('aperture-range-reversed')
    artifact = by_label(db, existing['label'])
    if artifact['product'] != 'register':
        raise Refusal('aperture-requires-registration')
    return {'job': job, 'label': artifact['label'], **aperture(project(artifact), low, high)}
