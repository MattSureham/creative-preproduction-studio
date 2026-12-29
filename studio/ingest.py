"""只接收内置工具的原始返回，解码、验尺寸、登记校验值。"""

import hashlib
import json
import sys
from pathlib import Path

from dispatch import directory, locked, now
from PIL import Image
from timing import guard, image_name, iso, utc


def inspect_image(path):
    with Image.open(path) as img:
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise ValueError("不支持的图像编码")
        img.verify()
    with Image.open(path) as img:
        img.load()
        return dict(
            format=img.format,
            width=img.width,
            height=img.height,
            mode=img.mode,
            bytes=path.stat().st_size,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )


def finish(folder, no, source, returned):
    with locked(folder) as run:
        if not 1 <= no <= len(run["attempts"]):
            raise ValueError("请求序号无效")
        entry = run["attempts"][no - 1]
        returned = iso(returned)
        if utc(returned) < utc(entry["called_at"]).replace(microsecond=0) or utc(returned) > utc(
            now()
        ):
            raise ValueError("回执时间超出调用区间")
        info = inspect_image(source)
        if entry["status"] == "success" and entry["sha256"] == info["sha256"]:
            return entry
        if entry["status"] != "unknown":
            raise ValueError("禁止覆盖已处理请求")
        guard(run, now(), "finish", entry["item"])
        if any(x["sha256"] == info["sha256"] for x in run["attempts"]):
            raise ValueError("原图已存在，不可重复登记")
        suffix = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[info["format"]]
        rel = "originals/" + image_name(entry["item"], suffix)
        dest = folder / rel
        if dest.exists() and inspect_image(dest) != info:
            raise ValueError("原图路径冲突")
        if not dest.exists():
            temp = dest.with_suffix(".partial")
            temp.write_bytes(source.read_bytes())
            if inspect_image(temp) != info:
                raise ValueError("写入校验失败")
            temp.replace(dest)
        entry.update(info, status="success", file=rel, returned_at=returned, verified_at=now())
        run["completed"].append(entry["item"])
        run["current"] = next(
            (x["item"] for x in run["attempts"] if x["status"] == "unknown"), "待选下一项"
        )
        guard(run, now(), "wrap")
        return entry


if __name__ == "__main__":
    a = finish(
        directory(sys.argv[1]),
        int(sys.argv[2]),
        Path(sys.argv[3]),
        sys.argv[4] if len(sys.argv) > 4 else now(),
    )
    print(json.dumps({k: v for k, v in a.items() if k != "prompt"}, ensure_ascii=False))
