"""生成不写审阅记录的连续阅读本。每页只引用四张原图，可独立打印。"""

import html


def esc(value):
    return html.escape(str(value), quote=True)


STYLE = """
:root { color-scheme:light; font:16px/1.5 "PingFang SC","Microsoft YaHei",sans-serif; color:#223938; background:#f6f3ea }
* {box-sizing:border-box}
body {margin:0 auto; padding:0 3% 5em; max-width:940px}
a {color:inherit; text-decoration:none}
a:hover {text-decoration:underline}
h1,h2 {font-family:"Songti SC","STSong",serif; line-height:1.2; margin:.4em 0}
main {display:block}
aside {position:sticky; top:0; z-index:2; display:flex; flex-wrap:wrap; gap:6px 16px; align-items:center; padding:12px 0; border-bottom:1px solid #c3c7bb; background:#f6f3ea; font-size:.88rem}
aside a:first-child {margin-right:auto}
button,label {cursor:pointer; font:inherit; color:#174842}
button {border:none; background:none}
label:before {content:'□　'}
#clean {position:fixed; opacity:0}
#clean:checked~aside label:before {content:'☑　'}
#clean:focus-visible~aside label {outline:2px solid teal}
#clean:checked~main figcaption {display:none}
header {margin:46px 0}
header h1 {font-size:clamp(38px,6vw,64px)}
ol {padding:0; display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,195px),1fr)); list-style:none; gap:9px 16px; margin-top:28px}
li {font-size:15px}
li b, small, figcaption b {color:#8e4626; font-weight:550}
li b {margin-right:10px; font-size:13px}
section {break-inside:avoid; scroll-margin-top:80px; margin-top:44px; padding-top:14px; border-top:1px solid #c3c7bb}
h2 {font-size:clamp(24px,4vw,36px); display:flex; justify-content:space-between; align-items:center}
small {font:13px/1.4 "PingFang SC",sans-serif}
.grid {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:clamp(9px,1.5vw,18px)}
figure {margin:0}
img {width:100%; height:auto; aspect-ratio:1; display:block; object-fit:contain; border-radius:3px}
figcaption {margin:.45em 0 0; font-size:clamp(14px,2vw,17px)}
figcaption p {margin:0 0 .12em}
figcaption b {margin-right:.8em; font-size:.8em}
footer {display:flex; justify-content:space-between; gap:8px; margin-top:18px; font-size:13px; color:#5c6864}
@media (max-width:550px){figcaption b{display:block} aside{font-size:13px;gap:6px}}
@media print {
 @page {size:A4 portrait; margin:15mm}
 :root {background:white; font-size:11pt}
 body {padding:0; max-width:none}
 section {margin:0; padding:0; border:none}
 section+section {break-before:page}
 header, aside, footer, #clean {display:none}
 h2 {font-size:20pt; margin:0 0 7mm}
 .grid {gap:4mm}
 figcaption {font-size:11.5pt}
 figcaption b {display:inline}
}
"""


SILENT_STYLE = """
#clean:checked~:is(header,main) .reveal {display:none}
#clean:checked~header ol {grid-template-columns:repeat(auto-fit,minmax(68px,1fr))}
#clean:checked~header ol a {display:block;border-bottom:1px solid #c3c7bb;padding:5px 0}
#clean:checked~main h2 {margin:.25em 0 .75em}
#clean:checked~main section {border-top:0;padding-top:0}
#clean:checked~main figcaption {display:none}
footer {flex-wrap:wrap}
footer a {text-decoration:underline;text-underline-offset:4px}
@media screen and (min-width:780px){
 #clean:checked~main section {width:min(100%,max(470px,100dvh - 168px));margin-inline:auto}
}
@media print{
 #clean:checked~main h2 {display:none}
 #clean:checked~main section {height:260mm;display:grid;align-content:center}
 #clean:checked~main .grid {width:100%;gap:3mm}
}
"""


def reader(data):
    b = data["book"]
    batch = data["batch"]
    universe = b["universe"]
    lookup = {x["item"]: x for x in data["images"]}
    names = {x["id"]: x["name"] for x in data["cast"]}
    names.update({"声": "音效", "旁白": "旁白"})
    series = {x["id"]: x["name"] for x in b["series"]}
    choices = data["project"]["display"]
    home = "../../index.html#/" + batch + "/"
    title = esc(universe["name"])
    silent = "casting" in b
    hide = "隐藏篇名和动作说明" if silent else "隐藏台词"
    checked = " checked" if silent else ""
    summary = "从左上向右读，点画格看独立原图。" if silent else universe["tagline"]
    toc = []
    sections = []
    for ep in data["stories"]:
        shots = ep["shots"]
        eid = ep["id"]
        if not all(choices.get(t["id"], t["id"]) in lookup for t in shots):
            continue
        name = esc(ep["title"])
        if silent:
            name = f'<span class="reveal">{name}</span>'
        toc.append(f'<li><a href="#{eid}-P01"><b>{eid}</b>{name}</a></li>')
        for pg in ep["pages"]:
            which = pg["number"]
            total = len(pg["panels"])
            size = f"　·　{total} 格" if total != 4 else ""
            cells = []
            for t in shots[(which - 1) * 4 : which * 4]:
                x = lookup[choices.get(t["id"], t["id"])]
                words = ""
                previous = None
                for line in t["dialogue"]:
                    speaker = names[line["speaker"]] + (" · 心声" if line["kind"] == "独白" else "")
                    who = (line["speaker"], line["kind"])
                    label = f"<b>{esc(speaker)}</b>" if who != previous else ""
                    words += f"<p>{label}{esc(line['text'])}</p>"
                    previous = who
                alt = esc(t["action"])
                if silent:
                    words = alt
                    alt = f"{eid} 第 {t['number']} 格，打开原图"
                cells.append(
                    f'<figure data-panel="{t["id"]}"><a href="{esc(x["file"])}" target="_blank" rel="noopener">'
                    f'<img src="{esc(x["file"])}" width="{x["width"]}" height="{x["height"]}" alt="{alt}">'
                    f"</a><figcaption>{words}</figcaption></figure>"
                )
            group = f"<span>{esc(series[ep['series']])}</span>"
            if silent:
                group = f'<a href="{home}clean/{eid}/{which}">无字整页与静音试读 ↗</a>'
            sections.append(
                f'<section id="{pg["id"]}"><h2>{name}'
                f"<small>{eid}　·　{which} / {len(ep['pages'])}{size}</small></h2>"
                f'<div class="grid">{"".join(cells)}</div>'
                f'<footer><a href="#start">↑ 目录</a>{group}'
                f'<a href="{home}story/{eid}/{which}">审阅与分镜 ↗</a></footer></section>'
            )
    return f"""<!doctype html>
<html lang="zh-Hans"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · 连续阅读本</title><style>{STYLE}{SILENT_STYLE if silent else ""}</style></head>
<body id="start"><input type="checkbox" id="clean" aria-label="{hide}"{checked}>
<aside><a href="{home}story">← 审阅室</a><a href="#start">目录</a><label for="clean">{hide}</label><button onclick="window.print()">打印全卷</button></aside>
<header><h1>{title}</h1><p>{esc(summary)}</p>
<small>{esc(universe["branchName"])} · 候选集　/　{len(toc)} 篇　/　{len(sections)} 页</small>
<ol>{"".join(toc)}</ol></header>
<main>{"".join(sections)}</main></body></html>
"""
