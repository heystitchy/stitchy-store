# SPDX-License-Identifier: GPL-3.0-or-later
"""Self-checks for store.py: python3 -m unittest discover -s tools"""
import json
import unittest
from pathlib import Path

import store

PKG = Path(__file__).resolve().parent.parent / "extensions/space-launches/packages/1.0.0.stitchyext"


def check(mutate=None):
    pkg = json.loads(PKG.read_text("utf-8"))
    if mutate:
        mutate(pkg["extension"])
    err = store.Errors()
    facts = store.check_package(json.dumps(pkg).encode(), "pkg", err)
    return facts, " | ".join(err.items)


class PackageTests(unittest.TestCase):
    def test_real_package_passes(self):
        facts, errors = check()
        self.assertEqual(errors, "")
        self.assertEqual(facts["permissions"]["network"], ["api.open-meteo.com", "ll.thespacedevs.com"])
        self.assertEqual(facts["permissions"]["alerts"], "islandAndNotification")

    def assertRejected(self, mutate, needle):
        facts, errors = check(mutate)
        self.assertIsNone(facts)
        self.assertIn(needle, errors)

    def test_http_refused(self):
        self.assertRejected(lambda e: e["dataSource"].update(url="http://example.com/x"), "https://")

    def test_template_in_host_refused(self):
        self.assertRejected(lambda e: e["extraSources"][0]["source"].update(url="https://{a}.com/x"), "host")

    def test_secret_header_refused(self):
        def m(e):
            e["dataSource"]["headers"].append({"id": "6E1F4C1A-0000-4000-8000-000000000001", "key": "X-API-Key", "value": "abc"})
        self.assertRejected(m, "looks like a secret")

    def test_token_pattern_refused(self):
        self.assertRejected(lambda e: e.update(summary="ghp_" + "a" * 36), "secret or personal data")

    def test_unknown_field_refused(self):
        self.assertRejected(lambda e: e.update(script="alert(1)"), "unknown field 'script'")

    def test_unknown_kind_refused(self):
        self.assertRejected(lambda e: e["root"]["children"].append({"kind": "webview"}), "unknown component kind")

    def test_newer_format_refused(self):
        self.assertRejected(lambda e: e.update(formatVersion=99), "formatVersion")

    def test_too_many_components_refused(self):
        self.assertRejected(lambda e: e["root"].update(children=[{"kind": "text"}] * 600), "at most 500")

    def test_token_on_extra_refused(self):
        self.assertRejected(lambda e: e["extraSources"][0]["source"].update(auth="bearer"), "only the first API")


if __name__ == "__main__":
    unittest.main()
