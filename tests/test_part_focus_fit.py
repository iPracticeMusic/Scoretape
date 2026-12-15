"""Part Focus centers and maximizes the complete selected staff without stretching."""
import os
import tempfile
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

from alignment_fixture import write_fixture
from check_player_alignment import PLAYER, seek

MEASURE = """() => {
 const sheet=document.querySelector('#sheet'), v=document.querySelector('#viewport');
 const p=v.getBoundingClientRect(), r=sheet.getBoundingClientRect(), b=sheet.viewBox.baseVal;
 return {w:r.width,h:r.height, vw:v.clientWidth,vh:v.clientHeight, ratio:b.width/b.height,
         dx:r.left-p.left-(v.clientWidth-r.width)/2, dy:r.top-p.top-(v.clientHeight-r.height)/2,
         marks:document.querySelectorAll('.activeMark').length};
}"""

def assert_part_focus(page):
    page.locator("#view").select_option("voice", force=True)
    page.locator("#part").select_option("0", force=True)
    seek(page, 2)
    first = page.evaluate(MEASURE)
    assert page.locator("#fitMode").text_content() == "Fit Staff"
    assert first["marks"] > 0, first
    assert first["w"] <= first["vw"] + .1 and first["h"] <= first["vh"] + .1, first
    assert abs(first["dx"]) < 1 and abs(first["dy"]) < 1, first
    assert abs(first["w"] - min(first["vw"], first["vh"] * first["ratio"])) < 1.05, first
    assert abs(first["w"] / first["h"] - first["ratio"]) < .003, first
    if not page.locator("#fitMode").is_visible():
        return
    page.locator("#plus").click()
    assert page.evaluate(MEASURE)["w"] > first["w"]
    page.locator("#view").select_option("system")
    assert page.locator("#fitMode").text_content() == "Fit Width"
    page.locator("#view").select_option("voice", force=True)
    assert page.locator("#fitMode").text_content() == "Fit Staff"

class PartFocusFitTest(unittest.TestCase):
    def test_native_aspect_fit_in_desktop_and_phone_orientations(self):
        path = Path(os.environ.get("SCORETAPE_PLAYER", PLAYER))
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            tape = Path(directory) / "fixture.scoretape"
            write_fixture(tape)
            with playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"),
                                            ignore_default_args=["--hide-scrollbars"]) as browser:
                for width,height,mobile in [(1180,840,False),(390,844,True),(844,390,True)]:
                    with self.subTest(width=width, height=height):
                        p=browser.new_page(viewport={"width":width,"height":height},is_mobile=mobile,has_touch=mobile)
                        try:
                            p.set_default_timeout(3000)
                            url="https://scoretape.test/pdf-lab.html"
                            p.route(url,lambda route: route.fulfill(path=path,content_type="text/html"))
                            p.goto(url)
                            p.locator("#load").set_input_files(tape)
                            p.locator("#sheet .hit").first.wait_for()
                            assert_part_focus(p)
                        finally:
                            p.close()
