"""Discovery database access (MEC registry, tiles, northbound services).

All functions use the pooled, context-managed ``discovery_connection`` from
:mod:`openapi_server.db`, which replaces the previous copy-pasted
``try/except/finally: cnx.close()`` scaffolding (prone to ``UnboundLocalError``
and connection leaks). Errors are logged instead of printed. SQL is fully
parameterized; table names are qualified with the discovery database name.
"""
import json
import logging

import mysql.connector
from flask import jsonify

from openapi_server import db as database
from openapi_server.input_validation import is_valid_tile
from openapi_server.models.mec_instance import MECInstance  # noqa: E501
from openapi_server.models.geolocation_tile import GeolocationTile

logger = logging.getLogger(__name__)


def _dbname():
    return database.discovery_db_name()


def default(o):
    return {k: v for k, v in o.items() if v}


def _db_error(err, context):
    logger.error("Database error in %s: %s", context, err)
    return jsonify({'message': "Something went wrong with the database"}), 400


def check_is_a_tile(tile):
    """True if tile is a digit-only quadkey of zoom 6..18 (never None)."""
    return is_valid_tile(tile)


def delete_mec_from_db(mec_id):
    """Delete a MEC and its tiles/services."""
    logger.info("DELETE MEC %s", mec_id)
    try:
        int(mec_id)
    except (TypeError, ValueError):
        logger.warning("NOT VALID mec_id %s", mec_id)
        return jsonify({'message': "not valid mec_id"}), 400

    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            for table, col in (("`MEC-tile`", "mec_id"), ("`nb_services`", "mec_id"), ("MECservers", "id")):
                cursor.execute(f"DELETE FROM {_dbname()}.{table} WHERE {col}=%s", (mec_id,))
            cursor.close()
            return True
    except mysql.connector.Error as err:
        logger.error("Error deleting mec_id %s: %s", mec_id, err)
        return jsonify({'message': "Error deleting mec_id"}), 400


def get_geovalidity_by_mecid(id):
    """Return the list of tiles for a MEC id."""
    if type(id) != int:
        return None
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            statement = (
                "SELECT mec.id, mec.name, mt.tile as mec_tile "
                f"FROM {_dbname()}.MECservers as mec INNER JOIN {_dbname()}.`MEC-tile` as mt "
                "on mec.id = mt.mec_id where mec.id = %s"
            )
            cursor.execute(statement, (id,))
            reslist = [GeolocationTile(len(mec_tile), mec_tile)
                       for (_id, _name, mec_tile) in cursor]
            cursor.close()
            return reslist
    except mysql.connector.Error as err:
        return _db_error(err, "get_geovalidity_by_mecid")


def _mecinstance_from_row(row, tiles):
    (id, name, lat, lng, organization, resources, sb_services, props) = row
    return MECInstance(id, name, lat, lng, organization,
                       json.JSONDecoder().decode(resources),
                       json.JSONDecoder().decode(sb_services),
                       json.JSONDecoder().decode(props),
                       tiles)


def _tiles_map(cursor, ids):
    """Fetch tiles for many MEC ids in a single query (avoids N+1).

    Returns ``{mec_id: [GeolocationTile, ...]}``.
    """
    result = {}
    if not ids:
        return result
    placeholders = ",".join(["%s"] * len(ids))
    cursor.execute(
        f"SELECT mec_id, tile FROM {_dbname()}.`MEC-tile` WHERE mec_id IN ({placeholders})",
        tuple(ids),
    )
    for mec_id, tile in cursor:
        result.setdefault(mec_id, []).append(GeolocationTile(len(tile), tile))
    return result


def get_mecinstance_by_id(id):
    """Return a MECInstance by id."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT * FROM {_dbname()}.MECservers where id=%s", (str(id),))
            rows = list(cursor)
            tiles = _tiles_map(cursor, [r[0] for r in rows])
            meclist = [default(_mecinstance_from_row(r, tiles.get(r[0], [])).to_dict()) for r in rows]
            cursor.close()
            return meclist
    except mysql.connector.Error as err:
        return _db_error(err, "get_mecinstance_by_id")


def get_locations():
    """Return all tiles available in the MEC registry."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT * FROM {_dbname()}.MECservers")
            rows = list(cursor)
            tiles = _tiles_map(cursor, [r[0] for r in rows])
            tilelist = [t.tile_id for r in rows for t in tiles.get(r[0], [])]
            cursor.close()
            return tilelist
    except mysql.connector.Error as err:
        return _db_error(err, "get_locations")


