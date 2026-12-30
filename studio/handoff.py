"""只读提取单集视频交接资料。字幕为试排节奏，不代表录音或已制作视频。"""

import csv
import html
import io
import json
import zipfile

from catalog import build, digest, require
from dispatch import ROOT, check_id
from storyboard import render
from workflow import verify_seal


def ms(time):
    sec, part = divmod(time, 1000)
    minute, sec = divmod(sec, 60)
    hour, minute = divmod(minute, 60)
    return f"{hour:02d}:{minute:02d}:{sec:02d}.{part:03d}"


def literal(value):
    # 表格中的自由文本按字面量导出。
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def motion_csv(specs, *, volume=False):
    """单集与全卷共用的主版逐段时间表。补姿落在某一段内，不增加格数或时长。"""
    stream = io.StringIO(newline="")
    table = csv.writer(stream)
    table.writerow(
        [
            "单集号",
            "画格",
            "格内段号",
            "每秒帧数",
            "首帧",
            "止帧（不含）",
            "段长（帧）",
            "阶段",
            "切点",
            "机位号",
            "机位",
            "演员",
            "动作",
            "声音建议",
            "本段关键帧",
            "视线",
            "方向",
            "物态",
            "衔接与补姿",
            "本段另画姿势（帧 / 图号 / 路径）",
            "原图版本",
            "原图路径",
            "SHA256",
            "实传图号（依次）",
            "备选停顿（帧）",
        ]
    )
    for spec in specs:
        story = spec["story"]
        test = story.get("pauseTest") or {}

        base = spec["sourceRoot"]
        if volume:
            # 整卷表在单集手册的上一级，同一列的路径始终相对 CSV 文件。
            base = base.removeprefix("../")

        def path(key):
            return spec.get("assetPaths", {}).get(key, base + "/" + spec["assets"][key]["file"])

        for t, cue in zip(story["shots"], spec["timeline"]):
            motion = t["motion"]
            key = cue["image"]
            for i, beat in enumerate(motion["beats"], 1):
                start, end = beat["startFrame"], beat["endFrameExclusive"]
                at = motion["keyFrame"]
                extra = "、".join(
                    f"{x['frame']} / {x['item']} / {path(x['item'])}"
                    for x in motion.get("studies", [])
                    if start <= x["frame"] < end
                )
                variant = test.get("panel") == t["number"] and test.get("beat") == i
                table.writerow(
                    map(
                        literal,
                        [
                            story["id"],
                            t["id"],
                            i,
                            story["fps"],
                            start,
                            end,
                            beat["frames"],
                            beat["stage"],
                            beat["cut"],
                            beat["camera"],
                            beat["lens"],
                            "、".join(spec["cast"][a]["name"] for a in t["cast"]),
                            beat["action"],
                            beat["sound"],
                            at if start <= at < end else "",
                            motion["gaze"],
                            motion["vector"],
                            motion["state"],
                            motion["bridge"],
                            extra,
                            key,
                            path(key),
                            spec["assets"][key]["sha256"],
                            " ".join(cue["inputs"]),
                            test["alternate"] if variant else "",
                        ],
                    )
                )
    return stream.getvalue().encode("utf-8-sig")


