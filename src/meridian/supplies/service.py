"""Traceable material lots sorted by expiry and serial within each product."""
from dataclasses import dataclass

from meridian.supplies.inventory import DEFAULT_LOTS, history, intake_manifest, lot_position, plan_material, tally
from meridian.values import Refusal, integer, object_keys, same_record, tag


MEDIA = {'register': 'card', 'overlay': 'film'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS media_lots (
  lot TEXT PRIMARY KEY, kind TEXT NOT NULL, capacity INTEGER NOT NULL, deadline INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS blank_use (
  job TEXT PRIMARY KEY, lot TEXT NOT NULL REFERENCES media_lots(lot),
  blank INTEGER NOT NULL, taken_at INTEGER NOT NULL, UNIQUE(lot,blank)
);
'''


@dataclass(frozen=True)
class Material:
    lot: str
    kind: str
    count: int
    deadline: int

    @classmethod
    def parse(cls, data):
        object_keys(data, ('lot', 'kind', 'count', 'deadline'))
        kind = data['kind']
        if kind not in tuple(MEDIA.values()):
            raise Refusal('unknown-stock-medium')
        return cls(tag(data['lot']), kind, integer(data['count'], 1, 5000, 'count'),
                   integer(data['deadline'], 1, 10**9, 'deadline'))

    def document(self):
        return {'lot': self.lot, 'kind': self.kind, 'count': self.count, 'deadline': self.deadline}


def enroll(db, data):
    material = Material.parse(data)
    props = (material.kind, material.count, material.deadline)
    previous = db.execute('SELECT kind,capacity,deadline FROM media_lots WHERE lot=?', (material.lot,)).fetchone()
    if previous:
        same_record(previous, props, 'lot-details-changed')
    else:
        db.execute('INSERT INTO media_lots VALUES (?,?,?,?)', (material.lot, *props))
    return material.document()


def serial_in_lot(db, lot):
    used = db.execute('SELECT COALESCE(MAX(blank),0) FROM blank_use WHERE lot=?', (lot,)).fetchone()[0]
    spent = db.execute('SELECT COUNT(*) FROM blank_use WHERE lot=?', (lot,)).fetchone()[0]
    if spent != used:
        raise Refusal('broken-material-numbering', lot)
    return used + 1


def existing_blank(db, job):
    row = db.execute('''
        SELECT u.lot,u.blank,m.kind,u.taken_at FROM blank_use AS u
        JOIN media_lots AS m ON m.lot=u.lot WHERE u.job=?
    ''', (job,)).fetchone()
    if row:
        return dict(zip(('lot', 'serial', 'kind', 'taken_at'), row))
    return None


def take(db, job, product, clock):
    job = tag(job)
    if product not in tuple(MEDIA):
        raise Refusal('unknown-product')
    kind = MEDIA[product]
    clock = integer(clock, 1, 10**9, 'clock')
    old = existing_blank(db, job)
    if old:
        if old['kind'] != kind:
            raise Refusal('job-already-has-different-medium')
        return old
    lots = db.execute('SELECT lot,capacity FROM media_lots WHERE kind=? AND deadline>=? ORDER BY deadline,lot', (kind, clock)).fetchall()
    for lot, count in lots:
        serial = serial_in_lot(db, lot)
        if serial <= count:
            db.execute('INSERT INTO blank_use VALUES (?,?,?,?)', (job, lot, serial, clock))
            return {'lot': lot, 'serial': serial, 'kind': kind, 'taken_at': clock}
    raise Refusal('no-usable-stock', kind)
