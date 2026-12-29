"""从本机人工审阅单摘取这版的意见。只生成 JSON，绝不发起修改或重新派图。"""

from pathlib import Path

from catalog import digest, require
from dispatch import ROOT, checksum, read_json, write
from workflow import reviewed_versions


def extract(folder, report):
    data, latest, records, _, _, by_file, images = reviewed_versions(folder, report)
    require("book" in data, "只适用于漫画批次")
    stories = {s["id"]: s for s in data["stories"]}
    shots = {t["id"]: t for s in stories.values() for t in s["shots"]}
    backup = set(data["project"].get("alternates", []))
    current = {t["art"]["item"]: t["id"] for t in shots.values()}

    def image_info(key):
        i = images[key]
        return dict(
            item=key,
            file=i["file"],
            sha256=i["sha256"],
            width=i["width"],
            height=i["height"],
            input="inputs/" + key + ".txt",
            request=i["no"],
            refs=[by_file[path] for path in i["refs"]],
            alternate=key in backup,
            selectedFor=current.get(key),
            observation=i["observed"],
            issue=i["issue"],
        )

    def around(t):
        story = stories[t["story"]]
        n = t["number"] - 1
        sequence = story["shots"]

        def neighbor(index):
            if not 0 <= index < len(sequence):
                return None
            x = sequence[index]
            return dict(id=x["id"], art=x["art"], action=x["action"])

        return dict(
            episode=story["id"],
            title=story["title"],
            page=t["page"],
            cell=t["cell"],
            panel=t["id"],
            action=t["action"],
            match=t["match"],
            selected=t["art"],
            previous=neighbor(n - 1),
            next=neighbor(n + 1),
        )

    out = dict(
        format="studio.feedback.1",
        batch=data["batch"],
        brief=data["brief"],
        context=data["project"]["comic"],
        source=checksum(Path(report)),
        pathsRelativeTo="batches/" + data["batch"] + "/",
        note="仅摘录待审意见和拒绝记录。位置为左上角起算的原始像素，从零开始。拒绝不自动派生改稿。其他版本不套用到本版。",
        pending=[],
        rejected=[],
        otherVersions=[],
    )
    for uid, event in latest.items():
        if uid not in records:
            out["otherVersions"].append(uid)
            continue
        status = event["status"]
        text = event.get("note", "")
        require(isinstance(text, str), "审阅意见字段应为文字")
        if status in (1, 3) or (status == 0 and not text.strip() and "pin" not in event):
            continue
        obj = records[uid]
        kind = uid.split("/")[0]
        key = obj["item"] if kind == "image" else obj["id"]
        title = obj.get("title") or obj.get("name") or obj.get("purpose") or key
        item = dict(uid=uid, kind=kind, id=key, title=title, at=event["at"], note=text)
        if "pin" in event:
            item["pin"] = event["pin"]
        if kind in ("image", "shot"):
            original = key if kind == "image" else obj["art"]["item"]
            if original in images:
                item["original"] = image_info(original)
            shot = key if kind == "shot" else obj["target"]
            if shot in shots:
                item["continuity"] = around(shots[shot])
        if kind == "image":
            item["directlyUsedBy"] = [v["item"] for v in data["images"] if obj["file"] in v["refs"]]
        out["pending" if status == 0 else "rejected"].append(item)
    return out


def export(folder, report, root=ROOT):
    advice = extract(folder, report)
    target = root / "review-data" / folder.name
    target.mkdir(parents=True, exist_ok=True)
    out = target / ("feedback-" + digest(advice)[:16] + ".json")
    if out.exists():
        require(read_json(out) == advice, "已有意见摘录内容有变，未覆盖")
    else:
        write(out, advice)
    return out
