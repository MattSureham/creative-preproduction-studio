"""单角色工作册。正式库和审阅单沿用独立的显式流程。"""

import json
from html import escape

from catalog import build, digest, require
from dispatch import ROOT, check_id
from handoff import add_paths, write_package
from workflow import verify_seal


def select(data, actor):
    require("book" in data, "只适用于漫画批次")
    book = data["book"]
    person = next((p for p in data["cast"] if p["id"] == actor), None)
    require(person, "角色不在本批次")
    images = {p["item"]: p for p in data["images"]}
    images.update(data.get("library", {}).get("assets", {}))
    primary = person["ref"]
    require(primary in images, "缺角色定妆图")
    ignored = set(data["project"].get("alternates", []))
    require(primary not in ignored, "不能用备查版作为定妆基准")
    studies = [primary] + [
        k
        for k, i in images.items()
        if i.get("sourceItem", k).startswith(actor + "-") and k != primary and k not in ignored
    ]
    if person.get("casting"):
        # 先看来源定妆与动作图，再看本轮补姿。
        studies[1:] = sorted(studies[1:], key=lambda k: "sourceBatch" not in images[k])
    performances = []
    shots = {t["id"]: (s, t) for s in data["stories"] for t in s["shots"]}
    for pick in book.get("performances", {}).get(actor, []):
        s, t = shots[pick["panel"]]
        require(actor in t["cast"], "表演选段中没有该角色")
        performances.append(
            dict(
                **pick,
                episode=s["id"],
                title=s["title"],
                panelVersion=t["revision"],
                item=t["art"]["item"],
                cast=t["cast"],
                action=t["action"],
                expression=t["expression"],
                match=t["match"],
            )
        )
    assets = {k: images[k] for k in studies + [x["item"] for x in performances]}
    require(
        all("sourceBatch" in v or (v.get("observed") and v.get("issue")) for v in assets.values()),
        "请先完成造型与表演逐图目检",
    )
    # 保留表演图的直接来源索引，避免打包时把其他演员和先前整集原图一并带入。
    paths = {img["file"]: img for img in images.values()}
    refs = {
        p: dict(item=paths[p]["item"], sha256=paths[p]["sha256"])
        for img in assets.values()
        for p in img["refs"]
    }
    return dict(
        batch=data["batch"],
        context=data["project"]["comic"],
        review="AWAITING_HUMAN_REVIEW",
        purpose="造型和表演供本分支工作参考。只收定妆、补充造型与表演选段，不含备查稿。直接引用见 sources，引用原图未全部装包。",
        universe=book["universe"]["name"],
        branch=book["universe"]["branchName"],
        style=book["style"],
        production=book["production"],
        actor=person,
        studies=studies,
        performances=performances,
        assets=assets,
        sources=refs,
    )


def export(folder, actor, media=False, root=ROOT):
    if (folder / "sealed.json").exists():
        verify_seal(folder)
    spec, files = contents(folder, build(folder, full=True), check_id(actor), media)
    key = digest(dict(spec=spec, page=files["index.html"].decode("utf-8")))
    return write_package(folder, root, actor, key, spec, files)


def contents(folder, data, actor, media, *, nested=False):
    spec = select(data, actor)
    add_paths(folder, spec, media, nested=nested)
    page = render(spec, nested=nested)
    return spec, {
        "character.json": json.dumps(spec, ensure_ascii=False, indent=2).encode("utf-8"),
        "index.html": page.encode("utf-8"),
    }


def render(spec, *, nested=False):
    """工作册仅使用相对路径与原图，离线可开，备查版本在审阅室查看。"""
    a = spec["actor"]
    ctx = spec["context"]
    esc = escape

    def picture(k, caption):
        x = spec["assets"][k]
        path = esc(spec.get("assetPaths", {}).get(k, spec["sourceRoot"] + "/" + x["file"]))
        return f'<a href="{path}"><img src="{path}" width="{x["width"]}" height="{x["height"]}" alt="{esc(caption)}"></a>'

    def points(key):
        return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in a[key]) + "</ul>"

    def origin(k):
        x = spec["assets"][k]
        if not x.get("sourceBatch"):
            return esc(k)
        source = f"取自 {esc(x['sourceBatch'])} / {esc(x['sourceItem'])}"
        if "purpose" in x:
            source += f" v{x['version']:02}　·　待审工作参考　·　{esc(x['purpose'])}"
        return source

    def study(k):
        x = spec["assets"][k]
        source = origin(k)
        return f"""<article>{picture(k, x["title"])}
        <small>{source}　·　{x["width"]} × {x["height"]}</small>
        <h3>{esc(x["title"])}</h3><p>{esc(x.get("observed", ""))}</p>
        <p class="note">{esc(x.get("issue", ""))}</p></article>"""

    def moment(pick):
        address = f"../{esc(pick['episode'])}/index.html#{esc(pick['panel'])}"
        related = f'<p><a href="{address}">到分镜看前后动作 ↗</a></p>' if nested else ""
        return f"""<article>{picture(pick["item"], pick["label"])}
        <small>{esc(pick["item"])}　·　《{esc(pick["title"])}》</small>
        <h3>{esc(pick["label"])}</h3><p>{esc(pick["direction"])}</p>
        <details><summary>动作与连续性</summary><p>{esc(pick["action"])}</p>
        <p>{esc(pick["expression"])}</p><p>{esc(pick["match"])}</p></details>{related}</article>"""

    gallery_title = "补充造型"
    if a.get("casting") and any("sourceBatch" not in spec["assets"][k] for k in spec["studies"]):
        gallery_title += "与过渡姿势"
    gallery = "".join(study(k) for k in spec["studies"][1:])
    examples = "".join(moment(p) for p in spec["performances"])
    lead = spec["studies"][0]

    def block(name, content):
        return f'<h2>{name}</h2><div class="grid">{content}</div>' if content else ""

    if "casting" in a:
        row = a["casting"]
        headline = esc(a["category"] + " · " + row["sign"])
        detail = "".join(
            f"<p><b>{label}　</b>{esc(row[key])}</p>"
            for label, key in (("选角", "why"), ("本领", "can"), ("边界", "limit"))
        )
    else:
        headline = "「" + esc(a["quote"]) + "」"
        detail = "<p><b>声音　</b>" + esc(a["voice"]) + "</p>"
    context = esc("　/　".join((spec["universe"], spec["branch"], ctx["style"], ctx["production"])))
    home = '<a href="../index.html">← 制作手册</a>' if nested else ""
    return f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(a["name"])} · 角色工作册</title>
