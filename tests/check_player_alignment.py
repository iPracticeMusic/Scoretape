"""Check a PDF ScoreTape against independently measured, top-left PDF-point ink bounds."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from zipfile import ZipFile

import pymupdf
from playwright.sync_api import sync_playwright

PLAYER = Path(__file__).resolve().parents[1] / "pdf-lab.html"
POINT_TOLERANCE = 0.25
PIXEL_TOLERANCE = 1  # CSS pixels, after cropping and zoom


class AlignmentError(AssertionError):
    pass


def read_landmarks(path, reference):
    """Resolve the same timeline IDs that the standalone player imports, before opening a browser."""
    with ZipFile(path) as tape:
        manifest = json.loads(tape.read("manifest.json"))
        visual = manifest["visual"]
        score = json.loads(tape.read(visual["map"]))
        parts = json.loads(tape.read(manifest["timeline"]))["parts"]
        pdf = tape.read(visual["pdf"])
        digest = hashlib.sha256(pdf).hexdigest()
        if reference["sourcePdfSha256"] != digest or score.get("sourcePdfSha256", digest) != digest:
            raise AlignmentError("Package: the reference, map and embedded PDF must match")
        if not reference["notes"] or score["notes"].keys() != reference["notes"].keys():
            raise AlignmentError("Package: the measured and mapped note IDs differ")
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            sizes = [(p.rect.width, p.rect.height) for p in doc]
        if len(sizes) != len(score["pages"]):
            raise AlignmentError("Package: the map and PDF have different page counts")
        for pg, (size, mapped) in enumerate(zip(sizes, score["pages"])):
            if any(abs(actual - mapped[k]) > POINT_TOLERANCE
                   for k, actual in zip(("width", "height"), size)):
                raise AlignmentError(f"Package: page {pg + 1} dimensions differ from its PDF")
        page_hashes = [hashlib.sha256(tape.read(p["image"])).hexdigest() for p in score["pages"]]

    if "pageImageSha256" in reference and page_hashes != reference["pageImageSha256"]:
        raise AlignmentError("Package: the page images differ from the measured engraving")

    result = []
    for role, part in enumerate(parts):
        for event in part["notes"]:
            note_id = event["id"]
            if note_id not in reference["notes"]:
                continue  # Unmapped timeline events have no overlay.
            ink = reference["notes"][note_id]
            left, top, right, bottom = ink["bounds"]
            pg = ink["page"]
            box = score["notes"][note_id]
            system = box["system"]
            box_page = box.get("page")
            if box_page is None and 0 <= system < len(score["systems"]):
                box_page = score["systems"][system].get("page")
            if box_page is None and len(sizes) == 1:
                box_page = 0
            if box_page != pg or system != ink["system"] or not 0 <= pg < len(sizes):
                raise AlignmentError(f"Package: {note_id} is on the wrong page or system")
            width, height = sizes[pg]
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise AlignmentError(f"Reference: {note_id} has invalid ink bounds")
            x, y = (left + right) / 2, (top + bottom) / 2
            if not all(math.isclose(box[k], v, abs_tol=POINT_TOLERANCE, rel_tol=0)
                       for k, v in [("x", x), ("y", y)]):
                raise AlignmentError(f"Package: {note_id} stored at ({box['x']}, {box['y']}), "
                                     f"printed center ({x}, {y}) on page {pg + 1}")
            # Once the stored center passes the ink check, isolate the player's contribution.
            result.append(dict(id=note_id, role=role, time=event["s"], page=pg, x=box["x"], y=box["y"],
                               width=width, height=height, imageHash=page_hashes[pg],
                               duration=event["d"]))
    if {n["id"] for n in result} != reference["notes"].keys():
        raise AlignmentError("Package: mapped landmarks are missing from the timeline")
    return result


# Project the validated page point through the image, independently of both overlays.
# Browser rectangles include SVG transforms, zoom, crop and current scroll offset.
MEASURE = """n => {
    const image = document.querySelector('#sheet image');
    const bounds = image.getBoundingClientRect();
    const x = bounds.left + n.x / n.width * bounds.width;
    const y = bounds.top + n.y / n.height * bounds.height;
    function error(element) {
        const r = element.getBoundingClientRect();
        return Math.max(Math.abs(r.left + r.width / 2 - x), Math.abs(r.top + r.height / 2 - y));
    }
    const marks = Array.from(document.querySelectorAll('#marks .activeMark'));
    const mark = marks.find(e => e.dataset.note === n.id || JSON.parse(e.dataset.notes || "[]").includes(n.id));
    // Repeated notes can share one target even when their timelines carry different lyrics.
    const hits = Array.from(document.querySelectorAll('#sheet .hit'));
    return {mark: mark ? error(mark) : null, hit: hits.length ? Math.min(...hits.map(error)) : null,
            url: image.href.baseVal, x, y};
}"""


def open_player(browser, tape, player=PLAYER):
    page = browser.new_page(viewport={"width": 940, "height": 740})
    # Serve the real page entirely in this isolated browser context.
    url = "https://scoretape.test/pdf-lab.html"
    page.route(url, lambda route: route.fulfill(path=player, content_type="text/html"))
    page.goto(url)
    page.locator("#load").set_input_files(tape)
    page.wait_for_function("!document.querySelector('#app').hidden || "
                           "document.querySelector('#loadStatus').textContent.startsWith('Cannot open')")
    if page.locator("#app").is_hidden():
        raise AlignmentError(page.locator("#loadStatus").inner_text())
    return page


def seek(page, time):
    page.locator("#seek").evaluate("""(slider, time) => {
        slider.value = time;
        slider.dispatchEvent(new Event('input'));
    }""", time)


def check_display(page, n, hashes):
    reading = page.evaluate(MEASURE, n)
    url = reading["url"]
    if url not in hashes:
        hashes[url] = page.evaluate("""async url => {
            const bytes = await (await fetch(url)).arrayBuffer();
            const hash = await crypto.subtle.digest('SHA-256', bytes);
            return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
        }""", url)
    if hashes[url] != n["imageHash"]:
        raise AlignmentError(f"Player: {n['id']} is over the wrong page image")
    for key in ("mark", "hit"):
        error = reading[key]
        if error is None or error > PIXEL_TOLERANCE:
            raise AlignmentError(f"Player: {n['id']} page {n['page'] + 1} {key} "
                                 f"center error {error} CSS px (missing if None)")
    return reading


def check_views(page, notes):
    hashes = {}
    for mode in ("page", "voice"):
        page.locator("#view").select_option(mode)
        for zoom in (100, 150):
            if zoom == 150:
                # A stable crop should grow on screen when the zoom control is used.
                sheet = page.locator("#sheet")
                before = sheet.bounding_box()["width"]
                for _ in range(2):
                    page.locator("#plus").click()
                if abs(sheet.bounding_box()["width"] - before * 1.5) > 1:
                    raise AlignmentError(f"Player: {mode} zoom did not scale the displayed score")
            if page.locator("#zoom").inner_text() != f"{zoom}%":
                raise AlignmentError(f"Player: expected zoom {zoom}%")
            current_role = None
            for n in notes:
                if n["role"] != current_role:
                    page.locator("#part").select_option(str(n["role"]))
                    current_role = n["role"]
                # The transport exposes centisecond steps. Seek inside this event.
                t = math.ceil((n["time"] - 0.0001) * 100) / 100
                if t >= n["time"] + n["duration"] - 0.0001:
                    raise AlignmentError(f"Transport: {n['id']} is shorter than a seek step")
                seek(page, t)
                try:
                    check_display(page, n, hashes)
                except AlignmentError as exc:
                    raise AlignmentError(f"{mode} at {zoom}%: {exc}") from exc
        for _ in range(2):
            page.locator("#minus").click()


def launch(p):
    return p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tape", type=Path)
    parser.add_argument("measurements", type=Path, help="Measured-ink JSON for this exact PDF")
    args = parser.parse_args()
    try:
        notes = read_landmarks(args.tape, json.loads(args.measurements.read_text()))
        with sync_playwright() as playwright, launch(playwright) as browser:
            check_views(open_player(browser, args.tape), notes)
    except AlignmentError as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{len(notes)} landmarks passed in Full Page and Part Focus at 100% and 150%.")
