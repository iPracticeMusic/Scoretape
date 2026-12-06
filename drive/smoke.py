"""Run with a trusted PDF-map ScoreTape longer than two seconds. No fixture is committed."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

tape = Path(sys.argv[1]).resolve(strict=True)
key = secrets.token_hex(32)
root = Path(__file__).resolve().parent.parent
url = 'http://127.0.0.1:8173'
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    server = subprocess.Popen([sys.executable, 'drive/server.py'], cwd=root,
        env=dict(os.environ, DRIVE_KEY=key, DRIVE_DB=tmp + '/test.sqlite3', PORT='8173'))
    try:
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError('Test server failed to start')
            try:
                with urlopen(url, timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        director = browser.new_page()
        director.goto(url)
        director.fill('#key', key)
        director.click('#auth button')
        director.fill('#name', 'Adult Choir')
        director.click('#create button')
        director.set_input_files('#files', tape)
        director.get_by_text('Show', exact=True).click()
        director.get_by_text('Hide', exact=True).wait_for()
        director.click('#share')
        director.fill('#pass', '0852')
        director.click('#options .gold')
        director.wait_for_selector('#link')
        guest = browser.new_page(viewport={'width': 390, 'height': 844})
        guest.goto(director.input_value('#link'))
        guest.fill('#pin', '0852')
        guest.click('#unlock button')
        guest.wait_for_selector('#list button')
        assert guest.evaluate('document.documentElement.scrollWidth') == 390
        guest.click('#list button')
        player = guest.frame_locator('#frame')
        player.locator('#play').click()
        player.locator('#clock').filter(has_text='0:01').wait_for(timeout=10000)
        with guest.expect_response(lambda r: r.url.endswith('/api/listen')) as returned:
            player.locator('#eject').click()
        assert returned.value.status == 200
        guest.wait_for_selector('#list button')
        assert not guest.evaluate('indexedDB.databases()')
        director.on('dialog', lambda dialog: dialog.accept())
        director.click('#revoke')
        director.wait_for_selector('#link', state='hidden')
        guest.reload()
        guest.get_by_text('This link is unavailable.').wait_for()
        director.goto(url + '/index.html')
        director.set_input_files('#file', tape)
        director.wait_for_function('items.size === 1')
        browser.close()
        print('Drive playback, revocation and original import passed.')
    finally:
        server.terminate()
        server.wait()
