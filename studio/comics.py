"""方格漫画的增量结构。原始图与决策存储都沿用首辑工作流。"""

import re

from catalog import mark, read, require
from dispatch import asset_context, check_id, check_profiles
from timing import comic_schedule, untimed


def by_id(items, label):
    lookup = {check_id(item["id"]): item for item in items}
    require(len(lookup) == len(items), label + "编号重复")
    return lookup


def read_book(folder, project, run):
    ctx = project["comic"]
    require(
        run.get("context") == ctx and ctx["schema"] == 1 and ctx["definition"] == "book.json",
        "宇宙配置与账本不符",
    )
    make_clock = untimed if run["clock"].get("mode") == "untimed" else comic_schedule
    require(
        run["clock"] == make_clock(run["clock"]["t0"]) == read(folder / "clock.json"),
        "漫画时钟不符",
    )
    book = read(folder / "book.json")
    scope = project["scope"]
    require(
        scope["worlds"] == [ctx["universe"]] and book["universe"]["branch"] == ctx["branch"],
        "宇宙或分支不符",
    )
    for key in ("universe", "production", "style"):
        require(book[key]["id"] == check_id(ctx[key]), key + " 不匹配")
        mark(book[key])
    check_profiles(book, run)
    require(
        not book["canonicalAssets"] and not book["canonicalFacts"], "创作批次不能写入人工正式库"
    )
    for key in ("series", "facts", "sets", "props", "stories"):
        by_id(book[key], key)
        for record in book[key]:
            record.setdefault("version", 1)
            require(record["version"] > 0, "资料版本号有误")
            if key == "stories" and "viewpoint" in record:
                # 共同物件或计时起点修改后，前版故事的决定不延用。
                shared = by_id(book["series"], "系列").get(record["series"], {})
                record["timeline"] = shared.get("timeline")
            mark(record)
    for key in ("sets", "props"):
        require(set(by_id(book[key], key)) == set(scope.get(key, [])), "场景或道具范围不符")
    owners = sum((scope.get(k, []) for k in ("sets", "props", "cast", "stories")), [])
    require(
        len(set(owners)) == len(owners) and all(re.fullmatch("[a-zA-Z0-9]+", k) for k in owners),
        "图号空间冲突",
    )
    for p in book["stories"]:
        if "beats" in p:
            beats = p["beats"]
            require(
                isinstance(beats, list)
                and beats
                and all(
                    isinstance(x, dict)
                    and type(x.get("sec")) is int
                    and x["sec"] > 0
                    and isinstance(x.get("action"), str)
                    and x["action"].strip()
                    for x in beats
                ),
                p["id"] + " 试写段落缺时长或动作",
            )
        require(
            p["series"] in by_id(book["series"], "系列") and set(p["cast"]) <= set(scope["cast"]),
            p["id"] + " 创意归属错误",
        )
    from casting import check_table

    check_table(book, run)
    check_timelines(book)
    for item, plan in run["plan"].items():
        binding = asset_context(folder, run, item, plan["refs"], book=book, project=project)
        require(plan.get("context") == binding["context"], "计划上下文不符 " + item)
    return book


def check_timelines(book):
    """同一件事的多个视角各自成篇。接点必须同时落在相邻两篇内。"""
    series = by_id(book["series"], "系列")
    tracks = {}
    for pitch in book["stories"]:
        if "viewpoint" not in pitch:
            continue
        point = pitch["viewpoint"]
        label = pitch["id"]
        require(
            series[pitch["series"]].get("timeline")
            and pitch.get("beats")
            and isinstance(point, dict)
            and all(type(point.get(k)) is int for k in ("start", "cue"))
            and all(isinstance(point.get(k), str) and point[k].strip() for k in ("place", "match")),
            label + " 缺少共同时钟、片段或视角信息",
        )
        start, cue = point["start"], point["cue"]
        end = start + sum(q["sec"] for q in pitch["beats"])
        require(0 <= start <= cue < end, label + " 接点超出片段")
        tracks.setdefault(pitch["series"], []).append((start, cue, end, label))
    for key, group in series.items():
        if "timeline" not in group:
            continue
        clock = group["timeline"]
        lines = sorted(tracks.get(key, []))
        require(
            isinstance(clock, dict)
            and all(
                isinstance(clock.get(k), str) and clock[k].strip() for k in ("origin", "object")
            )
            and len(lines) >= 2
            and lines[0][:2] == (0, 0),
            key + " 共同时钟需有起点、参照和两个以上视角",
        )
        for left, right in zip(lines, lines[1:]):
            require(left[1] < right[1] < left[2], right[3] + " 接点不在前一篇内")


