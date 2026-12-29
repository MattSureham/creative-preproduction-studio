"""以本地 Chrome 读取交付版本。写操作只在随机临时目录中的 QA 批次进行。"""

import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))
from catalog import build, index_current
from dispatch import plan_request, read_json, reserve, write
from ingest import finish
from timing import now
from workflow import archive, create, refresh


def open_page(browser, path, width=1440, fragment=""):
    page = browser.new_page(viewport={"width": width, "height": 925}, device_scale_factor=1)
    page.context.set_offline(True)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("requestfailed", lambda r: errors.append("请求失败 " + r.url.split("/")[-1]))
    page.on(
        "request",
        lambda r: errors.append("发现远程请求") if r.url.startswith(("http:", "https:")) else None,
    )
    page.set_default_timeout(8500)
    page.goto(path.resolve().as_uri() + fragment)
    page.wait_for_selector(".folioHead")
    assert page.evaluate("localStorage.length") == 0
    return page, errors


def decoded(p):
    p.evaluate(
        'Promise.all([...document.querySelectorAll("main img,dialog[open] img")].map(i=>{i.loading="eager";return i.decode()}))'
    )
    assert p.evaluate(
        '[...document.querySelectorAll("main img,dialog[open] img")].every(i=>i.naturalWidth>0 && i.naturalHeight>0)'
    )
    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), p.url.rsplit(
        "#", 1
    )[-1]


def goto(p, name, path):
    p.evaluate("(hash)=>{location.hash=hash}", f"#/{name}/{path}")
    p.wait_for_function("hash=>location.hash===hash", arg=f"#/{name}/{path}")
    p.wait_for_function("hash=>document.querySelector('main').dataset.view===hash", arg=path)
    decoded(p)


