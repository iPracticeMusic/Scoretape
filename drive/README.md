# ScoreTape Drive · local pilot

This branch adds a single-director web server. The existing local library is at
`/index.html`. Drive is at `/drive.html` or `/` on the pilot server. GitHub Pages
can serve the local player but cannot run the Drive API.

## Start on Windows (PowerShell)

From the repository root with Python 3.12 installed, run these commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r drive/requirements.txt
$env:DRIVE_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:DRIVE_KEY | Set-Clipboard
.\.venv\Scripts\python.exe drive/server.py
```

Open [ScoreTape Drive](http://127.0.0.1:8080/) on that computer and paste the
director key. Keep the key private. Clear the clipboard after signing in.
Ctrl+C stops the server. Re-running the commands creates a new key and keeps
the database. On macOS or Linux use the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r drive/requirements.txt
export DRIVE_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf '%s\n' "$DRIVE_KEY"
python drive/server.py
```

## Try sharing

1. Create a folder. Choose **Add music** and select one or more trusted ScoreTapes.
2. Choose **Show** for each piece the choir should see. New songs are hidden.
3. Choose **Share folder**, set a PIN or choose link-only access, then **Create link**.
4. Copy the link into a private browser window on the same computer. Enter the
   PIN if prompted. Select **Play**. Shared PDFs open in **Part Focus**. Choose
   a voice under **Practice** to solo its audio track, or **Full Page** to hear
   the ensemble. Use the page arrows on multi-page scores. **Eject** returns
   to the folder.
5. Hide a song or revoke the link. Refresh the guest window to check the result.
   Changes to the list keep the same link. Creating another link rotates it.

## Boundaries

- Localhost links work only on the host computer. No public hosting is configured.
  The server binds to loopback. Keep it there for the pilot.
- The database contains music and live sharing tokens. Keep it private. Set
  `DRIVE_DB` to a persistent, backed-up path outside the web root for hosting.
  Serve only through the app's allowlist. Never publish a database or a director key.
- Guests send the fragment token and optional PIN in request headers. The server
  checks both folder and song visibility on each request. Ten failed PIN attempts
  per minute per link trigger a temporary block. The limit is in-process.
- The player loads one complete package into memory on demand. It omits download,
  print and import actions. Responses request no storage. Eject releases the player.
  The app cannot recall loaded bytes or prevent capture. This is not DRM.
- Single director, flat folders, one link per folder, 60 MiB package limit and the
  existing player's score format limits. Sharing a PIN gives every holder the same
  access. No per-member identities, expiry, analytics or streaming yet.
- Before inviting singers, configure a dedicated HTTPS origin, protected persistent
  storage, director authentication, request limits, backups and a security review.
  Test on actual iOS and Android devices. Use only music you may distribute.

## Tests

Run `python -m unittest discover -s drive`. Set `TEST_TAPE` to an optional real
package to exercise the API with your own file. For the browser test, install
Playwright with `python -m pip install playwright`, then run
`python -m playwright install chromium` and
`python drive/smoke.py`. The browser test builds a two-page duet and a legacy
tape, shares them through the pilot on port 8173, and uses a temporary database.
The final checks open a single-page PDF tape through a second shared folder
and the standalone player. To use your own PDF tape for these checks, pass its
path as an argument. Use a tape longer than two seconds.
