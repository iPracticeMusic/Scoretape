"""An original two-part engraving. The printed artwork is independent of the serialized map."""
import hashlib
import io
import json
import wave
from zipfile import ZipFile

import pymupdf


# Final-page ink edges, in PDF points. Each pair belongs to one staff.
ARTWORK = [
    ((280, 260), [[(40, 59, 52, 67), (218, 53, 230, 61)],
                  [(40, 186, 52, 194), (218, 177, 230, 185)]]),
    ((330, 310), [[(49, 91, 61, 99), (282, 85, 294, 93)],
                  [(49, 236, 61, 244), (282, 224, 294, 232)]]),
]

# A frozen, known-good export. Do not calculate these landmarks from ARTWORK.
# The third beat revisits the first printed note on each staff.
EVENTS = [
    [(0, 46, 63), (0, 224, 57), (0, 46, 63), (1, 55, 95), (1, 288, 89)],
    [(0, 46, 190), (0, 224, 181), (0, 46, 190), (1, 55, 240), (1, 288, 228)],
]
PARTS = ["Soprano", "Bass"]


def write_fixture(path):
    bounds = {}
    pages, systems, parts, tracks = [], [], [], []
    landmarks = {}
    image_hashes = []
    manifest = {
        "format": "scoretape", "version": 1, "timeline": "timeline.json", "tracks": tracks,
        "visual": {"format": "pdf-note-map-v1", "pdf": "score.pdf", "map": "map.json"},
    }
    with ZipFile(path, "w") as tape, pymupdf.open() as doc:
        for pg, ((width, height), staves) in enumerate(ARTWORK):
            page = doc.new_page(width=width, height=height)
            for staff in staves:
                left, top, right, bottom = staff[0]
                for offset in (-16, -8, 0, 8, 16):
                    y = (top + bottom) / 2 + offset
                    page.draw_line((17, y), (width - 15, y), color=(.55,) * 3, width=.6)
                for left, top, right, bottom in staff:
                    page.draw_line((right - .5, (top + bottom) / 2), (right - .5, top - 20))
                    page.draw_oval((left, top, right, bottom), color=None, fill=(0, 0, 0))
                    if pg:
                        page.draw_oval((left + 3, top + 2, right - 3, bottom - 2),
                                       color=None, fill=(1, 1, 1))
                if pg == 0:
                    page.draw_line((staff[0][2] - .5, staff[0][1] - 20),
                                   (staff[1][2] - .5, staff[1][1] - 20), width=2)
            image = f"page-{pg}.png"
            png = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
            image_hashes.append(hashlib.sha256(png).hexdigest())
            tape.writestr(image, png)
            pages.append(dict(page=pg, width=width, height=height, image=image))
            systems.append(dict(page=pg, index=pg, full=[15, 24, width - 12, height - 27]))
        pdf = doc.tobytes(no_new_id=True)
        digest = hashlib.sha256(pdf).hexdigest()
        tape.writestr("score.pdf", pdf)
        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(5 * 8000 * 2))
        tape.writestr("silence.wav", audio.getvalue())
        for role, events in enumerate(EVENTS):
            notes = []
            for beat, (pg, x, y) in enumerate(events):
                note_id = f"{role}-{beat}"
                printed = (0, 1, 0, 0, 1)[beat]
                bounds[note_id] = dict(page=pg, system=pg, bounds=ARTWORK[pg][1][role][printed])
                landmarks[note_id] = dict(page=pg, system=pg, x=x, y=y, w=12, h=8)
                notes.append(dict(id=note_id, s=beat, d=1, name=("C4", "G3")[role], ly=""))
            parts.append(dict(id=str(role), name=PARTS[role], notes=notes))
            tracks.append(dict(id=str(role), audio="silence.wav", offsetSeconds=0))
        timeline = dict(title="Alignment study", tempo=60, duration=5, parts=parts,
                        measures=[dict(n=i+1, s=i, d=1) for i in range(5)])
        note_map = dict(version=1, coordinateSpace="pdf-points-top-left", noteAnchor="center",
                        sourcePdfSha256=digest, notes=landmarks, pages=pages, systems=systems)
        for name, data in [("manifest.json", manifest), ("map.json", note_map), ("timeline.json", timeline)]:
            tape.writestr(name, json.dumps(data))
    return dict(sourcePdfSha256=digest, pageImageSha256=image_hashes, notes=bounds)
