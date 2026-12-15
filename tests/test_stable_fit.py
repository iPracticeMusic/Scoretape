"""Exercise the real player with a classic, non-overlay vertical scrollbar."""
import os
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright
from alignment_fixture import write_fixture
from check_player_alignment import PLAYER, open_player, seek


def assert_stable_fit(page):
    page.locator("#view").select_option("system")
    page.add_style_tag(content="""
      #viewport {height: 680px !important; max-height: none !important; flex: none !important; min-height: 0 !important; overflow-y: auto;}
      #viewport::-webkit-scrollbar {width: 19px; height: 19px;}
    """)
    # A short notation system fits while a part crop or next page can overflow.
    # Force both states while measuring the real renderer, not a mocked resize listener.
    first, second, third = page.evaluate("""async () => {
      const v=document.querySelector('#viewport'), sheet=document.querySelector('#sheet');
      const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
      v.style.setProperty("height",(sheet.getBoundingClientRect().height+60)+"px","important");
      const sample=async()=>{for(let i=0;i<5;i++)await frame();
        return {viewWidth:v.clientWidth, sheetWidth:sheet.getBoundingClientRect().width,
                overflows:v.scrollHeight>v.clientHeight, h:v.clientHeight, sh:v.scrollHeight, rect:sheet.getBoundingClientRect().height}};
      const extra=document.createElement('div');
      extra.style.height='900px';extra.style.flex='none';
      const a=await sample();v.append(extra);
      const b=await sample();extra.remove();
      return [a,b,await sample()];
    }""")
    assert not first["overflows"] and second["overflows"], (first, second)
    assert first["viewWidth"] == second["viewWidth"] == third["viewWidth"], (first, second, third)
    assert first["sheetWidth"] == second["sheetWidth"] == third["sheetWidth"], (first, second, third)
    assert first["sheetWidth"] <= first["viewWidth"]
    page.set_viewport_size({"width": 760, "height": 740})
    page.wait_for_function("""old => document.querySelector('#sheet').getBoundingClientRect().width < old""", arg=first["sheetWidth"])
    seek(page, 2)
    assert page.locator(".activeMark").count() > 0


class StableFitTest(unittest.TestCase):
    def test_playback_width_survives_scrollbar_transitions(self):
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            tape = Path(directory) / "fixture.scoretape"
            write_fixture(tape)
            with playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"), ignore_default_args=["--hide-scrollbars"]) as browser:
                assert_stable_fit(open_player(browser, tape, Path(os.environ.get("SCORETAPE_PLAYER", PLAYER))))


if __name__ == "__main__":
    unittest.main()
