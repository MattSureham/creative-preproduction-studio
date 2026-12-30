"""离线批次工作流。所有写入都在显式命令中完成，不安装服务。"""

import json
import re
import tempfile
import zipfile
from pathlib import Path

from catalog import build, publish, require
from comics import blank_book
from dispatch import (
    ROOT,
    atomic_text,
    check_id,
    check_profiles,
    checksum,
    clock_digest,
    directory,
    locked,
    read_json,
    write,
)
from timing import (
    COMIC_LIMIT,
    comic_schedule,
    guard,
    now,
    phase,
    request_limit,
    root_item,
    schedule,
    tick,
    untimed,
    utc,
    wait_seconds,
)


def create(batch, brief, root=ROOT, *, context=None, profiles_from=None, no_deadline=False):
    require(not no_deadline or context, "无期限模式仅支持漫画批次")
    make_clock = untimed if no_deadline else comic_schedule if context else schedule
    folder = directory(batch, root)
    content = Path(brief).read_bytes()
    require(bool(content.decode("utf-8").strip()), "委托不能为空")
    book = blank_book(context) if context else None
    if profiles_from is not None:
        source = directory(profiles_from, root)
        require(
            context and source != folder and (source / "sealed.json").is_file(),
            "配置须来自另一封存漫画批次",
        )
        verify_seal(source)
        origin = read_json(source / "run.json")
        require(origin.get("context") == context, "配置来源的宇宙、分支、制作或风格不相容")
        original = read_json(source / "book.json")
        check_profiles(original, origin)
        for key in ("style", "production"):
            book[key] = original[key]
    if folder.exists():
        require((folder / "brief.md").read_bytes() == content, "批次同名但委托不同，不能覆盖")
        existing = read_json(folder / "run.json")
        require(context == existing.get("context"), "同名批次的创作上下文不符")
        require(
            (existing["clock"].get("mode") == "untimed") == no_deadline,
            "同名批次的计时模式不同，不能覆盖",
        )
        if profiles_from is not None:
            require(
                existing.get("profile_source") == profiles_from
                and check_profiles(read_json(folder / "book.json"), existing)
                == check_profiles(book, existing),
                "同名批次的配置来源或内容不符，不能覆盖",
            )
        return existing
    parent = folder.parent
    parent.mkdir(parents=True, exist_ok=True)
    clock = make_clock(now())
    run = dict(
        batch=batch,
        clock=clock,
        clock_digest=clock_digest(clock),
        state="ACTIVE",
        current="待选下一项",
        limit=100,
        count=0,
        attempts=[],
        completed=[],
        plan={},
        checklist=[],
        scope=dict(cast=[], stories=[], worlds=[]),
    )
    if context:
        run.update(mode="comic", context=context, limit=COMIC_LIMIT, review="AWAITING_HUMAN_REVIEW")
        run["scope"].update(worlds=[context["universe"]], sets=[], props=[])
        if profiles_from is not None:
            run["profile_source"] = profiles_from
            check_profiles(book, run, bind=True)
    tick(run, now())
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        work = Path(tmp) / batch
        for name in ("originals", "inputs", "cast", "stories"):
            (work / name).mkdir(parents=True)
        (work / "brief.md").write_bytes(content)
        write(work / "run.json", run)
        write(work / "notes.json", {})
        write(
            work / "project.json",
            dict(
                name="前期审片室",
                edition="批次 " + batch,
                intro="新一辑，待创作",
                approach="",
                medium="静帧预演",
                palette="",
                scope=dict(cast=[], stories=[], worlds=[]),
                version=1,
            ),
        )
        if context:
            write(work / "clock.json", clock)
            write(work / "book.json", book)
            project = read_json(work / "project.json")
            project.update(
                comic=context,
                name=context["universe"],
                medium="方格漫画",
                display={},
                scope=run["scope"],
            )
            write(work / "project.json", project)
        work.rename(folder)
    return run


def capture_scope(folder, run, at):
    nextscope = read_json(folder / "project.json")["scope"]
    stage = phase(run["clock"], at)
    if stage == "PRODUCE" and run["state"] == "ACTIVE":
        run["scope"] = nextscope
    else:
        require(nextscope == run.get("scope", {}), "已冻结的角色、世界、故事不能变更")


