"""单集交接包里的图文分镜，不需要服务器、网络或脚本。"""

from html import escape as esc

STYLE = """
*{box-sizing:border-box}
html{color-scheme:light;scroll-padding-block:12px}
body{margin:auto;max-width:1240px;background:#faf8f1;color:#173733;font:15px/1.7 "PingFang SC","Microsoft YaHei",sans-serif;overflow-wrap:anywhere;padding:32px clamp(16px,4vw,54px)}
h1,h2{font-family:"Songti SC",serif;line-height:1.3;margin:.25em 0}
h1{font-size:clamp(36px,5vw,58px)}
h2{font-size:clamp(21px,3vw,28px)}
p,figure{margin:0}a{color:inherit;text-underline-offset:4px}
.top,figcaption,.links{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:4px 14px}
.top,small,figcaption,.refs{color:#4d6862;font-size:13px}
header{border-top:4px solid #163b35;padding:14px 0}
header>p{max-width:58em;text-wrap:pretty}.time{display:flex;gap:0 1.3em;flex-wrap:wrap}
.time,b,.state,article:target h2,summary{color:#94421f}
.time,small,figcaption{font-variant-numeric:tabular-nums}
nav{display:flex;gap:4px;overflow:auto;margin:19px 0 9px}
nav a{padding:8px 5px;min-width:66px;font-size:14px;color:white;background:#21514a;text-align:center;text-decoration:none;border-radius:5px}
nav a:nth-child(even){background:#406663}
nav a:hover,nav a:focus-visible{background:#91421f}
article{border-top:1px solid #b3bfb9;display:grid;grid-template-columns:34% 1fr;gap:clamp(18px,3vw,40px);padding:30px 0}
article:target img{outline:3px solid #ab5025;outline-offset:3px}
figure img{display:block;height:auto;width:100%;border-radius:6px}
figcaption{margin-top:10px}
.action{font-size:17px;margin:.65em 0}
.words{color:#843f23;border-left:3px solid #d8996f;padding-inline-start:12px;margin:.5em 0;font-size:17px}
dl{margin:10px 0;display:grid;grid-template-columns:3.6em 1fr;gap:6px}
dt{color:#526d64}dd{margin:0}summary{cursor:pointer}
details{border-top:1px dotted #a0b7ae;margin-top:16px;padding-top:8px}
details p,footer p{margin:.5em 0}
details .links,footer .links{justify-content:flex-start}
.prompt{font:13px/1.6 monospace;white-space:pre-wrap}
footer{padding:20px 0;border-top:2px solid #21514a}
@media(max-width:720px){body{padding-top:16px}nav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))}nav a{min-width:0;font-size:13px;padding-inline:0}article{grid-template-columns:1fr;padding:22px 0}figure{max-width:440px}}
@page{size:A4;margin:14mm}
@media print{
 body{background:white;padding:0;font-size:10pt;line-height:1.45}
 header{padding:2mm 0}h1{font-size:20pt}h2{font-size:14pt}
 header nav,details,.links,.navtip{display:none}
 small,.top,figcaption{font-size:8pt}
 article{break-inside:avoid;grid-template-columns:30% 1fr;gap:6mm;padding:5mm 0}
 .action,.words{font-size:11pt}
 dl{gap:3px;margin:4px 0}
 article:target img{outline:none}figure img{border-radius:0}
}
"""


