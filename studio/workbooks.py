"""整卷图文分镜与角色工作册。本机版只引用原件，不复制原图，不访问审阅记录。"""

import csv
import hashlib
import io
import tempfile
from html import escape as esc
from pathlib import Path

import character
import handoff
from catalog import build, digest, require
from dispatch import ROOT, check_id
from workflow import verify_seal


def contents(folder, data):
    require("book" in data, "工作册只用于漫画批次")
    groups = {"角色": [], "单集": []}
    files = {}
    names = set()
    stream = io.StringIO(newline="")
    rows = csv.writer(stream)
    first = True
    timed = []

    def include(group, key, display, caption, cover, items):
        check_id(key)
        require(key.casefold() not in names, "工作册编号冲突")
        names.add(key.casefold())
        for name, payload in items.items():
            files[key + "/" + name] = payload
        groups[group].append((key, display, caption, cover))

    for person in data["cast"]:
        key = person["id"]
        spec, items = character.contents(folder, data, key, False, nested=True)
        label = f"{len(spec['studies'])} 张造型 · {len(spec['performances'])} 段表演"
        include("角色", key, person["name"], label, spec["assets"][person["ref"]], items)
    for story in data["stories"]:
        key = story["id"]
        spec, items = handoff.contents(folder, data, key, False, nested=True)
        label = f"{len(story['shots'])} 格 · {story['seconds']} 秒"
        chosen = data["project"]["display"].get(story["cover"], story["cover"])
        include("单集", key, story["title"], label, spec["assets"][chosen], items)
        if "motion.csv" in items:
            timed.append(spec)
        table = csv.reader(io.StringIO(items["shots.csv"].decode("utf-8-sig")))
        header = next(table)
        if first:
            rows.writerow(["单集号", *header])
            first = False
        rows.writerows([key, *row] for row in table)
    require(names, "本批次暂无可交接内容")
    if not first:
        files["shots.csv"] = stream.getvalue().encode("utf-8-sig")
    if timed:
        files["motion.csv"] = handoff.motion_csv(timed, volume=True)
    files["index.html"] = index(data, groups, motion=bool(timed)).encode("utf-8")
    return files


def export(folder, root=ROOT):
    if (folder / "sealed.json").exists():
        verify_seal(folder)
    data = build(folder, full=True, strict=True)
    files = contents(folder, data)
    base = root / "review-data" / folder.name
    base.mkdir(exist_ok=True, parents=True)
    key = digest({k: hashlib.sha256(v).hexdigest() for k, v in files.items()})
    dest = base / ("workbooks-" + key[:16])
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            staging = Path(tmp) / "workbooks"
            for k, content in files.items():
                out = staging / k
                out.parent.mkdir(exist_ok=True, parents=True)
                out.write_bytes(content)
            staging.rename(dest)
    for k, content in files.items():
        target = dest / k
        require(
            target.is_file() and target.read_bytes() == content,
            "原有工作册有改动，已保留。请先移走该目录 " + dest.name,
        )
    return dest / "index.html"


def index(data, groups, motion=False):
    batch = esc(data["batch"])
    book = data["book"]
    world = book["universe"]
    total = sum(len(s["shots"]) for s in data["stories"])
    name = esc(world["name"])

    def card(key, display, caption, cover):
        path = f"../../../batches/{batch}/" + esc(cover["file"])
        return f"""<a class="card" href="{esc(key)}/index.html">
        <img loading="lazy" width="{cover["width"]}" height="{cover["height"]}" src="{path}" alt="">
        <div><small>{esc(key)}</small><b>{esc(display)}</b></div><span>{esc(caption)}</span></a>"""

    body = "".join(
        f'<h2>{title} <small>{len(rows)}</small></h2><div class="grid">'
        + "".join(card(*row) for row in rows)
        + "</div>"
        for title, rows in groups.items()
        if rows
    )
    links = '<a href="shots.csv">全卷镜头表 ↓</a>' if total else ""
    if motion:
        links += '<a href="motion.csv">全卷动作段 ↓</a>'
    return f"""<!doctype html>
<html lang="zh-Hans"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} · 制作手册</title>
<style>
*{{box-sizing:border-box}}
body{{max-width:1120px;margin:auto;padding:32px clamp(15px,4vw,50px);background:#faf7f0;color:#173937;line-height:1.6;font-family:"PingFang SC",sans-serif;overflow-wrap:anywhere}}
a{{color:inherit;text-underline-offset:5px}}a:hover{{color:#af4018}}
header{{border-top:4px solid #1f493f;padding:18px 0 0;display:flex;flex-wrap:wrap;gap:16px;justify-content:space-between}}
small,.card span{{color:#5b6b62;font-size:13px}}
header small,.card small{{color:#99461f}}
h1,h2{{font-family:"Songti SC",serif;margin:.5em 0}}
h1{{font-size:clamp(32px,5vw,60px);line-height:1.2}}
h2{{border-top:1px solid #becabb;padding:18px 0 5px;margin-top:34px}}
.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:24px}}
.card{{text-decoration:none;break-inside:avoid}}.card small{{margin-right:10px}}
img{{width:100%;display:block;height:auto;aspect-ratio:1;object-fit:contain;border-radius:8px;margin-bottom:8px}}
@media(max-width:880px){{.grid{{grid-template-columns:repeat(3,minmax(0,1fr));gap:17px}}}}
@media(max-width:620px){{.grid{{grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 12px}}body{{padding-top:18px}}header{{font-size:14px}}}}
</style>
<header><small>{batch}　/　{esc(world["branchName"])}　/　待人工审阅</small>
{links}<a href="../../../index.html#/{batch}/home">回到审阅室 ↗</a></header>
<h1>{name} · 制作手册</h1>
<div>{len(groups["角色"])} 位角色　/　{len(groups["单集"])} 集　/　{total} 格　/　每秒 {book["production"]["fps"]} 帧</div>
<p>点封面打开角色工作册或图文分镜。镜头表的时间码和帧号从每集开头算起。<br>
<small>使用项目目录里的原图。本机手册未收录个人意见，需在审阅室中提交决定。</small></p>
<main>{body}</main></html>"""
