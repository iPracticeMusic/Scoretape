import io
import json
import os
from pathlib import Path
import secrets
import zipfile

from aiohttp.test_utils import AioHTTPTestCase
from server import make_app


def fixture():
    if os.getenv('TEST_TAPE'):
        return Path(os.environ['TEST_TAPE']).read_bytes()
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as z:
        z.writestr('manifest.json', json.dumps(dict(format='scoretape', version=1,
                   timeline='timeline.json', tracks=[dict(id='voice', audio='guide.mp3')])))
        z.writestr('timeline.json', json.dumps(dict(duration=5, parts=[dict(id='voice')], measures=[{}])))
        z.writestr('score.xml', '<score-partwise/>')
        z.writestr('guide.mp3', 'placeholder')
    return output.getvalue()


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
