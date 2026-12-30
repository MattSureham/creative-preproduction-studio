#!/usr/bin/env python3
"""前期创作室的离线命令行入口。默认只读校验交付批次。"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "studio"))
from catalog import index_current, reader_current
from comics import new_context, stats
from dispatch import ROOT, directory, fail, plan_request, read_json, reserve
from timing import now, wait_seconds
from workflow import (
    archive,
    build,
    canonical_manifest,
    checkpoint,
    close,
    create,
    refresh,
    run_unit,
    snapshot,
    status,
    verify_seal,
)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="cmd")

    def add(key, hint):
        q = cmds.add_parser(key, help=hint)
        if key in ("status", "check", "resume", "publish"):
            q.add_argument("batch", nargs="?", default="001")
        else:
            q.add_argument("batch")
        return q

    add("new", "显式创建新批次，复用同名委托不会重置").add_argument("brief", type=Path)
    q = add("new-comic", "创建独立漫画宇宙或候选分支")
    q.add_argument("brief", type=Path)
    for field in ("universe", "branch", "style", "production"):
        q.add_argument(field)
    q.add_argument("--profiles-from", help="显式沿用相同上下文封存批次的风格与制作配置")
    q.add_argument("--no-deadline", action="store_true", help="仅记录起点，不按时间自动冻结或停工")
    add("status", "查看时钟、用量与状态")
    add("resume", "核对持久状态，刷新可审索引，不发请求")
    add("publish", "更新可审索引，封存批次只做校验")
    add("check", "解码校验全部原图、镜号、时长与已封存文件")
    add("snapshot", "保存离线只读版本").add_argument("name")
    q = add("plan", "登记一条提示词及按顺序排列的参考图编号")
    q.add_argument("item")
    q.add_argument("refs", nargs="*")
    q = add("claim", "仅在会话已能立即发出一张图时记账，执行一次即占用一次额度")
    q.add_argument("item")
    q = add("ingest", "导入内置工具返回的原始文件")
    q.add_argument("no", type=int)
    q.add_argument("source", type=Path)
    q.add_argument("--returned")
    q = add("failed", "只处理已确认为失败的回执。工具受限须带 --hold")
    q.add_argument("no", type=int)
    q.add_argument("reason")
    q.add_argument("--hold", action="store_true")
    q = add("unit", "登记一项最小非生图工作或完成它")
    q.add_argument("mode", choices=["new", "complete", "done"])
    q.add_argument("key")
    q.add_argument("--scope")
    q = add("close", "收束并保护批次。无人工审阅动作")
    q.add_argument("result", choices=["COMPLETE", "PARTIAL", "BLOCKED"])
    q.add_argument("reason")
    q = add("attach-work", "挂接选角表逐张指定的待审参考，不引入正式资料")
    q.add_argument("source")
    q = add("attach", "显式挂接另一封存漫画批次中由人工指定的正式资料")
    q.add_argument("source")
    q.add_argument("review", type=Path)
    q = add("character", "生成单个角色的造型和表演工作册")
    q.add_argument("actor")
    q.add_argument("--media", action="store_true", help="附带定妆、补充造型和表演选段的原图")
    q = add("album", "制作带跳转目录的本机漫画合订本 PDF")
    selection = q.add_mutually_exclusive_group()
    selection.add_argument("--back", help="封底所用的画格号，省略则取最后一格")
    selection.add_argument("--blind", action="store_true", help="仅排入选画格，不加篇名、文字与封面")
    add("workbooks", "生成本批次的本机制作手册和全卷镜头表")
    q = add("handoff", "生成单集图文分镜、镜头表、节奏字幕和引用清单")
    q.add_argument("episode")
    q.add_argument("--media", action="store_true", help="带入入选画格及其上游实际参考原件")
    add("feedback", "提取当前待审意见及拒绝记录，核对原图和相邻画格").add_argument(
        "review", type=Path
    )
    add("canon", "从人工审阅单提取明确指定的正式设定和资产").add_argument("review", type=Path)
    add("archive", "仅按人工导出审阅单打包已归档版本及引用").add_argument("review", type=Path)
    return p


def main(argv=None):
    a = parser().parse_args(argv if argv is not None else sys.argv[1:] or ["check"])
    folder = directory(a.batch)

    def output(d):
        print(json.dumps(d, ensure_ascii=False, indent=2))

    if a.cmd == "new-comic":
        create(
            a.batch,
            a.brief,
            context=new_context(a.universe, a.branch, a.style, a.production),
            profiles_from=a.profiles_from,
            no_deadline=a.no_deadline,
        )
        output(status(folder))
    elif a.cmd == "new":
        create(a.batch, a.brief)
        output(status(folder))
    elif a.cmd == "plan":
        print(plan_request(folder, a.item, a.refs))
    elif a.cmd == "claim":
        row = reserve(a.batch, a.item)
        output(
            dict(
                request=row["no"],
                tool=row["tool"],
                prompt=row["prompt"],
                transparent_background=False,
                references=[
                    (folder / k).resolve().relative_to(ROOT).as_posix() for k in row["refs"]
                ],
                called_at=row["called_at"],
                max_wait_seconds=wait_seconds(read_json(folder / "run.json")["clock"], now()),
            )
        )
    elif a.cmd == "ingest":
        from ingest import finish

        row = finish(folder, a.no, a.source, a.returned or now())
        output({k: v for k, v in row.items() if k != "prompt"})
    elif a.cmd == "failed":
        fail(folder, a.no, a.reason, a.hold)
        output(status(folder))
    elif a.cmd == "unit":
        run_unit(folder, a.key, a.mode, a.scope)
        output(status(folder))
    elif a.cmd == "status":
        output(status(folder))
    elif a.cmd in ("resume", "publish"):
        refresh(folder)
        output(status(folder))
    elif a.cmd == "snapshot":
        if (folder / "sealed.json").exists():
            raise ValueError("已封存，请使用已有快照")
        if a.name in {"review", "freeze"}:
            raise ValueError("review 和 freeze 用于自动收束与冻结，手动快照请用其他名字")
        checkpoint(folder)
        print(snapshot(folder, a.name).relative_to(ROOT))
        checkpoint(folder)
    elif a.cmd == "check":
        sealed = (folder / "sealed.json").exists()
        if sealed:
            verify_seal(folder)
        data = build(
            folder, full=True, strict=read_json(folder / "run.json")["state"] == "COMPLETE"
        )
        current = index_current(folder, data)
        if sealed and not current:
            raise ValueError("交付索引与原始数据不一致")
        detail = {}
        if "book" in data:
            detail = dict(comic=stats(data), reader_current=reader_current(folder, data))
        image_ids = {i["target"] for i in data["images"]}
        cast_counts = {
            c["id"]: sum(i["item"].startswith(c["id"] + "-") for i in data["images"])
            for c in data["cast"]
        }
        frame_counts = {
            s["id"]: sum(t["id"] in image_ids for t in s["shots"]) for s in data["stories"]
        }
        output(
            dict(
                batch=a.batch,
                sealed=sealed,
                **detail,
                index_current=current,
                cast=len(data["cast"]),
                images=len(data["images"]),
                cast_images=cast_counts,
                illustrated_shots=frame_counts,
                extra_versions=len(data["images"]) - len(image_ids),
                shots=sum(len(s["shots"]) for s in data["stories"]),
                stories={s["title"]: s["seconds"] for s in data["stories"]},
                **{
                    k: v
                    for k, v in status(folder).items()
                    if k
                    in ("state", "calls", "remaining", "review", "unresolved", "failures", "gaps")
                },
            )
        )
    elif a.cmd == "close":
        close(folder, a.result, a.reason)
        output(status(folder))
    elif a.cmd == "attach-work":
        from library import attach_working

        attached = attach_working(folder, directory(a.source))
        output(
            dict(source=attached["source"], kind=attached["kind"], assets=len(attached["assets"]))
        )
    elif a.cmd == "attach":
        from library import attach

        output(attach(folder, directory(a.source), a.review))
    elif a.cmd == "character":
        from character import export

        print(export(folder, a.actor, a.media).relative_to(ROOT))
    elif a.cmd == "album":
        import album

        print(album.export(folder, a.back, blind=a.blind).relative_to(ROOT))
    elif a.cmd == "workbooks":
        import workbooks

        print(workbooks.export(folder).relative_to(ROOT))
    elif a.cmd == "handoff":
        from handoff import handoff

        print(handoff(folder, a.episode, a.media).relative_to(ROOT))
    elif a.cmd == "feedback":
        import feedback

        print(feedback.export(folder, a.review).relative_to(ROOT))
    elif a.cmd == "canon":
        print(canonical_manifest(folder, a.review).relative_to(ROOT))
    elif a.cmd == "archive":
        print(archive(folder, a.review).relative_to(ROOT))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TimeoutError, OSError, KeyError, IndexError) as exc:
        sys.exit("未执行 · " + str(exc))
