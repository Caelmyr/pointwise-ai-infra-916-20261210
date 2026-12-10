from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import ProxyHandler, build_opener

from meridian.dispatch.desk import connect, initialize, invoke
from meridian.dispatch.wire import decode, dispatch, server
from meridian.probes import demo
from meridian.values import Refusal
from workshop_case import WorkshopCase


class TestDispatch(WorkshopCase):
    def test_catalog_lists_relevant_desk_operations(self):
        _, routes = dispatch(self.db, 'GET', '/routes')
        self.assertIn('/desk/permit', routes['post'])
        self.assertIn('/desk/read', routes['post'])
        self.assertEqual(dispatch(self.db, 'GET', '/desk/read')[0], 404)

    def test_json_cannot_supply_shadowed_or_nonfinite_fields(self):
        for wire in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"name":"\xff"}'):
            with self.subTest(wire=wire), self.assertRaises(Refusal):
                decode(wire)
        self.assertEqual(dispatch(self.db, 'POST', '/desk/stock', b'{"clock":4}')[0], 200)

    def test_invalid_request_has_stable_status_and_refusal_code(self):
        status, document = dispatch(self.db, 'POST', '/desk/stock', b'{"clock":true}')
        self.assertEqual(status, 422)
        self.assertEqual(document['error'], 'integer-out-of-range')
        self.assertEqual(dispatch(self.db, 'GET', '/healthz?abc=1')[0], 400)

    def test_persisted_demo_can_be_read_with_a_new_connection(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'desk.sqlite'
            with closing(connect(path)) as original:
                initialize(original)
                produced = demo(original)
            with closing(connect(path)) as reopened:
                proof = invoke(reopened, 'receipt', {'job': 'morning-lesson'})
                self.assertEqual(proof, produced['receipt'])
                self.assertEqual(invoke(reopened, 'stock', {'clock': 6})['totals']['card']['used'], 1)
                self.assertEqual(demo(reopened)['plate'], produced['plate'])

    def test_transaction_serializes_two_replayed_exposures(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'live.sqlite'
            with closing(connect(path)) as main:
                initialize(main)
                initial = demo(main)
            payload = {'job': 'morning-lesson', 'token': initial['plate']['token'], 'station': 'bed-one', 'clock': 4}

            def replay(_):
                with closing(connect(path)) as db:
                    return invoke(db, 'expose', payload)

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(replay, range(2))), [initial['plate'], initial['plate']])
            with closing(connect(path)) as end:
                self.assertEqual(invoke(end, 'stock', {'clock': 6})['totals']['card']['used'], 1)

    def test_lightweight_http_health(self):
        with TemporaryDirectory() as temp, server(Path(temp) / 'live.sqlite', '127.0.0.1', 0) as desk:
            thread = Thread(target=desk.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
            thread.start()
            try:
                client = build_opener(ProxyHandler({}))
                with client.open(f'http://127.0.0.1:{desk.server_port}/healthz', timeout=2) as response:
                    self.assertEqual(json.load(response), {'status': 'ready'})
            finally:
                desk.shutdown()
                thread.join(timeout=2)