def summary(run):
    done = set(run["completed"]) | set(run.get("library", {}).get("assets", {}))
    waiting = {
        key: [ref for ref in row["refs"] if ref not in done]
        for key, row in run.get("plan", {}).items()
        if key not in done and not done.issuperset(row["refs"])
    }
    return dict(
        batch=run["batch"],
        state=run["state"],
        phase=run.get("phase"),
        clock=run["clock"],
        calls=run["count"],
        completed=run["completed"],
        unresolved=run.get("unresolved", []),
        failures=[x["no"] for x in run["attempts"] if x["status"] == "failed"],
        remaining=max(0, request_limit(run) - run["count"]),
        current=run["current"],
        queue=run.get("queue", []),
        awaiting_refs=waiting,
        blocked=run.get("blocked", []),
        cancelled=run.get("cancelled", []),
        max_wait_seconds=wait_seconds(run["clock"], now()) if run["state"] == "ACTIVE" else 0,
        checklist=run.get("checklist", []),
        gaps=run.get("gaps", []),
        image_hold=run.get("image_hold", ""),
        last_check=run.get("last_check"),
        ended_at=run.get("ended_at"),
        stop_reason=run.get("stop_reason"),
        review=run.get("review", "未交付"),
    )


def status(folder):
    data = read_json(folder / "run.json")
    if data["state"] == "ACTIVE":
        tick(data, now())
    return summary(data)


def index_batches(root):
    index = root / "index.html"
    before = index.read_text()
    scripts = []
    for path in sorted((root / "batches").glob("*/catalog.js")):
        check_id(path.parent.name)
        scripts.append('<script src="' + path.relative_to(root).as_posix() + '"></script>')
    after, n = re.subn(
        "<!-- batches -->.*?<!-- /batches -->",
        lambda m: "<!-- batches -->\n" + "\n".join(scripts) + "\n<!-- /batches -->",
        before,
        flags=re.S,
    )
    require(n == 1, "首页缺少批次定位标记")
    if after != before:
        atomic_text(index, after)


def snapshot(folder, name, root=ROOT):
    """冻结 UI、脚本和文字。所有图像保持原文件引用，拒绝覆盖旧快照。"""
    check_id(name)
    out = root / "snapshots" / f"{folder.name}-{name}.html"
    if out.exists():
        return out
    data = build(folder)
    html = (
        (root / "index.html")
        .read_text()
        .replace('<html lang="zh-Hans">', '<html lang="zh-Hans" data-root="../">')
    )
    css = (root / "web/screen.css").read_text()
    html = html.replace(
        '<link rel="stylesheet" href="web/screen.css">', "<style>" + css + "</style>"
    )
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    html = re.sub(
        "<!-- batches -->.*?<!-- /batches -->",
        lambda m: "<script>window.STUDIO.push(" + payload + ")</script>",
        html,
        flags=re.S,
    )
    html = html.replace(
        '<script src="web/desk.js"></script>',
        "<script>" + (root / "web/desk.js").read_text() + "</script>",
    )
    for name, tag, template in (
        ("comic.css", '<link rel="stylesheet" href="web/comic.css">', "<style>{}</style>"),
        ("comic.js", '<script src="web/comic.js"></script>', "<script>{}</script>"),
    ):
        if tag in html:
            html = html.replace(tag, template.format((root / "web" / name).read_text()))
    out.parent.mkdir(exist_ok=True)
    atomic_text(out, html)
    return out


def checkpoint(folder, root=ROOT):
    if (folder / "sealed.json").exists():
        verify_seal(folder)
        return status(folder)
    with locked(folder) as run:
        capture_scope(folder, run, now())
    return status(folder)


def run_unit(folder, key, mode, scope=None):
    """为跨工具的非生图最小工作项登记起止。"""
    check_id(key)
    with locked(folder) as run:
        at = now()
        capture_scope(folder, run, at)
        if mode == "done":
            require(run.get("active_unit", {}).get("id") == key, "未找到对应工作项")
            guard(run, at, "finish", key)
            task = run.pop("active_unit")
            run.setdefault("units", []).append(dict(task, ended_at=at))
            run.setdefault("checklist", []).append(key)
            return
        stage = guard(run, at, "expand" if mode == "new" else "complete", key)
        require(not run.get("active_unit") and not run.get("unresolved"), "先核对未结束工作")
        if stage == "FREEZE":
            require(scope in sum(run["scope"].values(), []), "冻结后只能完成已选稿件")
        run["active_unit"] = dict(id=key, started_at=at, scope=scope, kind=mode)


