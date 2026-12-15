"""Legacy notation renderer keeps a selected part fully visible on a narrow screen."""
import json
import os
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

class LegacyPartFitTest(unittest.TestCase):
    def test_selected_notation_scales_to_the_phone_width(self):
        root=Path(os.environ.get("SCORETAPE_LEGACY_ROOT",ROOT))
        data=dict(title='Legacy fixture',tempo=88,duration=4,
                  measures=[dict(n=1,s=0,d=4)],
                  parts=[dict(name='Soprano',clefs=['G'],notes=[dict(m=0,staff=1,b=0,s=0,d=1,p=60,name='C4',di=28,type='quarter',ly='',ties=[],id='1')])])
        host='<script>window.resizeTape=()=>{};window.scoreTapeActive='+json.dumps(
            dict(data=data,pref='soprano',tracks=[dict(kind='synthesized')],audio=[]))+';</script><iframe name="score" style="width:100%;height:570px;border:0" src="/player.html"></iframe>'
        with sync_playwright() as playwright, playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH")) as browser:
            page=browser.new_page(viewport=dict(width=390,height=844),is_mobile=True,has_touch=True)
            page.route('https://legacy.test/',lambda r:r.fulfill(body='<meta name="viewport" content="width=device-width">'+host,content_type='text/html'))
            page.route('https://legacy.test/player.html',lambda r:r.fulfill(path=root/'player.html',content_type='text/html'))
            page.route('https://legacy.test/signatures.js',lambda r:r.fulfill(path=root/'signatures.js',content_type='text/javascript'))
            page.route('https://legacy.test/retro.css',lambda r:r.fulfill(path=root/'retro.css',content_type='text/css'))
            page.on("pageerror",lambda e: print(e))
            page.goto('https://legacy.test/')
            player=page.frame(name='score')
            player.locator('#score svg').first.wait_for(timeout=5000)
            score=player.locator('#score')
            dims=score.evaluate("""e=>{
              const s=e.querySelector('svg'),b=s.getBoundingClientRect(),p=e.getBoundingClientRect();
              return {w:b.width, h:b.height, available:e.clientWidth,
                      left:b.left-p.left-e.clientLeft, ratio:s.viewBox.baseVal.width/s.viewBox.baseVal.height};
            }""")
            self.assertAlmostEqual(dims['w'],dims['available'],delta=1)
            self.assertAlmostEqual(dims['w']/dims['h'],dims['ratio'],delta=.003)
            self.assertAlmostEqual(dims['left'],0,delta=1)
            self.assertEqual(score.locator('.note.active').count(),1)
            player.locator('#view').select_option('all')
            self.assertIsNone(score.get_attribute('data-part-focus'))
