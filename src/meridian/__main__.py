"""Command-line tools for the night class print bench."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

from meridian.dispatch.desk import READ, WRITE, connect, import_folio, initialize, invoke, seed_lots
from meridian.dispatch.wire import decode, server
from meridian.probes import bench, demo, fuzz
from meridian.values import Refusal


def commands():
    root = argparse.ArgumentParser(prog='meridian')
    root.add_argument('--db', default='var/meridian.sqlite')
    sub = root.add_subparsers(dest='command', required=True)
    sub.add_parser('demo')
    sub.add_parser('stock-room')
    imported = sub.add_parser('load')
    imported.add_argument('file', type=Path)
    desk = sub.add_parser('desk')
    desk.add_argument('action', choices=sorted(READ.keys() | WRITE.keys()))
    desk.add_argument('message', nargs='?', default='-')
    test = sub.add_parser('bench')
    test.add_argument('--runs', type=int, default=30)
    test.add_argument('--rows', type=int, default=61)
    test = sub.add_parser('fuzz')
    test.add_argument('--seed', type=int, default=71)
    test.add_argument('--rounds', type=int, default=100)
    live = sub.add_parser('serve')
    live.add_argument('--host', default='127.0.0.1')
    live.add_argument('--port', type=int, default=19380)
    return root


def run(args):
    if args.command == 'bench':
        return bench(args.runs, args.rows)
    if args.command == 'fuzz':
        return fuzz(args.seed, args.rounds)
    if args.command == 'serve':
        with server(args.db, args.host, args.port) as desk:
            print(json.dumps({'listening': desk.server_address[1]}), flush=True)
            desk.serve_forever()
        return None
    with closing(connect(args.db)) as db:
        initialize(db)
        if args.command == 'demo':
            return demo(db)
        if args.command == 'load':
            return import_folio(db, decode(args.file.read_bytes()))
        if args.command == 'stock-room':
            return seed_lots(db)
        wire = sys.stdin.buffer.read() if args.message == '-' else args.message.encode('utf-8')
        return invoke(db, args.action, decode(wire))


def main():
    try:
        result = run(commands().parse_args())
    except (Refusal, OSError) as exc:
        reason = exc.reason if isinstance(exc, Refusal) else 'workspace-unavailable'
        print(json.dumps({'error': reason, 'detail': str(exc)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
