import io
import os
from pathlib import Path
import secrets

from aiohttp.test_utils import AioHTTPTestCase
from sample_tape import sample_tape
from server import make_app


def fixture():
    if os.getenv('TEST_TAPE'):
        return Path(os.environ['TEST_TAPE']).read_bytes()
    return sample_tape(pages=0)


class Drive(AioHTTPTestCase):
    async def get_application(self):
        key = secrets.token_hex(32)
        self.auth = {'Authorization': 'Bearer ' + key}
        return make_app(key, ':memory:')

    async def admin(self, path, body=b''):
        res = await self.client.post('/api/director/' + path, headers=self.auth, data=io.BytesIO(body) if isinstance(body, bytes) else body)
        self.assertEqual(res.status, 200, await res.text())
        return await res.json()

    async def test_permissions(self):
        data = fixture()
        for name in ('Choir', 'Cantors'):
            folder = await self.admin('folders', name)
            await self.admin(str(folder['id']) + '/songs', data)
        token = (await self.admin('1/share?mode=pin', '0123'))['token']
        headers = {'X-Share': token}
        async def listen(path='', status=200):
            res = await self.client.post('/api/listen' + path, headers=headers)
            self.assertEqual(res.status, status)
            self.assertIn('no-store', res.headers['Cache-Control'])
            return res
        await listen(status=401)
        headers['X-Pin'] = '1234'
        await listen('/1', 401)
        headers['X-Pin'] = '0123'
        self.assertEqual((await (await listen()).json())['songs'], [])
        await listen('/1', 404)
        await self.admin('song/1/show')
        await self.admin('song/2/show')
        await listen('/2', 404)
        self.assertEqual(await (await listen('/1')).read(), data)
        await self.admin('song/1/hide')
        await listen('/1', 404)
        new = await self.admin('1/share?mode=link')
        await listen(status=404)
        headers.clear()
        headers['X-Share'] = new['token']
        await listen()
        await self.admin('song/1/show')
        await self.admin('1/share?mode=private')
        await listen('/1', 404)
        await listen(status=404)

    async def test_shared_pdf_pages(self):
        await self.admin('folders', 'Rehearsal')
        token = (await self.admin('1/share?mode=link'))['token']
        for pages in (1, 2):
            with self.subTest(pages=pages):
                tape = sample_tape(pages)
                await self.admin('1/songs', tape)
                await self.admin(f'song/{pages}/show')
                res = await self.client.post(f'/api/listen/{pages}', headers={'X-Share': token})
                self.assertEqual(res.status, 200)
                self.assertEqual(await res.read(), tape)

    async def test_missing_second_page_is_not_added_to_folder(self):
        await self.admin('folders', 'Rehearsal')
        res = await self.client.post('/api/director/1/songs', headers=self.auth,
                                     data=io.BytesIO(sample_tape(missing_last_image=True)))
        self.assertEqual(res.status, 400)
        folders = await self.client.get('/api/director/folders', headers=self.auth)
        self.assertEqual((await folders.json())[0]['songs'], [])

    async def test_guards(self):
        self.assertEqual((await self.client.get('/api/director/folders')).status, 401)
        self.assertEqual((await self.client.post('/api/director/folders')).status, 401)
        for url in ('/drive.sqlite3', '/drive/server.py', '/.git/config'):
            self.assertEqual((await self.client.get(url)).status, 404)
        await self.admin('folders', 'Test')
        r = await self.client.post('/api/director/1/songs', data=b'invalid', headers=self.auth)
        self.assertEqual(r.status, 400)
        token = (await self.admin('1/share?mode=pin', '9999'))['token']
        for i in range(11):
            res = await self.client.post('/api/listen', headers={'X-Share':token, 'X-Pin':'0000'})
            self.assertEqual(res.status, 401 if i < 10 else 429)
