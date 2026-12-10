"""Bounded JSON messages from the teaching and print stations."""
from contextlib import closing
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from socket import timeout
import sqlite3
from urllib.parse import urlsplit

from meridian.dispatch.desk import READ, WRITE, connect, initialize, invoke
from meridian.values import Refusal


MAX_BYTES = 2 * 1024 * 1024


def reject_duplicate_pairs(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise Refusal('duplicate-json-field', key)
        data[key] = value
    return data


def invalid_constant(name):
    raise Refusal('nonfinite-json-value', name)


def decode(raw):
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicate_pairs, parse_constant=invalid_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise Refusal('invalid-json') from exc


def catalog():
    return {'get': ['/healthz', '/routes'], 'post': ['/desk/' + name for name in sorted(WRITE.keys() | READ.keys())]}


def dispatch(db, method, path, body=b''):
    target = urlsplit(path)
    if target.query or target.fragment:
        return HTTPStatus.BAD_REQUEST, {'error': 'unexpected-route-suffix'}
    if method == 'GET' and target.path == '/healthz':
        db.execute('SELECT 1 FROM folios LIMIT 1').fetchone()
        return HTTPStatus.OK, {'status': 'ready'}
    if method == 'GET' and target.path == '/routes':
        return HTTPStatus.OK, catalog()
    if method != 'POST' or target.path not in catalog()['post']:
        return HTTPStatus.NOT_FOUND, {'error': 'unknown-route'}
    try:
        return HTTPStatus.OK, invoke(db, target.path.removeprefix('/desk/'), decode(body))
    except Refusal as exc:
        return HTTPStatus.UNPROCESSABLE_ENTITY, {'error': exc.reason, 'detail': str(exc)}


def handler_for(path):
    class Handler(BaseHTTPRequestHandler):
        def answer(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.route()

        def do_POST(self):
            if self.headers.get_content_type() != 'application/json':
                self.answer(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {'error': 'json-required'})
                return
            try:
                size = int(self.headers.get('Content-Length', ''))
            except ValueError:
                size = -1
            if size < 0 or size > MAX_BYTES:
                self.answer(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {'error': 'request-size-out-of-range'})
                return
            self.connection.settimeout(3)
            try:
                body = self.rfile.read(size)
            except timeout:
                self.answer(HTTPStatus.REQUEST_TIMEOUT, {'error': 'request-body-timeout'})
                return
            self.route(body)

        def route(self, body=b''):
            try:
                with closing(connect(path)) as db:
                    [status, data] = dispatch(db, self.command, self.path, body)
            except sqlite3.OperationalError:
                status, data = HTTPStatus.SERVICE_UNAVAILABLE, {'error': 'desk-storage-unavailable'}
            self.answer(status, data)

        def log_message(self, *_):
            return

    return Handler


def server(path, host, port):
    with closing(connect(path)) as db:
        initialize(db)
    return ThreadingHTTPServer((host, port), handler_for(path))
