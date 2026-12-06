"""MEC registry and northbound-service management (discoverydb).

Thin orchestration over :mod:`openapi_server.controllers.data_5gmeta_functions`.
The repeated "does the MEC / service exist?" guards are centralized in
:func:`_require_mec` / :func:`_require_service`, and logging replaces the
previous ``print`` debugging.
"""
import logging

import connexion
from flask import jsonify

from openapi_server.models.mec_instance import MECInstance
from openapi_server.models.nb_service import NBService  # noqa: E501
from openapi_server.controllers.data_5gmeta_functions import (
    check_is_a_tile,
    check_mec_id_exists,
    check_service_id_exists,
    delete_mec_from_db,
    delete_tile_from_mec,
    delete_nbservice,
    get_mecinstances,
    get_mecinstance_by_id,
    get_mecinstances_by_tile,
    get_mecinstances_locations,
    get_locations,
    get_nbservice,
    get_nbservices,
    add_new_mecserver,
    add_tile_mec,
    add_new_nbservice,
    modify_nbservice,
)

logger = logging.getLogger(__name__)


def _valid_mec_id(mec_id):
    if mec_id is None:
        return jsonify({'message': 'Incorrect mec_id ', 'mec_id': mec_id}), 400
    try:
        int(mec_id)
    except (TypeError, ValueError):
        return jsonify({'message': 'MEC must be a number', 'mec_id': mec_id}), 400
    return None


def _require_mec(mec_id):
    """Return an error response if the MEC does not exist, else None."""
    if not check_mec_id_exists(mec_id):
        logger.debug("MEC ID NOT EXISTS: %s", mec_id)
        return jsonify({'message': "MEC ID NOT EXISTS"}), 404
    return None


def _require_service(mec_id, service_id):
    err = _require_mec(mec_id)
    if err:
        return err
    if not check_service_id_exists(mec_id, service_id):
        logger.debug("SERVICE ID NOT EXISTS IN MEC %s: %s", mec_id, service_id)
        return jsonify({"message": "SERVICE ID NOT EXISTS IN SPECIFIED MEC ID",
                        "mec_id": mec_id, "service_id": service_id}), 404
    return None


def delete_mec(mec_id):  # noqa: E501
    """Delete a MEC."""
    err = _valid_mec_id(mec_id)
    if err:
        return err
    if not check_mec_id_exists(mec_id):
        return jsonify({'message': 'MEC does not exists', 'mec_id': mec_id}), 404
    delete_mec_from_db(mec_id)
    return jsonify({'message': 'MEC deleted', 'mec_id': mec_id}), 200


def delete_tile_mec(mec_id, tile):  # noqa: E501
    """Delete a serving tile from a MEC instance."""
    if mec_id is None:
        return jsonify({'message': 'Incorrect MEC ID', 'mec_id': mec_id}), 400
    if tile is None:
        return jsonify({'message': 'Incorrect Tile', 'tile': tile}), 401
    if not check_mec_id_exists(mec_id):
        return jsonify({'message': 'MEC ID does not exists', 'tile': tile, 'mec_id': mec_id}), 404

    mecinstance = get_mecinstances_by_tile(tile)
    if len(mecinstance) == 0:
        return jsonify({'message': 'Tile does not exists', 'tile': tile, 'mec_id': mec_id}), 404
    if int(mecinstance[0].id) == int(mec_id):
        if delete_tile_from_mec(mec_id, tile):
            return jsonify({'message': 'Tile deleted', 'tile': tile, 'mec_id': mec_id}), 200
        return jsonify({'message': 'Tile not deleted', 'tile': tile, 'mec_id': mec_id}), 401
    return jsonify({'message': 'Incorrect tile or MEC ID', 'tile': tile, 'mec_id': mec_id}), 400


def get_mecs():  # noqa: E501
    """Get all serving MEC servers."""
    return get_mecinstances()


def get_mec(mec_id):  # noqa: E501
    """Get a serving MEC server."""
    err = _valid_mec_id(mec_id)
    if err:
        return err
    if not check_mec_id_exists(mec_id):
        return jsonify({'message': 'MEC does not exists', 'mec_id': mec_id}), 404
    return get_mecinstance_by_id(mec_id)


def get_mec_locations():  # noqa: E501
    """Get serving MEC servers with their locations."""
    return get_mecinstances_locations()


def get_tiles():  # noqa: E501
    """Get list of tiles."""
    return get_locations()


def get_mec_tile(tile):  # noqa: E501
    """Find serving MEC in a tile."""
    return get_mecinstances_by_tile(tile)