def refresh(folder, root=ROOT, full=True):
    if (folder / "sealed.json").exists():
        verify_seal(folder)
        return build(folder, full=full)
    checkpoint(folder, root)
    data = publish(folder, root, full=full)
    index_batches(root)
    checkpoint(folder, root)
    return data


def inventory(folder):
    return {
        p.relative_to(folder).as_posix(): checksum(p)
        for p in sorted(folder.rglob("*"))
        if p.is_file()
        and p.name != "sealed.json"
        and not p.name.startswith(".")
        and not p.name.endswith((".partial", ".lock"))
    }


def verify_seal(folder):
    seal = read_json(folder / "sealed.json")
    require(
        seal["files"] == inventory(folder),
        "交付版本已变动。请查明差异，从该批次 Git 版本恢复缺件。",
    )
    root = folder.parent.parent
    for name, value in seal.get("snapshots", {}).items():
        require(checksum(root / "snapshots" / name) == value, "审阅快照不符")
    return seal


def close(folder, result, reason, root=ROOT):
    if (folder / "sealed.json").exists():
        return verify_seal(folder)
    require(result in ("COMPLETE", "PARTIAL", "BLOCKED") and reason.strip(), "请记录交付状态和原因")
    d = build(folder, full=True, strict=result == "COMPLETE")
    with locked(folder) as r:
        capture_scope(folder, r, now())
        if result == "COMPLETE":
            require(not r.get("unresolved") and not r.get("active_unit"), "仍有未核实的在途项")
            require(set(r["plan"]) <= set(r["completed"]), "计划存在缺口")
            if "book" in d:
                require(d["stories"], "完整交付须有完整漫画")
            else:
                require(
                    len(d["stories"]) >= 2 and len(d["cast"]) >= 2, "完整交付至少两个故事和两位角色"
                )
                require(
                    all(
                        sum(i["item"].startswith(c["id"] + "-") for i in d["images"]) >= 6
                        for c in d["cast"]
                    ),
                    "人物图不足六张",
                )
        r.update(
            state=result,
            stop_reason=reason,
            ended_at=now(),
            current="本轮结束",
            review="AWAITING_HUMAN_REVIEW" if d["cast"] or d["stories"] else "无候选",
        )
        r["gaps"] = list(
            dict.fromkeys(
                r.get("gaps", []) + [k for k in r.get("plan", {}) if k not in r["completed"]]
            )
        )
        r["snapshot_due"] = False
    publish(folder, root, full=True, strict=result == "COMPLETE")
    index_batches(root)
    snapshot(folder, "review", root)
    r = read_json(folder / "run.json")
    require(phase(r["clock"], now()) != "HARD_STOP", "已到绝对停止点")
    snaps = {p.name: checksum(p) for p in (root / "snapshots").glob(folder.name + "-*.html")}
    seal = dict(batch=folder.name, state=r["state"], files=inventory(folder), snapshots=snaps)
    write(folder / "sealed.json", seal)
    return verify_seal(folder)


