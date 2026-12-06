"""Offline unit tests for input validation (WP3 injection hardening)."""
import unittest

from openapi_server.input_validation import (
    is_valid_tile, is_valid_mec_id, is_valid_quadkey_prefix,
    sanitize_ksql_identifier, escape_ksql_literal, is_valid_dns_label,
)


class TileValidationTest(unittest.TestCase):
    def test_valid_tiles(self):
        for tile in ("120202", "031333123201", "120202221322022302", "123456789"):
            self.assertTrue(is_valid_tile(tile), tile)

    def test_injection_payloads_rejected(self):
        for payload in ("' OR 1=1--", "123456'; DROP TABLE MECservers;--",
                        "123456%", "12345a", "", "12345", "1" * 19,
                        "123456\n", None, 123456):
            self.assertFalse(is_valid_tile(payload), repr(payload))


class MecIdValidationTest(unittest.TestCase):
    def test_valid(self):
        self.assertTrue(is_valid_mec_id("4"))
        self.assertTrue(is_valid_mec_id(4))

    def test_invalid(self):
        for payload in ("4 OR 1=1", "abc", None, ""):
            self.assertFalse(is_valid_mec_id(payload))


class KsqlIdentifierTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(sanitize_ksql_identifier("cits_stream"), "CITS_STREAM")
        self.assertEqual(sanitize_ksql_identifier("cits-small"), "CITS-SMALL")

    def test_injection_rejected(self):
        for payload in ("x'; DROP STREAM y;--", "a b", "a'b", 'a"b', "a`b",
                        "a;b", "", None):
            with self.assertRaises(ValueError):
                sanitize_ksql_identifier(payload)


class QuadkeyPrefixTest(unittest.TestCase):
    def test_valid(self):
        self.assertTrue(is_valid_quadkey_prefix("120"))
        self.assertTrue(is_valid_quadkey_prefix("031333123201"))

    def test_invalid(self):
        for payload in ("120'", "120%", "", "1" * 19, "abc", None):
            self.assertFalse(is_valid_quadkey_prefix(payload))


class KsqlLiteralTest(unittest.TestCase):
    def test_quote_doubled(self):
        self.assertEqual(escape_ksql_literal("cam"), "cam")
        self.assertEqual(escape_ksql_literal("a'b"), "a''b")

    def test_breakout_rejected(self):
        for payload in ("a\\'b", "a\nb", "a\rb", None, 5):
            with self.assertRaises(ValueError):
                escape_ksql_literal(payload)


class DnsLabelTest(unittest.TestCase):
    def test_valid(self):
        self.assertTrue(is_valid_dns_label("cits-small"))

    def test_invalid(self):
        for payload in ("../etc", "CITS", "-bad", "bad-", "a" * 64, "", None):
            self.assertFalse(is_valid_dns_label(payload))


if __name__ == "__main__":
    unittest.main()
