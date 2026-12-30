"""用目录、页书签、文字和 PDF 内容流逐项核对《窗沿小事》合订本。"""

import io
import sys
from hashlib import sha256
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from catalog import build


def verify_images(folder, originals, pg, expected):
    drawn = []
    for args, op in pg.get_contents().operations:
        if op == b"Do":
            obj = pg["/Resources"]["/XObject"][args[0]]
            assert obj["/Subtype"] == "/Image"
            assert obj["/Width"] == obj["/Height"] == 1254
            drawn.append(sha256(obj.get_data()).hexdigest())
    assert len(drawn) == len(expected)
    for item, actual in zip(expected, drawn):
        # 比对排版时的压缩字节，不依赖易混淆的缩略图和文件名。
        buf = io.BytesIO()
        with Image.open(folder / originals[item]["file"]) as source:
            source.save(buf, format="JPEG", quality=92, subsampling=0, optimize=True)
        assert actual == sha256(buf.getbuffer()).hexdigest(), item


def check(file):
    folder = ROOT / "batches/002"
    data = build(folder, full=True, strict=True)
    stories = data["stories"]
    cast = {c["id"]: c for c in data["cast"]}
    roles = [cast[k] for k in data["project"]["scope"]["cast"]]
    originals = {i["item"]: i for i in data["images"]}
    reader = PdfReader(file, strict=True)
    pages = reader.pages
    assert len(pages) == 28 and len(stories) == 20 and len(roles) == 8
    assert reader.metadata.title.startswith(data["book"]["universe"]["name"])
    lookup = {p.indirect_reference.idnum: n for n, p in enumerate(pages)}
    bookmarks = {x.title: reader.get_destination_page_number(x) for x in reader.outline}

    def links(p):
        rows = [x.get_object() for x in p.get("/Annots", [])]
        assert all(x["/Subtype"] == "/Link" and "/A" not in x for x in rows)
        return [lookup[a["/Dest"][0].idnum] for a in rows]

    def visuals(pg, expected):
        verify_images(folder, originals, pg, expected)

    assert links(pages[0]) == [1] and links(pages[-1]) == [1]
    cursor = 2
    starts = {}
    count = 0
    shots = {}
    for ep in stories:
        assert bookmarks[ep["title"]] == cursor
        starts[ep["id"]] = cursor
        shots.update({s["id"]: s for s in ep["shots"]})
        for pg in ep["pages"]:
            page = pages[cursor]
            text = "".join(page.extract_text().split())
            assert ep["title"] in text and ep["id"] in text
            assert links(page) == [1]
            visuals(page, [shots[key]["art"]["item"] for key in pg["panels"]])
            for key in pg["panels"]:
                for word in shots[key]["dialogue"]:
                    assert "".join(word["text"].split()) in text, (key, text)
                    count += 1
            cursor += 1
    assert cursor == 26
    assert links(pages[1]) == list(starts.values()) + [26, 0]
    assert bookmarks["角色索引"] == 26
    assert links(pages[26]) == [
        starts[next(s["id"] for s in stories if c["id"] in s["cast"])] for c in roles
    ] + [1]
    assert all(c["name"] in pages[26].extract_text() for c in roles)
    lead = data["project"]["featured"][0]
    cover = next(s["cover"] for s in stories if s["id"] == lead)
    visuals(pages[0], [shots[cover]["art"]["item"]])
    visuals(pages[-1], [shots["E19-04"]["art"]["item"]])
    visuals(pages[26], [c["ref"] for c in roles])
    print(
        f"28 页 · 96 格 · 8 位角色 · {count} 条独立台词与拟声 · {len(bookmarks)} 处书签 · {sum(len(links(p)) for p in pages)} 处内部链接。逐图、逐句及页序核对通过。"
    )


def check_silent(blind, annotated):
    """同一批无字画格的两种排法，逐格比对内容、页序、目录、角色和时长。"""
    import re

    folder = ROOT / "batches/003"
    data = build(folder, full=True, strict=True)
    images = {i["item"]: i for i in data["images"]}
    images.update(data["library"]["assets"])
    actors = {x["id"]: x for x in data["cast"]}
    cast = [actors[k] for k in data["project"]["scope"]["cast"]]
    clean = PdfReader(blind, strict=True)
    full = PdfReader(annotated, strict=True)
    assert len(clean.pages) == len(data["stories"]) == 8 and not clean.outline
    assert len(full.pages) == 12
    marks = {k.title: full.get_destination_page_number(k) for k in full.outline}
    index = {p.indirect_reference.idnum: n for n, p in enumerate(full.pages)}

    def links(p):
        entries = [x.get_object() for x in p.get("/Annots", [])]
        assert all(x["/Subtype"] == "/Link" and "/A" not in x for x in entries)
        return [index[x["/Dest"][0].idnum] for x in entries]

    starts = {}
    first = []
    for j, ep in enumerate(data["stories"]):
        starts[ep["id"]] = j + 2
        assert marks[ep["title"]] == j + 2
        page = clean.pages[j]
        assert not page.extract_text().strip() and not page.get("/Annots")
        assert page.mediabox.width == page.mediabox.height
        items = [t["art"]["item"] for t in ep["shots"]]
        first.append(items[0])
        verify_images(folder, images, page, items)
        pg = full.pages[j + 2]
        verify_images(folder, images, pg, items)
        raw = pg.extract_text()
        assert ep["title"] in raw and actors[ep["cast"][0]]["name"] in raw
        assert [int(s) for s in re.findall(r"(\d+)\s*秒", raw)] == [t["sec"] for t in ep["shots"]]
        assert links(pg) == [1]
    assert links(full.pages[1]) == list(starts.values()) + [10, 0]
    assert links(full.pages[0]) == links(full.pages[-1]) == [1]
    assert marks["角色索引"] == 10
    assert links(full.pages[10]) == [
        starts[next(ep["id"] for ep in data["stories"] if actor["id"] in ep["cast"])]
        for actor in cast
    ] + [1]
    verify_images(folder, images, full.pages[1], first)
    verify_images(folder, images, full.pages[10], [a["ref"] for a in cast])
    hero = next(s for s in data["stories"] if s["id"] == data["project"]["featured"][0])
    verify_images(
        folder,
        images,
        full.pages[0],
        [next(t["art"]["item"] for t in hero["shots"] if t["id"] == hero["cover"])],
    )
    verify_images(folder, images, full.pages[-1], [items[-1]])
    for path in (blind, annotated):
        assert b"/Users/" not in path.read_bytes()
    print(
        f"无字版 8 页、署题版 12 页、{len(marks)} 个书签、{sum(len(links(p)) for p in full.pages)} 个内部跳转。32 格逐图、时长、角色与入口一致。"
    )


if __name__ == "__main__":
    if len(sys.argv) == 3:
        check_silent(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        check(Path(sys.argv[1]))
