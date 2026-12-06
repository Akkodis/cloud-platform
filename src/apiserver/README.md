# 5GMETA Cloud Platform API Server

The Python API server for the 5GMETA Cloud Platform. It is a [Connexion](https://connexion.readthedocs.io/) / Flask application served by uvicorn, exposing the cloud instance, discovery (MEC/tile registry), dataflow catalogue and topic management APIs defined in [`src/openapi_server/openapi/cloudinstance.yaml`](src/openapi_server/openapi/cloudinstance.yaml).

This folder contains the projects used by the cloud-platform, such as the apiserver.

## Run

```bash
cd src
python -m pip install -r requirements-dev.txt   # runtime + dev dependencies
python -m openapi_server                        # serve on http://0.0.0.0:5000
```

The base path is `/api/v1`. A dependency-free liveness endpoint is available at `GET /api/v1/health`.

Real requests require the database/broker environment variables (`DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DATAFLOW_DB_NAME`, `DISCOVERY_DB_NAME`, `KAFKA_IP`, `MONGODB_HOST`, …) — see the `env` section of the apiserver Helm chart values for the full list.

## Test

```bash
cd src
python -m pytest -q        # offline unit tests (no database needed)
ruff check --select E9,F63,F7,F82 .
```

The offline unit tests cover input validation (SQL/ksqlDB injection hardening) and the controller refactor. The legacy generated controller stubs are integration tests requiring a live database and are excluded from the default run (see `pytest.ini`).

## Dependencies

- `src/requirements.txt` — runtime dependencies (compatible version ranges).
- `src/requirements.lock` — exact resolved versions used for reproducible builds and CI.
- `src/requirements-dev.txt` — development/CI tools (pytest, ruff).

## Container image

`src/Dockerfile` builds a `python:3.13-slim` image that installs the pinned lockfile, runs as a non-root user and includes a `HEALTHCHECK` against `/api/v1/health`.

## API examples

Northbound/southbound curl examples are in [`DEV.md`](DEV.md).

## TODO

1. Consolidate the relevant information from the following projects into this README:
   - https://github.com/Akkodis/cloud-instance-api
   - https://github.com/Akkodis/discovery.git
   - dataflow-api
2. Re-draw the diagrams.
