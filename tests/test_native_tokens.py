"""Offline contracts for the SwiftUI token exporter. No SDK or product run."""
from __future__ import annotations

import json
import unittest

import _paths  # noqa: F401
from uxloop.io import ContractError
from uxloop.native_tokens import MAX_SOURCE_BYTES, swift_tokens


class NativeTokenTests(unittest.TestCase):
    def test_deterministic_source_and_forward_aliases(self):
        css = """/* not a token: --a:#ccc; */
            :root { --text:var( --ink ); --gap-sm:.5rem; --ink:#0f08; }
            :root { --offset: -1.25px; --class:0; --1:var(--text) }"""
        result = swift_tokens(css)
        expected = """import SwiftUI
import CoreGraphics

enum DesignTokens {
    static let token_1 = Color(.sRGB, red: 0.0, green: 1.0, blue: 0.0, opacity: 0.5333333333333333)
    static let token_class: CGFloat = 0.0
    static let token_gap_sm: CGFloat = 8.0
    static let token_ink = Color(.sRGB, red: 0.0, green: 1.0, blue: 0.0, opacity: 0.5333333333333333)
    static let token_offset: CGFloat = -1.25
    static let token_text = Color(.sRGB, red: 0.0, green: 1.0, blue: 0.0, opacity: 0.5333333333333333)
}
"""
        self.assertEqual(result["swift_source"], expected)
        self.assertEqual(result["format"], "css")
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result["contrast"], [])
        self.assertEqual(result["contrast_without_opaque_background"], 3)

    def test_group_types_structured_values_and_legacy_json(self):
        palette = {
            "color": {"$type": "color", "link": {"$value": "{color.blue}"},
                      "blue": {"$value": {"colorSpace": "srgb", "components": [0, 0, 1], "alpha": .5}}},
            "space": {"$type": "dimension", "small": {"$value": {"value": 8, "unit": "px"}}},
            "legacy": {"type": "dimension", "value": "{space.small}"},
            "padding": "8pt", "offset": 8, "tint": "#0000ff80",
        }
        result = swift_tokens(json.dumps(palette))
        self.assertEqual(result, swift_tokens(json.dumps(palette, sort_keys=True)))
        self.assertEqual(result["format"], "json")
        rows = {row["name"]: row for row in result["tokens"]}
        self.assertEqual(rows["color.link"], {"name": "color.link", "type": "color",
                                             "swift_name": "token_color_link", "value": [0, 0, 1, .5]})
        self.assertEqual(rows["tint"]["value"], [0, 0, 1, 128 / 255])
        for token in ("legacy", "space.small", "padding", "offset"):
            self.assertEqual(rows[token]["value"], 8)
            self.assertEqual(rows[token]["type"], "dimension")

    def test_srgb_contrast_and_transparency(self):
        result = swift_tokens(":root {--canvas:#FFF; --ink:rgb(0,0,0); --overlay:rgba(0,0,0,.5)}")
        ratios = {(row["foreground"], row["background"]): row for row in result["contrast"]}
        self.assertEqual(ratios["canvas", "ink"]["ratio"], 21)
        self.assertFalse(ratios["canvas", "ink"]["below_4_5"])
        self.assertAlmostEqual(ratios["overlay", "canvas"]["ratio"], 3.976653, places=5)
        self.assertTrue(ratios["overlay", "canvas"]["below_4_5"])
        self.assertEqual(ratios["overlay", "ink"]["ratio"], 1)
        self.assertFalse(swift_tokens('{"low":"#767676","paper":"#fff"}')["contrast"][0]["below_4_5"])
        self.assertTrue(swift_tokens('{"low":"#777777","paper":"#fff"}')["contrast"][0]["below_4_5"])

    def test_unsafe_names_unsupported_values_and_metadata_never_enter_swift(self):
        secret = '*/\n#error("do not echo")\n//'
        data = {"ok": {"$value": "12px", "$description": secret}}
        self.assertNotIn("do not echo", str(swift_tokens(json.dumps(data))))
        for source in [json.dumps({secret: 1}), json.dumps({"gap": secret}),
                       ":root { --foo: 4px; " + secret + " }",
                       json.dumps({"a": secret})[:-1] + ',"a":1}']:
            with self.subTest(source=source), self.assertRaises(ContractError) as error:
                swift_tokens(source)
            self.assertNotIn("do not echo", str(error.exception))

    def test_no_partial_export_or_silent_overwrite(self):
        for source in (
            "", "{}", "[]", '{"a":1,}', '{"a":1,"a":2}', '{"a":true}', '{"a":null}',
            '{"a":1,"b":1e300}', '{"a":NaN}', '{"a":1e999}', '{"a":"#ffz"}',
            '{"a":"{b}","b":"{a}"}', '{"a":"{missing}"}', '{"a":"{a}"}',
            '{"a":{"$type":"color","$value":"{b}"},"b":"4px"}',
            '{"a":{"$type":"duration","$value":1}}', '{"x":{"value":2,"unit":[]}}',
            '{"$type":"color","a":{"$type":null,"$value":1}}',
            '{"a":1,"empty":{"$description":"nothing here"}}',
            '{"a":{"$value":{"colorSpace":"srgb","components":[0,0,true]}}}',
            '{"a":{"$value":{"colorSpace":"p3","components":[1,0,0]}}}',
            '{"a":{"b":2},"a_b":4}', '{"a":{"value":1,"$value":"#fff"}}',
            ":root{--a: 1px; --a: 1px}", ":root{--a-b:0; --a_b:1}",
            ":root{--a:var(--a)}", ":root{--a:var(--missing,#fff)}", ":root{--a:2em}",
            ":root{--a:calc(1px + 2px)}", ":root{--a:1px; --b:url(https://invalid.example)}",
            ":root{--a:rgb(0,0,256)}", ":root{--a:rgba(0,0,0,-1)}", ":root{--a:rgb(0,0)}",
            ":root{--a:#abcd0}", ":root{--a:1px}/*", ":root{--a:0}.dark{--a:1}",
            ":root{--ink\u00a0:#fff;--label:var(--ink)}",
        ):
            with self.subTest(source=source), self.assertRaises(ContractError):
                swift_tokens(source)

    def test_limits_are_bounded_and_contrast_truncation_is_explicit(self):
        chain = {f"a{i}": f"{{a{i + 1}}}" for i in range(255)}
        chain["a255"] = "2rem"
        maximum = swift_tokens(json.dumps(chain))
        self.assertEqual(len(maximum["tokens"]), 256)
        self.assertTrue(all(row["value"] == 32 for row in maximum["tokens"]))
        result = swift_tokens(json.dumps({f"color{i}": "#ffffff" for i in range(13)}))
        self.assertEqual(len(result["contrast"]), 64)
        self.assertEqual(result["contrast_truncated"], 14)
        self.assertEqual(result["contrast_without_opaque_background"], 0)
        for source in (
            "/*" + "가" * (MAX_SOURCE_BYTES // 3) + "*/ :root{--a:1}",
            json.dumps({f"t{i}": 1 for i in range(257)}),
            json.dumps({"a" * 97: "4pt"}),
            '{"x":' * 18 + "0" + "}" * 18,
            '{"x":' * 1500 + "0" + "}" * 1500,
        ):
            with self.assertRaises(ContractError):
                swift_tokens(source)