def get_mecinstances_locations():
    """Return MEC instances with their locations."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT * FROM {_dbname()}.MECservers")
            rows = list(cursor)
            tiles = _tiles_map(cursor, [r[0] for r in rows])
            meclist = [default(MECInstance(r[0], r[1], r[2], r[3], tiles.get(r[0], [])).to_dict())
                       for r in rows]
            cursor.close()
            return meclist
    except mysql.connector.Error as err:
        return _db_error(err, "get_mecinstances_locations")


def get_mecinstances():
    """Return all MEC instances."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT * FROM {_dbname()}.MECservers")
            rows = list(cursor)
            tiles = _tiles_map(cursor, [r[0] for r in rows])
            meclist = [_mecinstance_from_row(r, tiles.get(r[0], [])).to_dict() for r in rows]
            cursor.close()
            return meclist
    except mysql.connector.Error as err:
        return _db_error(err, "get_mecinstances")


def get_mecinstances_by_tile(tile, write=0):
    """Return the MEC instances serving a tile (and nested tiles).

    ``write=1`` indicates the call comes from an add-tile operation.
    """
    if not is_valid_tile(tile):
        logger.warning("Invalid tile rejected: %r", tile)
        return []
    logger.debug("searching for tile %s", tile)
    select_clause = (
        "SELECT mec.id, mec.name, mec.lat, mec.lng, mec.organization, mec.resources, mec.sb_services, mec.props "
        f"FROM {_dbname()}.MECservers as mec INNER JOIN {_dbname()}.`MEC-tile` as mt on mec.id = mt.mec_id "
    )
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            rows = []
            if write == 1:
                cursor.execute(select_clause + "where mt.tile LIKE %s GROUP BY mec.id;", (tile + '%',))
                rows = list(cursor)
            if not rows:
                cursor.execute(select_clause + "where mt.tile LIKE left(%s, length(mt.tile)) GROUP BY mec.id;", (tile,))
                rows = list(cursor)
                if not rows:
                    cursor.execute(select_clause + "where mt.tile LIKE %s GROUP BY mec.id;", (tile + '%',))
                    rows = list(cursor)
            tiles = _tiles_map(cursor, [r[0] for r in rows])
            meclist = [_mecinstance_from_row(r, tiles.get(r[0], [])).to_dict() for r in rows]
            cursor.close()
            return meclist
    except mysql.connector.Error as err:
        return _db_error(err, "get_mecinstances_by_tile")


def delete_tile_from_mec(mec_id, tile):
    """Delete a tile for the specified MEC."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"DELETE FROM {_dbname()}.`MEC-tile` WHERE mec_id=%s and tile=%s",
                           (str(mec_id), tile))
            cursor.close()
            return True
    except mysql.connector.Error as err:
        return _db_error(err, "delete_tile_from_mec")


def check_mec_id_exists(mec_id):
    """True if the mec_id exists."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT id FROM {_dbname()}.MECservers where id=%s", (str(mec_id),))
            exist = cursor.fetchone()
            cursor.close()
            return exist is not None
    except mysql.connector.Error as err:
        return _db_error(err, "check_mec_id_exists")


def check_service_id_exists(mec_id, service_id):
    """True if the service_id exists for the MEC."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT service_id FROM {_dbname()}.nb_services where mec_id=%s and service_id=%s",
                           (mec_id, service_id))
            exist = cursor.fetchone()
            cursor.close()
            return exist is not None
    except mysql.connector.Error as err:
        return _db_error(err, "check_service_id_exists")


def get_tiles_by_mecid(mec_id):
    """Return the tiles of a MEC id."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(
                "SELECT mec.id, mt.tile "
                f"FROM {_dbname()}.MECservers as mec INNER JOIN {_dbname()}.`MEC-tile` as mt "
                "on mec.id = mt.mec_id where mec.id = %s;", (mec_id,))
            res = [tile for (_mec_id, tile) in cursor]
            cursor.close()
            return res
    except mysql.connector.Error as err:
        return _db_error(err, "get_tiles_by_mecid")


