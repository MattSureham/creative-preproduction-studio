"""批次的单调阶段门。只在显式执行时读取 UTC，不安装唤醒任务。"""

from datetime import datetime, timedelta, timezone

STEPS = (
    ("t0", 0),
    ("freeze", 210),
    ("stop", 240),
    ("abandon", 285),
    ("exit_target", 295),
    ("hard", 300),
)
PHASES = ("PRODUCE", "FREEZE", "DRAIN", "WRAP", "EXIT", "HARD_STOP")
MAX_REQUESTS = 100
MAX_TRIES = 3
MAX_WAIT = 120
COMIC_LIMIT = 160
COMIC_STEPS = (0, 1020, 1050, 1065, 1075, 1080)


def request_limit(run):
    ceiling = COMIC_LIMIT if run.get("mode") == "comic" else MAX_REQUESTS
    return min(ceiling, run["limit"])


def comic_schedule(t0):
    return {k: iso(utc(t0) + timedelta(minutes=m)) for (k, _), m in zip(STEPS, COMIC_STEPS)}


def untimed(t0):
    """不自动冻结或停止。起点仍用于核对调用顺序。"""
    return {"mode": "untimed", "t0": iso(t0)}


def in_dispatch_window(clock, at):
    return utc(at) >= utc(clock["t0"]) and (
        clock.get("mode") == "untimed" or utc(at) < utc(clock["stop"])
    )


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("时间必须带时区")
    return value.astimezone(timezone.utc)


def iso(value):
    return utc(value).isoformat(timespec="auto").replace("+00:00", "Z")


def now():
    return iso(datetime.now(timezone.utc))


def schedule(t0):
    return {k: iso(utc(t0) + timedelta(minutes=m)) for k, m in STEPS}


def phase(clock, at):
    if clock.get("mode") == "untimed":
        if clock != untimed(clock["t0"]) or utc(at) < utc(clock["t0"]):
            raise ValueError("无期限时钟格式错误或当前时间早于 T0")
        return "PRODUCE"
    keys = [k for k, _ in STEPS]
    cuts = [utc(clock[k]) for k in keys]
    if any(a >= b for a, b in zip(cuts, cuts[1:])):
        raise ValueError("批次时钟有误")
    if utc(at) < cuts[0]:
        raise ValueError("当前时间早于 T0")
    return PHASES[sum(utc(at) >= t for t in cuts) - 1]


def wait_seconds(clock, at):
    """只允许等到下个关口，最长单次 120 秒。"""
    if clock.get("mode") == "untimed":
        phase(clock, at)
        return MAX_WAIT
    at = utc(at)
    future = [(utc(clock[k]) - at).total_seconds() for k, _ in STEPS if utc(clock[k]) > at]
    return max(0, min(MAX_WAIT, int(min(future, default=0))))


def root_item(item):
    return item.split("_r", 1)[0]


def revision(item):
    return int(item.split("_r", 1)[1]) if "_r" in item else 1


def image_name(item, suffix):
    return f"{root_item(item)}-v{revision(item):02}.{suffix}"


def worklist(run):
    attempts = run["attempts"]
    done = {x["item"] for x in attempts if x["status"] == "success"}
    done.update(run.get("library", {}).get("assets", {}))
    unknown = {x["item"] for x in attempts if x["status"] == "unknown"}
    queue = []
    blocked = []
    for item, plan in run.get("plan", {}).items():
        if item in done:
            continue
        family = [x for x in attempts if root_item(x["item"]) == root_item(item)]
        if (
            item in unknown
            or len(family) >= MAX_TRIES
            or any(x["status"] == "unknown" for x in family)
        ):
            blocked.append(item)
        elif all(r in done for r in plan["refs"]):
            queue.append(item)
    return queue, blocked


def tick(run, at):
    """更新检查点。硬截止调用方须立即退出，禁止落盘。"""
    name = phase(run["clock"], at)
    if name == "HARD_STOP":
        raise TimeoutError("已到绝对停止点")
    if "last_check" in run and utc(at) < utc(run["last_check"]):
        raise ValueError("时钟倒退，禁止重置")
    run.update(phase=name, last_check=iso(at))
    count = len(run["attempts"])
    if count != run.get("count", 0) or count > request_limit(run):
        raise ValueError("请求计数异常")
    outstanding = [x for x in run["attempts"] if x["status"] == "unknown"]
    queue, blocked = worklist(run)
    run["unresolved"] = [r["no"] for r in outstanding]
    run["blocked"] = blocked
    run["queue"] = queue
    if name != "PRODUCE":
        run.setdefault("scope_frozen_at", run["clock"]["freeze"])
        run.setdefault("snapshot_due", True)
    if (
        name in ("DRAIN", "WRAP", "EXIT")
        or run["state"] != "ACTIVE"
        or count >= request_limit(run)
        or run.get("image_hold")
    ):
        run["queue"] = []
        if (
            name in ("DRAIN", "WRAP", "EXIT")
            or run["state"] != "ACTIVE"
            or count >= request_limit(run)
        ):
            run["cancelled"] = [
                x for x in run.get("plan", {}) if x not in run["completed"] and x not in blocked
            ]
    if name in ("WRAP", "EXIT"):
        run["gaps"] = list(
            dict.fromkeys(
                run.get("gaps", [])
                + [k for k in run.get("plan", {}) if k not in run["completed"]]
                + [a["item"] for a in outstanding]
            )
        )
        task = run.pop("active_unit", None)
        if task:
            run["gaps"].append(task["id"])
        run["current"] = "收尾与校验"
    elif run["state"] == "ACTIVE":
        run["current"] = (
            outstanding[0]["item"]
            if outstanding
            else run.get("active_unit", {}).get(
                "id", "停止派发" if name == "DRAIN" else "待选下一项"
            )
        )
    return name


def guard(run, at, kind, item=None):
    """对新创作、补完、收图与收尾分别放行，单测可传入独立模拟时刻。"""
    stage = tick(run, at)
    if kind == "wrap":
        return stage
    if run["state"] != "ACTIVE":
        raise ValueError("批次已收束，只读")
    if stage in ("WRAP", "EXIT"):
        raise TimeoutError("已放弃生产，只可收尾")
    if kind == "finish":
        if not (
            run.get("active_unit", {}).get("id") == item
            or any(
                r["item"] == item
                and r["status"] == "unknown"
                and in_dispatch_window(run["clock"], r["called_at"])
                for r in run["attempts"]
            )
        ):
            raise ValueError("只可完成已有的最小项")
        return stage
    if stage == "DRAIN":
        raise TimeoutError("已停止新生产")
    if stage == "FREEZE" and (
        kind == "expand" or (kind == "image" and item not in run.get("plan", {}))
    ):
        raise TimeoutError("范围冻结，仅补已选稿件")
    if kind == "image":
        if run.get("active_unit"):
            raise ValueError("还有最小工作项未完")
        if run.get("image_hold"):
            raise ValueError("内置工具受限，生图已暂停")
        if len(run["attempts"]) >= request_limit(run):
            raise ValueError("额度用尽")
        if run.get("unresolved"):
            raise ValueError("先查明待核实回执，不得盲发")
        prior = [a for a in run["attempts"] if root_item(a["item"]) == root_item(item)]
        if any(a["item"] == item and a["status"] == "success" for a in prior):
            raise ValueError("已完成，跳过")
        if len(prior) >= MAX_TRIES:
            raise ValueError("同一项最多三次，含修改")
    return stage
