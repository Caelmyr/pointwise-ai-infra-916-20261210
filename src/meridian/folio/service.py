"""Registered folio shards remain tied to their original calibration run."""
from collections import defaultdict
import json

from meridian.folio.forms import Header, Shard, Witness, brief_limit
from meridian.values import Refusal, fingerprint, same_record, tag, text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS folios (
  name TEXT NOT NULL, run TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(name,run)
);
CREATE TABLE IF NOT EXISTS readings (
  name TEXT NOT NULL, run TEXT NOT NULL, shard TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(name,run,shard), FOREIGN KEY(name,run) REFERENCES folios(name,run)
);
CREATE TABLE IF NOT EXISTS folio_conflicts (
  name TEXT NOT NULL, run TEXT NOT NULL, shard TEXT NOT NULL, digest TEXT NOT NULL,
  PRIMARY KEY(name,run,shard,digest), FOREIGN KEY(name,run) REFERENCES folios(name,run)
);
'''


def declare(db, data):
    header = Header.parse(data)
    key = (header.folio, header.run)
    body = text(header.document())
    old = db.execute('SELECT body FROM folios WHERE name=? AND run=?', key).fetchone()
    if old:
        same_record(old[0], body, 'folio-registration-changed')
    else:
        db.execute('INSERT INTO folios VALUES (?,?,?)', (*key, body))
    return header.document()


def header_for(db, folio, run):
    entry = db.execute('SELECT body FROM folios WHERE name=? AND run=?', (tag(folio), tag(run))).fetchone()
    if not entry:
        raise Refusal('unknown-folio-run')
    return Header.parse(json.loads(entry[0]))


def append(db, data):
    shard = Shard.parse(data)
    header = header_for(db, shard.folio, shard.run)
    if shard.name not in header.shards:
        raise Refusal('unregistered-shard')
    key = (shard.folio, shard.run, shard.name)
    active = shard.document()
    body = text(active)
    old = db.execute('SELECT body FROM readings WHERE name=? AND run=? AND shard=?', key).fetchone()
    if old and old[0] != body:
        db.execute('INSERT OR IGNORE INTO folio_conflicts VALUES (?,?,?,?)', (*key, fingerprint(active)))
        condition = 'conflict'
    elif old:
        condition = 'repeat'
    else:
        db.execute('INSERT INTO readings VALUES (?,?,?,?)', (*key, body))
        condition = 'stored'
    return {'shard': shard.name, 'active': len(active), 'state': condition}


def evidence(db, folio, run):
    header = header_for(db, folio, run)
    key = (header.folio, header.run)
    fragments = db.execute('SELECT shard,body FROM readings WHERE name=? AND run=? ORDER BY shard', key).fetchall()
    conflict_shards = db.execute('SELECT DISTINCT shard FROM folio_conflicts WHERE name=? AND run=? ORDER BY shard', key)
    conflicts = [name for (name,) in conflict_shards]
    seen = {}
    blocked = set()
    for _, body in fragments:
        for candidate in map(Witness.parse, json.loads(body)):
            old = seen.setdefault(candidate.record, candidate)
            if old != candidate:
                blocked.add(candidate.record)
    by_source = defaultdict(list)
    for row in seen.values():
        by_source[row.source].append(row)
    for group in by_source.values():
        if len({row.sigma for row in group}) > 1:
            blocked.update(row.record for row in group)
    present = {name for name, _ in fragments}
    document = [seen[key].document() for key in sorted(seen)]
    return {
        'header': header, 'rows': tuple(seen[key] for key in sorted(seen)),
        'received': len(present), 'missing': sorted(set(header.shards) - present),
        'record_conflicts': sorted(blocked), 'shard_conflicts': conflicts,
        'digest': fingerprint([header.folio, header.run, str(header.early), str(header.late), document]),
    }


def folio_list(db, limit=30):
    limit = brief_limit(limit)
    rows = db.execute('SELECT name,run FROM folios ORDER BY name,run LIMIT ?', (limit,))
    return [{'folio': folio, 'run': run} for folio, run in rows]
