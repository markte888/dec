"""Builds the site into _site/.

Every top-level folder with photos is one series in the menu. Name folders
"YYYY-MM-DD anything": the menu shows only the date ("december 3 ’25"),
newest first. "YYYY-MM anything" shows "december ’25".
Photos inside a folder (subfolders included) are shown in filename order.
Each photo is resized for the web and saved without camera metadata.
"""
import hashlib
import json
import re
import shutil
from pathlib import Path

from PIL import Image, ImageOps

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

ROOT = Path(__file__).parent
OUT = ROOT / "_site"
MAX_SIDE = 2400
SMALL_SIDE = 1200  # light copy for phones
THUMB_H = 48  # tiny frames under the photo
CACHE = Path(__file__).parent / ".cache"  # resized photos, reused between builds
CACHE.mkdir(exist_ok=True)
QUALITY = 86
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}
SKIP = {"_site", "node_modules"}
DATED = re.compile(r"^(\d{4}-\d{2}(?:-\d{2})?)\s+(.+)$")


def natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july",
               "august", "september", "october", "november", "december"]


def parse(name):
    """'2025-12-03 задания 05.12' -> ('2025-12-03', 'december 3 ’25').

    The menu shows only the date, in one style; the rest of the folder name
    is a note for you and does not appear on the site."""
    m = DATED.match(name)
    if m:
        parts = [int(x) for x in m.group(1).split("-")]
        month = MONTH_NAMES[parts[1] - 1]
        year = f"\u2019{parts[0] % 100:02d}"
        if len(parts) == 3:
            return m.group(1), f"{month} {parts[2]} {year}"
        return m.group(1), f"{month} {year}"
    return "", re.sub(r"[-_]+", " ", name).strip().lower()


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "img").mkdir(parents=True)
    projects = []
    folders = [p for p in ROOT.iterdir()
               if p.is_dir() and not p.name.startswith((".", "_")) and p.name not in SKIP]
    dated = sorted(sorted((p for p in folders if parse(p.name)[0]), key=lambda p: natural(p.name)),
                   key=lambda p: parse(p.name)[0], reverse=True)  # same date: by folder name
    undated = sorted((p for p in folders if not parse(p.name)[0]), key=lambda p: natural(p.name))
    slugs = set()
    for folder in dated + undated:
        files = sorted((f for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in EXTS),
                       key=lambda f: [natural(part) for part in f.relative_to(folder).parts])
        if not files:
            continue
        date, title = parse(folder.name)
        slug = date or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "series"
        while slug in slugs:
            slug += "-2"
        slugs.add(slug)
        dest = OUT / "img" / slug
        dest.mkdir(parents=True, exist_ok=True)
        photos = []
        for i, f in enumerate(files, 1):
            try:
                digest = hashlib.sha1(f.read_bytes()).hexdigest()[:12]
                name = f"{i:03d}-{digest}.jpg"
                sname = name[:-4] + "-s.jpg"
                key = CACHE / f"{digest}-{MAX_SIDE}-{SMALL_SIDE}-{QUALITY}"
                meta = key.with_suffix(".json")
                if not meta.exists():  # new or changed photo: resize once, keep in cache
                    with Image.open(f) as im:
                        icc = im.info.get("icc_profile")
                        im = ImageOps.exif_transpose(im)
                        if im.mode not in ("RGB", "L"):
                            im = im.convert("RGB")
                        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
                        kw = {"quality": QUALITY, "optimize": True, "progressive": True}
                        if icc:
                            kw["icc_profile"] = icc
                        im.save(f"{key}.jpg", "JPEG", **kw)
                        sm = im.copy()
                        sm.thumbnail((SMALL_SIDE, SMALL_SIDE), Image.LANCZOS)
                        sm.save(f"{key}-s.jpg", "JPEG", **kw)
                        meta.write_text(json.dumps({"w": im.width, "h": im.height, "sw": sm.width}))
                if not Path(f"{key}-t{THUMB_H}.jpg").exists():
                    with Image.open(f"{key}-s.jpg") as im:
                        icc = im.info.get("icc_profile")
                        im = im.resize((max(1, round(im.width * THUMB_H / im.height)), THUMB_H), Image.LANCZOS)
                        im.save(f"{key}-t{THUMB_H}.jpg", "JPEG", quality=80, optimize=True,
                                **({"icc_profile": icc} if icc and len(icc) < 4000 else {}))
                d = json.loads(meta.read_text())
                shutil.copy(f"{key}.jpg", dest / name)
                shutil.copy(f"{key}-s.jpg", dest / sname)
                tname = name[:-4] + "-t.jpg"
                shutil.copy(f"{key}-t{THUMB_H}.jpg", dest / tname)
                photos.append({"src": f"img/{slug}/{name}", "sm": f"img/{slug}/{sname}",
                               "th": f"img/{slug}/{tname}",
                               "sw": d["sw"], "w": d["w"], "h": d["h"]})
            except Exception as e:  # a broken file should not stop the whole site
                print(f"skipped {f}: {e}")
        projects.append({"id": slug, "title": title, "date": date, "photos": photos})
        print(f"{folder.name}: {len(photos)} photos")
    # several series on one date: "october 25 ’26 i", "… ii", …
    roman = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"]
    for pr in projects:
        same = [q for q in projects if q["date"] and q["date"] == pr["date"]]
        if len(same) > 1:
            pr["title"] += " " + roman[same.index(pr)]
    for pr in projects:
        del pr["date"]
    (OUT / "photos.json").write_text(json.dumps({"projects": projects}, indent=1))
    shutil.copy(ROOT / "index.html", OUT / "index.html")
    for extra in ("CNAME", "favicon.ico", "favicon.svg", "apple-touch-icon.png"):
        if (ROOT / extra).exists():
            shutil.copy(ROOT / extra, OUT / extra)
    (OUT / ".nojekyll").write_text("")


if __name__ == "__main__":
    main()
