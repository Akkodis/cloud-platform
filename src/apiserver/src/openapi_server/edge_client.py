"""Shared client for calling MEC edge APIs through the discovery service.

``types_instances_controller`` used to repeat the same ~20-line "resolve the
``edgeinstance-api`` service from discovery, then call it" block ten times,
with subtle inconsistencies (some calls dropped the port, some disabled TLS,
some ignored the resource id, none set a timeout). This module centralizes that
logic behind a pooled :class:`requests.Session` with timeouts, retries,
consistent TLS verification and a single error-mapping path.

TLS verification is ON by default. For self-signed edge certificates set
``EDGE_CA_BUNDLE`` to a CA bundle path; only set ``EDGE_TLS_VERIFY=false`` as a
last resort in development.
"""
import os
import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

DISCOVERY_URL = os.environ.get(
    "DISCOVERY_URL",
    "http://apiserver.cloud-platform.svc.cluster.local:5000/api/v1",
)
EDGE_SERVICE_NAME = "edgeinstance-api"
DEFAULT_TIMEOUT = float(os.environ.get("EDGE_HTTP_TIMEOUT", "10"))
EDGE_CA_BUNDLE = os.environ.get("EDGE_CA_BUNDLE")
EDGE_VERIFY = os.environ.get("EDGE_TLS_VERIFY", "true").lower() != "false"


class EdgeError(Exception):
    """An error talking to a MEC edge API, carrying the HTTP status to return."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


_session = None


def _get_session():
    global _session
    if _session is None:
        session = requests.Session()
        retry = Retry(
            total=2,
            backoff_factor=0.3,
            status_forcelist=(502, 503, 504),
            allowed_methods=frozenset(["GET", "POST", "PUT", "PATCH", "DELETE"]),
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=20)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        _session = session
    return _session


def _verify():
    if EDGE_CA_BUNDLE:
        return EDGE_CA_BUNDLE
    return EDGE_VERIFY


def resolve_edge_service(mec_id):
    """Return ``(host, port)`` of the edgeinstance-api registered for ``mec_id``.

    Raises :class:`EdgeError` with 404 if the MEC is unknown, or 502 if the edge
    API is not registered / discovery is unreachable.
    """
    url = f"{DISCOVERY_URL}/mec/{mec_id}/nbservices"
    try:
        resp = _get_session().get(
            url, headers={"accept": "application/json"},
            timeout=DEFAULT_TIMEOUT, verify=_verify(),
        )
    except requests.RequestException as exc:
        logger.warning("Discovery unreachable for MEC %s: %s", mec_id, exc)
        raise EdgeError("Failed to reach the discovery service", 502) from exc

    if resp.status_code == 404:
        raise EdgeError("Edge server not found", 404)
    if resp.status_code >= 400:
        raise EdgeError("Discovery service returned an error", 502)

    services = resp.json()
    service = next(
        (s for s in services if s.get("service_name") == EDGE_SERVICE_NAME), None
    )
    if service is None:
        raise EdgeError("Edge Instance API not available in specified server", 502)
    return service["host"], service["port"]


def edge_request(method, mec_id, path, payload=None):
    """Call ``https://<edge>/api/v1<path>`` and return ``(body, status_code)``.

    ``path`` must start with ``/``. The resource id belongs in ``path`` — this
    helper never drops it. Raises :class:`EdgeError` on transport failures.
    """
    host, port = resolve_edge_service(mec_id)
    url = f"https://{host}:{port}/api/v1{path}"
    headers = {"accept": "application/json"}
    kwargs = {"headers": headers, "timeout": DEFAULT_TIMEOUT, "verify": _verify()}
    if payload is not None:
        headers["Content-Type"] = "application/json"
        kwargs["json"] = payload

    try:
        resp = _get_session().request(method, url, **kwargs)
    except requests.RequestException as exc:
        logger.warning("Edge %s %s failed: %s", method, url, exc)
        raise EdgeError("Failed to establish connection with Edge Instance API", 502) from exc

    try:
        body = resp.json()
    except ValueError:
        body = resp.text
    return body, resp.status_code