def add_tile_mec(mec_id, tile):
    """Add a tile to a MEC. Returns True/False."""
    logger.info("Adding tile %s to mec %s", tile, mec_id)
    if not check_is_a_tile(tile):
        return False
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"INSERT INTO {_dbname()}.`MEC-tile`(mec_id, tile) VALUES( %s, %s )",
                           (str(mec_id), tile))
            cursor.close()
            return True
    except mysql.connector.Error as err:
        logger.error("Error adding tile %s to mec %s: %s", tile, mec_id, err)
        return False


def add_new_mecserver(name="", lat="", lng="", organization="", resources="",
                      sb_services="", props="", geolocation=""):
    """Register a new MEC server. Returns the new id, or -1 on error."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            statement = (
                f"INSERT INTO {_dbname()}.MECservers( name, lat, lng, organization, resources, sb_services, props) "
                "VALUES ( %s, %s, %s, %s, %s, %s, %s)"
            )
            vals = (name, lat, lng, organization,
                    json.JSONEncoder().encode(resources),
                    json.JSONEncoder().encode(sb_services),
                    json.JSONEncoder().encode(props))
            cursor.execute(statement, vals)
            mec_id = cursor.lastrowid
            cursor.close()

        for tile in geolocation:
            add_tile_mec(mec_id, tile["tile-id"])
        return mec_id
    except mysql.connector.Error as err:
        logger.error("Error adding MEC server: %s", err)
        return -1


def add_new_nbservice(mec_id, service_name, host, port, description, props):
    """Add a northbound service to a MEC."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            statement = (
                f"INSERT INTO {_dbname()}.nb_services( mec_id, service_name, host, port, description, props) "
                "VALUES ( %s, %s, %s, %s, %s, %s)"
            )
            vals = (mec_id, service_name, host, port, description, props)
            try:
                cursor.execute(statement, vals)
            except mysql.connector.IntegrityError:
                return jsonify({"message": "Service name already exists, it must be unique"}), 400
            service_id = cursor.lastrowid
            cursor.close()
            return jsonify({'service_id': service_id}), 200
    except mysql.connector.IntegrityError:
        return jsonify({"message": "Service name already exists, it must be unique"}), 400
    except mysql.connector.Error as err:
        return _db_error(err, "add_new_nbservice")


def modify_nbservice(mec_id, service_id, service_name, host, port, description, props):
    """Modify a northbound service."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            statement = (
                f"UPDATE {_dbname()}.nb_services SET service_name=%s, host=%s, port=%s, description=%s, props=%s "
                "WHERE mec_id=%s AND service_id=%s"
            )
            vals = (service_name, host, port, description, props, mec_id, service_id)
            try:
                cursor.execute(statement, vals)
            except mysql.connector.IntegrityError:
                return jsonify({"message": "Service name already exists, it must be unique"}), 400
            cursor.close()
            return True
    except mysql.connector.IntegrityError:
        return jsonify({"message": "Service name already exists, it must be unique"}), 400
    except mysql.connector.Error as err:
        return _db_error(err, "modify_nbservice")


def delete_nbservice(mec_id, service_id):
    """Delete a northbound service."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"DELETE FROM {_dbname()}.nb_services WHERE mec_id=%s AND service_id=%s",
                           (mec_id, service_id))
            cursor.close()
            return True
    except mysql.connector.Error as err:
        return _db_error(err, "delete_nbservice")


def _rows_to_dicts(cursor):
    columns = cursor.description
    result = []
    for value in cursor.fetchall():
        result.append({columns[i][0]: col for i, col in enumerate(value)})
    return result


def get_nbservices(mec_id):
    """Return all northbound services of a MEC."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT * FROM {_dbname()}.nb_services WHERE mec_id=%s", (mec_id,))
            result = _rows_to_dicts(cursor)
            cursor.close()
            return jsonify(result)
    except mysql.connector.Error as err:
        return _db_error(err, "get_nbservices")


def get_nbservice(mec_id, service_id):
    """Return a northbound service of a MEC."""
    try:
        with database.discovery_connection() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"SELECT * FROM {_dbname()}.nb_services WHERE mec_id=%s AND service_id=%s",
                           (mec_id, service_id))
            result = _rows_to_dicts(cursor)
            cursor.close()
            return jsonify(result)
    except mysql.connector.Error as err:
        return _db_error(err, "get_nbservice")
