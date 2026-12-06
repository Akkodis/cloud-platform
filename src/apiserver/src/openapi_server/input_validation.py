"""Input validation helpers (pure functions, no DB/framework imports).

Used to reject injection payloads at the API boundary and before building
SQL/ksqlDB statements. Keep this module dependency-free so it is unit-testable
offline.
"""
import re

# Quadkey tiles: digit strings, zoom levels 6..18 (see MEC onboarding docs).
_TILE_RE = re.compile(r"[0-9]{6,18}\Z")
# Quadkey prefixes used in LIKE filters (may be shorter than a full tile).
_QUADKEY_PREFIX_RE = re.compile(r"[0-9]{1,18}\Z")
# ksqlDB/Kafka identifiers (stream, topic, connector names). Hyphens and dots
# are legal in quoted ksql identifiers and Kafka topic names; quotes, spaces,
# backticks and semicolons are not.
_IDENTIFIER_RE = re.compile(r"[A-Za-z0-9._-]+\Z")
# DNS-1123 label (k8s namespace names derived from user input).
_DNS_LABEL_RE = re.compile(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?\Z")


def is_valid_tile(tile):
    """True if tile is a digit-only quadkey of length 6..18."""
    return isinstance(tile, str) and _TILE_RE.match(tile) is not None


def is_valid_quadkey_prefix(value):
    """True if value is a digit-only quadkey prefix (1..18 digits)."""
    return isinstance(value, str) and _QUADKEY_PREFIX_RE.match(value) is not None


def is_valid_mec_id(mec_id):
    """True if mec_id can be safely used as an integer identifier."""
    try:
        int(mec_id)
        return True
    except (TypeError, ValueError):
        return False


def sanitize_ksql_identifier(name):
    """Return name uppercased if it is a safe ksqlDB identifier.

    Raises ValueError otherwise. Never interpolate unvalidated names into
    CREATE/DROP STREAM or connector statements.
    """
    if not isinstance(name, str) or _IDENTIFIER_RE.match(name) is None:
        raise ValueError("Invalid ksqlDB identifier: %r" % (name,))
    return name.upper()


def escape_ksql_literal(value):
    """Escape a string for use inside a ksqlDB single-quoted literal.

    Single quotes are doubled; control characters and backslashes are
    rejected to avoid statement breakouts.
    """
    if not isinstance(value, str):
        raise ValueError("ksqlDB literal must be a string")
    if "\\" in value or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid characters in ksqlDB literal")
    return value.replace("'", "''")


def is_valid_dns_label(name):
    """True if name is a valid DNS-1123 label (max 63 chars)."""
    return (isinstance(name, str) and 1 <= len(name) <= 63
            and _DNS_LABEL_RE.match(name) is not None)
