"""Run the Drive player regression, optionally also checking a supplied PDF tape."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from sample_tape import PAGE_IMAGES, sample_tape


def check_page(player, number):
    expect(player.locator('#pageNumber')).to_have_text(f'Page {number} of 2')
    image = player.locator('#sheet image').evaluate("""async element => {
        const response = await fetch(element.getAttribute('href'));
        const bytes = new Uint8Array(await response.arrayBuffer());
        return btoa(String.fromCharCode(...bytes));
    }""")
    assert image == PAGE_IMAGES[number - 1]


def check_practice(guest):
    player = guest.frame_locator('#frame')
    expect(player.locator('#view')).to_have_value('voice')
    expect(player.locator('#activePart')).to_have_text('Soprano')
    expect(player.locator('#volume0')).to_have_value('0')
    expect(player.locator('#volume1')).to_have_value('100')
    player.locator('#part').select_option(label='Alto')
    expect(player.locator('#activePart')).to_have_text('Alto')
    expect(player.locator('#volume0')).to_have_value('100')
    expect(player.locator('#volume1')).to_have_value('0')
    expect(player.locator('.activeMark')).to_have_attribute('data-note', 'Alto-0')
    for view in ('page', 'system'):
        player.locator('#view').select_option(view)
        expect(player.locator('.activeMark')).to_have_count(2)
        expect(player.locator('#volume1')).to_have_value('100')
    player.locator('#view').select_option('voice')

    check_page(player, 1)
    expect(player.locator('#prevPage')).to_be_disabled()
    player.locator('#nextPage').click()
    check_page(player, 2)
    expect(player.locator('#nextPage')).to_be_disabled()
    expect(player.locator('.activeMark')).to_have_attribute('data-note', 'Alto-1')
    expect(player.locator('#measure')).to_have_text('Measure 2')
    expect(player.locator('.activeMark')).to_have_attribute('cx', '72')
    expect(player.locator('.activeMark')).to_have_attribute('cy', '70')

    # Observe a real Web Audio source start, after the sample has decoded.
    frame = guest.frame(name='frame')
    frame.evaluate("""() => {
        window.previewFrames = 0;
        const start = AudioBufferSourceNode.prototype.start;
        AudioBufferSourceNode.prototype.start = function (...args) {
            window.previewFrames = this.buffer.length;
            return start.apply(this, args);
        };
    }""")
    player.locator('.hit').click()
    frame.wait_for_function('window.previewFrames > 0')
    player.locator('#prevPage').click()
    check_page(player, 1)
    for width, height in ((844, 390), (390, 844)):
        guest.set_viewport_size(dict(width=width, height=height))
        frame.wait_for_function("""() => {
            const bounds = document.querySelector('#viewport').getBoundingClientRect();
            const play = document.querySelector('#play').getBoundingClientRect();
            return bounds.height >= 120 && play.bottom <= innerHeight + 1 &&
                   document.documentElement.scrollWidth <= innerWidth;
        }""")


key = secrets.token_hex(32)
root = Path(__file__).resolve().parent.parent
url = 'http://127.0.0.1:8173'
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    tape = Path(tmp) / 'duet.scoretape'
    tape.write_bytes(sample_tape())
    legacy = Path(tmp) / 'legacy.scoretape'
    legacy.write_bytes(sample_tape(pages=0))
    extra_tape = Path(tmp) / 'single.scoretape'
    extra_tape.write_bytes(sample_tape(pages=1))
    if len(sys.argv) > 1:
        extra_tape = Path(sys.argv[1]).resolve(strict=True)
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
        expect(director.locator('#add')).to_be_visible()
        director.set_input_files('#files', [tape, legacy])
        pdf_row = director.locator('article').filter(has_text='Practice duet')
        pdf_row.get_by_text('Show', exact=True).click()
        director.get_by_text('Hide', exact=True).wait_for()
        director.click('#share')
        director.fill('#pass', '0852')
        director.click('#options .gold')
        director.wait_for_selector('#link')
        guest = browser.new_page(viewport={'width': 390, 'height': 844})
        guest.goto(director.input_value('#link'))
        expect(guest.locator('#list button')).to_have_count(0)
        guest.fill('#pin', '0852')
        guest.click('#unlock button')
        guest.wait_for_selector('#list button')
        assert guest.evaluate('document.documentElement.scrollWidth') == 390
        expect(guest.locator('#list article')).to_have_count(1)
        expect(guest.locator('#manage')).to_be_hidden()
        guest.click('#list button')
        check_practice(guest)
        player = guest.frame_locator('#frame')
        player.locator('#play').click()
        player.locator('#clock').filter(has_text='0:01').wait_for(timeout=10000)
        expect(player.locator('#pageNumber')).to_have_text('Page 2 of 2')
        with guest.expect_response(lambda r: r.url.endswith('/api/listen')) as returned:
            player.locator('#eject').click()
        assert returned.value.status == 200
        guest.wait_for_selector('#list button')
        assert guest.evaluate('window.scoreTapeActive === null')
        assert not guest.evaluate('indexedDB.databases()')

        # A fresh link-only guest can use either player without a director login.
        old_link = guest.url
        director.locator('article').filter(has_text='Legacy duet').get_by_text('Show').click()
        director.click('#share')
        director.select_option('#mode', 'link')
        with director.expect_response(lambda r: '/api/director/folders' in r.url):
            director.click('#options .gold')
        expect(director.locator('#link')).not_to_have_value(old_link)
        guest.reload()
        guest.get_by_text('This link is unavailable.').wait_for()
        guest.close()
        guest = browser.new_page()
        guest.goto(director.input_value('#link'))
        expect(guest.locator('#gate')).to_be_hidden()
        guest.locator('article').filter(has_text='Legacy duet').get_by_role('button').click()
        player = guest.frame_locator('#frame')
        expect(player.locator('#modeLabel')).to_have_text('FULL ARRANGEMENT')
        player.locator('#eject').click()
        guest.locator('article').filter(has_text='Practice duet').get_by_role('button').click()
        expect(player.locator('#view')).to_have_value('voice')
        director.on('dialog', lambda dialog: dialog.accept())
        director.click('#revoke')
        director.wait_for_selector('#link', state='hidden')
        player.locator('#eject').click()
        guest.get_by_text('This link is unavailable.').wait_for()
        expect(guest.locator('#layout')).to_be_hidden()

        # Cover older one-page PDF decks, or exercise a caller's real tape end to end.
        director.fill('#name', 'Other rehearsal')
        director.click('#create button')
        expect(director.locator('#heading')).to_have_text('Other rehearsal')
        director.set_input_files('#files', extra_tape)
        director.get_by_text('Show', exact=True).click()
        director.get_by_text('Hide', exact=True).wait_for()
        director.click('#share')
        director.select_option('#mode', 'link')
        director.click('#options .gold')
        director.wait_for_selector('#link')
        guest.goto(director.input_value('#link'))
        guest.click('#list button')
        expect(player.locator('#view')).to_have_value('voice')
        if len(sys.argv) == 1:
            expect(player.locator('#pageNav')).to_be_hidden()
        player.locator('#play').click()
        player.locator('#clock').filter(has_text='0:01').wait_for(timeout=10000)
        player.locator('#eject').click()
        expect(guest.locator('#heading')).to_have_text('Other rehearsal')

        director.goto(url + '/index.html')
        director.get_by_text('Listen to the full score', exact=True).click()
        director.set_input_files('#file', tape)
        director.locator('#detail .primary').click()
        local = director.frame_locator('#frame')
        expect(local.locator('#view')).to_have_value('page')
        local.locator('#eject').click()
        director.click('#change')
        director.get_by_text('Practice Alto', exact=True).click()
        director.locator('#detail .primary').click()
        expect(local.locator('#view')).to_have_value('voice')
        expect(local.locator('#activePart')).to_have_text('Alto')

        director.goto(url + '/pdf-lab.html')
        director.set_input_files('#load', extra_tape)
        director.click('#play')
        director.locator('#clock').filter(has_text='0:01').wait_for(timeout=10000)
        browser.close()
        print('Drive guest access, PDF practice, legacy playback and standalone import passed.')
    finally:
        server.terminate()
        server.wait()