def render(spec, *, nested=False):
    """时间来自镜表，图片来自实际采用的版本。路径由打包层统一提供。"""
    story = spec["story"]
    ctx = spec["context"]
    cast = {key: p["name"] for key, p in spec["cast"].items()}
    names = {**cast, "旁白": "旁白", "声": "音效"}
    shots = story["shots"]
    timeline = spec["timeline"]

    def path(key):
        return esc(
            spec.get("assetPaths", {}).get(
                key, spec["sourceRoot"] + "/" + spec["assets"][key]["file"]
            )
        )

    def tc(n):
        return f"{n // 60:02d}:{n % 60:02d}"

    def words(t):
        rows = []
        for line in t["dialogue"]:
            who = names[line["speaker"]] + (" · 心声" if line["kind"] == "独白" else "")
            rows.append(f"<p><b>{esc(who)}</b>　{esc(line['text'])}</p>")
        return '<div class="words">' + "".join(rows) + "</div>" if rows else "<small>无台词</small>"

    def shot(t, cue):
        key = cue["image"]
        image = spec["assets"][key]
        identity = "、".join(cast[i] for i in t["cast"]) or "空镜"
        layout = [identity, spec["settings"][t["set"]]["name"]]
        layout.extend(spec["props"][p]["name"] for p in t["props"])
        fields = [
            ("现场", "　/　".join(layout)),
            ("构图", t["composition"]),
            ("镜头", "　·　".join(t[x] for x in ("scale", "angle", "move"))),
            ("表演", t["emotion"] + "　·　" + t["expression"]),
            ("声音", t["sound"]),
            ("连戏", t["match"]),
            ("起帧", t["entry"]),
            ("尾帧", t["exit"]),
        ]
        details = "".join(f"<dt>{label}</dt><dd>{esc(value)}</dd>" for label, value in fields)
        links = "".join(f'<a href="{path(k)}">{esc(k)}</a>' for k in cue["inputs"])
        return f"""<article id="{esc(t["id"])}" data-image="{esc(key)}">
        <figure><a href="{path(key)}"><img src="{path(key)}" width="{image["width"]}" height="{image["height"]}" alt="{esc(t["composition"])}"></a>
        <figcaption><span>{esc(key)}　·　{image["width"]} × {image["height"]}</span><span>页 {t["page"]}　格 {t["cell"]}</span></figcaption></figure>
        <div><div class="top"><b>{esc(t["id"])}　/　{tc(t["start"])} → {tc(t["start"] + t["sec"])}　·　{t["sec"]} 秒</b>
        <span>第 {cue["startFrame"]} 至 {cue["endFrameExclusive"] - 1} 帧</span></div>
        <h2>{esc(t["purpose"])}</h2><p class="action">{esc(t["action"])}</p>
        {words(t)}<dl>{details}</dl>
        <details><summary>目检、输入与原始参考</summary><p>{esc(image["observed"])}</p><p>{esc(image["issue"])}</p>
        <div class="links">{links or "未传入参考"}</div><p class="prompt">{esc(image["prompt"])}</p>
        <p class="refs">SHA-256　{esc(image["sha256"])}</p></details>
        </div></article>"""

    nav = "".join(
        f'<a href="#{esc(t["id"])}" style="flex:{t["sec"]}">{t["number"]:02d} · {t["sec"]}s</a>'
        for t in shots
    )
    collection = "".join(shot(t, c) for t, c in zip(shots, timeline))
    identity = "　/　".join(esc(ctx[k]) for k in ("universe", "branch", "style", "production"))
    blocking = f"<p><b>同框走位　</b>{esc(story['blocking'])}</p>" if story.get("blocking") else ""
    home = ""
    if nested:
        links = ['<a href="../index.html">← 制作手册</a>']
        links.extend(
            f'<a href="../{esc(k)}/index.html">{esc(name)} · 角色册</a>' for k, name in cast.items()
        )
        home = '<div class="links">' + "".join(links) + "</div>"
    return f"""<!doctype html>
<html lang="zh-Hans">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(story["title"])} · 图文分镜</title>
<style>{STYLE}</style>
<header id="top">{home}
<div class="top"><span>{identity}</span><span class="state">图文分镜　/　待人工审阅</span></div>
<h1>{esc(story["title"])}</h1>
<p class="time"><span>{esc(spec["batch"])}　{esc(story["id"])}</span><span>{len(shots)} 格　/　{story["seconds"]} 秒</span><span>每秒 {story["fps"]} 帧　/　共 {timeline[-1]["endFrameExclusive"]} 帧</span></p>
<p>{esc(story["direction"])}</p>{blocking}
<nav aria-label="按画格跳转">{nav}</nav>
<small class="navtip">轻点格号跳转，点画面打开原件。帧号从 0 开始，此处显示每格首帧至最后一帧。可再细分镜头或补帧。</small></header>
<main>{collection}</main>
<footer>
<p><b>仅本集　</b>{esc(story["assumption"])}</p><p><b>连戏复核　</b>{esc(story["quality"])}</p>
<div class="links"><a href="#top">回到顶部 ↑</a><a href="shots.csv">镜头表</a>
<a href="dialogue.vtt">试排字幕</a><a href="episode.json">单集与来源</a></div>
<small>本册给出静帧和拍摄建议，未制作视频或录音。意见和决定保留在原项目的审阅室。</small>
</footer></html>"""