<style>
*{{box-sizing:border-box}}
body{{margin:auto;padding:36px clamp(18px,4vw,60px);max-width:1160px;background:#faf7f0;color:#183936;font:15px/1.75 "PingFang SC", sans-serif;overflow-wrap:anywhere}}
a{{color:inherit;text-underline-offset:4px}}header,footer{{display:flex;gap:14px;justify-content:space-between;flex-wrap:wrap}}
header small{{color:#9b411e}}
h1,h2,h3{{font-family:"Songti SC",serif;line-height:1.3;margin:.35em 0}}
h1{{font-size:clamp(38px,6vw,68px)}} h2{{font-size:27px;border-top:1px solid #b7c7ba;margin-top:1.4em;padding:1em 0 .3em}}
.grid,.lead,.rules{{display:grid;gap:26px;grid-template-columns:repeat(3,minmax(0,1fr))}}
.grid:has(>article:nth-child(2):last-child){{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(min-width:581px){{.grid article:only-child{{grid-column:1/-1;display:grid;grid-template-columns:35% 1fr;column-gap:28px;align-content:start;grid-template-rows:auto auto auto 1fr}}
.grid article:only-child a{{grid-area:1/1/6/2}}}}
.lead,.rules{{grid-template-columns:repeat(2,minmax(0,1fr));align-items:center;margin:25px 0}}
.rules{{align-items:start;background:#efece3;padding:24px;border-radius:8px}}
article,.rules{{break-inside:avoid}}
img{{border-radius:9px;display:block;width:100%;height:auto;margin-bottom:10px}}
small,footer,.note,details{{color:#53675e;font-size:13px}}
summary{{cursor:pointer}} ul{{padding-inline-start:20px;margin:6px 0}}
li{{margin-bottom:5px}} p{{margin:.55em 0}} strong,.quote{{color:#96441e}}
.quote{{font-size:20px;margin:.8em 0}}
footer{{border-top:1px solid #b7c7ba;margin-top:32px;padding:18px 0}}
@media(max-width:820px){{.grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
@media(max-width:580px){{.grid,.grid:has(>article:nth-child(2):last-child),.lead,.rules{{grid-template-columns:1fr}}body{{padding-top:16px}}}}
@media print{{body{{padding:0;font-size:11pt}}h2{{break-after:avoid}} .lead{{break-inside:avoid}}}}
</style>
<header>{home}<b>{context}</b><small>角色工作册　/　待人工审阅</small></header>
<div class="lead"><div>{picture(lead, a["name"])}<small>{origin(lead)}　·　定妆参考　/　点图打开原件</small></div>
<div><strong>{esc(a["id"])}　{esc(a["role"])}</strong>
<h1>{esc(a["name"])}</h1><p class="quote">{headline}</p>
<p>{esc(a["bio"])}</p><p><b>习惯　</b>{esc(a["habit"])}</p>
{detail}<p><b>表演　</b>{esc(a["performance"])}</p>
<p><b>比例　</b>{esc(a["scale"])}</p></div></div>
<div class="rules"><div><h3>识别特征</h3>{points("anchors")}</div><div><h3>允许变化</h3>{points("variables")}
<p class="note">{esc(spec["assets"][lead].get("issue", ""))}</p></div></div>
{block(gallery_title, gallery)}{block("表演选段", examples)}
<footer><span>批次 {esc(spec["batch"])}　·　候选资料，不改变审阅决定</span><span>原始提示与图源见 character.json</span></footer>
</html>"""
