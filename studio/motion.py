"""将按表演拆分的动作段对齐 24 fps 静帧时间线。帧号从零起，区间左闭右开。"""

from catalog import require


def compile_pose(panel, episode, previous):
    """补齐帧区间与机位。动作数据进入画格版本，避免错用旧的分镜意见。"""
    motion = panel["motion"]
    fps = episode["fps"]
    label = panel["id"]
    require(fps == 24 and not panel["dialogue"], label + " 无声分镜不应有台词，须为 24 fps")
    require(
        all(motion[k].strip() for k in ("gaze", "vector", "state", "bridge")) and motion["beats"],
        label + " 缺视线、方向、物态、补姿或动作段",
    )
    start = pos = panel["start"] * fps
    for beat in motion["beats"]:
        frames, camera = beat["frames"], beat["camera"]
        require(
            type(frames) is int
            and frames > 0
            and episode["cameras"].get(camera, "").strip()
            and all(beat[k].strip() for k in ("stage", "action", "sound")),
            label + " 动作段需写明帧数、机位、动作、声音",
        )
        cut = "起镜" if not previous else "接拍" if camera == previous else "切入"
        beat.update(
            startFrame=pos, endFrameExclusive=pos + frames, lens=episode["cameras"][camera], cut=cut
        )
        pos += frames
        previous = camera
    require(pos - start == panel["sec"] * fps, label + " 动作段与格长不符")
    require(
        type(motion["offset"]) is int and 0 <= motion["offset"] < pos - start,
        label + " 关键姿势越界",
    )
    motion["keyFrame"] = start + motion["offset"]
    return previous


def check_silent(episode, panels):
    """试读可单独改一段停顿，四幅原图和主分镜的帧号不动。"""
    require(not any(t["dialogue"] for t in panels), "无声漫画不得叠加台词或拟声")
    if any("motion" in t for t in panels):
        require(all("motion" in t for t in panels), "同一篇的动作分解需齐全")
    alt = episode.get("pauseTest")
    if not alt:
        return
    require(
        type(alt["panel"]) is int
        and 1 <= alt["panel"] <= len(panels)
        and type(alt["beat"]) is int
        and alt["beat"] >= 1,
        "试读停顿指向不存在的格或段",
    )
    panel = panels[alt["panel"] - 1]
    beats = panel["motion"]["beats"]
    require(alt["beat"] <= len(beats), "无对应的停顿")
    beat = beats[alt["beat"] - 1]
    require(
        beat["stage"] == "停顿"
        and type(alt["alternate"]) is int
        and alt["alternate"] > 0
        and alt["alternate"] != beat["frames"],
        "试读只可改变停顿，须使用不同的正帧数",
    )
    alt.update(base=beat["frames"], delta=alt["alternate"] - beat["frames"])
