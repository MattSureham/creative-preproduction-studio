"""可选的本机纸本排版。用已校验的原图和独立文字合成，不带入私人意见。"""

import io
import math
import tempfile
from pathlib import Path

from catalog import build, require
from dispatch import ROOT, checksum, read_json
from timing import utc
from workflow import verify_seal

# 210 × 260 mm。预留页边距，原图在纸上等比放置。
W, H = (v * 72 / 25.4 for v in (210, 260))
M, GAP = 34, 14
SIDE = (W - M * 2 - GAP) / 2
PAPER, INK, SEA, RUST, HAIR = "#fffdf8", "#193934", "#132d3b", "#a54123", "#ccd2c8"
DUSK, GOLD, MILK = "#59716c", "#fbbe73", "#fff9e9"


def export(folder, back=None, root=ROOT, *, blind=False):
    require(not (back and blind), "盲读版不放封面和封底")
    if (folder / "sealed.json").exists():
        verify_seal(folder)
    data = build(folder, full=True, strict=True)
    require(data.get("book") and data["stories"], "需要已经整篇目检的漫画批次")
    try:
        from PIL import Image
        from reportlab import rl_config
        from reportlab.lib.colors import HexColor
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas
    except ImportError as exc:
        raise ValueError("可选合订本需安装 requirements-print.txt，仍可在阅读本直接打印") from exc

    fonts = {
        "Song": ("Supplemental/Songti.ttc", 1),
        "Hei": ("STHeiti Light.ttc", 1),
        "Strong": ("STHeiti Medium.ttc", 1),
        "Mono": ("Menlo.ttc", 0),
    }
    for name, (file, index) in ({} if blind else fonts).items():
        path = Path("/System/Library/Fonts") / file
        require(path.is_file(), "合订本需要本机宋体、黑体和 Menlo 字体，其他系统可用阅读本打印")
        pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=index))

    # 页码包括封面和目录。提前计算书签，允许多页目录及多页角色索引。
    episodes = data["stories"]
    universe = data["book"]["universe"]
    project = data["project"]
    pics = {v["item"]: v for v in data["images"]}
    pics.update(data.get("library", {}).get("assets", {}))
    roles = {v["id"]: v for v in data["cast"]}
    stories = {s["id"]: s for s in episodes}
    cast = [roles[k] for k in project["scope"]["cast"]]
    groups = {s["id"]: s["name"] for s in data["book"]["series"]}
    shots = {t["id"]: t for s in episodes for t in s["shots"]}
    featured = project.get("featured") or [episodes[0]["id"]]
    lead = shots[stories[featured[0]]["cover"]]
    silent = "casting" in data["book"]
    back = back or episodes[-1]["shots"][-1]["id"]
    require(back in shots, "封底应选择已有画格")
    closing = shots[back]
    issue = project["edition"]
    name = universe["name"]
    toc_count = math.ceil(len(episodes) / 20)
    cast_count = math.ceil(len(cast) / 8)
    page = 2 + toc_count
    starts = {}
    for s in episodes:
        starts[s["id"]] = page
        page += len(s["pages"])
    cast_start = page

    rl_config.useA85 = False
    stream = io.BytesIO()
    paper_height = W if blind else H
    book = canvas.Canvas(stream, pagesize=(W, paper_height), invariant=1, pageCompression=1)
    book.setTitle(folder.name if blind else name + " · " + issue)
    book.setAuthor("Creative Pre-production Studio" if blind else name)
    book.setSubject("候选漫画 · 待人工审阅")
    book.setCreator("Creative Pre-production Studio")
    book.setViewerPreference("DisplayDocTitle", "true")
    # 取批次的版本时间，保证同一封存版重复排印时元数据不变。
    ledger = read_json(folder / "run.json")
    stamp = utc(ledger.get("ended_at") or ledger["last_check"]).strftime("D:%Y%m%d%H%M%SZ")
    book.setDateFormatter(lambda *_: stamp)
    missing = set()

    def line(x, y, right, tone=HAIR, weight=0.55):
        book.setStrokeColor(HexColor(tone))
        book.setLineWidth(weight)
        book.line(x, H - y, right, H - y)

    def text(x, y, value, font="Hei", size=11, tone=INK, align="left", limit=None):
        face = pdfmetrics.getFont(font).face
        missing.update(c for c in value if not face.charToGlyph.get(ord(c)))
        width = pdfmetrics.stringWidth(value, font, size)
        if limit and width > limit:
            size *= limit / width
            require(size >= 8, "排版文字过长，请先核对 " + value[:24])
        book.setFont(font, size)
        book.setFillColor(HexColor(tone))
        method = {
            "left": book.drawString,
            "right": book.drawRightString,
            "center": book.drawCentredString,
        }
        method[align](x, H - y, value)
        return pdfmetrics.stringWidth(value, font, size)

    def link(dest, x, top, width, height):
        book.linkRect("", dest, Rect=(x, H - top - height, x + width, H - top), thickness=0)

    def start(key, title=None, color=PAPER):
        book.bookmarkPage(key)
        if title:
            book.addOutlineEntry(title, key, level=0)
        book.setFillColor(HexColor(color))
        book.rect(0, 0, W, H, fill=1, stroke=0)

    def photo(item, x, top, side):
        # 只在 PDF 内编码 DCT 流，原生宽高不变，不输出衍生图片。
        asset = pics[item]
        path = folder / asset["file"]
        width, height = asset["width"], asset["height"]
        ratio = side / max(width, height)
        dw, dh = width * ratio, height * ratio
        # 挂接的旧图清单可能未带 mode，直接读取实际通道数。
        with Image.open(path) as original:
            if original.mode == "RGB":
                buf = io.BytesIO()
                original.save(buf, format="JPEG", quality=92, subsampling=0, optimize=True)
                buf.seek(0)
                source = ImageReader(buf)
            else:
                source = ImageReader(str(path))
        book.drawImage(
            source, x + (side - dw) / 2, paper_height - top - (side + dh) / 2, dw, dh, mask="auto"
        )

    def finish(extra="", dest="contents0"):
        line(M, H - 45, W - M)
        text(M, H - 25, name + "     /     " + issue, "Strong", 9, DUSK, limit=W * 0.45)
        if extra:
            text(W / 2, H - 25, extra, "Hei", 9, DUSK, "center", limit=110)
        text(
            W - M - 41,
            H - 25,
            "目录" if dest == "contents0" else "封面",
            "Strong",
            9,
            RUST,
            "right",
        )
        link(dest, W - M - 72, H - 43, 45, 26)
        text(W - M, H - 25, f"{book.getPageNumber():02}", "Mono", 11, INK, "right")
        book.showPage()

    if blind:
        # 正方形无字本，原格序。缺格留空，不补图、不放书签或本机文件链接。
        margin, gap = 18, 9
        side = (W - margin * 2 - gap) / 2
        for episode in episodes:
            for pg in episode["pages"]:
                for j, key in enumerate(pg["panels"]):
                    x = margin + (side + gap) * (j % 2)
                    y = margin + (side + gap) * (j // 2)
                    photo(shots[key]["art"]["item"], x, y, side)
                book.showPage()
        book.save()
        return store_pdf(stream, folder, root, "blind")

    start("front", "封面", SEA)
    text(M, 42, issue, "Strong", 12, GOLD, limit=280)
    text(W - M, 42, "候选漫画   /   待审", "Strong", 10, MILK, "right")
    text(M - 2, 110, name, "Song", 56, MILK, limit=W - M * 2)
    photo(lead["art"]["item"], 0, H - W, W)
    link("contents0", 0, 0, W, H)
    book.showPage()

    for sheet in range(toc_count):
        start("contents" + str(sheet), "目录" if not sheet else None)
        text(M, 51, name, "Strong", 12, RUST)
        text(
            W - M,
            51,
            f"{len(episodes)} 篇     /     {sum(len(s['pages']) for s in episodes)} 页漫画",
            "Strong",
            11,
            DUSK,
            "right",
        )
        text(M - 2, 110, "目 录", "Song", 34, INK)
        text(M, 141, universe["tagline"], "Hei", 13, DUSK, limit=W - M * 2)
        entries = episodes[sheet * 20 : sheet * 20 + 20]
        for j, s in enumerate(entries):
            if silent and len(entries) <= 8:
                top = 163 + j * 55
                key = s["id"]
                line(M, top, W - M)
                photo(s["shots"][0]["art"]["item"], M, top + 6.5, 42)
                text(M + 57, top + 31, key, "Mono", 10, RUST, limit=34)
                text(M + 100, top + 33, s["title"], "Song", 17, INK, limit=137)
                actors = "、".join(roles[c]["name"] for c in s["cast"])
                text(M + 250, top + 31, actors, "Strong", 12, INK, limit=80)
                family = roles[s["cast"][0]]["category"]
                text(M + 342, top + 31, family, "Hei", 10, DUSK, limit=63)
                text(W - M - 60, top + 31, f"{s['seconds']} 秒", "Hei", 10, DUSK, "right")
                text(W - M, top + 31, f"{starts[key]:02}", "Mono", 11, RUST, "right")
                link("episode-" + key, M, top, W - 2 * M, 55)
                continue
            x = M + (W / 2 - M + 14) * (j // 10)
            top = 172 + (j % 10) * 44
            right = x + W / 2 - M - 14
            key = s["id"]
            line(x, top, right)
            text(x, top + 26, key, "Mono", 9.3, RUST, limit=30)
            text(x + 36, top + 28, s["title"], "Song", 15, INK, limit=right - x - 68)
            text(right, top + 27, f"{starts[key]:02}", "Mono", 10, DUSK, "right")
            link("episode-" + key, x, top, right - x, 43)
        line(M, 621, W - M, INK, 0.85)
        if cast:
            text(M, 650, "角色索引", "Strong", 13, INK)
            text(W - M, 650, f"{cast_start:02}", "Mono", 11, RUST, "right")
            link("actors0", M, 621, W - M * 2, 38)
        finish("点篇名翻页", "front")
    # 漫画页的格序、选图、文字完全沿用分镜数据，空白的对白区不补旁白。
    speakers = {k: x["name"] for k, x in roles.items()}
    speakers.update({"声": "音效", "旁白": "旁白"})
    for episode in episodes:
        eid = episode["id"]
        title = episode["title"]
        total = len(episode["pages"])
        for pg in episode["pages"]:
            n = pg["number"]
            start("episode-" + eid if n == 1 else "page-" + pg["id"], title if n == 1 else None)
            text(M, 48, eid, "Mono", 12, RUST, limit=37)
            text(M + 44, 49, title, "Song", 23, INK, limit=295)
            text(
                W - M,
                46,
                groups[episode["series"]]
                + (f"     ·     第 {n} / {total} 页" if total > 1 else ""),
                "Strong",
                10,
                DUSK,
                "right",
                limit=160,
            )
            line(M, 65, W - M, INK, 0.72)
            for j, key in enumerate(pg["panels"]):
                shot = shots[key]
                x = M + (SIDE + GAP) * (j % 2)
                top = 80 + (SIDE + (GAP if silent else 45)) * (j // 2)
                photo(shot["art"]["item"], x, top, SIDE)
                previous = None
                block = shot["dialogue"]
                step = min(16, 32 / max(len(block), 1))
                require(step >= 10, "本格对白过多，纸本须另行编排 " + key)
                for z, word in enumerate(block):
                    who = word["speaker"]
                    label = speakers[who] + (" · 心声" if word["kind"] == "独白" else "")
                    voice = (who, word["kind"])
                    y = top + SIDE + 18.5 + step * z
                    if previous != voice:
                        offset = (
                            text(x, y - 0.4, label, "Strong", min(step - 1, 9.8), RUST, limit=65)
                            + 8
                        )
                    text(
                        x + offset,
                        y,
                        word["text"],
                        "Hei",
                        min(13.2, step - 1.2),
                        INK,
                        limit=SIDE - offset,
                    )
                    previous = voice
            if silent:
                # 只在署题版给出本页的计时示意。所有文字均在四格之外。
                performer = "、".join(roles[c]["name"] for c in episode["cast"])
                text(M, 633, performer, "Strong", 12, INK, limit=215)
                text(W - M, 633, "静帧试读   /   本页各格停留时间", "Hei", 10, DUSK, "right")
                x = M
                span = sum(shots[k]["sec"] for k in pg["panels"])
                for j, key in enumerate(pg["panels"]):
                    seconds = shots[key]["sec"]
                    width = (W - 2 * M) * seconds / span
                    tone = SEA if j % 2 == 0 else RUST
                    line(x, 650, x + max(0, width - 3), tone, 3)
                    if width >= 28:
                        text(x, 670, str(seconds) + " 秒", "Hei", 10, tone, limit=width - 3)
                    x += width
            finish()
    for sheet in range(cast_count):
        start("actors" + str(sheet), "角色索引" if not sheet else None)
        text(M, 52, name, "Strong", 11, RUST)
        text(W - M, 52, "角色索引", "Strong", 11, DUSK, "right")
        text(
            M - 2,
            105,
            project.get("shelf", {}).get("castHeading", "出场角色"),
            "Song",
            31,
            INK,
            limit=W - 2 * M,
        )
        for j, actor in enumerate(cast[sheet * 8 : sheet * 8 + 8]):
            x = M + (SIDE + GAP) * (j % 2)
            top = 134 + 135 * (j // 2)
            line(x, top, x + SIDE)
            photo(actor["ref"], x, top + 15, 100)
            left = x + 111
            text(left, top + 32, actor["name"], "Song", 17, INK, limit=SIDE - 111)
            text(left, top + 53, actor.get("role", ""), "Strong", 9.6, RUST, limit=SIDE - 111)
            if actor.get("quote"):
                # 角色口头禅优先在句末换行，保持中文标点与前字相连。
                quote = actor["quote"]
                bits = []
                while len(quote) > 13:
                    ends = [n + 1 for n, ch in enumerate(quote[:13]) if ch in "，。！？……"]
                    pos = ends[-1] if ends else 13
                    bits.append(quote[:pos])
                    quote = quote[pos:]
                bits.append(quote)
                require(len(bits) <= 2, "角色短句过长，纸本需重新编排 " + actor["id"])
                for k, phrase in enumerate(bits):
                    text(left, top + 76 + 15 * k, phrase, "Hei", 10.6, INK, limit=SIDE - 111)
            debut = next((s for s in episodes if actor["id"] in s["cast"]), None)
            if debut:
                text(
                    left,
                    top + 114,
                    ("本卷   /   " if silent else "初登场   /   ") + debut["title"],
                    "Hei",
                    9.3,
                    DUSK,
                    limit=SIDE - 111,
                )
                link("episode-" + debut["id"], x, top, SIDE, 126)
        finish("点角色读首篇")
    start("back", "封底", SEA)
    photo(closing["art"]["item"], 0, 0, W)
    last = closing["dialogue"]
    if last:
        text(M, W + 56, last[-1]["text"], "Song", 23, MILK, limit=W - M * 2)
    else:
        text(M, W + 56, universe["tagline"], "Song", 19, MILK, limit=W - M * 2)
    text(M, W + 109, name + "   /   " + issue, "Strong", 10, GOLD, limit=W - 2 * M - 100)
    text(W - M, W + 109, "回到目录", "Strong", 10, MILK, "right")
    link("contents0", 0, W, W, H - W)
    book.showPage()
    require(not missing, "印刷字体缺字 " + "".join(sorted(missing)))
    book.save()
    return store_pdf(stream, folder, root, "album")


def store_pdf(stream, folder, root, edition):
    # 先完成整份，再按内容摘要落到本机。不会覆盖原有改动或修改源批次。
    output = root / "output/pdf"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        staged = Path(tmp) / "album.pdf"
        staged.write_bytes(stream.getbuffer())
        stamp = checksum(staged)
        result = output / (folder.name + "-" + edition + "-" + stamp[:16] + ".pdf")
        if result.exists():
            require(checksum(result) == stamp, "同名合订本已变化，请先移走该文件")
        else:
            staged.rename(result)
    return result