def post_mec(body):  # noqa: E501
    """Register a MEC instance in the discovery service."""
    mec_id = -1
    if connexion.request.mimetype == "application/json":
        mec_id = add_new_mecserver(body['name'], body['lat'], body['lng'],
                                   body['organization'], body['resources'],
                                   body['sb_services'], body['props'], body['geolocation'])
    if mec_id == -1:
        return "Error cannot add the new record.", 404
    return jsonify({'mec_id': str(mec_id)}), 200


def post_tile_mec(mec_id, tile):  # noqa: E501
    """Add serving tile to a MEC instance."""
    if mec_id is None or tile is None:
        return jsonify({'message': 'Incorrect Tile or mec id type'}), 200
    if not check_is_a_tile(tile):
        return jsonify({'message': 'Incorrect Tile'}), 200
    if not check_mec_id_exists(mec_id):
        return jsonify({'message': 'Mec id does not exists'}), 404

    returned_tiles = get_mecinstances_by_tile(tile, 1)
    if len(returned_tiles) == 0:
        if add_tile_mec(mec_id, tile):
            return jsonify({'message': 'Added'}), 200
        return jsonify({'message': 'Not added'}), 400

    for ctile in returned_tiles:
        for geolocation in ctile.geolocation:
            if str(tile) == geolocation.tile_id:
                return jsonify({'message': 'Tile was added to a previous MEC'}), 400
            elif str(tile) in str(geolocation.tile_id):
                return jsonify({'message': 'Tile requested contains an existing tile'}), 400
            elif str(geolocation.tile_id) in str(tile):
                return jsonify({'message': 'Tile is defined inside a previous defined tile'}), 400
    return jsonify({'message': 'Tile was added to a previous MEC'}), 400


def update_mec(body, tile):
    """Updates or create a Service in the registry with form data."""
    res = ""
    if connexion.request.mimetype == "application/json":
        body = MECInstance.from_dict(body)
        res = "Modified/Create MEC " + body['id'] + " org: " + body['organization'] + " adding tile " + tile
        mec_id = int(body['id'])
        logger.info(res)

        if type(mec_id) != int or tile is None:
            return jsonify({'message': "Incorrect Tile or mec Id type"}), 404
        if not check_is_a_tile(tile):
            return jsonify({'message': "Incorrect Tile"}), 401
        if not check_mec_id_exists(mec_id):
            mec_id = add_new_mecserver("" + body.name, 0.0, 0.0, "")
        if post_tile_mec(mec_id, tile):
            return jsonify({"message": "Tile added to MEC", "mec_id": mec_id, "tile": tile}), 200
        return jsonify({'message': "Not deleted"}), 401

    if res == "":
        return jsonify({'message': "error"}), 400
    return res, 200


def add_nbservice_to_mec(mec_id, body=None):  # noqa: E501
    """Add a northbound service information to a MEC."""
    err = _require_mec(mec_id)
    if err:
        return err
    return add_new_nbservice(mec_id, body['service_name'], body['host'],
                             body['port'], body['description'], body['props'])


def delete_nbservice_in_mec(mec_id, service_id):  # noqa: E501
    """Delete a northbound service in a MEC."""
    err = _require_service(mec_id, service_id)
    if err:
        return err
    if delete_nbservice(mec_id, service_id):
        return jsonify({"message": "Service deleted", "mec_id": mec_id, "service_id": service_id}), 200
    return jsonify({"message": "Service could not be deleted", "mec_id": mec_id, "service_id": service_id}), 400


def get_nbservice_from_mec(mec_id, service_id):  # noqa: E501
    """Get a northbound service from a MEC."""
    err = _require_service(mec_id, service_id)
    if err:
        return err
    return get_nbservice(mec_id, service_id)


def get_nbservices_from_mec(mec_id):  # noqa: E501
    """Get a northbound service information from a MEC."""
    err = _require_mec(mec_id)
    if err:
        return err
    return get_nbservices(mec_id)


def modify_nbservice_in_mec(mec_id, service_id, body=None):  # noqa: E501
    """Modify a northbound service in a MEC."""
    err = _require_service(mec_id, service_id)
    if err:
        return err
    if connexion.request.mimetype == "application/json":
        body = NBService.from_dict(body)  # noqa: E501
    if modify_nbservice(mec_id, service_id, body.service_name, body.host,
                        body.port, body.description, body.props):
        return jsonify({'service_id': service_id, "message": "updated"}), 200
    return jsonify({'message': "Not deleted"}), 400