def inspect_real(browser, entry):
    d = build(ROOT / "batches/001", full=True)
    assert index_current(ROOT / "batches/001", d), (
        "有新回执或改稿，先运行 python3 run.py publish 001"
    )
    page, errors = open_page(browser, entry, fragment="#/001/home")
    decoded(page)
    assert page.locator(".personCard").count() == len(d["cast"])
    assert page.locator(".storyCard").count() == len(d["stories"])
    assert page.locator(".reviewBtn:not(.state0)").count() == 0
    assert page.locator(".progress .count").inner_text().strip().startswith("0 /")
    for badge in page.locator(".frameNo").all():
        key = badge.inner_text().split()[0]
        story_id, shot = key.rsplit("-", 1)
        assert badge.get_attribute("href") == f"#/001/shots/{story_id}/{int(shot)}"
    page.locator(".frameNo").first.click()
    page.wait_for_selector(".shotNum")
    assert page.locator(".shotNum").inner_text() == d["stories"][0]["cover"]
    page.locator(".shotStage [data-do=source]").click()
    page.wait_for_selector("#modal[open] .source[open]")
    page.keyboard.press("Escape")
    for c in d["cast"]:
        goto(page, "001", "cast/" + c["id"])
        pics = [x for x in d["images"] if x["item"].startswith(c["id"] + "-")]
        assert page.locator(".looks article").count() == len(pics)
        if len(pics) > 2:
            page.locator('[data-slot="1"]').select_option(pics[-1]["item"])
            assert page.locator(".comparePic").last.get_attribute("data-val") == pics[-1]["item"]
            page.locator("[data-do=pick]").nth(2).click()
            assert page.locator(".comparePic").first.get_attribute("data-val") == pics[1]["item"]
    goto(page, "001", "story")
    assert page.locator(".matrix>div").count() == 4
    total = 0
    tracks = set()
    for s in d["stories"]:
        sid = s["id"]
        goto(page, "001", "story/" + sid)
        assert page.locator(".filmHero h1").inner_text() == s["title"]
        assert page.locator(".boards .picture").count() == len(
            [x for x in s["shots"] if any(i["item"] == x["id"] for i in d["images"])]
        )
        if s.get("pair"):
            pair = [f"{sid}-{n:02d}" for n in s["pair"]["shots"]]
            if all(any(i["item"] == k for i in d["images"]) for k in pair):
                page.locator(".framePair summary").click()
                decoded(page)
                assert s["pair"]["note"] in page.locator(".framePair").inner_text()
                for n, key in enumerate(pair):
                    show = d["project"].get("display", {}).get(key, key)
                    assert (
                        page.locator(".framePair .picture").nth(n).get_attribute("data-val") == show
                    )
                select = page.locator('.framePair [data-frame-slot="1"]')
                select.select_option(pair[0])
                assert page.locator(".framePair .picture").last.get_attribute("data-val") == pair[0]
                assert page.locator(".framePair[open]").count() == 1
                page.locator(".framePair .picture").first.click()
                page.wait_for_selector("#modal[open]")
                page.keyboard.press("Escape")
        goto(page, "001", "script/" + sid)
        assert page.locator(".scripts article").count() == len(s["shots"])
        for t in s["shots"]:
            goto(page, "001", "shots/" + sid + "/" + str(t["number"]))
            assert page.locator(".shotNum").inner_text() == t["id"]
            assert len(page.locator(".shotSheet dd").all_text_contents()) == 7
            assert page.locator(".track .current").inner_text().strip() == f"{t['number']:02d}"
            assert page.locator(".shotSheet .mono").inner_text().startswith(str(t["sec"]) + " 秒")
            real = [i for i in d["images"] if i["target"] == t["id"]]
            if real:
                expected = d["project"].get("display", {}).get(t["id"], t["id"])
                assert page.locator(".shotStage .picture").get_attribute("data-val") == expected
                tracks.add(t["id"])
                if len(real) > 1:
                    assert page.locator(".variants .picture").count() == len(real)
                    assert page.locator(".variants .picture").evaluate_all(
                        "els=>els.map(el=>el.dataset.val)"
                    ) == [i["item"] for i in real]
            else:
                assert page.locator(".scriptOnly").count() == 1
            if t.get("study") and any(i["item"] == t["study"]["item"] for i in d["images"]):
                assert (
                    page.locator(".studyLink button").get_attribute("data-val")
                    == t["study"]["item"]
                )
                assert t["study"]["purpose"] in page.locator(".studyLink").inner_text()
                page.locator(".studyLink button").click()
                page.wait_for_selector("#modal[open]")
                assert t["study"]["item"] in page.locator("#modal .figCap").inner_text()
                page.keyboard.press("Escape")
            total += 1
        page.keyboard.press("ArrowLeft")
        page.wait_for_function(
            "n=>document.querySelector('.shotNum').innerText===n",
            arg=s["shots"][-2]["id"],
        )
        page.keyboard.press("ArrowRight")
        page.wait_for_function(
            "n=>document.querySelector('.shotNum').innerText===n",
            arg=s["shots"][-1]["id"],
        )
    goto(page, "001", "proof")
    links = page.locator('main a[href]:not([href^="#"])').evaluate_all(
        "els=>els.map(e=>e.getAttribute('href'))"
    )
    checked = 0
    by_file = {i["file"]: i["item"] for i in d["images"]}
    for i in d["images"]:
        page.locator(f'.ledger [data-do="source"][data-val="{i["item"]}"]').click()
        page.wait_for_selector("#modal[open] .source[open]")
        decoded(page)
        assert page.locator("#modal .canvas img").evaluate(
            "(i)=>[i.naturalWidth,i.naturalHeight]"
        ) == [i["width"], i["height"]]
        assert page.locator("#modal .source pre").first.inner_text() == i["sha256"]
        assert page.locator("#modal .source pre").last.text_content() == i["prompt"]
        assert page.locator("#modal .source button[data-do=zoom]").evaluate_all(
            "els=>els.map(el=>el.dataset.val)"
        ) == [by_file[ref] for ref in i["refs"]]
        owner, n = i["target"].rsplit("-", 1)
        address = (
            f"cast/{owner}"
            if any(c["id"] == owner for c in d["cast"])
            else f"shots/{owner}/{int(n)}"
        )
        assert page.locator("#modal .source .links a").get_attribute("href") == "#/001/" + address
        assert page.locator("#modal .reviewBtn").get_attribute("class").endswith("state0")
        links += page.locator('#modal a[href]:not([href^="#"])').evaluate_all(
            "els=>els.map(e=>e.getAttribute('href'))"
        )
        if i is d["images"][0]:
            page.locator("#modal button[data-do=size]").click()
            assert page.locator(".canvas.full").count() == 1
            page.keyboard.press("ArrowRight")
            assert (
                page.locator("#modal .canvas img").get_attribute("src").split("/")[-1]
                != i["file"].split("/")[-1]
            )
        page.keyboard.press("Escape")
        page.wait_for_selector("#modal[open]", state="detached")
        checked += 1
    assert all((entry.parent / f).resolve().is_file() for f in links)
    goto(page, "001", "shelf")
    count = len(d["images"]) + len(d["cast"]) + len(d["stories"]) + total
    assert page.locator(".shelf article").count() == count
    page.locator("#filter-kind").select_option("shot")
    assert page.locator(".shelf article").count() == total
    page.locator("#filter-scope").select_option(d["stories"][0]["id"])
    assert page.locator(".shelf article").count() == len(d["stories"][0]["shots"])
    page.locator('[data-do=status][data-val="1"]').click()
    assert page.locator(".shelf .empty").count() == 1
    assert page.evaluate("localStorage.length") == 0
    for width in [390, 768, 1280]:
        page.set_viewport_size({"width": width, "height": 850})
        for view in [
            "home",
            "cast/C02",
            "story",
            "story/C",
            "script/B",
            "shots/A/1",
            "shots/B/18",
            "shots/C/10",
            "proof",
            "shelf",
        ]:
            goto(page, "001", view)
    assert not errors, errors
    page.close()
    print(
        f"{entry.name} · {total} 镜，{len(tracks)} 有图镜，{checked} 原图，{len(links)} 处文件引用，{count} 项全待审。无持久化写入。",
        flush=True,
    )


