"""对已封存的相容漫画显式挂接正式资料或仅限本轮的工作参考。只存来源和选择，不复制原图和私人意见。"""

from pathlib import Path

from catalog import read, require
from dispatch import (
    check_id,
    check_profiles,
    checksum,
    directory,
    locked,
    profile_digest,
)
from timing import guard, now


def asset_id(image):
    return "ref" + str(image["no"]).zfill(4)


def attach(folder, source, report):
    """每个候选分支使用一份固定的引用清单。后续改变决定时另开批次，避免过往镜头失去出处。"""
    from workflow import reviewed_versions, verify_seal

    require(source != folder and (source / "sealed.json").is_file(), "引用来源必须是另一封存批次")
    verify_seal(source)
    data, latest, records, *_ = reviewed_versions(source, report)
    require("book" in data, "引用来源必须是漫画")
    facts, assets = [], {}
    for uid, row in latest.items():
        if row.get("canonical") is not True:
            continue
        require(uid in records, "须从对应的封存版本选取正式资料")
        rec = records[uid]
        if uid.startswith("fact/"):
            facts.append(dict(uid=uid, title=rec["title"], text=rec["text"]))
        elif uid.startswith("image/"):
            key = asset_id(rec)
            assets[key] = dict(
                uid=uid,
                sourceItem=rec["item"],
                sha256=rec["sha256"],
                file="../" + source.name + "/" + rec["file"],
                context=rec["context"],
                item=key,
                refs=[],
                width=rec["width"],
                height=rec["height"],
                title=rec["title"],
                sourceBatch=source.name,
            )
    require(assets or facts, "需要人工在批准时明确指定为正式")
    record = dict(
        source=source.name,
        seal=checksum(source / "sealed.json"),
        approval=checksum(Path(report)),
        context=data["project"]["comic"],
        facts=facts,
        assets=assets,
    )
    with locked(folder) as run:
        guard(run, now(), "expand")
        require(
            run.get("mode") == "comic" and run["context"] == record["context"],
            "来源的宇宙、分支、制作或风格不相容",
        )
        require(
            check_profiles(read(folder / "book.json"), run, bind=True)
            == profile_digest(data["book"]),
            "编号相同，但实际视觉原则或制作规格不相容",
        )
        require(run.get("library", record) == record, "不可替换已挂接的清单")
        run["library"] = record
        validate(folder, run, full=True)
    return record


def validate(folder, run, full=False):
    """路径必须可以从封存版本独立推导，不信任外部相对地址。"""
    lib = run.get("library")
    if lib is None:
        return {}
    require(run.get("mode") == "comic" and lib["context"] == run["context"], "引用库的上下文不符")
    source = directory(check_id(lib["source"]), folder.parent.parent)
    seal = source / "sealed.json"
    require(
        source != folder and not seal.is_symlink() and checksum(seal) == lib["seal"],
        "引用库来源或印记不符",
    )
    files = read(seal)["files"]
    require(
        checksum(source / "run.json") == files["run.json"]
        and checksum(source / "book.json") == files["book.json"],
        "引用库来源已变更",
    )
    origin = read(source / "run.json")
    require(origin.get("context") == run["context"], "引用库不相容")
    book = read(source / "book.json")
    require(
        check_profiles(read(folder / "book.json"), run) == check_profiles(book, origin),
        "引用库实际视觉原则或制作规格不相容",
    )
    if lib.get("kind") == "working":
        table = read(folder / "book.json")["casting"]
        require(working_record(source, origin, table, files) == lib, "临时参考与指定的源版本不一致")
    else:
        require("approval" in lib and "casting" not in lib, "正式引用缺人工审阅来源")
    expected = {asset_id(x): x for x in origin["attempts"] if x["status"] == "success"}
    for key, v in lib["assets"].items():
        original = expected[key]
        p = source / original["file"]
        require(
            key == v["item"]
            and v["sourceItem"] == original["item"]
            and v["sourceBatch"] == source.name
            and v["context"] == run["context"]
            and v["file"] == "../" + source.name + "/" + original["file"]
            and not v["refs"]
            and p.resolve().parent == source / "originals"
            and v["sha256"] == original["sha256"] == files[original["file"]]
            and v["uid"] == f"image/{v['sourceItem']}@v{int(p.stem[-2:]):02}@{original['sha256']}",
            "引用库的原件与清单不符",
        )
        if full:
            require(checksum(p) == v["sha256"], "引用原件已改变")
    if lib["facts"]:
        from catalog import mark

        approved = {}
        for fact in book["facts"]:
            fact.setdefault("version", 1)
            mark(fact)
            key = f"fact/{fact['id']}@v{fact['version']:02}@{fact['revision']}"
            approved[key] = dict(uid=key, title=fact["title"], text=fact["text"])
        require(all(f == approved.get(f["uid"]) for f in lib["facts"]), "来源设定与版本不符")
    return lib["assets"]