def reviewed_versions(folder, path):
    """按版本号与内容摘要重建人工导出单，忽略导出文件中的可改内容副本。"""
    if (folder / "sealed.json").exists():
        verify_seal(folder)
    data = build(folder, full=True)
    report = read_json(Path(path))
    require(
        report.get("format") == "chaosheng.review.1"
        and report.get("batch") == folder.name
        and report.get("brief") == data["brief"],
        "审阅单与批次不符",
    )
    if "book" in data:
        require(report.get("context") == data["project"]["comic"], "审阅单创作上下文不符")
    latest = {}
    for ev in sorted(report["events"], key=lambda x: utc(x["at"])):
        require(type(ev["status"]) is int and ev["status"] in range(4), "未知审阅状态")
        if ev["status"] == 3:
            require(ev.get("manualArchive") is True, "缺人工归档确认")
        if ev.get("canonical"):
            require(
                "book" in data
                and ev["status"] == 1
                and ev["canonical"] is True
                and ev["uid"].split("/")[0] in ("fact", "image"),
                "正式版本需单独批准",
            )
        latest[ev["uid"]] = ev
    records = {}
    links = {}
    uids = {}

    def register(kind, ident, obj, edges):
        uid = f"{kind}/{ident}@v{obj['version']:02}@{obj['revision']}"
        records[uid] = obj
        links[uid] = edges
        uids[(kind, ident)] = uid

    for c in data["cast"]:
        register(
            "cast",
            c["id"],
            c,
            [i["item"] for i in data["images"] if i["item"].startswith(c["id"] + "-")]
            + [
                k for k, image in data.get("library", {}).get("assets", {}).items()
                if k == c.get("ref") or (c.get("casting") and image["sourceItem"] in c["casting"]["studies"])
            ],
        )
    for s in data["stories"]:
        by_shot = {
            t["id"]: {x["item"] for x in t.get("motion", {}).get("studies", [])}
            | ({t["study"]["item"]} if "study" in t else set())
            for t in s["shots"]
        }
        studies = set().union(*by_shot.values())
        register(
            "story",
            s["id"],
            s,
            [
                i["item"]
                for i in data["images"]
                if root_item(i["item"]).split("-")[0] == s["id"] or i["item"] in studies
            ],
        )
        for t in s["shots"]:
            register(
                "shot",
                t["id"],
                t,
                [
                    i["item"]
                    for i in data["images"]
                    if root_item(i["item"]) == t["id"]
                    or i["item"] in by_shot[t["id"]]
                ],
            )
        for pg in s.get("pages", []):
            register(
                "page",
                pg["id"],
                pg,
                [i["item"] for i in data["images"] if i["target"] in pg["panels"]],
            )
    if "book" in data:
        book = data["book"]
        world = book["universe"]
        register("world", world["id"], world, [])
        for name, kind in (
            ("facts", "fact"),
            ("stories", "pitch"),
            ("sets", "place"),
            ("props", "prop"),
        ):
            for obj in book[name]:
                edges = [
                    i["item"]
                    for i in data["images"]
                    if kind in ("place", "prop") and i["target"].startswith(obj["id"] + "-")
                ]
                edges = list(dict.fromkeys(edges + obj.get("guides", [])))
                register(kind, obj["id"], obj, edges)
    imgs = {i["item"]: i for i in data["images"]}
    for k, i in imgs.items():
        register("image", k, i, [k])
    imgs.update(data.get("library", {}).get("assets", {}))
    byfile = {i["file"]: i["item"] for i in imgs.values()}
    for event in report["events"]:
        if "pin" not in event:
            continue
        pin = event["pin"]
        uid = event["uid"]
        require(
            "book" in data
            and isinstance(pin, dict)
            and uid.startswith(("shot/", "image/"))
            and isinstance(pin.get("item"), str)
            and isinstance(pin.get("sha256"), str)
            and re.fullmatch("[a-f0-9]{64}", pin["sha256"])
            and all(type(pin.get(k)) is int and pin[k] >= 0 for k in ("x", "y")),
            "画面定位格式不符",
        )
        if uid not in records:
            continue  # 其他版本只作为历史留存，不能用在本版。
        obj = records[uid]
        original = imgs.get(obj["art"]["item"] if uid.startswith("shot/") else obj["item"])
        require(
            original
            and original["item"] == pin["item"]
            and original["sha256"] == pin["sha256"]
            and pin["x"] < original["width"]
            and pin["y"] < original["height"],
            "画面定位与版本不符",
        )
    return data, latest, records, links, uids, byfile, imgs


def canonical_manifest(folder, path, root=ROOT):
    """只导出被人工显式认定的正式事实及资产，不改变创作批次。"""
    data, latest, records, *_ = reviewed_versions(folder, path)
    require("book" in data, "仅适用于漫画分支")
    manifest = dict(
        batch=folder.name,
        brief=data["brief"],
        context=data["project"]["comic"],
        source=checksum(Path(path)),
        canonicalFacts=[],
        canonicalAssets=[],
    )
    for uid, event in latest.items():
        if event.get("canonical") is not True:
            continue
        require(uid in records, "正式记录已不是当前版本，请从对应 Git 快照导出")
        group = "canonicalFacts" if uid.startswith("fact/") else "canonicalAssets"
        manifest[group].append(dict(uid=uid, event=event, content=records[uid]))
    output = root / "review-data" / folder.name
    output.mkdir(parents=True, exist_ok=True)
    out = output / ("canon-" + manifest["source"][:16] + ".json")
    if out.exists():
        require(read_json(out) == manifest, "已有清单不一致，禁止覆盖")
    else:
        write(out, manifest)
    return out


