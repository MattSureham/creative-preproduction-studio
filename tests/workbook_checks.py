"""离线打开卷一制作手册的每一页，核验交叉引用、图源、时间码和浏览器实际读出的字幕。"""

import csv
import html
import json
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from catalog import build
from comic_browser import start
from workflow import verify_seal


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def captions(page, path):
    # 由浏览器解析同一份 VTT，无需视频、服务器或网络请求。
    return page.evaluate(
        """text=>new Promise((resolve,reject)=>{
          const video=document.createElement('video'),track=document.createElement('track');
          const url=URL.createObjectURL(new Blob([text],{type:'text/vtt'}));
          track.onload=()=>{
            const cues=Array.from(track.track.cues,c=>[c.id,c.startTime,c.endTime,c.text]);
            URL.revokeObjectURL(url);
            video.remove();
            resolve(cues)
          };
          track.onerror=()=>{URL.revokeObjectURL(url);video.remove();reject(Error('VTT'))};
          document.body.append(video);
          track.src=url;
          video.append(track);
          track.track.mode='hidden';
        })""",
        path.read_text(),
    )


def check(index, browser):
    folder = ROOT / "batches/002"
    verify_seal(folder)
    data = build(folder, full=True, strict=True)
    assets = {p["item"]: p for p in data["images"]}
    cast = {c["id"]: c["name"] for c in data["cast"]}
    names = {**cast, "声": "音效", "旁白": "旁白"}
    episodes = {s["id"]: s for s in data["stories"]}
    root = index.parent
    pages = [index] + [root / k / "index.html" for k in [*cast, *episodes]]
    master = table(root / "shots.csv")
    assert len(master) == sum(len(e["shots"]) for e in episodes.values())
    seen, links = {}, []
    images = words = frames = 0
    for file in pages:
        page, errors = start(browser, file.as_uri(), 1220)
        page.evaluate(
            "Promise.all(Array.from(document.images,i=>{i.loading='eager';return i.decode()}))"
        )
        assert page.evaluate(
            "Array.from(document.images).every(i=>i.naturalWidth===1254 && i.naturalHeight===1254)"
        )
        images += page.locator("img").count()
        seen[file] = set(page.locator("[id]").evaluate_all("nodes=>nodes.map(n=>n.id)"))
        links.extend(page.locator("a").evaluate_all("nodes=>nodes.map(n=>n.href)"))
        key = file.parent.name
        if file == index:
            assert page.locator(".card").count() == len(pages) - 1
        elif key in cast:
            spec = json.loads((file.parent / "character.json").read_text())
            assert spec["actor"]["name"] == cast[key]
            assert not set(spec["assets"]) & set(data["project"]["alternates"])
            assert page.locator("img").count() == len(spec["studies"]) + len(spec["performances"])
        else:
            story = episodes[key]
            spec = json.loads((file.parent / "episode.json").read_text())
            assert spec["review"] == "AWAITING_HUMAN_REVIEW" and spec["story"] == story
            rows = table(file.parent / "shots.csv")
            assert [r for r in master if r["单集号"] == key] == [{"单集号": key, **r} for r in rows]
            art = page.locator("article").evaluate_all(
                "nodes=>nodes.map(n=>[n.id,n.dataset.image,n.querySelector('img').src])"
            )
            assert len(art) == len(rows) == len(story["shots"]) == len(spec["timeline"])
            expected = []
            start_at = 0
            fps = story["fps"]
            for t, row, cue, shown in zip(story["shots"], rows, spec["timeline"], art):
                item = t["art"]["item"]
                src = assets[item]
                assert shown == [t["id"], item, (folder / src["file"]).as_uri()]
                assert row["画格"] == cue["panel"] == t["id"] and cue["image"] == item
                assert row["SHA256"] == src["sha256"] and row["排版原图"] == src["file"]
                assert [assets[k]["file"] for k in row["直接引用"].split()] == src["refs"]
                assert int(row["首帧"]) == cue["startFrame"] == start_at * fps
                lines = t["dialogue"]

                def boundary(n):
                    return (start_at * 1000 + t["sec"] * 1000 * n // len(lines)) / 1000

                for i, line in enumerate(lines):
                    speaker = names[line["speaker"]] + ("·心声" if line["kind"] == "独白" else "")
                    expected.append(
                        [
                            t["id"] + "-" + str(i + 1),
                            boundary(i),
                            boundary(i + 1),
                            speaker + "　" + line["text"],
                        ]
                    )
                start_at += t["sec"]
                assert int(row["止帧（不含）"]) == cue["endFrameExclusive"] == start_at * fps
            assert start_at == story["seconds"]
            frames += start_at * fps
            cues = captions(page, file.parent / "dialogue.vtt")
            for cue in cues:
                cue[3] = html.unescape(cue[3])
            assert cues == expected, (key, cues, expected)
            words += len(cues)
        for width in (1220, 390, 320):
            page.set_viewport_size(dict(width=width, height=880))
            for expanded in (False, True):
                page.evaluate(
                    "v=>document.querySelectorAll('details').forEach(d=>d.open=v)", expanded
                )
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                    key,
                    width,
                )
        assert not errors and not page.evaluate("localStorage.length"), errors
        page.context.close()
    for address in links:
        parsed = urlsplit(address)
        assert parsed.scheme == "file" and not parsed.netloc, address
        target = Path(unquote(parsed.path)).resolve()
        assert target.is_relative_to(ROOT) and target.is_file(), address
        if target == ROOT / "index.html":
            assert parsed.fragment == "/002/home"
        elif parsed.fragment:
            assert unquote(parsed.fragment) in seen[target], address
    print(
        f"{len(pages)} 页，{images} 处图像，{len(links)} 个链接，{len(master)} 格，{frames} 帧，{words} 条字幕。三档宽度与离线核验通过。"
    )


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            check(Path(sys.argv[1]).resolve(), browser)
        finally:
            browser.close()