def archive_name(image):
    """压缩包不使用相对上级路径。"""
    if "sourceBatch" in image:
        return "library/" + image["sourceBatch"] + "/" + Path(image["file"]).name
    return image["file"]


def working_record(source, origin, table, files):
    """用已封存的定妆和动作图构建可复算的临时引用，不读取或产生人工决定。"""
    from catalog import digest
    from timing import revision

    for name in ("project.json", "notes.json"):
        require(checksum(source / name) == files[name], "来源索引已变化")
    project = read(source / "project.json")
    notes = read(source / "notes.json")
    lookup = {r["item"]: r for r in origin["attempts"] if r["status"] == "success"}
    assets = {}
    cards = {}
    for actor, row in table.items():
        card = f"cast/{check_id(actor)}.json"
        require(actor in project["scope"]["cast"] and card in files, "来源批次缺少演员 " + actor)
        require(checksum(source / card) == files[card], "来源角色卡已变化 " + actor)
        cards[actor] = dict(file=card, sha256=files[card])
        for item, purpose in row["studies"].items():
            require(
                item in lookup
                and item.startswith(actor + "-")
                and item not in project.get("alternates", []),
                "定妆须属于该演员且非备查版本 " + item,
            )
            r = lookup[item]
            v = revision(item)
            key = asset_id(r)
            title, observed, issue = notes[item]
            assets[key] = dict(
                uid=f"image/{item}@v{v:02}@{r['sha256']}",
                sourceItem=item,
                sourceBatch=source.name,
                version=v,
                file="../" + source.name + "/" + r["file"],
                sha256=r["sha256"],
                context=r["context"],
                item=key,
                refs=[],
                width=r["width"],
                height=r["height"],
                title=title,
                observed=observed,
                issue=issue,
                purpose=purpose,
                review="AWAITING_HUMAN_REVIEW",
            )
    return dict(
        kind="working",
        source=source.name,
        seal=checksum(source / "sealed.json"),
        context=origin["context"],
        casting=digest(table),
        cards=cards,
        facts=[],
        assets=assets,
    )


def attach_working(folder, source):
    from casting import check_table
    from workflow import verify_seal

    require(source != folder and (source / "sealed.json").is_file(), "请指定另一封存漫画批次")
    seal = verify_seal(source)
    origin = read(source / "run.json")
    with locked(folder) as run:
        guard(run, now(), "expand")
        require(
            run.get("mode") == origin.get("mode") == "comic"
            and run["context"] == origin["context"],
            "漫画上下文不相容",
        )
        book = read(folder / "book.json")
        check_profiles(book, run, bind=True)
        check_table(book, run)
        require(book.get("casting"), "先在选角表里逐图指定用途")
        record = working_record(source, origin, book["casting"], seal["files"])
        require(run.get("library", record) == record, "不可替换已挂接的清单")
        require(not run["plan"] or "library" in run, "须在规划原图前挂接")
        run["library"] = record
        validate(folder, run, full=True)
    return record
