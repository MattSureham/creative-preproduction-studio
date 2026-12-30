"""构建可直接从 file:// 浏览的审片索引，无需本地服务。"""

import hashlib
import json
import re
from pathlib import Path

from dispatch import ROOT, atomic_text, check_id, checksum, clock_digest
from timing import MAX_TRIES, image_name, in_dispatch_window, request_limit, revision, root_item


def read(path, default=None):
    if not path.exists() and default is not None:
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def mark(data):
    data["revision"] = digest(data)
    return data


def story_data(path):
    data = read(path)
    sid = check_id(data["id"])
    require(sid == path.stem, "故事编号与文件不一致")
    lines = path.with_suffix(".shots").read_text(encoding="utf-8").strip().splitlines()
    require(
        lines[0] == "镜号|秒|景别|机位与运动|主体与空间|动作与表演|对白与声音|光线|衔接|连续性",
        "分镜字段不匹配",
    )
    shots = []
    duration = 0
    for num, line in enumerate(lines[1:], 1):
        cells = line.split("|")
        require(
            len(cells) == 10 and all(s.strip() for s in cells),
            "缺少镜头字段 " + sid + str(num),
        )
        row = dict(zip("id sec scale camera where action sound light cut match".split(), cells))
        require(row["id"] == f"{sid}-{num:02}", "镜号断点 " + row["id"])
        row.update(
            sec=int(row["sec"]),
            number=num,
            start=duration,
            version=data["version"],
            story=sid,
        )
        require(row["sec"] > 0, "镜时长必须为正")
        duration += row["sec"]
        if row["id"] in data.get("studies", {}):
            ref, purpose = data["studies"][row["id"]]
            require(ref.split("-")[0] in data["cast"] and purpose.strip(), "人物参考无效")
            row["study"] = dict(item=check_id(ref), purpose=purpose)
        shots.append(mark(row))
    require(duration == data["seconds"], f"{sid} 时长应为 {duration} 秒")
    require(
        [s for _, a, b in data["blocks"] for s in range(a, b + 1)]
        == list(range(1, len(shots) + 1)),
        sid + " 段落范围不完整",
    )
    ids = [s["id"] for s in shots]
    require(set(data.get("studies", {})) <= set(ids), sid + " 人物参考镜号不匹配")
    require(all(v in ids for v in (data["highlight"], data["cover"])), sid + " 主镜号错误")
    require(all(0 < x <= len(shots) for x in data["frames"]), sid + " 关键帧编号错误")
    if "pair" in data:
        pair = data["pair"]
        require(
            len(pair["shots"]) == len(set(pair["shots"])) == 2
            and set(pair["shots"]) <= set(data["frames"])
            and pair["note"].strip(),
            sid + " 对照镜号或说明有误",
        )
    data["shots"] = shots
    return mark(data)


