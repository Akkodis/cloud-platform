"""Offline unit tests for the apiserver refactor (shared client/DB + fixes).

These run without a database or network by mocking the transport and the
connection context managers.
"""
import unittest
from unittest import mock

import requests

from openapi_server import edge_client
from openapi_server import db as database
from openapi_server.controllers import types_instances_controller as tic
from openapi_server.controllers import dataflow_catalogue_controller as dcc


class FakeResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = str(body)

    def json(self):
        if isinstance(self._body, (dict, list)):
            return self._body
        raise ValueError("not json")


class EdgeClientTest(unittest.TestCase):
    def test_resolve_mec_not_found(self):
        with mock.patch.object(edge_client, "_get_session") as gs:
            gs.return_value.get.return_value = FakeResponse(404, {})
            with self.assertRaises(edge_client.EdgeError) as ctx:
                edge_client.resolve_edge_service(99)
            self.assertEqual(ctx.exception.status, 404)

    def test_resolve_service_missing(self):
        with mock.patch.object(edge_client, "_get_session") as gs:
            gs.return_value.get.return_value = FakeResponse(200, [{"service_name": "other"}])
            with self.assertRaises(edge_client.EdgeError) as ctx:
                edge_client.resolve_edge_service(1)
            self.assertEqual(ctx.exception.status, 502)

    def test_resolve_success(self):
        with mock.patch.object(edge_client, "_get_session") as gs:
            gs.return_value.get.return_value = FakeResponse(
                200, [{"service_name": "edgeinstance-api", "host": "edge", "port": 8443}])
            host, port = edge_client.resolve_edge_service(1)
            self.assertEqual((host, port), ("edge", 8443))

    def test_edge_request_transport_error(self):
        with mock.patch.object(edge_client, "resolve_edge_service", return_value=("edge", 8443)), \
             mock.patch.object(edge_client, "_get_session") as gs:
            gs.return_value.request.side_effect = requests.ConnectionError("boom")
            with self.assertRaises(edge_client.EdgeError) as ctx:
                edge_client.edge_request("GET", 1, "/types")
            self.assertEqual(ctx.exception.status, 502)

    def test_edge_request_url_includes_port_and_path(self):
        with mock.patch.object(edge_client, "resolve_edge_service", return_value=("edge", 8443)), \
             mock.patch.object(edge_client, "_get_session") as gs:
            gs.return_value.request.return_value = FakeResponse(200, {"ok": True})
            body, status = edge_client.edge_request("GET", 1, "/instances/42")
            url = gs.return_value.request.call_args[0][1]
            self.assertEqual(url, "https://edge:8443/api/v1/instances/42")
            self.assertEqual(status, 200)


class InstanceIdForwardingTest(unittest.TestCase):
    """Regression: get/delete instance used to drop the instance_id."""

    def _capture(self, fn, *args):
        with mock.patch.object(tic, "edge_request", return_value=({}, 200)) as er:
            fn(*args)
            return er.call_args[0]  # (method, mec_id, path, payload)

    def test_get_instance_forwards_id(self):
        method, mec_id, path, _ = self._capture(tic.get_instance, 1, 42)
        self.assertEqual(path, "/instances/42")

    def test_delete_instance_forwards_id(self):
        method, mec_id, path, _ = self._capture(tic.delete_instance, 1, 42)
        self.assertEqual(method, "DELETE")
        self.assertEqual(path, "/instances/42")

    def test_edge_error_maps_to_status(self):
        with mock.patch.object(tic, "edge_request",
                               side_effect=edge_client.EdgeError("Edge server not found", 404)):
            body, status = tic.get_types(1)
            self.assertEqual(status, 404)


class DataflowCatalogueTest(unittest.TestCase):
    """Use a real in-memory SQLite table to exercise the actual SQL."""

    def setUp(self):
        import sqlalchemy as sdb
        self.engine = sdb.create_engine("sqlite://")
        metadata = sdb.MetaData()
        self.dataflows = sdb.Table(
            "dataflows", metadata,
            sdb.Column("dataflowId", sdb.Integer, primary_key=True),
            sdb.Column("dataType", sdb.String),
            sdb.Column("counter", sdb.Integer, default=0),
        )
        metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            conn.execute(self.dataflows.insert().values(dataflowId=5, dataType="cits", counter=3))
        self._p1 = mock.patch.object(database, "get_engine", return_value=self.engine)
        self._p2 = mock.patch.object(database, "get_table", return_value=self.dataflows)
        self._p1.start()
        self._p2.start()

    def tearDown(self):
        self._p1.stop()
        self._p2.stop()

    def test_get_data_flows_empty_returns_list(self):
        result = dcc.get_data_flows("no-such-type")
        self.assertIsInstance(result, list)
        self.assertEqual(result, [])

    def test_get_data_flows_returns_ids(self):
        self.assertEqual(dcc.get_data_flows("cits"), [5])

    def test_count_matches(self):
        self.assertEqual(dcc.count_data_flows("cits"), 1)
        self.assertEqual(dcc.count_data_flows("no-such-type"), 0)

    def test_counter_is_atomic(self):
        dcc.increase_interested_parties_counter(5)
        dcc.increase_interested_parties_counter(5)
        dcc.decrease_interested_parties_counter(5)
        with self.engine.connect() as conn:
            import sqlalchemy as sdb
            row = conn.execute(
                sdb.select(self.dataflows.c.counter).where(self.dataflows.c.dataflowId == 5)
            ).fetchone()
        self.assertEqual(row[0], 4)  # 3 + 1 + 1 - 1


if __name__ == "__main__":
    unittest.main()
