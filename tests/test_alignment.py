import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright

from alignment_fixture import write_fixture
from check_player_alignment import (
    AlignmentError, check_display, check_views, launch, open_player, read_landmarks, seek,
)


def amber_pixels(image):
    return sum(r > 110 and 20 < g < 185 and r-g > 35 and g-b > 22
               for r, g, b in image.getdata())


class AlignmentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.path = Path(work.name) / "study.scoretape"
        cls.ink = write_fixture(cls.path)
        cls.notes = read_landmarks(cls.path, cls.ink)
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = launch(playwright)
        cls.addClassCleanup(cls.browser.close)

    def player(self):
        page = open_player(self.browser, self.path)
        self.addCleanup(page.close)
        return page

    def test_all_landmarks_in_full_page_and_part_focus_at_two_zooms(self):
        check_views(self.player(), self.notes)

    def test_displaced_export_is_reported_before_rendering(self):
        for shift in (-1, 1):
            with self.subTest(shift=shift):
                bad = self.path.with_name("shifted.scoretape")
                with ZipFile(self.path) as original, ZipFile(bad, "w") as output:
                    for entry in original.infolist():
                        data = original.read(entry)
                        if entry.filename == "map.json":
                            score = json.loads(data)
                            box = score["notes"]["1-4"]
                            box["x"] += shift * box["w"] / 2
                            box["y"] += shift * box["h"] / 2
                            data = json.dumps(score)
                        output.writestr(entry, data)
                with self.assertRaisesRegex(AlignmentError, r"Package: 1-4 stored at"):
                    read_landmarks(bad, self.ink)

    def test_rejects_measurements_from_a_different_engraving(self):
        other = copy.deepcopy(self.ink)
        other["sourcePdfSha256"] = "0" * 64
        with self.assertRaisesRegex(AlignmentError, r"Package: the reference"):
            read_landmarks(self.path, other)

    def test_rejects_changed_page_artwork(self):
        other = copy.deepcopy(self.ink)
        other["pageImageSha256"].reverse()
        with self.assertRaisesRegex(AlignmentError, r"Package: the page images"):
            read_landmarks(self.path, other)

    def test_clicking_repeated_ink_returns_to_nearest_occurrence(self):
        page = self.player()
        seek(page, 2.4)
        n = self.notes[2]
        reading = check_display(page, n, {})
        self.assertEqual(page.locator("#sheet .hit").count(), 2)
        page.mouse.click(reading["x"], reading["y"])
        self.assertEqual(float(page.locator("#seek").input_value()), 2)

    def test_render_errors_are_distinct_from_export_errors(self):
        for selector, component in [(".activeMark", "mark"), (".hit", "hit")]:
            with self.subTest(component=component):
                page = self.player()
                page.add_style_tag(content=selector + " { transform: translate(4px, -3px); }")
                with self.assertRaisesRegex(AlignmentError, f"Player: .* {component} center error"):
                    check_display(page, self.notes[0], {})

    def test_printed_note_is_visible_highlighted_and_clickable_after_page_turn(self):
        page = self.player()
        page.locator("#part").select_option("1")
        page.locator("#view").select_option("voice")
        page.locator("#nextPage").click()
        self.assertEqual(page.locator("#pageNumber").inner_text(), "Page 2 of 2")
        # Wait for the decoded page's staff-specific crop, beyond the initial whole-system crop.
        page.wait_for_function("document.querySelector('#sheet').viewBox.baseVal.y > 100")
        for _ in range(2):
            page.locator("#plus").click()
        n = self.notes[-1]
        seek(page, n["time"])
        self.assertEqual(page.locator(".activeMark").count(), 1)
        point = check_display(page, n, {})
        x, y = point["x"], point["y"]
        viewport = page.locator("#viewport")
        v = viewport.bounding_box()
        self.assertTrue(v["x"] < x < v["x"] + v["width"] and v["y"] < y < v["y"] + v["height"],
                        "Auto-Scroll left the printed note outside the viewport")
        self.assertGreater(viewport.evaluate("el => el.scrollLeft"), 0)
        # The hollow head has a white center. Read the actual composited screen before/after
        # hiding only the overlay to catch invisible/misaligned paint or a missing score image.
        clip = dict(x=round(x)-20, y=round(y)-16, width=41, height=33)
        marked = Image.open(io.BytesIO(page.screenshot(clip=clip))).convert("RGB")
        paper = Image.open(io.BytesIO(page.screenshot(clip=clip, style="#marks {visibility:hidden}"))).convert("RGB")
        self.assertEqual(marked.getpixel((20, 16)), paper.getpixel((20, 16)),
                         "The outline changed the printed notehead")
        self.assertGreater(amber_pixels(marked) - amber_pixels(paper), 8,
                           "No visible amber outline surrounding the printed note")
        self.assertGreater(min(paper.getpixel((20, 16))), 225, "Expected the hole of the notehead")
        row = [min(paper.getpixel((i, 16))) < 80 for i in range(41)]
        left = next((i for i in range(19, -1, -1) if row[i]), None)
        right = next((i for i in range(21, 41) if row[i]), None)
        self.assertIsNotNone(left, "Missing printed ink to the left")
        self.assertIsNotNone(right, "Missing printed ink to the right")
        self.assertAlmostEqual((left + right) / 2, 20, delta=1,
                               msg="Highlight is displaced from the visible hole")
        # Move time between beats without changing the crop. Click the ink, not a DOM locator.
        seek(page, 4.5)
        page.mouse.click(x, y)
        self.assertEqual(float(page.locator("#seek").input_value()), n["time"])


    def test_filled_note_highlight_is_visible_at_fit_page_phone_width(self):
        page = self.player()
        page.set_viewport_size({"width": 390, "height": 740})
        page.locator("#fitMode").click()
        n = self.notes[0]
        seek(page, n["time"])
        point = check_display(page, n, {})
        x, y = point["x"], point["y"]
        mark = page.locator(f'.activeMark[data-note="{n["id"]}"]')
        box = mark.bounding_box()
        self.assertGreaterEqual(box["width"], 11.9)
        self.assertGreaterEqual(box["height"], 9.9)
        clip = dict(x=round(x)-13, y=round(y)-12, width=27, height=25)
        marked = Image.open(io.BytesIO(page.screenshot(clip=clip))).convert("RGB")
        paper = Image.open(io.BytesIO(page.screenshot(clip=clip, style="#marks {visibility:hidden}"))).convert("RGB")
        before = paper.getpixel((13, 12))
        after = marked.getpixel((13, 12))
        self.assertLess(max(before), 85, "Fixture must have dark ink at the note center")
        self.assertEqual(after, before, "The highlight must not tint the filled notehead")
        self.assertGreater(amber_pixels(marked) - amber_pixels(paper), 8,
                           "No visible amber outline around the filled notehead")

    def test_phone_landscape_auto_hides_and_restores_controls(self):
        page = self.browser.new_page(viewport={"width": 844, "height": 390},
                                     has_touch=True, is_mobile=True)
        self.addCleanup(page.close)
        from check_player_alignment import PLAYER
        url = "https://scoretape.test/pdf-lab.html"
        page.route(url, lambda route: route.fulfill(path=PLAYER, content_type="text/html"))
        page.goto(url)
        page.locator("#load").set_input_files(self.path)
        page.wait_for_function("document.querySelector('#app').classList.contains('controls-hidden')")
        self.assertFalse(page.locator("#play").is_visible())
        height = page.locator("#viewport").bounding_box()["height"]
        self.assertGreaterEqual(height, 385)
        # First tap on a note reveals controls without changing time or auditioning.
        old = page.locator("#seek").input_value()
        page.locator(".hit").first.dispatch_event("click")
        page.wait_for_function("!document.querySelector('#app').classList.contains('controls-hidden')")
        self.assertTrue(page.locator("#play").is_visible())
        self.assertEqual(page.locator("#seek").input_value(), old)
        self.assertAlmostEqual(page.locator("#viewport").bounding_box()["height"], height, delta=1)
        # Settings are never auto-hidden; returning starts the inactivity timer again.
        page.locator("#settings").click()
        page.wait_for_timeout(3700)
        self.assertTrue(page.locator("#done").is_visible())
        page.locator("#done").click()
        page.locator("#viewport").evaluate("el => el.focus()")
        page.wait_for_function("document.querySelector('#app').classList.contains('controls-hidden')")
        page.locator("#viewport").dispatch_event("click")
        self.assertTrue(page.locator("#play").is_visible())
        # Portrait restores normal permanently visible controls.
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_function("!document.querySelector('#app').classList.contains('landscape-reader')")
        page.wait_for_timeout(3700)
        self.assertTrue(page.locator("#play").is_visible())


if __name__ == "__main__":
    unittest.main()