def fixture(root, images=True):
    # 每轮全新的物理目录、委托散列、测试 ID、审阅存储和浏览器上下文。
    for f in ["index.html"]:
        shutil.copy2(ROOT / f, root / f)
    shutil.copytree(ROOT / "web", root / "web")
    brief = root / "fixture.md"
    brief.write_text("测试专用，不参与创作。")
    create("QA", brief, root)
    f = root / "batches/QA"
    meta = read_json(f / "project.json")
    meta.update(name="隔离审阅演练", scope=dict(cast=["T01"], stories=["Z"], worlds=["测试"]))
    if images:
        meta["display"] = {"Z-01": "Z-01_r2"}
    write(f / "project.json", meta)
    person = dict(
        id="T01",
        version=1,
        name="试验甲",
        age=40,
        role="测试",
        quote="引号测试",
        logline="测试人物独立性",
        bio="仅测试",
        want="甲",
        blind="乙",
        cost="丙",
        performance="丁",
        anchors=["甲"],
        variables=["乙"],
        ref="T01-01",
        costumeRef="T01-01",
        accent="#254567",
    )
    write(f / "cast/T01.json", person)
    s = dict(
        id="Z",
        version=1,
        title="独立样例",
        pitch="测试意见",
        genre="测试",
        tag="测试",
        difference="测试",
        cast=["T01"],
        cover="Z-01",
        highlight="Z-01",
        accent="#24506a",
        rules=["规则"],
        beats=[["起", "一"], ["承", "二"], ["转", "三"], ["合", "四"]],
        scenes=["测试"],
        money="测试",
        silent="测试",
        continuity=["测试"],
        blocks=[["测试段", 1, 2], ["留空", 3, 3]],
        frames=[1],
        fps=24,
        seconds=9,
    )
    write(f / "stories/Z.json", s)
    (f / "stories/Z.shots").write_text(
        "镜号|秒|景别|机位与运动|主体与空间|动作与表演|对白与声音|光线|衔接|连续性\n"
        + "".join(f"Z-0{k}|3|近景|固定|左|测试{k}|无|亮|切|左\n" for k in range(1, 4))
    )
    if not images:
        refresh(f, root)
        return f
    notes = {}
    for key, ref, raw in [
        ("T01-01", [], "C01-01"),
        ("Z-01", ["T01-01"], "A-01"),
        ("Z-01_r2", ["Z-01"], "A-14"),
    ]:
        (f / "inputs" / f"{key}.txt").write_text("测试文件引用，不执行生图 " + key)
        plan_request(f, key, ref)
        entry = reserve("QA", key, root=root)
        finish(f, entry["no"], ROOT / "batches/001/originals" / f"{raw}-v01.png", now())
        notes[key] = ["样例版本 " + key, "复用已有真图作字节样本", "只供测试"]
    write(f / "notes.json", notes)
    refresh(f, root)
    return f


