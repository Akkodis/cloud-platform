"""Liveness endpoint.

Returns a static OK without touching the database or any downstream service,
so it can be used by Kubernetes liveness/readiness probes and the Docker
HEALTHCHECK even when MariaDB/Kafka/FerretDB are unavailable. It must stay
cheap and dependency-free.
"""


def get_health():  # noqa: E501
    """Lightweight liveness probe.

    Returns ``{"status": "ok"}`` with HTTP 200. No database or network access.
    """
    return {"status": "ok"}, 200