def materials(data, eid):
    """沿实际引用查回上游，文字、字幕和画格分开，排除其他候选版本。"""
    book = data["book"]
    story = next((s for s in data["stories"] if s["id"] == eid), None)
    require(story and story.get("quality"), "请选择已完成目检的单集")
    images = {i["item"]: i for i in data["images"]}
    images.update(data.get("library", {}).get("assets", {}))
    bypath = {i["file"]: i["item"] for i in images.values()}
    assets = {}

    def collect(key):
        if key in assets:
            return
        require(key in images, "缺少原图 " + key)
        assets[key] = image = images[key]
        for source in image["refs"]:
            collect(bypath[source])

    cast = {c["id"]: c for c in data["cast"] if c["id"] in story["cast"]}
    names = {k: v["name"] for k, v in cast.items()}
    names.update({"旁白": "旁白", "声": "音效"})
    rows = io.StringIO(newline="")
    out = csv.writer(rows)
    out.writerow(
        [
            "画格",
            "页",
            "页内序",
            "入点",
            "出点",
            "首帧",
            "止帧（不含）",
            "秒",
            "出镜",
            "环境",
            "道具",
            "目的",
            "构图",
            "景别",
            "机位",
            "运镜",
            "动作",
            "表情",
            "情绪",
            "台词",
            "环境声",
            "连续性",
            "起帧",
            "尾帧",
            "排版原图",
            "SHA256",
            "直接引用",
            "同框走位",
        ]
    )
    locations = {x["id"]: x for x in book["sets"] if x["id"] in story["settings"]}
    props = {x["id"]: x for x in book["props"] if x["id"] in story["props"]}
    cues = ["WEBVTT", "", "NOTE 试排节奏，非实录。同格多句均分时长。", ""]
    timeline = []
    fps = story["fps"]
    for t in story["shots"]:
        key = t["art"]["item"]
        collect(key)
        for extra in t.get("motion", {}).get("studies", []):
            collect(extra["item"])
        image = images[key]
        start = t["start"]
        end = start + t["sec"]
        lines = []
        for n, line in enumerate(t["dialogue"]):
            name = names[line["speaker"]] + ("·心声" if line["kind"] == "独白" else "")
            text = name + "　" + line["text"]
            lines.append(text)
            span = t["sec"] * 1000
            count = len(t["dialogue"])
            a = start * 1000 + span * n // count
            b = start * 1000 + span * (n + 1) // count
            cues.extend(
                [
                    t["id"] + "-" + str(n + 1),
                    ms(a) + " --> " + ms(b),
                    html.escape(text, quote=False),
                    "",
                ]
            )
        refs = [bypath[k] for k in image["refs"]]
        timeline.append(
            dict(
                panel=t["id"],
                startFrame=start * fps,
                endFrameExclusive=end * fps,
                image=key,
                inputs=refs,
            )
        )
        row = [
            t["id"],
            t["page"],
            t["cell"],
            ms(start * 1000),
            ms(end * 1000),
            start * fps,
            end * fps,
            t["sec"],
            "、".join(names[k] for k in t["cast"]),
            locations[t["set"]]["name"],
            "、".join(props[q]["name"] for q in t["props"]),
            *[
                t[k]
                for k in "purpose composition scale angle move action expression emotion".split()
            ],
            " / ".join(lines),
            t["sound"],
            t["match"],
            t["entry"],
            t["exit"],
            image["file"],
            image["sha256"],
            " ".join(refs),
            story.get("blocking", "") if len(t["cast"]) > 1 else "",
        ]
        out.writerow(map(literal, row))
    spec = dict(
        batch=data["batch"],
        context=data["project"]["comic"],
        review="AWAITING_HUMAN_REVIEW",
        purpose="每格是可扩展的关键帧。帧号从 0 起，区间含首不含尾。字幕只作节奏建议。未制作音视频。",
        production=book["production"],
        style=book["style"],
        cast=cast,
        settings=locations,
        props=props,
        story=story,
        timeline=timeline,
        assets=assets,
    )
    if "casting" in book:
        spec["purpose"] = (
            "无字四格与静帧计时分镜。帧号从 0 起，含首不含尾。补姿不占漫画格。声音仅为建议，未制作音视频。"
        )
        cues = ["WEBVTT", "", "NOTE 无字短篇，无字幕。", ""]
    return spec, rows.getvalue().encode("utf-8-sig"), ("\n".join(cues) + "\n").encode("utf-8")


def handoff(folder, eid, media=False, root=ROOT):
    if (folder / "sealed.json").exists():
        verify_seal(folder)
    data = build(folder, full=True)
    require("book" in data, "只适用于漫画批次")
    spec, entries = contents(folder, data, check_id(eid), media)
    key = digest({name: raw.decode("utf-8") for name, raw in entries.items()})
    return write_package(folder, root, eid, key, spec, entries)


def contents(folder, data, eid, media, *, nested=False):
    spec, csv_data, subtitles = materials(data, eid)
    add_paths(folder, spec, media, nested=nested)
    files = {
        "index.html": render(spec, nested=nested).encode("utf-8"),
        "episode.json": json.dumps(spec, ensure_ascii=False, indent=2).encode("utf-8"),
        "shots.csv": csv_data,
        "dialogue.vtt": subtitles,
    }
    if all("motion" in panel for panel in spec["story"]["shots"]):
        files["motion.csv"] = motion_csv([spec])
    return spec, files


def add_paths(folder, spec, media, *, nested=False):
    """原始引用按批次路径保留，打包位置另列。"""
    from library import archive_name

    spec["mediaIncluded"] = media
    if media:
        spec["assetPaths"] = {k: archive_name(i) for k, i in spec["assets"].items()}
    base = "../../../../" if nested else "../../../"
    spec["sourceRoot"] = "." if media else base + "batches/" + folder.name


def write_package(folder, root, label, key, spec, entries):
    """复用交接包的内容校验和原件直拷，不在批次内生成副本。"""
    destination = root / "review-data" / folder.name
    destination.mkdir(exist_ok=True, parents=True)
    media = spec["mediaIncluded"]
    path = destination / (label + ("-media-" if media else "-data-") + key[:16] + ".zip")
    media_files = {path: spec["assets"][k] for k, path in spec.get("assetPaths", {}).items()}
    expected = {n: v["sha256"] for n, v in media_files.items()}
    require(not set(entries).intersection(expected), "交接文件名冲突")

    def verify(zipped):
        import hashlib

        with zipfile.ZipFile(zipped, "r") as pack:
            require(
                len(pack.namelist()) == len(entries) + len(expected)
                and set(pack.namelist()) == set(entries) | set(expected),
                "交接包缺项或重名",
            )
            for name, raw in entries.items():
                require(pack.read(name) == raw, "已有交接资料不符")
            for name, sha in expected.items():
                require(hashlib.sha256(pack.read(name)).hexdigest() == sha, "交接原图不符")

    if path.exists():
        verify(path)
        return path
    tmp = path.with_suffix(".partial")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as pack:
            for name, raw in entries.items():
                pack.writestr(name, raw)
            for name in expected:
                pack.write(folder / media_files[name]["file"], name)
        verify(tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path
