"""Count expired and consumed blanks separately for shop reconciliation."""
from collections import Counter

from meridian.values import Refusal, integer, object_keys, tag


DEFAULT_LOTS = (
    {'lot': 'heavy-white', 'kind': 'card', 'count': 1, 'deadline': 50},
    {'lot': 'clear-matte', 'kind': 'film', 'count': 1, 'deadline': 50},
)


def tally(db, clock):
    checked = integer(clock, 1, 10**9, 'clock')
    result = []
    rows = db.execute('''
        SELECT m.lot,m.kind,m.capacity,m.deadline,COUNT(u.blank)
        FROM media_lots AS m LEFT JOIN blank_use AS u ON u.lot=m.lot
        GROUP BY m.lot ORDER BY m.kind,m.deadline,m.lot
    ''')
    totals = {kind: Counter(used=0, available=0, expired=0) for kind in ('card', 'film')}
    for lot, kind, capacity, deadline, spent in rows:
        expired = deadline < checked
        available = capacity - spent if not expired else 0
        retired = capacity - spent if expired else 0
        totals[kind].update(used=spent, available=available, expired=retired)
        result.append({'lot': lot, 'kind': kind, 'capacity': capacity, 'deadline': deadline,
                       'used': spent, 'available': available, 'expired': retired})
    return {'clock': checked, 'totals': {key: dict(value) for key, value in totals.items()}, 'lots': result}


def intake_manifest(enroll, db, raw):
    object_keys(raw, ('lots',))
    lots = raw['lots']
    if not isinstance(lots, list) or not 1 <= len(lots) <= 500:
        raise Refusal('invalid-material-manifest')
    registered = []
    seen = set()
    for lot in lots:
        entry = enroll(db, lot)
        if entry['lot'] not in seen:
            seen.add(entry['lot'])
            registered.append(entry)
    return registered


def history(db, lot):
    lot = tag(lot)
    if not db.execute('SELECT 1 FROM media_lots WHERE lot=?', (lot,)).fetchone():
        raise Refusal('unknown-material-lot')
    rows = db.execute('SELECT job,blank,taken_at FROM blank_use WHERE lot=? ORDER BY blank', (lot,))
    return [{'job': job, 'serial': serial, 'taken_at': clock} for job, serial, clock in rows]


def lot_position(db, lot, clock):
    clock = integer(clock, 1, 10**9, 'clock')
    row = db.execute('SELECT kind,capacity,deadline FROM media_lots WHERE lot=?', (tag(lot),)).fetchone()
    if not row:
        raise Refusal('unknown-material-lot')
    kind, capacity, deadline = row
    taken = history(db, lot)
    serials = {item['serial'] for item in taken}
    if serials != set(range(1, len(taken) + 1)) or len(taken) > capacity:
        raise Refusal('broken-material-numbering', lot)
    remaining = capacity - len(taken)
    return {'lot': lot, 'kind': kind, 'clock': clock, 'deadline': deadline, 'history': taken,
            'first_unused': len(taken) + 1 if remaining else None,
            'usable_blanks': remaining if clock <= deadline else 0}


def plan_material(db, kind, clock, requested):
    clock = integer(clock, 1, 10**9, 'clock')
    requested = integer(requested, 1, 5000, 'requested')
    if kind not in ('card', 'film'):
        raise Refusal('unknown-stock-medium')
    eligible = db.execute('''
        SELECT m.lot,m.capacity-COUNT(u.blank),m.deadline FROM media_lots AS m
        LEFT JOIN blank_use AS u ON u.lot=m.lot WHERE m.kind=? AND m.deadline>=?
        GROUP BY m.lot HAVING m.capacity>COUNT(u.blank) ORDER BY m.deadline,m.lot
    ''', (kind, clock))
    projected = []
    pending = requested
    for lot, available, deadline in eligible:
        quantity = min(available, pending)
        projected.append({'lot': lot, 'quantity': quantity, 'deadline': deadline})
        pending -= quantity
        if not pending:
            break
    return {'kind': kind, 'clock': clock, 'requested': requested, 'missing': pending, 'lots': projected}
