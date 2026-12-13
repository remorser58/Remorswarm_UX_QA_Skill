"""In-memory synthetic pixel regressions. They establish no product verdict."""
import json
import unittest

import _paths  # noqa: F401
from ergoqa.png import Image, decode, new_image
from uxloop.native_pixels import audit_icon, compare, icon_sheet, portfolio


BLACK = (0, 0, 0, 255)
WHITE = (255, 255, 255, 255)
RED = (255, 0, 0, 255)
BLUE = (0, 0, 255, 255)


def drawing(side, paint):
    return Image(side, side, 4, b"".join(bytes(paint(x, y)) for y in range(side) for x in range(side)))


class ComparisonTests(unittest.TestCase):
    def test_same_and_higher_density_reproduce_same_samples(self):
        for size, alignment in ((32, "same_size"), (96, "density_normalized")):
            def diagonal(n):
                return drawing(n, lambda x, y: RED if (x * 4 // n) > (y * 4 // n) else BLUE)

            data = compare(diagonal(32), diagonal(size))
            self.assertEqual(data["alignment"], alignment)
            self.assertTrue(data["comparable"])
            self.assertEqual(data["sample_count"], 1024)
            self.assertEqual(data["changed_fraction"], 0)
            self.assertEqual(data["mean_edge_delta"], 0)
            self.assertIsNone(data["changed_bounds"])
            self.assertEqual(data["hotspots"], [])

    def test_aspect_mismatch_never_scored(self):
        data = compare(new_image(80, 120, fill=RED), new_image(80, 121, fill=RED))
        self.assertFalse(data["comparable"])
        self.assertEqual(data["alignment"], "aspect_mismatch")
        self.assertEqual(data["sample_count"], 0)
        for key in ("mean_rgb_delta", "mean_edge_delta", "changed_fraction", "changed_bounds"):
            self.assertIsNone(data[key])

    def test_local_drift_and_color_only_change(self):
        blank = new_image(20, 20, fill=BLACK)
        image = drawing(20, lambda x, y: WHITE if x >= 15 and y < 5 else BLACK)
        result = compare(blank, image)
        self.assertEqual(result["changed_bounds"], [0.75, 0, 1, 0.25])
        self.assertEqual(result["changed_fraction"], 1 / 16)
        self.assertEqual(result["mean_rgb_delta"], 255 / 16)
        self.assertGreater(result["mean_edge_delta"], 0)
        self.assertEqual(result["hotspots"], [{"column": 3, "row": 0, "mean_rgb_delta": 255}])
        recolor = compare(new_image(20, 20, fill=RED), new_image(20, 20, fill=BLUE))
        self.assertEqual(recolor["mean_rgb_delta"], 170)
        self.assertEqual(recolor["mean_edge_delta"], 0)

    def test_hidden_color_is_discarded_and_opacity_changes_visible(self):
        hidden = new_image(1, 1, fill=(0, 255, 0, 0))
        self.assertEqual(compare(hidden, new_image(1, 1))["changed_fraction"], 0)
        for color in (BLACK, WHITE):
            data = compare(hidden, new_image(1, 1, fill=color))
            self.assertEqual(data["mean_alpha_delta"], 255)
            self.assertEqual(data["mean_rgb_delta"], 127.5)
            self.assertIsNone(data["mean_edge_delta"])

    def test_budget_independent_of_input_size(self):
        data = compare(new_image(800, 1200, fill=BLACK), new_image(800, 1200, fill=WHITE))
        self.assertEqual(data["sample_count"], 192**2)
        self.assertEqual(data["changed_fraction"], 1)
        self.assertLessEqual(len(data["hotspots"]), 4)


class IconTests(unittest.TestCase):
    def test_exact_alpha_and_master_dimensions(self):
        opaque = new_image(1024, 1024, fill=WHITE)
        raw = bytearray(opaque.data)
        raw[3] = 0
        raw[4 * (512 * 1024 + 2) + 3] = 254
        data = audit_icon(opaque._replace(data=bytes(raw)))
        self.assertTrue(data["square_1024"])
        self.assertTrue(data["has_transparency"])
        self.assertEqual(data["alpha"], {"clear": 1, "partial": 1, "opaque": 1024**2 - 2})
        self.assertEqual(data["corners"]["transparent_tips"], ["top_left"])
        self.assertIn("weak_light_edge_separation", data["flags"])
        self.assertNotIn("weak_dark_edge_separation", data["flags"])
        self.assertIn("low_color_detail", data["flags"])

    def test_mask_detail_and_flat_background(self):
        data = audit_icon(drawing(100, lambda x, y: WHITE if x >= 94 and y >= 94 else BLACK))
        self.assertEqual(data["corners"]["detail_at_risk"], ["bottom_right"])
        self.assertIn("review_mask_clipping", data["flags"])
        self.assertIn("weak_dark_edge_separation", data["flags"])
        self.assertFalse(data["square_1024"])
        self.assertFalse(data["has_transparency"])

    def test_isoluminant_mark_loses_edges_with_tint_and_grayscale(self):
        image = drawing(100, lambda x, y: RED if 20 <= x < 80 and 20 <= y < 80 else (0, 76, 0, 255))
        data = audit_icon(image)
        self.assertEqual([item["size_px"] for item in data["small_sizes"]], [16, 29, 32, 40, 60])
        for item in data["small_sizes"]:
            self.assertGreater(item["color_edge_fraction"], 0.005)
            self.assertEqual(item["grayscale_edge_fraction"], 0)
            self.assertEqual(item["tinted_edge_fraction"], 0)
        self.assertEqual(data["corners"]["detail_at_risk"], [])

    def test_non_square_preview_excluded_and_hidden_rgb_irrelevant(self):
        data = audit_icon(new_image(8, 4, fill=WHITE))
        self.assertEqual(data["small_sizes"], [])
        self.assertIn("review_master_dimensions", data["flags"])
        clear = audit_icon(new_image(8, 8))
        noisy = audit_icon(drawing(8, lambda x, y: (x * 30, y * 20, 200, 0)))
        self.assertEqual(clear, noisy)
        self.assertIn("fully_transparent", clear["flags"])
        self.assertEqual(clear["edge_separation"]["light"]["mean_contrast"], 1)


class SheetTests(unittest.TestCase):
    def test_contact_sheet_dimensions_placements_and_tint(self):
        sheet = decode(icon_sheet(new_image(64, 64, fill=RED)))
        self.assertEqual(sheet[:3], (480, 240, 3))
        for row, size in enumerate((29, 40, 60)):
            inset = (80 - size) // 2
            top = row * 80 + inset
            for col, color in enumerate((RED[:3], RED[:3], (54,) * 3, (54,) * 3,
                                         (27, 41, 54), (27, 41, 54))):
                left = 80 * col + inset
                background = BLACK[:3] if col % 2 else WHITE[:3]
                self.assertEqual(sheet.pixel(left, top), color)
                self.assertEqual(sheet.pixel(left + size - 1, top + size - 1), color)
                self.assertEqual(sheet.pixel(left - 1, top), background)
                self.assertEqual(sheet.pixel(left, top + size), background)

    def test_transparent_pixels_and_non_square_sheet(self):
        with self.assertRaises(ValueError):
            icon_sheet(new_image(2, 1))
        hidden = decode(icon_sheet(new_image(32, 32, fill=(124, 186, 21, 0))))
        self.assertEqual(hidden.data, (bytes(WHITE[:3]) * 80 + bytes(BLACK[:3]) * 80) * 3 * 240)
        translucent = decode(icon_sheet(new_image(32, 32, fill=(255, 0, 0, 128))))
        self.assertEqual(translucent.pixel(40, 40), (255, 127, 127))
        self.assertEqual(translucent.pixel(120, 40), (128, 0, 0))


class PortfolioTests(unittest.TestCase):
    def test_near_matches_and_separation_by_structure(self):
        visible = new_image(16, 16, fill=RED)
        self.assertFalse(portfolio([visible])["icons"][0]["compared"])
        excluded = [visible, new_image(20, 10, fill=BLUE), new_image(8, 8)]
        self.assertFalse(any(item["compared"] for item in portfolio(excluded)["icons"]))
        self.assertTrue(all(item["compared"] for item in portfolio([visible, visible])["icons"]))
        left = drawing(16, lambda x, y: RED if x < 8 else BLUE)
        close = drawing(32, lambda x, y: (251, 2, 0, 255) if x < 16 else BLUE)
        right = drawing(16, lambda x, y: BLUE if x < 8 else RED)
        data = portfolio([left, right, close])
        self.assertEqual(data["icon_count"], 3)
        self.assertEqual([m["indices"] for m in data["near_matches"]], [[0, 2]])
        self.assertGreater(data["near_matches"][0]["distance"], 0)
        self.assertNotIn("0-60", data["unrepresented_hue_ranges"])
        self.assertIn("120-180", data["unrepresented_hue_ranges"])

    def test_weighting_uses_alpha_and_ignores_hidden_colors(self):
        data = portfolio([new_image(32, 32, fill=WHITE), new_image(4, 4, fill=(255, 0, 0, 85)),
                          new_image(20, 20, fill=(0, 0, 255, 0)), new_image(12, 12)])
        self.assertEqual(data["hue_occupancy"]["neutral"], 0.75)
        self.assertEqual(data["brightness_occupancy"]["dark"], 0.25)
        self.assertEqual(data["near_matches"], [])
        self.assertEqual(data["hue_occupancy"]["240-300"], 0)
        self.assertFalse(data["icons"][2]["compared"])
        self.assertEqual(portfolio([new_image(3, 3)])["hue_occupancy"]["neutral"], 0)

    def test_bounds_and_json_contract(self):
        icon = new_image(10, 10, fill=RED)
        for images in ([], [icon] * 33):
            with self.assertRaises(ValueError):
                portfolio(images)
        with self.assertRaises(ValueError):
            audit_icon(new_image(1, 1, channels=3))
        for data in (audit_icon(icon), compare(icon, icon), portfolio([icon, icon])):
            self.assertTrue(data["advisory"])
            self.assertEqual(json.loads(json.dumps(data, allow_nan=False)), data)
            self.assertTrue({"pass", "passed", "ready", "product_ready"}.isdisjoint(data))


if __name__ == "__main__":
    unittest.main()
