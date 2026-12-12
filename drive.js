'use strict';
const el = id => document.getElementById(id);
const token = new URLSearchParams(location.hash.slice(1)).get('share');
const guest = token !== null;
let secret = '', pin = '', current = null, library = [], opening = false;
const notice = message => el('notice').textContent = message;
const run = fn => async event => {
  event?.preventDefault();
  notice('');
  try { await fn(event); } catch (error) { notice(error.message); }
};
function button(label, fn) {
  const b = document.createElement('button');
  b.textContent = label;
  b.onclick = run(fn);
  return b;
}
async function api(path, body, binary = false) {
  const headers = guest ? {'X-Share': token, 'X-Pin': pin} : {Authorization: 'Bearer ' + secret};
  const response = await fetch('/api/' + (guest ? 'listen' : 'director') + path, {
    method: guest || body !== undefined ? 'POST' : 'GET', body, headers,
    cache: 'no-store', redirect: 'error'
  });
  if (!response.ok) {
    if (guest) {
      el('layout').hidden = true;
      el('gate').hidden = response.status !== 401 && response.status !== 429;
      current = null;
    }
    throw Error((await response.text()).slice(0, 180) || 'Unable to open this request.');
  }
  return binary ? response.blob() : response.json();
}
function select(folder) {
  current = folder;
  el('search').value = '';
  el('layout').hidden = false;
  el('manage').hidden = guest || !folder;
  el('music').hidden = !folder;
  if (!folder) return;
  el('heading').textContent = folder.name;
  if (!guest) {
    for (const b of el('folders').children) b.classList.toggle('active', b.dataset.id === String(folder.id));
    el('link').hidden = el('copy').hidden = el('revoke').hidden = !folder.token;
    el('link').value = folder.token ? location.origin + '/drive.html#share=' + folder.token : '';
    const access = !folder.token ? 'Private folder' : folder.locked ? 'PIN required' : 'Anyone with the link';
    el('access').textContent = access + ' · New uploads stay hidden until you share each song.';
  }
  render();
}
function render() {
  const list = el('list');
  list.replaceChildren();
  if (!current) return;
  const query = el('search').value.trim().toLowerCase();
  for (const song of current.songs.filter(s => s.title.toLowerCase().includes(query))) {
    const row = document.createElement('article'), info = document.createElement('div');
    const meta = document.createElement('span');
    info.textContent = song.title;
    meta.textContent = Math.floor(song.duration / 60) + ':' + String(song.duration % 60).padStart(2,'0')
      + (guest ? '' : song.visible ? ' · Visible' : ' · Hidden');
    info.append(meta);
    row.append(info);
    if (guest) {
      const play = button('▶ Play', () => openSong(song, play));
      play.className = 'gold';
      row.append(play);
    } else {
      async function edit(action) {
        if (action === 'remove' && !confirm('Remove “' + song.title + '” from Drive?')) return;
        await api('/song/' + song.id + '/' + action, '');
        await refresh();
      }
      row.append(button(song.visible ? 'Hide' : 'Show', () => edit(song.visible ? 'hide' : 'show')),
                 button('Remove', () => edit('remove')));
    }
    list.append(row);
  }
  if (!list.children.length) list.textContent = query ? 'No matching music.' : 'No music available yet.';
}
async function refresh(id = current?.id) {
  if (guest) {
    const folder = await api('');
    el('gate').hidden = true;
    el('kicker').textContent = 'SHARED MUSIC';
    select(folder);
    return;
  }
  library = await api('/folders');
  el('login').hidden = true;
  el('logout').hidden = false;
  el('folders').replaceChildren(...library.map(f => {
    const b = button(f.name, () => select(f));
    b.dataset.id = f.id;
    return b;
  }));
  select(library.find(f => f.id === id) || library[0]);
}
async function openSong(song, control) {
  if (opening) return;
  opening = control.disabled = true;
  notice('Opening ' + song.title + '…');
  try {
    const pack = await parse(await api('/' + song.id, undefined, true));
    // Let the PDF Player select its practice part. Legacy tapes start in the full arrangement.
    window.scoreTapeActive = pack.pdfPack ? pack : {...pack, pref: 'recording', partIndex: -1};
    el('frame').src = pack.pdfPack ? 'pdf-lab.html?embedded=1&v=0.3.10-landscape' : 'player.html';
    el('shell').hidden = true;
    el('frame').hidden = false;
    notice('');
  } finally { opening = control.disabled = false; }
}
window.resizeTape = height => {
  if (!window.scoreTapeActive?.pdfPack) el('frame').style.height = Math.max(500, height + 4) + 'px';
};
window.ejectTape = () => {
  el('frame').hidden = true;
  el('frame').src = 'about:blank';
  el('frame').style.height = '';
  window.scoreTapeActive = null;
  el('shell').hidden = false;
  run(() => refresh())();
};
el('search').oninput = render;
el('refresh').onclick = run(() => refresh());
el('auth').onsubmit = run(async () => {
  secret = el('key').value;
  el('key').value = '';
  await refresh();
});
el('logout').onclick = () => location.reload();
el('unlock').onsubmit = run(async () => {
  pin = el('pin').value;
  el('pin').value = '';
  await refresh();
});
el('create').onsubmit = run(async () => {
  const folder = await api('/folders', el('name').value);
  el('name').value = '';
  await refresh(folder.id);
});
el('add').onclick = () => el('files').click();
el('files').onchange = run(async () => {
  const folder = current, files = Array.from(el('files').files), errors = [];
  el('files').value = '';
  el('add').disabled = true;
  try {
    for (const file of files) {
      notice('Checking ' + file.name + '…');
      try {
        await parse(file);
        await api('/' + folder.id + '/songs', file);
      } catch (error) { errors.push(file.name + ' — ' + error.message); }
    }
    await refresh(folder.id);
    notice(errors.join(' · ') || 'Music added. Select Show to make a song visible.');
  } finally { el('add').disabled = false; }
});
el('share').onclick = () => el('sharing').showModal();
el('cancel').onclick = () => el('sharing').close();
el('mode').onchange = () => el('passLabel').hidden = el('pass').disabled = el('mode').value !== 'pin';
async function change(mode) {
  const id = current.id;
  const pass = mode === 'pin' ? el('pass').value : '';
  el('pass').value = '';
  el('sharing').close();
  await api('/' + id + '/share?mode=' + mode, pass);
  await refresh(id);
  notice(mode === 'private' ? 'Link revoked.' : 'Link created. Share the PIN separately if required.');
}
el('options').onsubmit = run(() => change(el('mode').value));
el('revoke').onclick = run(() => {
  if (confirm('Disable this link for everyone?')) return change('private');
});
el('copy').onclick = run(async () => {
  el('link').select();
  try { await navigator.clipboard.writeText(el('link').value); notice('Link copied.'); }
  catch { notice('Link selected. Copy it using your device’s Copy command.'); }
});
window.onhashchange = () => location.reload();
if (guest) {
  el('sidebar').hidden = true;
  el('layout').className = 'shared';
  run(() => refresh())();
} else el('login').hidden = false;
