# PDF note alignment

From the repository root, install the test dependencies and run the regression suite.

```sh
python -m pip install -r tests/requirements.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
```

The suite imports an original two-page ScoreTape through the standalone PDF player's file input. The engraving and the stored map are authored separately. The tests exercise both parts, filled and hollow noteheads, repeated notes, page turns, cropping, zoom, auto-scroll and a click on the printed note. The GitHub pull-request check runs this suite on player or test changes.

## Check an outgoing packet

Run the existing engraving-side ink-bounds check during export. For the browser check, use the same independent measurements of the final printed noteheads or rests. Page coordinates are PDF points measured from the top left. The sidecar contains the SHA-256 of the exact packaged PDF and one entry per mapped timeline ID.

```json
{
  "sourcePdfSha256": "<SHA-256 of the embedded PDF>",
  "notes": {
    "example-id": {"page": 0, "system": 0, "bounds": [40, 59, 52, 67]}
  }
}
```

```sh
python tests/check_player_alignment.py rehearsal.scoretape measured-ink.json
```

A package failure identifies a stored center more than 0.25 PDF points from the reference, a mismatched source, or a page/landmark inconsistency. A player failure identifies the page, view, zoom, note ID and missing or displaced overlay. The browser compares the highlight and tap target against the validated stored center projected onto the displayed page image, allowing one CSS pixel. Each mapped event is checked in Full Page and Part Focus at 100% and 150%. A nonzero exit stops a release script. For real packets, verify that the measured artwork is the one used to produce the embedded page PNGs.

For repeatable checks of previously reviewed artwork, include a `pageImageSha256` array with the SHA-256 of each reviewed PNG in display order. This also catches repackaged page images that no longer match the measured engraving.

To use an already installed Chromium, set `CHROMIUM_PATH` to its executable.

## Keep Part Focus consistent in every PDF player

Use the current `pdf-lab.html` on `main` as the reference for new rehearsal decks. Part Focus defaults to **Fit Staff**, which uses the smaller of the height and width limits and centers the crop without changing its aspect ratio. Manual Fit Width and zoom still work; Full Page and Current Line keep their existing fit controls. The PDF player used by a hosted deck can be tested from this suite with `SCORETAPE_PLAYER=/absolute/path/to/player.html` and `python -m unittest discover -s tests -p 'test_part_focus_fit.py'`. Run the scrollbar and alignment tests too when copying player code. Keep using the original audio and score bytes; this is a renderer change only.