def archive(folder, path, root=ROOT):
    """仅打包最后一次明确归档的对象，引用另列，不改变任何审阅状态。"""
    data, latest, records, links, uids, byfile, imgs = reviewed_versions(folder, path)
    chosen = {k: v for k, v in latest.items() if v["status"] == 3}
    require(chosen, "未选择归档对象")
    require(all(x in records for x in chosen), "导出记录中有非当前版本，请从对应 Git 快照打包")

    def relations(uid):
        """保留文本镜头的上级版本和画面关系，不把引用对象也计为归档。"""
        kind, item = uid.split("@", 1)[0].split("/", 1)
        content = records[uid]
        keys = []
        if kind == "shot":
            keys.append(("story", content["story"]))
        if kind == "story":
            keys.extend(("cast", c) for c in content["cast"])
            keys.extend(("shot", t["id"]) for t in content["shots"])
        if kind == "cast":
            keys.extend(("story", s["id"]) for s in data["stories"] if item in s["cast"])
        if "book" in data:
            if kind == "page":
                keys.append(("story", content["episode"]))
                keys.extend(("shot", x) for x in content["panels"])
            if kind == "story":
                keys.append(("pitch", content["sourceStory"]))
                keys.extend(("page", p["id"]) for p in content["pages"])
            if kind == "shot":
                keys.append(("page", f"{content['story']}-P{content['page']:02}"))
                keys.append(("place", content["set"]))
                keys.extend(("prop", x) for x in content["props"])
                keys.extend(("cast", x) for x in content["cast"])
            if kind == "pitch":
                keys.extend(("cast", x) for x in content["cast"])
                keys.extend(("story", s["id"]) for s in data["stories"] if s["sourceStory"] == item)
            if kind == "world":
                keys.extend(("fact", x["id"]) for x in data["book"]["facts"])
            if kind == "fact":
                keys.append(("world", data["book"]["universe"]["id"]))
            if kind in ("prop", "place"):
                keys.extend(
                    ("story", s["id"])
                    for s in data["stories"]
                    if item in s["settings"] + s["props"]
                )
            if kind == "image":
                keys.extend((t, item.split("-")[0]) for t in ("place", "prop"))
                keys.extend(
                    ("shot", t["id"])
                    for s in data["stories"]
                    for t in s["shots"]
                    if any(x["item"] == item for x in t.get("motion", {}).get("studies", []))
                )
        if kind == "image":
            keys.append(("shot", content["target"]))
            keys.append(("cast", item.split("-", 1)[0]))
            keys.extend(("image", byfile[path]) for path in content["refs"])
        else:
            keys.extend(("image", v) for v in links[uid])
        return [uids[k] for k in keys if k in uids]

    used = {}

    def visit(ident):
        if ident in used:
            return
        i = imgs[ident]
        from library import archive_name

        used[ident] = dict(i, archiveFile=archive_name(i)) if "sourceBatch" in i else i
        for rel in i["refs"]:
            visit(byfile[rel])

    for uid in chosen:
        for item in links[uid]:
            visit(item)
    manifest = dict(
        batch=folder.name,
        brief=data["brief"],
        archived=[
            dict(event=ev, content=records[uid], images=links[uid], related=relations(uid))
            for uid, ev in chosen.items()
        ],
        references=used,
        **(dict(context=data["project"]["comic"]) if "book" in data else {}),
        note="仅 archived 中的版本被手动归档。related 列出直接关联的版本，references 含各级引用图。关联项的审阅状态不变。",
    )
    output = root / "review-data" / folder.name
    output.mkdir(parents=True, exist_ok=True)
    out = output / ("archive-" + checksum(Path(path))[:16] + ".zip")
    if not out.exists():
        tmp = out.with_suffix(".partial")
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for im in used.values():
                z.write(folder / im["file"], im.get("archiveFile", im["file"]))
        with zipfile.ZipFile(tmp) as z:
            require(z.testzip() is None, "打包失败")
        tmp.replace(out)
    else:
        try:
            with zipfile.ZipFile(out) as z:
                require(z.testzip() is None, "已有归档包损坏，原件未改动")
                require(json.loads(z.read("manifest.json")) == manifest, "已有归档包清单不同")
        except zipfile.BadZipFile as e:
            raise ValueError("已有归档包无法读取，原件未改动") from e
    return out