def episode_data(path, book, ctx, *, rendered=None, display=None):
    data = read(path)
    eid = check_id(data["id"])
    require(path.stem == eid, "单集编号不符")
    pitches = by_id(book["stories"], "梗概")
    source = pitches[data["sourceStory"]]
    require(
        data["series"] == source["series"] and data["cast"] == source["cast"],
        "单集与故事不符 " + eid,
    )
    if "casting" in book:
        from casting import check_cast

        check_cast(book["casting"], data["cast"], eid)
    data["pitch"] = source["logline"]
    data["accent"] = data.get("accent", "#187362")
    data["fps"] = book["production"]["fps"]
    data["cover"] = data["highlight"]
    data["context"] = ctx
    require(
        set(data["settings"]) <= set(by_id(book["sets"], "场景"))
        and set(data["props"]) <= set(by_id(book["props"], "道具")),
        "单集缺场景或道具 " + eid,
    )
    require(data["assumption"].strip() and data["direction"].strip(), "缺少临时假设或导演提示")
    shots = data.pop("panels")
    # 默认按四格验收。显式声明短尾页，避免漏写末格时被误判为有意留白。
    last = data.get("lastPageSize", 4)
    require(
        shots and type(last) is int and last == (len(shots) % 4 or 4),
        "标准页需要四格，短尾页的 lastPageSize 须与实际格数相符",
    )
    duration = 0
    previous_camera = None
    for n, t in enumerate(shots, 1):
        key = f"{eid}-{n:02}"
        require(
            t["id"] == key and type(t["sec"]) is int and t["sec"] > 0, "画格顺序或时长有误 " + key
        )
        require(
            t["set"] in data["settings"]
            and set(t["props"]) <= set(data["props"])
            and set(t["cast"]) <= set(data["cast"]),
            "画格资产越界 " + key,
        )
        require(
            all(
                t[f].strip()
                for f in "purpose composition scale angle move action expression emotion sound match entry exit".split()
            ),
            "缺少视频分镜字段 " + key,
        )
        for line in t["dialogue"]:
            require(
                line["speaker"] in data["cast"] + ["旁白", "声"]
                and line["kind"] in ("旁白", "对白", "独白", "拟声")
                and line["text"].strip(),
                "台词有误 " + key,
            )
        t.update(
            version=t.get("version", data["version"]),
            story=eid,
            number=n,
            start=duration,
            page=(n - 1) // 4 + 1,
            cell=(n - 1) % 4 + 1,
            context=ctx,
        )
        selected = (display or {}).get(key, key)
        t["art"] = dict(item=selected, sha256=(rendered or {}).get(selected))
        if "motion" in t:
            from motion import compile_pose

            previous_camera = compile_pose(t, data, previous_camera)
        mark(t)
        duration += t["sec"]
    require(
        duration == data["seconds"] and data["cover"] in {t["id"] for t in shots},
        "总时长或封面不匹配 " + eid,
    )
    require(set(sum((t["cast"] for t in shots), [])) == set(data["cast"]), "有角色未出场 " + eid)
    if "casting" in book:
        from motion import check_silent

        check_silent(data, shots)
    if "blocking" in data:
        require(
            isinstance(data["blocking"], str)
            and data["blocking"].strip()
            and any(len(set(t["cast"])) > 1 for t in shots),
            "同框提示需对应至少一格实际双人戏 " + eid,
        )
    if "pair" in data:
        pair = data["pair"]
        wanted = pair.get("shots") if isinstance(pair, dict) else None
        require(
            isinstance(wanted, list)
            and len(wanted) == 2
            and all(type(i) is int and 1 <= i <= len(shots) for i in wanted)
            and wanted[0] != wanted[1]
            and isinstance(pair.get("note"), str)
            and pair["note"].strip(),
            "推荐对照需指定本集中不同的两格和对照说明 " + eid,
        )
    data["shots"] = shots
    data["frames"] = list(range(1, len(shots) + 1))
    data["pages"] = [
        mark(
            dict(
                id=f"{eid}-P{i // 4 + 1:02}",
                version=data["version"],
                episode=eid,
                number=i // 4 + 1,
                panels=[t["id"] for t in shots[i : i + 4]],
                sources=[t["revision"] for t in shots[i : i + 4]],
            )
        )
        for i in range(0, len(shots), 4)
    ]
    return mark(data)


