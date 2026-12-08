"""Tests for the settings: environment, repository file, and their merge order."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sanad.config import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_REFRESH,
    ENV_ALLOWED_EMAILS,
    ENV_HOST,
    ENV_PORT,
    ENV_REFRESH,
    ENV_REPO,
    ConfigError,
    Settings,
    load_allowed_emails,
    merge_addresses,
    read_config_file,
    split_addresses,
)


class SplitTests(unittest.TestCase):
    def test_one_address(self):
        self.assertEqual(split_addresses("you@example.com"), ["you@example.com"])

    def test_several_separators(self):
        got = split_addresses(" a@x.com, b@x.com;c@x.com d@x.com ")
        self.assertEqual(got, ["a@x.com", "b@x.com", "c@x.com", "d@x.com"])

    def test_empty(self):
        self.assertEqual(split_addresses("   "), [])
        self.assertEqual(split_addresses(""), [])


class MergeTests(unittest.TestCase):
    def test_repeats_are_dropped_regardless_of_case(self):
        self.assertEqual(
            merge_addresses(["You@Example.com"], ["you@example.com", "other@example.com"]),
            ["You@Example.com", "other@example.com"],
        )

    def test_blank_entries_are_dropped(self):
        self.assertEqual(merge_addresses(["", "  "], ["a@x.com"]), ["a@x.com"])


class ConfigFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, payload: str) -> Path:
        path = self.repo / ".sanad.json"
        path.write_text(payload, encoding="utf-8")
        return path

    def test_no_file_means_no_addresses(self):
        self.assertEqual(read_config_file(self.repo / ".sanad.json"), [])

    def test_valid_file(self):
        self.write(json.dumps({"allowed_emails": ["you@example.com", " two@example.com "]}))
        self.assertEqual(read_config_file(self.repo / ".sanad.json"), ["you@example.com", "two@example.com"])

    def test_missing_key_is_empty(self):
        self.write(json.dumps({"something_else": 1}))
        self.assertEqual(read_config_file(self.repo / ".sanad.json"), [])

    def test_broken_json_is_reported(self):
        self.write("{not json")
        with self.assertRaises(ConfigError) as raised:
            read_config_file(self.repo / ".sanad.json")
        self.assertIn("not valid JSON", str(raised.exception))

    def test_json_that_is_not_an_object_is_reported(self):
        self.write('["a@x.com"]')
        with self.assertRaises(ConfigError) as raised:
            read_config_file(self.repo / ".sanad.json")
        self.assertIn("JSON object", str(raised.exception))

    def test_a_string_instead_of_a_list_is_reported(self):
        self.write(json.dumps({"allowed_emails": "you@example.com"}))
        with self.assertRaises(ConfigError) as raised:
            read_config_file(self.repo / ".sanad.json")
        self.assertIn("must be a list", str(raised.exception))

    def test_a_number_inside_the_list_is_reported(self):
        self.write(json.dumps({"allowed_emails": ["ok@example.com", 7]}))
        with self.assertRaises(ConfigError) as raised:
            read_config_file(self.repo / ".sanad.json")
        self.assertIn("must be a string", str(raised.exception))

    def test_flags_and_file_are_merged(self):
        self.write(json.dumps({"allowed_emails": ["file@example.com"]}))
        self.assertEqual(
            load_allowed_emails(self.repo, ["flag@example.com"]),
            ["flag@example.com", "file@example.com"],
        )


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        settings = Settings.from_env({})
        self.assertEqual(settings.repo, ".")
        self.assertEqual(settings.host, DEFAULT_HOST)
        self.assertEqual(settings.port, DEFAULT_PORT)
        self.assertEqual(settings.refresh, DEFAULT_REFRESH)
        self.assertEqual(settings.allowed_emails, ())

    def test_every_variable(self):
        settings = Settings.from_env(
            {
                ENV_REPO: "/srv/repo",
                ENV_HOST: "0.0.0.0",
                ENV_PORT: "9000",
                ENV_REFRESH: "5",
                ENV_ALLOWED_EMAILS: "a@x.com,b@x.com",
            }
        )
        self.assertEqual(settings.repo, "/srv/repo")
        self.assertEqual(settings.host, "0.0.0.0")
        self.assertEqual(settings.port, 9000)
        self.assertEqual(settings.refresh, 5)
        self.assertEqual(settings.allowed_emails, ("a@x.com", "b@x.com"))

    def test_blank_values_fall_back_to_the_defaults(self):
        settings = Settings.from_env({ENV_REPO: "  ", ENV_HOST: "", ENV_PORT: " "})
        self.assertEqual(settings.repo, ".")
        self.assertEqual(settings.host, DEFAULT_HOST)
        self.assertEqual(settings.port, DEFAULT_PORT)

    def test_a_port_that_is_not_a_number_is_reported(self):
        with self.assertRaises(ConfigError) as raised:
            Settings.from_env({ENV_PORT: "eight"})
        self.assertIn(ENV_PORT, str(raised.exception))

    def test_a_port_out_of_range_is_reported(self):
        with self.assertRaises(ConfigError):
            Settings.from_env({ENV_PORT: "70000"})
        with self.assertRaises(ConfigError):
            Settings.from_env({ENV_PORT: "0"})

    def test_a_negative_refresh_is_reported(self):
        with self.assertRaises(ConfigError):
            Settings.from_env({ENV_REFRESH: "-1"})


if __name__ == "__main__":
    unittest.main()
