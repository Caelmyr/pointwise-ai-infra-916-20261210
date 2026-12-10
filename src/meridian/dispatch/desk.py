"""Transactions and desk routing shared by command and HTTP callers."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from meridian.budget import service as calculus
from meridian.folio import service as ledger
from meridian.lightbox import service as claims
from meridian.platen import service as press
from meridian.requisition import service as counter
from meridian.supplies import service as stock
from meridian.values import Refusal, object_keys


SCHEMAS = (ledger.SCHEMA, calculus.SCHEMA, stock.SCHEMA, counter.SCHEMA, press.SCHEMA, claims.SCHEMA)
WRITE = {
    'folio': ledger.declare, 'fragment': ledger.append, 'attest': calculus.attest,
    'enroll': stock.enroll, 'requisition': counter.submit, 'permit': counter.authorize,
    'expose': press.expose, 'pickup': claims.collect,
}


def variance(db, data):
    object_keys(data, ('folio', 'run', 'limits'), ('stamp',))
    return calculus.report(db, data['folio'], data['run'], data['limits'], data.get('stamp'))


def only(key, handler):
    def route(db, data):
        object_keys(data, (key,))
        return handler(db, data[key])
    return route


def proof(db, data):
    object_keys(data, ('job',), ('stamp',))
    return counter.review_status(db, data['job'], data.get('stamp'))


def ordered_params(handler, *fields):
    def route(db, data):
        object_keys(data, fields)
        return handler(db, *(data[key] for key in fields))
    return route


READ = {
    'report': variance, 'stock': only('clock', stock.tally), 'lot-history': only('lot', stock.history),
    'proof': proof, 'manifest': only('label', press.read_manifest), 'read': claims.read,
    'receipt': only('job', claims.receipt), 'incoming': only('teacher', claims.awaiting),
    'queue': lambda db, data: _queue(db, data),
    'folios': only('limit', ledger.folio_list), 'source': ordered_params(calculus.describe_sources, 'folio', 'run', 'source'),
    'paper-trace': ordered_params(stock.lot_position, 'lot', 'clock'),
    'paper-plan': ordered_params(stock.plan_material, 'kind', 'clock', 'requested'),
    'signed-proof': only('job', counter.evidence_sheet), 'deadlines': ordered_params(counter.deadline_sheet, 'teacher', 'clock'),
    'preview': only('job', press.inspection_preview), 'journey': ordered_params(press.machine_record, 'label', 'step'),
    'press-journal': ordered_params(press.journal, 'first', 'last'),
    'compare-prints': ordered_params(claims.compare_prints, 'first', 'second'),
    'pickup-log': ordered_params(claims.closeout, 'teacher', 'start', 'stop'),
    'aperture': ordered_params(claims.aperture_read, 'job', 'claim', 'low', 'high'),
}


def _queue(db, data):
    object_keys(data, ())
    return press.press_queue(db)


def connect(path):
    if str(path) != ':memory:':
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None, timeout=4)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA journal_mode=WAL')
    return db


def initialize(db):
    for schema in SCHEMAS:
        db.executescript(schema)


@contextmanager
def transaction(db, writing=False):
    db.execute('BEGIN IMMEDIATE' if writing else 'BEGIN')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def invoke(db, action, raw):
    handler = WRITE.get(action) or READ.get(action)
    if not handler:
        raise Refusal('unknown-desk-action', action)
    with transaction(db, writing=action in WRITE):
        return handler(db, raw)


def import_folio(db, data):
    object_keys(data, ('header', 'fragments'))
    if not isinstance(data['fragments'], list):
        raise Refusal('invalid-fragment-manifest')
    with transaction(db, writing=True):
        header = ledger.declare(db, data['header'])
        result = []
        for raw in data['fragments']:
            object_keys(raw, ('shard', 'slots'))
            result.append(ledger.append(db, {**raw, 'folio': header['folio'], 'run': header['run']}))
    return {'header': header, 'fragments': result}


def seed_lots(db):
    with transaction(db, writing=True):
        return stock.intake_manifest(stock.enroll, db, {'lots': list(stock.DEFAULT_LOTS)})
