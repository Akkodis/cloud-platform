"""Instance-type and pipeline-instance operations, proxied to the MEC edge API.

All operations resolve the target MEC's ``edgeinstance-api`` through discovery
and forward the request. The shared :mod:`openapi_server.edge_client` handles
service resolution, timeouts, TLS and error mapping, so each handler below is a
thin, readable wrapper. Resource ids are always forwarded (the previous
implementation silently dropped ``instance_id`` on get/delete).
"""
import logging

from openapi_server.edge_client import edge_request, EdgeError

logger = logging.getLogger(__name__)


def _call(method, mec_id, path, payload=None):
    try:
        body, status = edge_request(method, mec_id, path, payload)
        return body, status
    except EdgeError as exc:
        return str(exc), exc.status


def post_type(payload, mec_id):  # noqa: E501
    """Add a new instance type in a specific MEC."""
    return _call("POST", mec_id, "/types", payload)


def get_types(mec_id):  # noqa: E501
    """Get instance types in a specific MEC."""
    return _call("GET", mec_id, "/types")


def get_type(mec_id, type_id):  # noqa: E501
    """Get an instance type in a specific MEC."""
    return _call("GET", mec_id, f"/types/{type_id}")


def patch_type(payload, mec_id, type_id):  # noqa: E501
    """Update an instance type in a specific MEC."""
    return _call("PATCH", mec_id, f"/types/{type_id}", payload)


def delete_type(mec_id, type_id):  # noqa: E501
    """Delete an instance type in a specific MEC."""
    return _call("DELETE", mec_id, f"/types/{type_id}")


def get_instances(mec_id):  # noqa: E501
    """Get the deployed instances in a specific MEC."""
    return _call("GET", mec_id, "/instances")


def post_instance(payload, mec_id):  # noqa: E501
    """Deploy a pipeline instance in a specific MEC."""
    return _call("POST", mec_id, "/instances", payload)


def get_instance(mec_id, instance_id):  # noqa: E501
    """Get a specific instance information in a specific MEC."""
    return _call("GET", mec_id, f"/instances/{instance_id}")


def delete_instance(mec_id, instance_id):  # noqa: E501
    """Delete an instance in a specific MEC."""
    return _call("DELETE", mec_id, f"/instances/{instance_id}")