def build(folder, full=False, strict=False):
    # 实图和跨卷引用都按绝对父目录校验，保留后续的符号链接检查。
    folder = folder.absolute()
    run = read(folder / "run.json")
    project = read(folder / "project.json")
    notes = read(folder / "notes.json", {})
    scope = project["scope"]
    if "clock_digest" in run:
        require(clock_digest(run["clock"]) == run["clock_digest"], "时间表被更改")
    if "scope" in run and run.get("phase") != "PRODUCE":
        require(scope == run["scope"], "冻结范围变动")
    cast = [read(p) for p in sorted((folder / "cast").glob("*.json"))]
    comic = run.get("mode") == "comic"
    stories_on_disk = sorted((folder / "stories").glob("*.json"))
    if comic:
        from comics import episode_data, inspect_comic, read_book

        book = read_book(folder, project, run)
        rendered = {r["item"]: r["sha256"] for r in run["attempts"] if r["status"] == "success"}
        stories = [
            episode_data(p, book, project["comic"], rendered=rendered, display=project["display"])
            for p in stories_on_disk
        ]
    else:
        stories = [story_data(p) for p in stories_on_disk]
    if comic and "casting" in book:
        for c in cast:
            c["casting"] = book["casting"][c["id"]]
            c["category"] = c["casting"]["group"]
    for c in cast:
        mark(c)
    images = []
    from library import validate

    linked = validate(folder, run, full)
    paths = {i["file"] for i in linked.values()}
    sha = {i["sha256"] for i in linked.values()}
    castids = [p["id"] for p in cast]
    sids = [s["id"] for s in stories]
    for entity in cast + stories:
        check_id(entity["id"])
        require(re.fullmatch(r"#[0-9a-fA-F]{6}", entity["accent"]), "强调色格式错误")
        require(
            type(entity["version"]) is int and entity["version"] > 0,
            "版本号必须为正整数",
        )
    shotids = {sh["id"] for s in stories for sh in s["shots"]}
    require(
        len(castids) == len(set(castids)) and set(castids) <= set(scope["cast"]),
        "角色范围有误",
    )
    require(
        len(sids) == len(set(sids)) and set(sids) <= set(scope["stories"]),
        "故事范围有误",
    )
    for s in stories:
        require(set(s["cast"]) <= set(castids), "存在未登记角色 " + s["id"])
    attempts = run["attempts"]
    require(len(attempts) == run.get("count", 0) <= request_limit(run), "预算计数不一致")
    for i, entry in enumerate(attempts, 1):
        item = check_id(entry["item"])
        require(
            in_dispatch_window(run["clock"], entry["called_at"]),
            "派发越过时间窗 " + item,
        )
        require(
            sum(root_item(x["item"]) == root_item(item) for x in attempts[:i]) <= MAX_TRIES,
            "超出改稿预算 " + item,
        )
        if "plan" in run:
            planned = run["plan"][item]
            require(
                checksum(folder / "inputs" / (item + ".txt")) == planned["input_sha256"],
                "请求文件变化 " + item,
            )
            seen = {
                row["item"]: row["file"] for row in attempts[: i - 1] if row["status"] == "success"
            }
            seen.update({k: r["file"] for k, r in linked.items()})
            require(
                [seen[r] for r in planned["refs"]] == entry["refs"],
                "引用清单不符 " + item,
            )
        require(entry["status"] in ("success", "failed", "unknown"), "状态不符")
        require(
            entry.get("tool") == "image_gen__imagegen" and entry.get("prompt", "").strip(),
            "工具或提示词缺失",
        )
        require(
            entry["no"] == i
            and entry["attempt"] == sum(x["item"] == item for x in attempts[:i]) <= 3,
            "重试或顺序错误 " + item,
        )
        require(all(r in paths for r in entry["refs"]), "参考图不存在或晚于请求 " + item)
        if entry["status"] != "success":
            continue
        path = folder / entry["file"]
        require(
            path.is_file() and path.resolve().parent == (folder / "originals").resolve(),
            "缺失原图 " + item,
        )
        require(path.name == image_name(item, path.suffix[1:]), "原图命名异常")
        require(entry["sha256"] not in sha, "原图重复 " + item)
        if full:
            from ingest import inspect_image

            require(
                all(entry.get(k) == v for k, v in inspect_image(path).items()),
                "解码数据或 SHA 不符 " + item,
            )
        require(
            (folder / "inputs" / (item + ".txt")).read_text().strip() == entry["prompt"],
            "输入与登记不一致 " + item,
        )
        paths.add(entry["file"])
        sha.add(entry["sha256"])
        desc = notes.get(item, ["待补观察", "", ""])
        if strict:
            require(item in notes and len(desc) == 3 and all(desc), "缺逐图观察 " + item)
            require(
                comic or root_item(item) in shotids or item.rsplit("-", 1)[0] in castids,
                "未关联原图 " + item,
            )
        images.append(
            dict(
                entry,
                title=desc[0],
                observed=desc[1],
                issue=desc[2],
                revision=entry["sha256"],
                version=revision(item),
                target=root_item(item),
            )
        )
    imageids = {v["item"] for v in images}
    require(set(run["completed"]) == imageids, "完工清单不一致")
    for key, choice in project.get("display", {}).items():
        require(
            key in shotids and choice in imageids and root_item(choice) == key,
            "展示版本不匹配 " + key,
        )
    if strict:
        require(
            set(scope["cast"]) == set(castids) and set(scope["stories"]) == set(sids),
            "范围未完成",
        )
        for p in [] if comic else cast:
            require({p["ref"], p["costumeRef"]} <= imageids, "缺角色基准")
        for s in stories:
            require(
                all(k in imageids for k, _ in s.get("studies", {}).values()),
                "缺镜头人物参考 " + s["id"],
            )
            require(
                {s["id"] + "-%02d" % i for i in s["frames"]} <= imageids,
                "关键帧未齐 " + s["id"],
            )
        require(
            {
                p.name
                for p in (folder / "originals").iterdir()
                if p.is_file() and not p.name.startswith(".")
            }
            == {Path(i["file"]).name for i in images},
            "有未登记原图",
        )
    output = dict(
        batch=run["batch"],
        project=project,
        cast=cast,
        stories=stories,
        images=images,
        clock=run["clock"],
        state=run["state"],
        requests=len(attempts),
        limit=run["limit"],
        pending=[r for r in attempts if r["status"] != "success"],
        brief=hashlib.sha256((folder / "brief.md").read_bytes()).hexdigest(),
    )
    if comic:
        output["book"] = book
        if run.get("library"):
            output["library"] = run["library"]
        inspect_comic(output, run, notes, strict)
    return output


def serialized(data):
    return "window.STUDIO.push(" + json.dumps(data, ensure_ascii=False, indent=1) + ");\n"


def index_current(folder, data):
    out = folder / "catalog.js"
    return out.is_file() and out.read_text(encoding="utf-8") == serialized(data)


def reader_current(folder, data):
    """连续阅读本独立于审阅索引，检查时不尝试重建。"""
    from reader import reader

    pages = folder / "reader.html"
    return pages.is_file() and pages.read_text(encoding="utf-8") == reader(data)


def publish(folder, root=ROOT, **kwargs):
    data = build(folder, **kwargs)
    out = folder / "catalog.js"
    if not index_current(folder, data):
        atomic_text(out, serialized(data))
    if "book" in data:
        from reader import reader

        text = reader(data)
        pages = folder / "reader.html"
        if not pages.exists() or pages.read_text() != text:
            atomic_text(pages, text)
    return data