def exercise(browser, root):
    fallback = root / "text-only"
    fallback.mkdir()
    fixture(fallback, images=False)
    page, errors = open_page(browser, fallback / "index.html", width=390)
    assert not page.locator("img").count()
    goto(page, "QA", "cast/T01")
    assert "暂无实图" in page.locator("main").inner_text()
    goto(page, "QA", "story/Z")
    assert "暂无关键帧" in page.locator("main").inner_text()
    goto(page, "QA", "shots/Z/1")
    assert page.locator(".scriptOnly").count() == 1
    goto(page, "QA", "shelf")
    assert page.locator(".shelf article").count() == 5
    assert not errors, errors
    page.close()
    print("QA · 仅文字时可读人物、故事和逐镜脚本，未加载任何图片。", flush=True)

    f = fixture(root)
    entry = root / "index.html"
    p, errors = open_page(browser, entry)
    decoded(p)

    def choose(key, state, text="", test_block=False):
        p.locator(f'main button[data-val="{key}"][data-do=review]').first.click()
        decide(state, text, test_block)

    def decide(state, text="", test_block=False):
        p.locator(f"#review fieldset label.state{state}").click()
        p.locator("#note").fill(text)
        if state == 3:
            if test_block:
                p.locator("#saveReview").click()
                assert p.locator("#review[open]").count() == 1
            p.locator("#confirmArchive").check()
        p.locator("#saveReview").click()
        p.wait_for_selector("#review[open]", state="detached")

    def review_data():
        return p.evaluate("JSON.parse(localStorage.getItem(localStorage.key(0))||'[]')")

    def download(file):
        with p.expect_download() as d:
            p.locator('main [data-do="export"]').click()
        d.value.save_as(file)

    note = "仅保留角色 <b>带引号的“意见”</b>"
    choose("cast/T01", 1, note)
    assert p.locator('main [data-val="story/Z"].state0').count() == 1
    p.reload()
    p.wait_for_selector(".personCard .state1")
    p.locator('main [data-val="cast/T01"]').click()
    assert p.locator("#note").input_value() == note
    p.locator("#review [data-do=dismiss]").click()
    choose("story/Z", 2, "只退回剧情")
    goto(p, "QA", "shots/Z/1")
    assert p.locator(".variants .picture").count() == 2
    assert p.locator(".shotStage .picture").get_attribute("data-val") == "Z-01_r2"
    assert p.locator(".shotSheet .reviewBtn.state0").count() == 1
    p.locator("[data-do=jumpBlock]").click()
    decide(1, "这两镜可以保留")
    assert len(review_data()) == 4
    goto(p, "QA", "script/Z")
    assert p.locator(".scripts .state1").count() == 2
    p.locator("[data-do=block]").last.click()
    assert p.locator("#nSel").inner_text() == "1"
    p.locator("[data-do=bundle]").click()
    decide(2, "测试改稿")
    choose("shot/Z-03", 0, "回待审")
    assert p.locator("#row-Z-03 .reviewBtn.state0").count() == 1
    choose("shot/Z-01", 3, "只归档第一镜", True)
    assert p.locator("#row-Z-02 .reviewBtn.state1").count() == 1
    goto(p, "QA", "shots/Z/1")
    p.locator(".shotStage .picture").click()
    assert p.locator("#modal .state0").count() == 1
    p.locator("#modal .reviewBtn").click()
    decide(2, "仅退回修订图")
    assert p.locator("#modal .state2").count() == 1
    p.keyboard.press("Escape")
    goto(p, "QA", "shelf")
    assert p.locator(".comment b").count() == 0
    assert note in p.locator(".shelf").inner_text()
    assert p.locator('main button[data-val="image/Z-01"].state0').count() == 1
    assert p.locator('main button[data-val="image/Z-01_r2"].state2').count() == 1
    assert p.locator('main button[data-val="cast/T01"].state1').count() == 1
    assert p.locator('main button[data-val="story/Z"].state2').count() == 1
    p.locator('[data-do=status][data-val="3"]').click()
    assert p.locator(".shelf article").count() == 1
    assert "Z-01" in p.locator(".shelf").inner_text()
    out = root / "review-test.json"
    download(out)
    assert len(read_json(out)["events"]) == 8
    package = archive(f, out, root)
    with zipfile.ZipFile(package) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert len(manifest["archived"]) == 1 and manifest["archived"][0]["content"]["id"] == "Z-01"
        assert {s.split("@")[0] for s in manifest["archived"][0]["related"]} == {
            "story/Z",
            "image/Z-01",
            "image/Z-01_r2",
        }
        assert set(manifest["references"]) == {"T01-01", "Z-01", "Z-01_r2"}
    assert not errors, errors
    p.close()
    p, errors = open_page(browser, entry)
    goto(p, "QA", "shelf")
    p.on("dialog", lambda d: d.accept())
    p.locator("#restore").set_input_files(out)
    p.wait_for_selector('button[data-val="shot/Z-01"].state3')
    assert len(review_data()) == 8
    p.locator("#restore").set_input_files(out)
    p.wait_for_function("document.querySelector('#flash').textContent==='没有新的记录'")
    assert len(review_data()) == 8
    choose("shot/Z-01", 0, "取消归档后仍可查看历史")
    assert len(review_data()) == 9
    p.reload()
    p.wait_for_selector('button[data-val="shot/Z-01"].state0')
    p.locator('main button[data-val="shot/Z-01"]').click()
    assert "历史记录 · 3" in p.locator("#review").inner_text()
    p.locator("#review [data-do=dismiss]").click()
    choose("cast/T01", 3, "单独归档这个角色", True)
    actor_sheet = root / "review-actor.json"
    download(actor_sheet)
    with zipfile.ZipFile(archive(f, actor_sheet, root)) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert [i["content"]["id"] for i in manifest["archived"]] == ["T01"]
        assert set(manifest["references"]) == {"T01-01"}
        assert {i.split("@")[0] for i in manifest["archived"][0]["related"]} == {
            "image/T01-01",
            "story/Z",
        }
    # 用隔离副本模拟改稿与批次切换。相同 ID 不能把上一版的意见套到新稿。
    meta = read_json(f / "cast/T01.json")
    updated = dict(meta, version=2, logline="仅用于测试的第二版")
    write(f / "cast/T01.json", updated)
    refresh(f, root)
    other = root / "batches/QA-alt"
    create(other.name, root / "fixture.md", root)
    other_project = read_json(other / "project.json")
    other_project["scope"]["cast"] = ["T01"]
    write(other / "project.json", other_project)
    write(other / "cast/T01.json", meta)
    refresh(other, root)
    p.reload()
    p.wait_for_selector('button[data-val="cast/T01"].state0')
    assert "仅用于测试的第二版" in p.locator(".shelf").inner_text()
    assert "单独归档这个角色" in p.locator("main details").text_content()
    assert p.locator('main button[data-val="story/Z"].state2').count() == 1
    p.locator("#batch").select_option(other.name)
    p.wait_for_function("location.hash === '#/QA-alt/home'")
    p.wait_for_selector('.personCard button[data-val="cast/T01"].state0')
    p.locator("#restore").set_input_files(actor_sheet)
    p.wait_for_function("document.querySelector('#flash').textContent.includes('批次或委托不匹配')")
    assert p.evaluate("localStorage.length") == 1
    write(f / "cast/T01.json", meta)
    refresh(f, root)
    p.reload()
    p.locator("#batch").select_option("QA")
    p.wait_for_selector('.personCard button[data-val="cast/T01"].state3')
    assert len(review_data()) == 10
    assert not errors, errors
    p.close()
    print(
        "QA · 独立保留、退回、双版筛选、跨镜选择、显式归档及解档、刷新、导入去重、"
        "单镜与单人 ZIP 归档、改稿回溯与批次隔离均通过。",
        flush=True,
    )


def main():
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as tmp:
        b = pw.chromium.launch(channel="chrome", headless=True)
        print("Chrome " + b.version, flush=True)
        try:
            if "--only-real" not in sys.argv:
                exercise(b, Path(tmp))
            if "--only-qa" not in sys.argv:
                inspect_real(b, ROOT / "index.html")
                snap = ROOT / "snapshots/001-review.html"
                if snap.exists():
                    inspect_real(b, snap)
        finally:
            b.close()


if __name__ == "__main__":
    main()
