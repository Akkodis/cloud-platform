"""Dataflow catalogue queries (dataflowdb, SQLAlchemy Core).

Uses the pooled, context-managed connections from :mod:`openapi_server.db`.
Fixes versus the previous implementation:

* the interested-parties counter is updated atomically (``counter = counter +/- 1``)
  and committed, instead of a non-atomic read-modify-write under ``READ UNCOMMITTED``;
* ``get_data_flows`` always returns a list (it used to return a dict when empty,
  which made ``count_data_flows`` report ``1`` for zero matches);
* ``count_data_flows`` issues a real ``COUNT`` instead of fetching every id;
* ``extra_parameters`` defaults to ``None`` safely;
* the invalid ``.where([col] == value)`` list comparison is corrected.
"""
import logging

import sqlalchemy as db

from openapi_server import db as database
from openapi_server.models.data_flow import DataFlow  # noqa: E501
from openapi_server.models.data_info import DataInfo
from openapi_server.models.data_type_info import DataTypeInfo
from openapi_server.models.data_source_info import DataSourceInfo
from openapi_server.models.license_info import LicenseInfo
from openapi_server.models.source_location_info import SourceLocationInfo

logger = logging.getLogger(__name__)


def _dataflows():
    return database.get_table("dataflows")


def change_inserted_number(dataflow_id, value: int):
    """Atomically increment/decrement the interested-parties counter."""
    dataflows = _dataflows()
    with database.dataflow_connection() as conn:
        conn.execute(
            db.update(dataflows)
            .where(dataflows.c.dataflowId == dataflow_id)
            .values(counter=dataflows.c.counter + value)
        )


def increase_interested_parties_counter(dataflow_id):
    change_inserted_number(dataflow_id, 1)


def decrease_interested_parties_counter(dataflow_id):
    change_inserted_number(dataflow_id, -1)


def _apply_filters(query, data_type, data_sub_type=None, data_format=None,
                   country=None, quadkey=None, source_id=None, source_type=None,
                   license_type=None, license_geo_limit=None, extra_parameters=None):
    dataflows = _dataflows()
    query = query.where(dataflows.c.dataType == data_type)
    if data_sub_type:
        query = query.where(dataflows.c.dataSubType == data_sub_type)
    if data_format:
        query = query.where(dataflows.c.dataFormat == data_format)
    if country:
        query = query.where(dataflows.c.locationCountry == country)
    if quadkey:
        query = query.where(dataflows.c.locationQuadkey.startswith(quadkey))
    if source_id:
        query = query.where(dataflows.c.sourceId == source_id)
    if source_type:
        query = query.where(dataflows.c.sourceType == source_type)
    if license_type:
        query = query.where(dataflows.c.licenseType == license_type)
    if license_geo_limit:
        query = query.where(dataflows.c.licenseGeolimit == license_geo_limit)

    for key, value in (extra_parameters or {}).items():
        pieces = key.split(",")
        field = pieces[0]
        json_value = db.func.json_extract(dataflows.c.extraAttributes, "$." + field)
        if len(pieces) == 1:
            if str(value).isnumeric():
                query = query.where(json_value == int(value))
            else:
                query = query.where(json_value == value)
        elif pieces[1] == "max":
            query = query.where(json_value <= int(value))
        elif pieces[1] == "min":
            query = query.where(json_value >= int(value))
    return query


def get_data_flows(data_type, data_sub_type=None, data_format=None, country=None,
                   quadkey=None, source_id=None, source_type=None, license_type=None,
                   license_geo_limit=None, extra_parameters=None):  # noqa: E501
    """Return the list of dataflow ids matching the query (always a list)."""
    dataflows = _dataflows()
    query = _apply_filters(
        db.select(dataflows.c.dataflowId), data_type, data_sub_type, data_format,
        country, quadkey, source_id, source_type, license_type, license_geo_limit,
        extra_parameters,
    )
    with database.dataflow_connection() as conn:
        result = conn.execute(query).fetchall()
    return [row.dataflowId for row in result]


def count_data_flows(data_type, data_sub_type=None, data_format=None, country=None,
                     quadkey=None, source_id=None, source_type=None, license_type=None,
                     license_geo_limit=None, extra_parameters=None):  # noqa: E501
    """Return the number of dataflows matching the query (SQL COUNT)."""
    dataflows = _dataflows()
    query = _apply_filters(
        db.select(db.func.count()).select_from(dataflows), data_type, data_sub_type,
        data_format, country, quadkey, source_id, source_type, license_type,
        license_geo_limit, extra_parameters,
    )
    with database.dataflow_connection() as conn:
        return conn.execute(query).scalar() or 0


def get_metadata(data_flow_id):  # noqa: E501
    """Return the metadata of the chosen dataflow."""
    dataflows = _dataflows()
    query = db.select(dataflows).where(dataflows.c.dataflowId == data_flow_id)
    with database.dataflow_connection() as conn:
        result = conn.execute(query).fetchone()
    if result is None:
        return {"error": "Item not found"}, 404

    m = result._mapping
    dataTypeInfo = DataTypeInfo(m["dataType"], m["dataSubType"])
    dataInfo = DataInfo(m["dataflowDirection"], m["dataFormat"],
                        m["dataSampleRate"], m["extraAttributes"])
    licenseInfo = LicenseInfo(m["licenseType"], m["licenseGeolimit"])
    sourceLocationInfo = SourceLocationInfo(m["locationCountry"],
                                            m["locationLatitude"],
                                            m["locationLongitude"],
                                            m["locationQuadkey"])
    dataSourceInfo = DataSourceInfo(m["sourceId"], m["sourceType"],
                                    m["timeRegistration"], m["timeLastUpdate"],
                                    m["timeZone"], m["timeStratumLevel"],
                                    sourceLocationInfo)
    return DataFlow(data_flow_id, dataTypeInfo, dataInfo, licenseInfo,
                    dataSourceInfo, m["quality"])


def get_datatypes(quadkey):
    dataflows = _dataflows()
    query = (db.select(dataflows.c.dataType).distinct()
             .where(dataflows.c.locationQuadkey.startswith(quadkey)))
    with database.dataflow_connection() as conn:
        result = conn.execute(query).fetchall()
    return [row.dataType for row in result]


def get_possible_value(data_type):  # noqa: E501
    """Return the possible values of each field for a specific dataType."""
    dataflows = _dataflows()
    skip = {dataflows.c.timeLastUpdate, dataflows.c.timeRegistration,
            dataflows.c.dataflowId, dataflows.c.dataType}
    result = {}
    with database.dataflow_connection() as conn:
        for field in dataflows.columns:
            if field in skip:
                continue
            query = (db.select(field).distinct()
                     .where(dataflows.c.dataType == data_type))
            rows = conn.execute(query).fetchall()
            result[field.key] = [row._mapping[field.key] for row in rows]
    return result
