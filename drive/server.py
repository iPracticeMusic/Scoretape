"""Single-director pilot. Run on loopback or behind a trusted HTTPS proxy."""
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import zipfile

from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 60 * 1024 * 1024
ASSETS = {'index.html', 'library.css', 'retro.css', 'signatures.js', 'cover.js',
          'package-reader.js', 'player.html', 'pdf-lab.html', 'icon-180.png',
          'icon-192.png', 'icon-512.png', 'manifest.webmanifest', 'sw.js',
          'drive.html', 'drive.css', 'drive.js'}
routes = web.RouteTableDef()
DB = web.AppKey('database', sqlite3.Connection)
KEY = web.AppKey('director_key', bytes)
ATTEMPTS = web.AppKey('attempts', dict)


def require(condition, message):
    if not condition:
        raise web.HTTPBadRequest(text=message)


def inspect_tape(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = z.infolist()
            if len(files) > 100 or sum(f.file_size for f in files) > LIMIT:
                raise ValueError
            if any(f.compress_type not in (0, 8) or f.flag_bits & 1 for f in files):
                raise ValueError
            if len(set(z.namelist())) != len(files) or z.testzip():
                raise ValueError
            m = json.loads(z.read('manifest.json'))
            data = json.loads(z.read(m['timeline']))
            if m['format'] != 'scoretape' or m['version'] != 1 or not data['measures']:
                raise ValueError
            if not 0 < data['duration'] <= 1800 or not 1 <= len(data['parts']) <= 12:
                raise ValueError
            tracks = {t['id']: t['audio'] for t in m['tracks']}
            for part in data['parts']:
                z.getinfo(tracks[part['id']])
            if m.get('visual'):
                v = m['visual']
                chart = json.loads(z.read(v['map']))
                pages = chart['pages']
                if v['format'] != 'pdf-note-map-v1' or not isinstance(pages, list) or not pages:
                    raise ValueError
                for page in pages:
                    z.getinfo(page['image'])
            elif not any(n.lower().endswith(('.xml', '.musicxml')) for n in z.namelist()):
                raise ValueError
            return str(m.get('title') or data.get('title') or 'Untitled')[:160], round(data['duration'])
    except Exception as exc:
        raise web.HTTPBadRequest(text='Invalid or unsupported ScoreTape.') from exc


def pin_hash(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=salt.encode(), n=16384, r=8, p=1)


@web.middleware
async def guard(request, handler):
    try:
        if request.path.startswith('/api/director/'):
            auth = request.headers.get('Authorization', '')
            if not secrets.compare_digest(auth.encode(), b'Bearer ' + request.app[KEY]):
                raise web.HTTPUnauthorized(text='Check your director key.')
        response = await handler(request)
    except web.HTTPException as exc:
        response = web.Response(status=exc.status, text=exc.text)
    except (json.JSONDecodeError, UnicodeError):
        response = web.Response(status=400, text='Invalid request.')
    response.headers.update({'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer',
                             'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'SAMEORIGIN',
                             'Cross-Origin-Resource-Policy': 'same-origin'})
    return response


@routes.get('/')
@routes.get('/{asset}')
async def page(request):
    name = request.match_info.get('asset', 'drive.html')
    if name not in ASSETS:
        raise web.HTTPNotFound()
    return web.FileResponse(ROOT / name)


def songs(db, folder, public=False):
    sql = 'SELECT id,title,duration,visible FROM songs WHERE folder=?'
    if public:
        sql += ' AND visible=1'
    return [dict(r) for r in db.execute(sql + ' ORDER BY title COLLATE NOCASE', (folder,))]


@routes.get('/api/director/folders')
async def listing(request):
    db = request.app[DB]
    return web.json_response([dict(r, songs=songs(db, r['id'])) for r in db.execute(
        'SELECT id,name,token,pin IS NOT NULL AS locked FROM folders ORDER BY id DESC')])


@routes.post('/api/director/folders')
async def create(request):
    name = (await request.text()).strip()
    require(0 < len(name) <= 100, 'Enter a folder name up to 100 characters.')
    db = request.app[DB]
    with db:
        folder = db.execute('INSERT INTO folders(name) VALUES (?)', (name,)).lastrowid
    return web.json_response({'id': folder})


@routes.post('/api/director/{folder:[0-9]+}/share')
async def share(request):
    db, folder = request.app[DB], request.match_info['folder']
    mode = request.query.get('mode')
    require(mode in ('private', 'link', 'pin'), 'Unknown sharing mode.')
    token = None if mode == 'private' else secrets.token_urlsafe(32)
    digest = None
    if mode == 'pin':
        pin = await request.text()
        require(re.fullmatch('[0-9]{4,10}', pin), 'Use 4–10 digits.')
        digest = await asyncio.to_thread(pin_hash, pin, token)
    with db:
        cur = db.execute('UPDATE folders SET token=?,pin=? WHERE id=?', (token, digest, folder))
        require(cur.rowcount, 'Folder unavailable.')
    return web.json_response({'token': token})


@routes.post('/api/director/{folder:[0-9]+}/songs')
async def upload(request):
    db, folder = request.app[DB], request.match_info['folder']
    raw = await request.read()
    title, duration = await asyncio.to_thread(inspect_tape, raw)
    with db:
        require(db.execute('SELECT 1 FROM folders WHERE id=?', (folder,)).fetchone(), 'Folder unavailable.')
        db.execute('INSERT INTO songs(folder,title,duration,body) VALUES(?,?,?,?)',
                   (folder, title, duration, raw))
    return web.json_response({'title': title})


@routes.post('/api/director/song/{song:[0-9]+}/{action}')
async def edit(request):
    action = request.match_info['action']
    require(action in ('show', 'hide', 'remove'), 'Invalid action.')
    db = request.app[DB]
    with db:
        sql = 'DELETE FROM songs WHERE id=?' if action == 'remove' else (
            'UPDATE songs SET visible=' + ('1' if action == 'show' else '0') + ' WHERE id=?')
        require(db.execute(sql, (request.match_info['song'],)).rowcount, 'Song unavailable.')
    return web.json_response({})


@routes.post('/api/listen')
@routes.post('/api/listen/{song:[0-9]+}')
async def listen(request):
    db = request.app[DB]
    token = request.headers.get('X-Share', '')
    row = db.execute('SELECT * FROM folders WHERE token=?', (token,)).fetchone()
    if not row:
        raise web.HTTPNotFound(text='This link is unavailable.')
    if row['pin']:
        pin = request.headers.get('X-Pin', '')
        if not re.fullmatch('[0-9]{4,10}', pin):
            raise web.HTTPUnauthorized(text='Enter the folder PIN.')
        # One process, per-link rolling limit. Reserve a slot before hashing.
        attempts = request.app[ATTEMPTS]
        now = time.monotonic()
        recent = [t for t in attempts.get(token, []) if now - t < 60]
        if len(recent) >= 10:
            raise web.HTTPTooManyRequests(text='Try again in one minute.')
        attempts[token] = recent + [now]
        digest = await asyncio.to_thread(pin_hash, pin, token)
        if not secrets.compare_digest(row['pin'], digest):
            raise web.HTTPUnauthorized(text='Incorrect PIN.')
        if now in attempts[token]:
            attempts[token].remove(now)
        if not db.execute('SELECT 1 FROM folders WHERE token=?', (token,)).fetchone():
            raise web.HTTPNotFound(text='This link is unavailable.')
    song = request.match_info.get('song')
    if not song:
        return web.json_response({'name': row['name'], 'songs': songs(db, row['id'], True)})
    item = db.execute('SELECT body FROM songs WHERE id=? AND folder=? AND visible=1',
                      (song, row['id'])).fetchone()
    if not item:
        raise web.HTTPNotFound(text='This piece is unavailable.')
    return web.Response(body=item['body'], content_type='application/octet-stream')


def make_app(key, path):
    if len(key) < 24 or not key.isascii():
        raise ValueError('Set DRIVE_KEY to a random ASCII secret of at least 24 characters.')
    app = web.Application(middlewares=[guard], client_max_size=LIMIT + 1)
    app[KEY], app[ATTEMPTS] = key.encode(), {}
    db = app[DB] = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS folders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, token TEXT UNIQUE, pin BLOB);
        CREATE TABLE IF NOT EXISTS songs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, folder INTEGER REFERENCES folders(id),
            title TEXT, duration INTEGER, visible INTEGER DEFAULT 0, body BLOB NOT NULL);
        CREATE INDEX IF NOT EXISTS by_folder ON songs(folder);
    ''')
    async def close(app):
        app[DB].close()
    app.on_cleanup.append(close)
    app.add_routes(routes)
    return app


if __name__ == '__main__':
    os.umask(0o077)
    web.run_app(make_app(os.getenv('DRIVE_KEY', ''), os.getenv('DRIVE_DB', 'drive.sqlite3')),
                host='127.0.0.1', port=int(os.getenv('PORT', '8080')), access_log=None)
