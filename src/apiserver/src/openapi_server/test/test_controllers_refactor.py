"""Offline unit tests for the discovery/MEC refactor and topic authorization."""
import unittest
from contextlib import contextmanager
from unittest import mock

from flask import Flask

from openapi_server import db as database
from openapi_server.controllers import data_5gmeta_functions as d5
from openapi_server.controllers import mec_services_controller as msc
from openapi_server.controllers import topic_management_controller as tmc


class FakeCursor:
    def __init__(self, fetchone=None, rows=None):
        self._fetchone = fetchone
        self._rows = rows or []
        self.executed = []
        self.description = None
        self.lastrowid = 1

    def execute(self, stmt, params=None):
        self.executed.append((stmt, params))

    def fetchone(self):
        return self._fetchone

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)

    def close(self):
        pass


class FakeCnx:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor

    def commit(self):
        pass

    def close(self):
        pass


class RefactorTestBase(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.ctx = self.app.test_request_context()
        self.ctx.push()

    def tearDown(self):
        self.ctx.pop()

    def patch_db(self, cursor):
        @contextmanager
        def fake():
            yield FakeCnx(cursor)
        return (mock.patch.object(database, "discovery_connection", fake),
                mock.patch.object(database, "discovery_db_name", return_value="disc"))


class DataFunctionsTest(RefactorTestBase):
    def test_check_mec_id_exists(self):
        cur = FakeCursor(fetchone=(1,))
        p1, p2 = self.patch_db(cur)
        with p1, p2:
            self.assertTrue(d5.check_mec_id_exists(1))
        cur = FakeCursor(fetchone=None)
        p1, p2 = self.patch_db(cur)
        with p1, p2:
            self.assertFalse(d5.check_mec_id_exists(1))

    def test_check_service_id_exists(self):
        cur = FakeCursor(fetchone=(7,))
        p1, p2 = self.patch_db(cur)
        with p1, p2:
            self.assertTrue(d5.check_service_id_exists(1, 7))

    def test_invalid_tile_rejected_without_db(self):
        # invalid tile returns [] before any DB access
        self.assertEqual(d5.get_mecinstances_by_tile("'; DROP TABLE x;--"), [])

    def test_add_tile_invalid_returns_false(self):
        self.assertFalse(d5.add_tile_mec(1, "abc"))

    def test_delete_mec_invalid_id_returns_400(self):
        body, status = d5.delete_mec_from_db("not-a-number")
        self.assertEqual(status, 400)

    def test_queries_are_parameterized(self):
        cur = FakeCursor(fetchone=None)
        p1, p2 = self.patch_db(cur)
        with p1, p2:
            d5.check_mec_id_exists("1 OR 1=1")
        stmt, params = cur.executed[0]
        self.assertIn("%s", stmt)
        self.assertNotIn("OR 1=1", stmt)
        self.assertEqual(params, ("1 OR 1=1",))


class MecServicesTest(RefactorTestBase):
    def test_delete_mec_not_found(self):
        with mock.patch.object(msc, "check_mec_id_exists", return_value=False):
            body, status = msc.delete_mec("1")
        self.assertEqual(status, 404)

    def test_delete_mec_ok(self):
        with mock.patch.object(msc, "check_mec_id_exists", return_value=True), \
             mock.patch.object(msc, "delete_mec_from_db", return_value=True):
            body, status = msc.delete_mec("1")
        self.assertEqual(status, 200)

    def test_delete_mec_non_numeric(self):
        body, status = msc.delete_mec("abc")
        self.assertEqual(status, 400)

    def test_get_nbservices_requires_mec(self):
        with mock.patch.object(msc, "check_mec_id_exists", return_value=False):
            body, status = msc.get_nbservices_from_mec("1")
        self.assertEqual(status, 404)


class BatchedTilesTest(RefactorTestBase):
    """get_mecinstances must issue 2 queries (MECs + tiles), not N+1."""

    def test_get_mecinstances_uses_two_queries(self):
        mec_rows = [(1, "m1", 0.0, 0.0, "org", "{}", "[]", "{}"),
                    (2, "m2", 0.0, 0.0, "org", "{}", "[]", "{}"),
                    (3, "m3", 0.0, 0.0, "org", "{}", "[]", "{}")]
        tile_rows = [(1, "120202"), (2, "120203"), (3, "120204")]

        class Cur:
            def __init__(self):
                self.calls = []
                self._results = [mec_rows, tile_rows]
                self.description = None

            def execute(self, stmt, params=None):
                self.calls.append(stmt)

            def __iter__(self):
                return iter(self._results[len(self.calls) - 1])

            def close(self):
                pass

        cur = Cur()

        @contextmanager
        def fake():
            yield FakeCnx(cur)

        with mock.patch.object(database, "discovery_connection", fake), \
             mock.patch.object(database, "discovery_db_name", return_value="disc"):
            result = d5.get_mecinstances()

        self.assertEqual(len(cur.calls), 2)  # one MEC query + one batched tile query
        self.assertIn("IN (%s,%s,%s)", cur.calls[1])
        self.assertEqual(len(result), 3)

    def test_tiles_map_groups_by_mec(self):
        class Cur:
            def __init__(self):
                self.description = None

            def execute(self, stmt, params=None):
                pass

            def __iter__(self):
                return iter([(1, "120202"), (1, "120203"), (2, "121212")])

            def close(self):
                pass

        with mock.patch.object(database, "discovery_db_name", return_value="disc"):
            tiles = d5._tiles_map(Cur(), [1, 2])
            self.assertEqual(len(tiles[1]), 2)
            self.assertEqual(len(tiles[2]), 1)
            self.assertEqual(d5._tiles_map(Cur(), []), {})


class TopicAuthorizationTest(RefactorTestBase):
    def _request(self, user):
        req = mock.MagicMock()
        req.headers = {"X-Userinfo": user}
        return mock.patch.object(tmc.connexion, "request", new=req)

    def test_delete_foreign_topic_forbidden(self):
        with mock.patch.object(tmc, "sanitize_ksql_identifier", side_effect=lambda x: x), \
             self._request("alice"), \
             mock.patch.object(tmc, "topic_exists", return_value=True):
            body, status = tmc.delete_topic("BOB_1000_CITS_SMALL")
        self.assertEqual(status, 403)

    def test_delete_own_topic_passes_ownership(self):
        with mock.patch.object(tmc, "sanitize_ksql_identifier", side_effect=lambda x: x), \
             self._request("alice"), \
             mock.patch.object(tmc, "topic_exists", return_value=False):
            body, status = tmc.delete_topic("ALICE_1000_CITS_SMALL")
        # ownership passed; topic absent -> 404 (not 403)
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
