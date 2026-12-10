"""Small in-memory rehearsal packages for the API and browser tests."""
import base64
import io
import json
import wave
import zipfile

# Two different page images let browser tests detect reuse of the first page.
PAGE_IMAGES = (
    'iVBORw0KGgoAAAANSUhEUgAAAGQAAABkAQAAAABYmaj5AAAANElEQVR4nGP8z4AAH5kYkMEoj868vwrIvD8fkHk/fiDzODiQeSwCUB7jaGyOJN5oehmyPAC57BDQbX+93QAAAABJRU5ErkJggg==',
    'iVBORw0KGgoAAAANSUhEUgAAAGQAAABkAQAAAABYmaj5AAAANklEQVR4nGP8z4AAH5kYkMEobwB4fxWQeX8+IPN+/EDmcXAg81gEGBgYGEdjc6TxRtPLkOQBAJEEENCxUV5cAAAAAElFTkSuQmCC',
)


def sample_tape(pages=2, *, missing_last_image=False):
    """Use zero pages for a legacy MusicXML tape."""
    parts, tracks, boxes = [], [], {}
    measures = [dict(n=i + 1, s=2 * i, d=2, meter='4/4') for i in range(2)]
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as tape:
        for i, (name, pitch) in enumerate([('Alto', 60), ('Soprano', 69)]):
            notes = []
            for bar in range(2):
                note_id = f'{name}-{bar}'
                page = min(bar, max(0, pages - 1))
                notes.append(dict(id=note_id, m=bar, s=bar * 2, d=2, b=0, staff=1,
                                  name=('C4', 'A4')[i], p=pitch, midi=pitch))
                boxes[note_id] = dict(x=40 + (32 * page), y=70 - i * 40, w=8, system=page)
                if pages > 1:
                    boxes[note_id]['page'] = page
            parts.append(dict(id=name, name=name, clefs=['G'], notes=notes))
            filename = name + '.wav'
            tracks.append(dict(id=name, audio=filename))
            audio = io.BytesIO()
            with wave.open(audio, 'wb') as wav:
                wav.setparams((1, 1, 8000, 0, 'NONE', ''))
                half_period = (15, 9)[i]
                cycle = bytes([120] * half_period + [136] * half_period)
                wav.writeframes((cycle * (32000 // len(cycle) + 1))[:32000])
            tape.writestr(filename, audio.getvalue())
        title = 'Practice duet' if pages else 'Legacy duet'
        manifest = dict(format='scoretape', version=1, title=title, timeline='timeline.json',
                        tracks=tracks)
        if pages:
            images, systems = [], []
            for page in range(pages):
                filename = f'page-{page}.png'
                images.append(dict(image=filename, width=100, height=100))
                systems.append(dict(id=page, full=[0, 0, 100, 100]))
                if pages > 1:
                    systems[-1]['page'] = page
                if not (missing_last_image and page == pages - 1):
                    tape.writestr(filename, base64.b64decode(PAGE_IMAGES[page]))
            manifest['visual'] = dict(format='pdf-note-map-v1', map='map.json')
            tape.writestr('map.json', json.dumps(dict(version=1, pages=images,
                                                      systems=systems, notes=boxes)))
        else:
            tape.writestr('score.xml', '<score-partwise/>')
        tape.writestr('manifest.json', json.dumps(manifest))
        tape.writestr('timeline.json', json.dumps(dict(title=title, tempo=120, duration=4,
                                                       parts=parts, measures=measures)))
    return output.getvalue()