def inspect_comic(data, run, notes, strict):
    book = data["book"]
    pics = {x["item"]: x for x in data["images"]}
    linked = data.get("library", {}).get("assets", {})
    sources = {**pics, **linked}
    byfile = {i["file"]: k for k, i in sources.items()}
    owners = set(
        data["project"]["scope"]["cast"]
        + data["project"]["scope"].get("sets", [])
        + data["project"]["scope"].get("props", [])
    )
    panels = {t["id"]: t for s in data["stories"] for t in s["shots"]}
    profile = book["production"]
    display = data["project"]["display"]
    ignored = set(data["project"].get("alternates", []))
    for person in data["cast"]:
        ref = person["ref"]
        require(ref not in ignored, "定妆参考不能同时标为备查 " + ref)
        if "measurements" in person:
            ruler = person["measurements"]
            require(
                isinstance(ruler, list)
                and ruler
                and all(
                    isinstance(length, dict)
                    and isinstance(length.get("label"), str)
                    and length["label"].strip()
                    and type(length.get("mm")) is int
                    and length["mm"] > 0
                    for length in ruler
                )
                and len({q["label"] for q in ruler}) == len(ruler),
                "角色比例应注明测量位置和正整数毫米数 " + person["id"],
            )
        require(
            linked.get(ref, {}).get("sourceItem", ref).startswith(person["id"] + "-"),
            "角色引用错配",
        )
    for i in pics.values():
        require(i.get("context") == run["context"], "原图上下文错误")
        parent = i["target"].split("-")[0]
        if parent in owners:
            continue
        require(i["target"] in panels, "画格没有对应的分镜 " + i["item"])
        chosen = display.get(i["target"], i["target"])
        if chosen != i["item"]:
            continue
        require(chosen not in ignored, "展示版不能标记为备查")
        require(i["width"] == i["height"] >= profile["width"], "画格须为足尺正方形 " + chosen)
        inputs = set()

        def visit(asset):
            if asset["item"] not in inputs:
                inputs.add(asset["item"])
                for ref in asset["refs"]:
                    require(ref in byfile, "缺少上游参考 " + ref)
                    visit(sources[byfile[ref]])

        visit(i)
        for actor in panels[i["target"]]["cast"]:
            require(
                any(linked.get(k, {}).get("sourceItem", k).startswith(actor + "-") for k in inputs),
                chosen + " 缺少实际角色引用 " + actor,
            )
    # 书架编排仅指向已可整篇阅读的单集。它不改变故事版本、卷内顺序或审批。
    featured = data["project"].get("featured", [])
    require(
        isinstance(featured, list)
        and all(isinstance(x, str) for x in featured)
        and len(featured) <= 5
        and len(featured) == len(set(featured)),
        "书架可选一篇封面和四篇推荐，不能重复",
    )
    episodes = by_id(data["stories"], "单集")
    for eid in featured:
        require(
            eid in episodes
            and all(display.get(t["id"], t["id"]) in pics for t in episodes[eid]["shots"]),
            "书架推荐须有完整画格 " + eid,
        )
    # 推荐表演只引用本分支正在展示的实际画格，不改写角色版本或增加原图数。
    for actor, picks in book.get("performances", {}).items():
        require(actor in {p["id"] for p in data["cast"]}, "表演角色未登记")
        require(len(set(p["panel"] for p in picks)) == len(picks), "表演选段重复")
        for pick in picks:
            panel = pick["panel"]
            require(
                panel in panels
                and actor in panels[panel]["cast"]
                and display.get(panel, panel) in pics
                and pick["label"].strip()
                and pick["direction"].strip(),
                "表演选段缺原图、角色或演出说明 " + panel,
            )
    for category, key in [("sets", "set"), ("props", "props")]:
        for row in book[category]:
            for guide in row.get("guides", []):
                require(
                    guide in pics and guide not in ignored, row["id"] + " 缺可用的场景或道具参考"
                )
                target = pics[guide]["target"]
                if target in panels:
                    source = panels[target]
                    require(
                        row["id"] == source[key] if key == "set" else row["id"] in source[key],
                        "不能跨场景或道具引用画格",
                    )
    for s in data["stories"]:
        require(len(s["pages"]) == (len(s["shots"]) + 3) // 4, "漫画页数错误")
        for j, page in enumerate(s["pages"]):
            expected = [t["id"] for t in s["shots"][4 * j : 4 * j + 4]]
            require(page["panels"] == expected, "漫画与分镜页序不符 " + page["id"])
            keys = [display.get(k, k) for k in page["panels"]]
            require(len(set(keys)) == len(expected), "页面不得复用同一张图")
            if strict:
                require(set(keys) <= pics.keys(), "缺少画格 " + page["id"])
    if strict:
        if "casting" in book:
            require(all("motion" in t for t in panels.values()), "无声短篇缺动作段")
            for s in data["stories"]:
                require(s.get("reading") and s["reading"].get("versions") == [t["art"]["item"] for t in s["shots"]], "静音目检与排版版本不符 " + s["id"])
                if "pauseTest" in s:
                    require(s["pauseTest"].get("result"), "试读未记录对比结论")
        require(set(notes) == set(pics) and ignored <= pics.keys(), "图像观察或备查清单不符")
        require(all(i["ref"] in sources for i in data["cast"]), "缺定妆基准")
        require(all(s.get("quality", "").strip() for s in data["stories"]), "单集还未做连贯性复核")


def reference_usage(data):
    """只数当前排版实际用到的图。间接引用是否能追到角色由 inspect_comic 另行校验。"""
    originals = {x["item"]: x for x in data["images"]}
    sources = list(originals.values()) + list(data.get("library", {}).get("assets", {}).values())
    owners = {i["file"]: i.get("sourceItem", i["item"]).split("-")[0] for i in sources}
    per_actor = {p["id"]: dict(episodes=[], panels=0, direct=0) for p in data["cast"]}
    inserts = direct = via = 0
    for s in data["stories"]:
        for panel in s["shots"]:
            image = originals.get(panel["art"]["item"])
            if image is None:
                continue
            if not panel["cast"]:
                inserts += 1
                continue
            actors = {owners[k] for k in image["refs"]}
            if set(panel["cast"]) <= actors:
                direct += 1
            else:
                via += 1
            for key in panel["cast"]:
                counts = per_actor[key]
                counts["panels"] += 1
                counts["direct"] += key in actors
                if s["id"] not in counts["episodes"]:
                    counts["episodes"].append(s["id"])
    return dict(no_cast=inserts, direct_all=direct, indirect_needed=via, by_actor=per_actor)


def stats(data):
    panels = [t for s in data["stories"] for t in s["shots"]]
    ids = {p["id"] for p in panels}
    originals = {i["item"]: i for i in data["images"]}
    # 仅计入当前选用的画格。未完成的单集和未选用的修订仍保留单独计数。
    selected = {
        t["id"]: originals[t["art"]["item"]] for t in panels if t["art"]["item"] in originals
    }
    sizes = {}
    for image in selected.values():
        dimensions = f"{image['width']}x{image['height']}"
        sizes[dimensions] = sizes.get(dimensions, 0) + 1
    return dict(
        universe=data["book"]["universe"]["id"],
        production=data["book"]["production"]["id"],
        style=data["book"]["style"]["id"],
        ideas=len(data["book"]["stories"]),
        episodes=len(data["stories"]),
        complete_episodes=sum(
            all(t["id"] in selected for t in s["shots"]) for s in data["stories"]
        ),
        pages=sum(
            all(k in selected for k in p["panels"]) for s in data["stories"] for p in s["pages"]
        ),
        panels=len(selected),
        panel_resolutions=sizes,
        planned_panels=len(panels),
        panel_files=sum(i["target"] in ids for i in data["images"]),
        references=sum(len(i["refs"]) for i in data["images"]),
        reference_usage=reference_usage(data),
        seconds=sum(
            s["seconds"] for s in data["stories"] if all(t["id"] in selected for t in s["shots"])
        ),
        planned_seconds=sum(s["seconds"] for s in data["stories"]),
        alternates=len(data["project"].get("alternates", [])),
        locations=len(data["book"]["sets"]),
        props=len(data["book"]["props"]),
        acting_examples=sum(len(v) for v in data["book"].get("performances", {}).values()),
        reviewed_by_agent=sum(bool(s.get("quality")) for s in data["stories"]),
        canonical_assets=0,
        canonical_facts=0,
    )


def new_context(universe, branch, style, production):
    """不同的候选分支也要显式开批，不隐式拷贝任何旧库。"""
    return dict(
        schema=1,
        universe=check_id(universe),
        branch=check_id(branch),
        style=check_id(style),
        production=check_id(production),
        definition="book.json",
    )


def blank_book(context):
    """空批次只继承排版约定，不自动继承已有住户和剧情。"""
    return dict(
        universe=dict(
            id=context["universe"],
            name=context["universe"],
            version=1,
            branch=context["branch"],
            branchName=context["branch"],
            tagline="",
            description="",
            bounds=[],
        ),
        style=dict(id=context["style"], name=context["style"], version=1, principles=[]),
        production=dict(
            id=context["production"],
            name="方格短篇",
            version=1,
            width=1024,
            height=1024,
            columns=2,
            rows=2,
            fps=24,
            reading="行先于列，左上到右下",
            rationale="一格一张正方形原图，适合手机放大与四格等距排版，文字另行渲染。",
        ),
        canonicalAssets=[],
        canonicalFacts=[],
        series=[],
        sets=[],
        props=[],
        facts=[],
        stories=[],
    )
