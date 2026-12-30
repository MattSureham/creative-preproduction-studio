"""先在本地原子记账，再允许会话调用一次内置工具。无网络请求。"""

import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from timing import guard, now, root_item, tick

ROOT = Path(__file__).resolve().parents[1]
TOOL = "image_gen__imagegen"


def check_id(value):
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,64}", value):
        raise ValueError("编号无效")
    return value


def directory(batch, root=ROOT):
    folder = root / "batches" / check_id(batch)
    if folder.resolve() != folder.absolute():
        raise ValueError("不允许重定向批次路径")
    return folder


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_text(path, text):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".partial",
            delete=False,
        ) as f:
            tmp = Path(f.name)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        tmp.chmod(0o644)
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def write(path, obj):
    atomic_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def locked(folder):
    if (folder / "sealed.json").exists():
        raise ValueError("已封存，禁止覆盖。请显式开启新批次。")
    with (folder / ".run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (folder / "sealed.json").exists():
            raise ValueError("已封存")
        path = folder / "run.json"
        run = read_json(path)
        if run["batch"] != folder.name:
            raise ValueError("批次不符")
        if run.get("clock_digest") and run["clock_digest"] != clock_digest(run["clock"]):
            raise ValueError("时钟指纹错误")
        tick(run, now())
        if run["phase"] == "PRODUCE" and run["state"] == "ACTIVE":
            run["scope"] = read_json(folder / "project.json")["scope"]
        if run.get("snapshot_due"):
            from workflow import snapshot

            try:
                snapshot(folder, "freeze", folder.parent.parent)
                run["snapshot_due"] = False
                run["snapshot"] = "snapshots/" + folder.name + "-freeze.html"
            except (ValueError, KeyError, OSError) as err:
                run["snapshot_error"] = type(err).__name__
            tick(run, now())
            write(path, run)
        try:
            yield run
        except Exception:
            clean = read_json(path)
            tick(clean, now())
            write(path, clean)
            raise
        tick(run, now())
        write(path, run)


def clock_digest(clock):
    return hashlib.sha256(json.dumps(clock, sort_keys=True).encode()).hexdigest()


def profile_digest(book):
    """绑定会影响画面和交接的规格，允许润色名称和排版说明。"""
    style, production = book["style"], book["production"]
    keys = ("id", "version", "width", "height", "rows", "columns", "fps", "reading")
    if not (
        all(type(production[k]) is int for k in keys if k not in ("id", "reading"))
        and production["rows"] == production["columns"] == 2
        and production["width"] == production["height"] >= 1024
        and production["fps"] > 0
        and production["version"] > 0
        and type(style["version"]) is int
        and style["version"] > 0
        and isinstance(style["principles"], list)
        and all(isinstance(v, str) and v.strip() for v in style["principles"])
    ):
        raise ValueError("四格制作规格或视觉风格错误")
    selected = {
        "style": {k: style[k] for k in ("id", "version", "principles")},
        "production": {k: production[k] for k in keys},
    }
    return hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest()


def check_profiles(book, run, *, bind=False):
    digest = profile_digest(book)
    if bind and "profile_binding" not in run:
        run["profile_binding"] = dict(sha256=digest, bound_at=now(), prior_calls=run["count"])
    if run.get("profile_binding", {}).get("sha256", digest) != digest:
        raise ValueError("视觉原则或制作规格与本批次不符，请恢复原配置或另开批次")
    return digest


def asset_context(folder, run, item, refs, *, bind=False, book=None, project=None):
    """漫画的每个计划和回执都绑定当前宇宙、候选分支、视觉与制作配置。"""
    if run.get("mode") != "comic":
        return {}
    context = run["context"]
    project = read_json(folder / "project.json") if project is None else project
    if project.get("comic") != context:
        raise ValueError("创作上下文已改变，必须另开批次")
    if book is None:
        book = read_json(folder / "book.json")
        check_profiles(book, run, bind=bind)
    if (
        any(book[key]["id"] != context[key] for key in ("universe", "style", "production"))
        or book["universe"]["branch"] != context["branch"]
        or run["scope"].get("worlds") != [context["universe"]]
    ):
        raise ValueError("宇宙、分支或制作与视觉风格不一致")
    owner = root_item(item).rsplit("-", 1)[0]
    names = sum((run["scope"].get(k, []) for k in ("cast", "stories", "sets", "props")), [])
    if names.count(owner) != 1 or not re.fullmatch("[A-Za-z0-9]+-[0-9]{2}", root_item(item)):
        raise ValueError("图号需属于当前批次的唯一角色、场景、道具或单集")
    local = run.get("plan", {})
    linked = run.get("library", {}).get("assets", {})
    if any(local.get(k, linked.get(k, {})).get("context") != context for k in refs):
        raise ValueError("不得跨宇宙、风格、制作配置或批次引用")
    if "_r" in item and not any(root_item(k) == root_item(item) for k in refs):
        raise ValueError("变体必须引用原画或前版")
    from casting import check_inputs

    check_inputs(folder, run, book, item, refs)
    return {"context": context}


def plan_request(folder, item, refs, kind="expand"):
    check_id(item)
    for ref in refs:
        check_id(ref)
    with locked(folder) as run:
        plan = run.setdefault("plan", {})
        path = folder / "inputs" / (item + ".txt")
        if not path.is_file() or path.is_symlink() or not path.read_text().strip():
            raise ValueError("先保存非空提示词到 inputs/" + item + ".txt")
        row = dict(
            refs=list(refs),
            input_sha256=checksum(path),
            **asset_context(folder, run, item, refs, bind=True),
        )
        if item in plan:
            if row != plan[item]:
                raise ValueError("任务已经登记，修改请另建版本")
            return "已在清单"
        guard(run, now(), kind, item)
        linked = run.get("library", {}).get("assets", {})
        if any(ref not in plan and ref not in linked for ref in refs) or len(set(refs)) != len(
            refs
        ):
            raise ValueError("参考图须先登记且不可重复")
        if "_r" in item:
            base = root_item(item)
            if not re.fullmatch(re.escape(base) + "_r[23]", item) or base not in plan:
                raise ValueError("修改项须使用原项编号加 _r2 或 _r3")
        plan[item] = row
    return "已登记"


def reserve(batch, item, refs=None, root=ROOT):
    folder = directory(batch, root)
    item = check_id(item)
    with locked(folder) as run:
        at = now()
        guard(run, at, "image", item)
        attempts = run["attempts"]
        planned = run.get("plan", {}).get(item)
        if not planned or item not in run["queue"]:
            raise ValueError("未排入清单或参考图尚未就绪")
        binding = asset_context(folder, run, item, planned["refs"], bind=True)
        if binding and planned.get("context") != binding["context"]:
            raise ValueError("请求不属于当前创作上下文")
        path = folder / "inputs" / (item + ".txt")
        if (
            path.is_symlink()
            or path.resolve().parent != folder / "inputs"
            or checksum(path) != planned["input_sha256"]
        ):
            raise ValueError("提示词已被修改")
        lookup = {x["item"]: x for x in attempts if x["status"] == "success"}
        from library import validate

        linked = validate(folder, run)
        lookup.update(linked)
        files = [lookup[k]["file"] for k in planned["refs"]]
        if refs is not None and list(refs) != files:
            raise ValueError("传入参考与任务清单不符")
        for key in planned["refs"]:
            source = folder / lookup[key]["file"]
            source_dir = folder.parent / linked[key]["sourceBatch"] if key in linked else folder
            if (
                source.is_symlink()
                or source.resolve().parent != source_dir / "originals"
                or (binding and lookup[key].get("context") != binding["context"])
            ):
                raise ValueError("非法的批次外引用")
            if checksum(source) != lookup[key]["sha256"]:
                raise ValueError("参考图被改变")
        prior = [x for x in attempts if x["item"] == item]
        entry = dict(
            no=len(attempts) + 1,
            item=item,
            attempt=len(prior) + 1,
            called_at=now(),
            status="unknown",
            tool=TOOL,
            model="unknown",
            seed="unknown",
            prompt=path.read_text().strip(),
            refs=files,
            transparent_background=False,
            file="unknown",
            sha256="unknown",
            **binding,
        )
        guard(run, entry["called_at"], "image", item)
        attempts.append(entry)
        run.update(current=item, count=len(attempts))
    return entry


def fail(folder, no, reason, hold=False):
    if (
        not reason.strip()
        or len(reason) > 240
        or re.search(r"(/Users/|https?://|bearer|token=|sk-)", reason, re.I)
    ):
        raise ValueError("请用 240 字以内的脱敏短句概括失败原因")
    with locked(folder) as run:
        if not 0 < no <= len(run["attempts"]):
            raise ValueError("序号无效")
        row = run["attempts"][no - 1]
        if row["status"] != "unknown":
            raise ValueError("不可改写已完成回执")
        guard(run, now(), "finish", row["item"])
        row.update(status="failed", reason=reason, returned_at=now())
        if hold:
            run["image_hold"] = reason


if __name__ == "__main__":
    try:
        print(json.dumps(reserve(*sys.argv[1:3], sys.argv[3:] or None), ensure_ascii=False))
    except (ValueError, TimeoutError) as e:
        sys.exit(str(e))
