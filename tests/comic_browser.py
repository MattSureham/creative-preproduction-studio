"""离线核对真实漫画。所有模拟审阅仅限独立临时 QA 批次和空白浏览器配置。"""

import base64
import csv
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from browser_checks import ROOT, decoded, goto
from catalog import build, index_current
from comics import new_context
from dispatch import plan_request, read_json, reserve, write
from ingest import finish
from playwright.sync_api import sync_playwright
from timing import now
from workflow import archive, canonical_manifest, close, create, verify_seal


def start(browser, uri, width=1366):
    p = browser.new_page(
        viewport=dict(width=width, height=925), device_scale_factor=1, accept_downloads=True
    )
    p.context.set_offline(True)
    errors = []
    p.on("pageerror", lambda exc: errors.append(str(exc)))
    p.on("requestfailed", lambda req: errors.append("失败 " + req.url.split("/")[-1]))
    p.on(
        "request",
        lambda req: errors.append("远端请求") if req.url.startswith(("http:", "https:")) else None,
    )
    p.set_default_timeout(11000)
    p.goto(uri)
    assert p.evaluate("localStorage.length") == 0
    return p, errors


def fixture(root):
    shutil.copy2(ROOT / "index.html", root / "index.html")
    shutil.copytree(ROOT / "web", root / "web")
    brief = root / "test.md"
    brief.write_text("隔离 QA。复用真实样本验证离线逻辑，无真实生成、审阅或交付。")
    ctx = new_context("TEST", "local", "test-style", "test-size")
    create("QACOMIC", brief, root, context=ctx)
    d = root / "batches/QACOMIC"
    p = read_json(d / "project.json")
    p["scope"].update(cast=["A1"], stories=["B1"], sets=["T1"], props=["T2"])
    p["display"] = {"B1-01": "B1-01_r2"}
    p["alternates"] = ["B1-01"]
    write(d / "project.json", p)
    b = read_json(d / "book.json")
    b["style"]["principles"] = ["隔离的风格原则"]
    b["production"]["fps"] = 30
    b.update(
        facts=[dict(id="F1", title="试验", text="没有自动确认")],
        sets=[dict(id="T1", name="室内", description="测试场景")],
        props=[dict(id="T2", name="白纸", description="测试道具")],
        series=[dict(id="A", name="试验", description="隔离")],
        stories=[
            dict(id="S1", series="A", cast=["A1"], title="图层测试", logline="试读", ending="完")
        ],
    )
    write(d / "book.json", b)
    c = dict(
        version=1,
        id="A1",
        name="测试甲",
        ref="A1-01",
        accent="#135355",
        anchors=["试"],
        variables=["验"],
    )
    c.update(
        {
            field: "测试"
            for field in "habit engine scale role logline voice category quote want blind bio cost performance".split()
        }
    )
    write(d / "cast/A1.json", c)
    pages = []
    for n in range(1, 5):
        t = dict(
            id=f"B1-{n:02}",
            set="T1",
            props=["T2"],
            cast=["A1"],
            sec=4,
            dialogue=[dict(kind="独白", speaker="A1", text="仅限测试")],
        )
        t.update(
            {
                field: "测试"
                for field in "purpose composition scale angle move action expression emotion sound match entry exit".split()
            }
        )
        pages.append(t)
    write(
        d / "stories/B1.json",
        dict(
            version=1,
            id="B1",
            series="A",
            sourceStory="S1",
            title="图层测试",
            settings=["T1"],
            props=["T2"],
            cast=["A1"],
            highlight="B1-01",
            assumption="仅测试",
            direction="试验",
            seconds=16,
            quality="样本复用",
            panels=pages,
        ),
    )
    # 只在即将销毁的独立目录复用字节测试离线导入与版本引用。
    samples = ["M01-01", "V01-01", "E01-01", "E01-02", "E01-03", "E01-04", "N02-01"]
    ids = ["A1-01", "T2-01", "B1-01", "B1-02", "B1-03", "B1-04", "B1-01_r2"]
    for n, item in enumerate(ids):
        (d / "inputs" / (item + ".txt")).write_text("QA only. No generation.")
        refs = [] if n < 2 else ["A1-01", "T2-01"]
        if item == "B1-03":
            refs = ["B1-02", "T2-01"]
        if n == 6:
            refs.append("B1-01")
        plan_request(d, item, refs)
        receipt = reserve("QACOMIC", item, root=root)
        finish(d, receipt["no"], ROOT / ("batches/002/originals/" + samples[n] + "-v01.png"), now())
    write(d / "notes.json", {i: ["样本", "观察", "测试"] for i in ids})
    close(d, "COMPLETE", "隔离测试已结束", root)
    return d


def check_boards(browser, root, folder):
    from handoff import handoff

    for media in (False, True):
        path = handoff(folder, "B1", media, root)
        assert path == handoff(folder, "B1", media, root)
        target = path.with_suffix("") if not media else root / "offline"
        with zipfile.ZipFile(path) as z:
            z.extractall(target)
        page, errors = start(browser, (target / "index.html").as_uri())
        decoded(page)
        assert page.locator("article").count() == 4
        assert page.locator("article").first.get_attribute("data-image") == "B1-01_r2"
        page.locator("nav a").last.click()
        assert page.url.endswith("#B1-04")
        assert "至 479 帧" in page.locator("article:target").inner_text()
        page.locator("article:target summary").click()
        assert "QA only" in page.locator("article:target details").inner_text()
        for href in page.locator("a").evaluate_all("a=>a.map(x=>x.getAttribute('href'))"):
            assert href.startswith("#") or (target / href).is_file(), href
        for w in (1280, 390, 320):
            page.set_viewport_size(dict(width=w, height=845))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors, errors
        page.context.close()
    print("QA · 图文分镜的原地包和带图包均可离线查看、跳格及追溯", flush=True)


def check_workbooks(browser, root, folder):
    from workbooks import export

    index = export(folder, root)
    assert index == export(folder, root)
    dest = index.parent
    assert not list(dest.rglob("*.png"))
    shots = dest / "shots.csv"
    with shots.open(encoding="utf-8-sig", newline="") as file:
        table = list(csv.DictReader(file))
    assert len(table) == 4 and {r["单集号"] for r in table} == {"B1"}
    assert table[0]["首帧"] == "0" and table[-1]["止帧（不含）"] == "480"
    assert table[0]["排版原图"].endswith("B1-01-v02.png")
    p, errors = start(browser, index.as_uri(), 390)
    decoded(p)
    assert p.locator(".card").count() == 2
    assert p.locator(".card img").last.get_attribute("src").endswith("B1-01-v02.png")
    p.locator(".card").last.click()
    decoded(p)
    assert p.locator("article").first.get_attribute("data-image") == "B1-01_r2"
    assert p.locator("img").first.get_attribute("src").startswith("../../../../batches/")
    p.locator('header a[href="../A1/index.html"]').click()
    assert p.locator("h1").inner_text() == "测试甲"
    p.evaluate("Promise.all([...document.images].map(i=>i.decode()))")
    p.locator('header a[href="../index.html"]').click()
    assert p.url == index.as_uri()
    assert p.evaluate("!localStorage.length")
    assert not errors, errors
    p.context.close()
    shots.write_text("QA 已有修改")
    try:
        export(folder, root)
        raise AssertionError("不应覆盖已有文件")
    except ValueError as exc:
        assert "已保留" in str(exc)
    assert shots.read_text() == "QA 已有修改"
    print("QA · 整卷手册可交叉查阅、按版本汇总并保留已有改动", flush=True)


def check_pins(browser, root, d):
    """坐标绑定到审阅时的单一原件。缩放、修订、历史、导入都不能把点挪到别的图上。"""
    from workflow import reviewed_versions

    uri = (root / "index.html").as_uri() + "#/QACOMIC/"
    data = build(d)
    by = {x["item"]: x for x in data["images"]}
    p, errors = start(browser, uri + "story/B1", 1240)
    p.locator('main [data-do=review][data-val="shot/B1-01"]').click()
    dialog = p.locator("#review[open]")
    pad = dialog.locator(".pinPad")
    pic = by["B1-01_r2"]
    assert pad.locator("img").get_attribute("src").endswith(pic["file"])
    decoded(p)
    pad.click()
    pad.press("ArrowUp")
    pad.press("Shift+ArrowRight")
    assert dialog.locator("i").is_visible()
    position = dialog.locator("#pinCoords").inner_text()
    assert position.startswith("X ")
    dialog.locator("#note").fill("检查带子")
    dialog.locator("#saveReview").click()
    dialog.wait_for(state="detached")
    goto(p, "QACOMIC", "shots/B1/1")
    assert p.locator(".ccScript .comment").count() == 1
    p.locator(".comment [data-do=review]").click()
    assert position == dialog.locator("#pinCoords").inner_text()
    p.keyboard.press("Escape")
    goto(p, "QACOMIC", "shelf")
    p.locator("#filter-record").select_option("pin")
    assert p.locator("main .shelf article").count() == 1
    assert "已定位" in p.locator("main .shelf").inner_text()
    p.locator("#filter-record").select_option("")
    p.locator('main [data-val="image/B1-01"]').click()
    assert pad.locator("img").get_attribute("src").endswith(by["B1-01"]["file"])
    pad.press("Enter")
    pad.press("Shift+ArrowLeft")
    pad.press("Shift+ArrowDown")
    dialog.locator("#saveReview").click()
    dialog.wait_for(state="detached")
    with p.expect_download() as info:
        p.locator("main [data-do=export]").click()
    report = root / "points.json"
    info.value.save_as(report)
    doc = read_json(report)
    assert len(doc["events"]) == 2
    point, old = [e["pin"] for e in doc["events"]]
    assert point["item"] == "B1-01_r2" and point["sha256"] == pic["sha256"]
    assert abs(point["x"] - pic["width"] / 2 - 10) <= 3
    assert abs(point["y"] - pic["height"] / 2 + 1) <= 3
    assert old["item"] == "B1-01" and old["sha256"] == by["B1-01"]["sha256"]
    reviewed_versions(d, report)
    from feedback import export

    excerpt = export(d, report, root)
    assert export(d, report, root) == excerpt
    panel, previous = read_json(excerpt)["pending"]
    assert panel["pin"] == point and panel["original"]["item"] == "B1-01_r2"
    assert panel["original"]["selectedFor"] == "B1-01"
    assert panel["continuity"]["previous"] is None and panel["continuity"]["next"]["id"] == "B1-02"
    assert previous["pin"] == old and previous["original"]["alternate"]
    assert previous["original"]["selectedFor"] is None
    assert previous["continuity"]["selected"]["item"] == "B1-01_r2"
    assert "B1-01_r2" in previous["directlyUsedBy"]
    excerpt.write_text("QA · 不得覆盖")
    try:
        export(d, report, root)
        raise AssertionError("意见文件发生覆盖")
    except ValueError:
        assert excerpt.read_text() == "QA · 不得覆盖"
    assert not errors, errors
    p.context.close()
    p, errors = start(browser, uri + "shelf", 320)
    p.on("dialog", lambda msg: msg.accept())
    wrong = root / "point-other-version.json"
    doc["events"][0]["pin"] = old
    write(wrong, doc)
    try:
        reviewed_versions(d, wrong)
        raise AssertionError("不可借用旧版坐标")
    except ValueError as exc:
        assert "画面定位" in str(exc)
    p.locator("#restore").set_input_files(str(wrong))
    p.wait_for_function("document.getElementById('flash').textContent.includes('画面定位')")
    assert p.evaluate("localStorage.length") == 0
    p.locator("#restore").set_input_files(str(report))
    p.wait_for_function("document.getElementById('flash').textContent.includes('已合并')")
    p.reload()
    p.locator("#filter-record").select_option("pin")
    assert p.locator("main .shelf article").count() == 2
    p.locator('main [data-val="shot/B1-01"]').click()
    dialog = p.locator("#review[open]")
    assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
    assert position == dialog.locator("#pinCoords").inner_text()
    dialog.locator(".pinClear").click()
    assert not dialog.locator(".pinPad i").is_visible()
    dialog.locator("#saveReview").click()
    dialog.wait_for(state="detached")
    assert p.locator("main .shelf article").count() == 1
    assert p.locator('main [data-val="image/B1-01"]').count() == 1
    events = p.evaluate("JSON.parse(localStorage.getItem(localStorage.key(0)))")
    assert events[0]["pin"] == point and events[1]["pin"] == old and "pin" not in events[2]
    assert not errors, errors
    p.context.close()
    verify_seal(d)
    print("QA · 画格定位、原图另版、跨尺寸恢复、错版拦截与撤回通过", flush=True)


def check_shared_review(browser, root):
    """两个标签页独立修改、同项修改、导出和重载都不能抹掉另一方的意见。"""
    uri = (root / "index.html").as_uri() + "#/QACOMIC/story/B1"
    ctx = browser.new_context(accept_downloads=True)
    ctx.set_offline(True)
    a = ctx.new_page()
    errors = []
    a.set_default_timeout(6500)
    a.on("pageerror", lambda e: errors.append(str(e)))
    a.goto(uri)
    b = ctx.new_page()
    b.on("pageerror", lambda e: errors.append(str(e)))
    b.set_default_timeout(6500)
    b.goto(uri)

    def draft(tab, key, msg):
        tab.locator(f'main .ccCell [data-do=review][data-val="shot/{key}"]').click()
        tab.locator("#review[open] #note").fill(msg)

    def submit(tab):
        tab.locator("#review[open] #saveReview").click()
        tab.wait_for_selector("#review[open]", state="detached")

    def events(tab):
        return tab.evaluate("JSON.parse(localStorage.getItem(localStorage.key(0)))")

    draft(a, "B1-01", "甲改一")
    draft(b, "B1-02", "乙改二")
    submit(a)
    assert [e["note"] for e in events(b)] == ["甲改一"]
    assert b.locator("#note").input_value() == "乙改二"
    submit(b)
    assert [e["note"] for e in events(a)] == ["甲改一", "乙改二"], events(a)
    # 同格已有人先提交，保留未提交文本，由人决定是否再追加。
    draft(a, "B1-03", "甲改三")
    draft(b, "B1-03", "乙改三")
    submit(a)
    seen = []

    def alert(dialog):
        seen.append(dialog.message)
        if len(seen) == 1:
            dialog.dismiss()
        else:
            dialog.accept()

    b.on("dialog", alert)
    b.locator("#saveReview").click()
    assert seen and "其他标签页" in seen[0]
    assert b.locator("#review[open] #note").input_value() == "乙改三"
    assert len(events(a)) == 3
    submit(b)
    expected = ["甲改一", "乙改二", "甲改三", "乙改三"]
    assert [e["note"] for e in events(a)] == expected
    with a.expect_download() as info:
        a.locator("footer [data-do=export]").click()
    copy = root / "tabs.json"
    info.value.save_as(copy)
    assert [e["note"] for e in read_json(copy)["events"]] == expected
    a.reload()
    draft(a, "B1-03", "不提交")
    assert "甲改三" in a.locator("#review").text_content()
    assert "乙改三" in a.locator("#review").text_content()
    a.keyboard.press("Escape")
    # 暂占同一写锁，让两次保存都排在锁后，模拟同时提交不同画格。
    draft(a, "B1-01", "甲并发")
    draft(b, "B1-02", "乙并发")
    a.evaluate("""() => new Promise(taken => {
        navigator.locks.request(localStorage.key(0), () => new Promise(release => {
            window.releaseTestLock = release;
            taken(true);
        }));
    })""")
    try:
        a.locator("#saveReview").click()
        b.locator("#saveReview").click()
        assert a.locator("#review[open]").count() == b.locator("#review[open]").count() == 1
    finally:
        a.evaluate("window.releaseTestLock()")
    for tab in (a, b):
        tab.wait_for_selector("#review[open]", state="detached")
    assert sorted(e["note"] for e in events(a)) == sorted(expected + ["甲并发", "乙并发"])
    assert not errors, errors
    a.context.close()
    print("QA · 两个标签的独立意见、同格冲突确认、历史和导出通过", flush=True)


def exercise(browser, root):
    d = fixture(root)
    check_shared_review(browser, root)
    check_pins(browser, root, d)
    check_boards(browser, root, d)
    check_workbooks(browser, root, d)
    uri = (root / "index.html").as_uri() + "#/QACOMIC/"
    p, errors = start(browser, uri + "home", 390)

    def visit(page):
        goto(p, "QACOMIC", page)

    def mark(key, status, word, canon=False):
        p.locator(f'main [data-do=review][data-val="{key}"]').first.click()
        r = p.locator("#review[open]")
        r.locator(f"fieldset label.state{status}").click()
        assert r.locator("#canon").is_visible() == (
            status == 1 and key.split("/")[0] in ("fact", "image")
        )
        if canon:
            r.locator("#canon").check()
        if status == 3:
            r.locator("#saveReview").click()
            assert r.is_visible()
            r.locator("#confirmArchive").check()
        r.locator("#note").fill(word)
        r.locator("#saveReview").click()
        p.wait_for_selector("#review[open]", state="detached")

    def expect(key, state):
        assert p.locator(f'main .state{state}[data-val="{key}"]').count() > 0, key

    p.wait_for_selector(".sillCover")
    visit("story/B1")
    assert p.locator(".ccCell [data-do=zoom]").first.get_attribute("data-val") == "B1-01_r2"
    mark("story/B1", 2, "退回故事")
    mark("shot/B1-01", 0, "修改第一格　<script>doNotRun()</script>")
    mark("page/B1-P01", 3, "保留整页")
    expect("shot/B1-02", 0)
    visit("cast/A1")
    expect("cast/A1", 0)
    expect("image/A1-01", 0)
    p.locator(".bioCover").click()
    usage = p.locator("#modal[open] .ccUsage")
    usage.locator("summary").first.click()
    assert usage.locator("button").evaluate_all("nodes=>nodes.map(x=>x.dataset.val)") == [
        "B1-01",
        "B1-02",
        "B1-04",
        "B1-01_r2",
    ]
    assert "备查" in usage.locator("button").first.inner_text()
    assert usage.locator(".ccWhere a").count() == 4
    assert usage.locator(".ccWhere a").all_text_contents() == [
        "01　直接",
        "02　直接",
        "04　直接",
        "03　间接",
    ]
    assert p.locator("#modal").evaluate("el=>el.scrollWidth<=el.clientWidth")
    usage.locator("details summary").click()
    third = usage.locator(".ccWhere a").last
    assert third.get_attribute("title") == "A1-01 → B1-02 → B1-03"
    third.click()
    p.wait_for_selector("main[data-view='shots/B1/3']")
    assert not p.locator("#modal[open]").count()
    decoded(p)
    visit("cast/A1")
    mark("cast/A1", 1, "保留角色")
    expect("image/A1-01", 0)
    mark("image/A1-01", 1, "指定参考", True)
    visit("world")
    mark("fact/F1", 1, "指定设定", True)
    mark("prop/T2", 1, "仅通过")
    expect("world/TEST", 0)
    visit("pitch")
    expect("pitch/S1", 0)
    visit("story/B1")
    expect("story/B1", 2)
    expect("page/B1-P01", 3)
    visit("shots/B1/1")
    assert "修改第一格" in p.locator(".comment").inner_text()
    assert p.locator(".ccVariants article").count() == 2
    visit("shelf")
    records = p.locator("#filter-record")
    rows = p.locator("main .shelf article")
    records.select_option("canon")
    assert rows.count() == 2
    expect("fact/F1", 1)
    expect("image/A1-01", 1)
    records.select_option("any")
    assert rows.count() == 7
    records.select_option("note")
    p.locator("#filter-kind").select_option("shot")
    p.locator("#filter-scope").select_option("B1")
    p.locator('main [data-do="status"][data-val="0"]').click()
    assert rows.count() == 1 and "修改第一格" in rows.inner_text()
    assert "<script>" in rows.inner_text() and not rows.locator("script").count()
    expect("shot/B1-01", 0)
    # Export always retains all records, even while one pending shot is in view.
    with p.expect_download() as info:
        p.locator("main [data-do=export]").click()
    report = root / "review.json"
    info.value.save_as(report)
    assert not errors, errors
    p.context.close()
    log = read_json(report)
    assert len(log["events"]) == 7
    from feedback import extract

    feedback = extract(d, report)
    assert [x["id"] for x in feedback["pending"]] == ["B1-01"]
    assert [x["id"] for x in feedback["rejected"]] == ["B1"]
    assert feedback["otherVersions"] == []
    past = root / "prior.json"
    edited = dict(log["events"][1], at="2030-01-01T12:00:00Z", note="")
    previous = dict(edited, uid=edited["uid"] + "-previous", note="不应用到新版")
    write(past, dict(log, events=log["events"] + [edited, previous]))
    changed = extract(d, past)
    assert changed["pending"] == []
    assert changed["otherVersions"] == [previous["uid"]]
    assert "不应用到新版" not in str(changed) and "指定参考" not in str(changed)
    manifest = read_json(canonical_manifest(d, report, root))
    assert [i["content"]["id"] for i in manifest["canonicalFacts"]] == ["F1"]
    assert [i["content"]["item"] for i in manifest["canonicalAssets"]] == ["A1-01"]
    with zipfile.ZipFile(archive(d, report, root)) as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        assert [i["content"]["id"] for i in manifest["archived"]] == ["B1-P01"]
        assert len(manifest["references"]) == 7
    p, errors = start(browser, uri + "shelf")
    p.on("dialog", lambda x: x.accept())

    def restore(path):
        p.locator("#restore").set_input_files(str(path))

    mismatch = root / "mismatch.json"
    write(mismatch, dict(log, context=dict(log["context"], branch="different")))
    restore(mismatch)
    p.wait_for_function("document.getElementById('flash').textContent.includes('不匹配')")
    assert p.evaluate("localStorage.length") == 0
    restore(report)
    p.wait_for_function("document.getElementById('flash').textContent.includes('已合并')")
    restore(report)
    p.wait_for_function("document.getElementById('flash').textContent.includes('没有新的')")
    p.reload()
    expect("cast/A1", 1)
    expect("story/B1", 2)
    expect("page/B1-P01", 3)
    expect("image/A1-01", 1)
    p.locator("#filter-record").select_option("note")
    mark("shot/B1-01", 0, "")
    assert p.locator("main .shelf article").count() == 6
    p.locator("#filter-record").select_option("any")
    expect("shot/B1-01", 0)
    visit("world")
    assert p.locator(".ccNotes").first.locator("article").count() == 1
    mark("fact/F1", 2, "撤回")
    assert not p.locator(".ccNotes").first.locator("article").count()
    assert not errors, errors
    p.context.close()
    verify_seal(d)
    reuse(browser, root, d, report)
    print("QA · 角色与单集独立、逐格批注、修订、正式库、手动归档及跨分支导入隔离通过", flush=True)


def reuse(browser, root, source, report):
    from library import attach
    from workflow import refresh

    context = read_json(source / "run.json")["context"]
    brief = root / "reuse.md"
    brief.write_text("一次隔离的续作演练")
    create("QAsame", brief, root, context=context)
    try:
        attach(root / "batches/QAsame", source, report)
        raise AssertionError("编号相同的实际配置不相容")
    except ValueError as exc:
        assert "实际视觉原则或制作规格不相容" in str(exc)
    assert "library" not in read_json(root / "batches/QAsame/run.json")
    first = create("QAnew", brief, root, context=context, profiles_from=source.name)
    assert first == create("QAnew", brief, root, context=context, profiles_from=source.name)
    dst_book = read_json(root / "batches/QAnew/book.json")
    assert dst_book["style"]["principles"] == ["隔离的风格原则"]
    assert dst_book["production"]["fps"] == 30
    assert not any(dst_book[k] for k in ("facts", "series", "sets", "props", "stories"))
    assert not first["completed"] and not first["scope"]["cast"] and "library" not in first
    create("QAbad", brief, root, context=dict(context, style="incompatible"))
    try:
        attach(root / "batches/QAbad", source, report)
        raise AssertionError("错误混用风格")
    except ValueError as exc:
        assert "不相容" in str(exc)
    dest = root / "batches/QAnew"
    lib = attach(dest, source, report)
    assert lib == attach(dest, source, report)
    assert len(lib["facts"]) == len(lib["assets"]) == 1
    assert "指定参考" not in (dest / "run.json").read_text()
    p = read_json(dest / "project.json")
    p["scope"]["cast"] = ["A1"]
    write(dest / "project.json", p)
    actor = read_json(source / "cast/A1.json")
    actor["ref"] = "ref0001"
    write(dest / "cast/A1.json", actor)
    (dest / "inputs/A1-02.txt").write_text("QA only")
    plan_request(dest, "A1-02", ["ref0001"])
    assert read_json(dest / "run.json")["count"] == 0
    assert not list((dest / "originals").iterdir())
    receipt = reserve(dest.name, "A1-02", root=root)
    assert receipt["refs"] == ["../QACOMIC/originals/A1-01-v01.png"]
    finish(dest, receipt["no"], source / "originals/T2-01-v01.png", now())
    write(dest / "notes.json", {"A1-02": ["测试", "观察", "备注"]})
    result = refresh(dest, root)
    assert len(result["images"]) == 1
    assert result["requests"] == 1
    p, errors = start(browser, (root / "index.html").as_uri() + "#/QAnew/world")
    decoded(p)
    assert "挂接自批次 QACOMIC" in p.locator("main").inner_text()
    assert p.locator("#batch optgroup").count() == 1
    assert p.locator("#batch option").count() == 2
    assert (
        p.locator("#batch option:checked").get_attribute("title")
        == "local / test-style / test-size"
    )
    goto(p, dest.name, "home")
    assert p.locator(".brand .mark").inner_text() == "T"
    assert "角色" in p.locator("nav").inner_text()
    assert all(x not in p.locator("main").inner_text() for x in ("窗边", "住户", "住在这里"))
    goto(p, dest.name, "world")
    assert p.locator(".ccUsage button").get_attribute("data-val") == "A1-02"
    goto(p, dest.name, "cast/A1")
    assert "QACOMIC" in p.locator(".bioCover").get_attribute("href")
    p.locator(".looks [data-do=zoom]").click()
    p.locator("dialog[open] summary").first.click()
    assert "ref0001" in p.locator("dialog[open] .source").inner_text()
    assert p.evaluate("localStorage.length") == 0
    assert not errors, errors
    p.context.close()
    # 在临时项目模拟浏览器不能写入或没有写锁。内存中只保存当前标签页的待导出意见。
    p, errors = start(browser, (root / "index.html").as_uri() + "#/QACOMIC/story/B1")
    p.evaluate("""() => {
        Object.defineProperty(navigator, 'locks', {value:undefined});
        Storage.prototype.setItem = () => {throw new Error('QA storage full')};
    }""")
    p.locator('main [data-do=review][data-val="shot/B1-02"]').click()
    p.locator("#note").fill("仅存在本页的意见")
    p.locator("#saveReview").click()
    p.wait_for_selector("#review[open]", state="detached")
    assert p.evaluate("localStorage.length") == 0
    assert "存储受限" in p.locator("#flash").inner_text()
    goto(p, dest.name, "shelf")
    assert "仅存在本页的意见" not in p.locator("main").inner_text()
    goto(p, "QACOMIC", "shelf")
    assert "仅存在本页的意见" in p.locator("main").inner_text()
    with p.expect_download() as info:
        p.locator("main [data-do=export]").click()
    copy = root / "memory.json"
    info.value.save_as(copy)
    assert [e["note"] for e in read_json(copy)["events"]] == ["仅存在本页的意见"]
    assert not errors, errors
    p.context.close()
    verify_seal(source)
    print("QA · 按委托复制两份配置，跨风格或同号异规均拒绝。只读挂接正式资料不重复计费", flush=True)


def printed_pages(p):
    # 高分辨率整卷可能超过一次消息的承受量。分块读取，只保留页标记可能跨块的尾部。
    session = p.context.new_cdp_session(p)
    marker = re.compile(rb"/Type\s*/Page\b")
    count, tail = 0, b""
    try:
        job = session.send(
            "Page.printToPDF",
            {
                "paperWidth": 210 / 25.4,
                "paperHeight": 297 / 25.4,
                "preferCSSPageSize": True,
                "transferMode": "ReturnAsStream",
            },
        )
        handle = job["stream"]
        try:
            while True:
                block = session.send("IO.read", {"handle": handle, "size": 262144})
                raw = (
                    base64.b64decode(block["data"])
                    if block.get("base64Encoded")
                    else block["data"].encode()
                )
                data = tail + raw
                cut = len(data) if block["eof"] else max(0, len(data) - 48)
                count += sum(m.start() < cut for m in marker.finditer(data))
                if block["eof"]:
                    break
                tail = data[cut:]
        finally:
            session.send("IO.close", {"handle": handle})
    finally:
        session.detach()
    return count


def check_pairs(p, data):
    for s in data["stories"]:
        if not s.get("quality") or len(s["shots"]) < 2:
            continue
        sid = s["id"]
        page = len(s["pages"])
        goto(p, "002", f"story/{sid}/{page}")
        href = f"pair/{sid}/{page}"
        p.locator(f".reading a[href$='/{href}']").click()
        box = p.locator(".ccCompare")
        box.wait_for()
        decoded(p)
        chosen = s.get("pair", {}).get("shots", [1, len(s["shots"])])
        pics = box.locator(".compareItem .picture")
        items = [s["shots"][n - 1]["art"]["item"] for n in chosen]
        assert [pics.nth(k).get_attribute("data-val") for k in range(2)] == items
        assert box.locator(".ccMatch").count() == 2
        if s.get("pair"):
            assert s["pair"]["note"] in box.inner_text()
        if sid == "E03":
            slot = box.locator('select[data-frame-slot="1"]')
            slot.select_option("E03-01")
            assert pics.last.get_attribute("data-val") == "E03-01"
            assert pics.first.get_attribute("data-val") == "E03-01_r2"
            pics.last.click()
            assert p.locator("#modal .canvas img").get_attribute("src").endswith("E03-01-v01.png")
            p.keyboard.press("Escape")
            box.locator("[data-do=reset-pair]").click()
            assert pics.last.get_attribute("data-val") == items[1]
        box.locator(f"a[href$='/story/{sid}/{page}']").click()
        p.wait_for_selector(f".ccPage[data-page='{sid}-P{page:02}']")
        assert p.evaluate("localStorage.length") == 0


def check_rehearsal(p, data):
    # 用真实分镜验证逐帧进度、选用版本、同格两句和隐藏字幕。
    for story in data["stories"]:
        if not story.get("quality"):
            continue
        sid, fps = story["id"], story["fps"]
        goto(p, "002", "story/" + sid + "/1")
        p.locator("button[data-do=pace]").click()
        p.wait_for_function('document.querySelector(".paceToggle").textContent==="暂停"')
        p.locator(".paceToggle").click()
        box = p.locator(".ccPace")
        track = box.locator(".paceProgress")
        assert int(track.get_attribute("max")) == story["seconds"] * fps
        for n, t in enumerate(story["shots"]):
            if n:
                p.keyboard.press("ArrowRight")
                assert int(track.input_value()) == t["start"] * fps
            img = box.locator("img:visible")
            assert img.get_attribute("data-id") == t["id"]
            asset = t["art"]["item"]
            art = next(i for i in data["images"] if i["item"] == asset)
            assert img.get_attribute("src").endswith(art["file"])
            lines = t["dialogue"]
            for ix, line in enumerate(lines):
                # 将滑杆拖到每一句的中间，按真实试排时长断言。
                tick = round(fps * (t["start"] + t["sec"] * (ix + 0.5) / len(lines)))
                track.evaluate("(e,n)=>{e.value=n;e.dispatchEvent(new Event('input'))}", tick)
                assert line["text"] in box.locator(".paceWords").inner_text()
            if not lines:
                assert not box.locator(".paceWords").inner_text()
        box.locator(".paceText").click()
        assert not box.locator(".paceWords").inner_text()
        track.evaluate("e=>{e.value=e.max;e.dispatchEvent(new Event('input'))}")
        assert box.locator(".paceToggle").inner_text() == "重播"
        p.keyboard.press("Escape")
        box.wait_for(state="detached")
    goto(p, "002", "shots/E01/3")
    p.locator("button[data-do=pace]").click()
    p.wait_for_selector(".ccPace img[data-id='E01-03']:visible")
    p.locator(".paceNext").click()
    p.locator(".paceLink").click()
    p.wait_for_selector("main[data-view='shots/E01/4']")
    p.locator(".ccPace").wait_for(state="detached")
    assert p.evaluate("localStorage.length") == 0


def check_navigation(p, data):
    pages = [(s["id"], pg) for s in data["stories"] for pg in s["pages"]]
    if not pages:
        return
    eid, first = pages[0]
    goto(p, "002", "story/" + eid + "/1")
    control = p.locator("#fit")
    assert control.get_attribute("aria-pressed") == "true"
    small = p.locator(".ccPage").bounding_box()["width"]
    control.click()
    assert control.get_attribute("aria-pressed") == "false"
    assert p.locator(".ccPage").bounding_box()["width"] > small
    control.click()
    assert printed_pages(p) == 1
    p.set_viewport_size(dict(width=1280, height=720))
    for step, seq in (("ArrowRight", pages), ("ArrowLeft", pages[::-1])):
        for idx, (_, pg) in enumerate(seq):
            if idx:
                p.keyboard.press(step)
            p.wait_for_selector(f'.ccPage[data-page="{pg["id"]}"]')
            decoded(p)
            assert p.locator(".ccPage").evaluate(
                "e=>e.getBoundingClientRect().bottom<=innerHeight+1"
            ), pg["id"]
    p.set_viewport_size(dict(width=1366, height=925))


def check_duets(p, data):
    from itertools import combinations

    labels = {x["id"]: x for x in data["cast"]}
    ids = list(labels)
    actual = {i["item"] for i in data["images"]}
    pairs = set()
    for i, (left, right) in enumerate(combinations(ids, 2)):
        actors = [left, right]
        p.set_viewport_size(dict(width=(320, 390, 768, 1280)[i % 4], height=845))
        goto(p, data["batch"], "duet/" + left + "/" + right)
        assert p.locator("[data-duet]").evaluate_all("xs=>xs.map(el=>el.value)") == actors
        bars = p.locator(".ccMetric i").evaluate_all(
            "xs=>xs.map(el=>el.getBoundingClientRect().width)"
        )
        mm = [v["mm"] for k in actors for v in labels[k].get("measurements", [])]
        assert len(bars) == len(mm)
        if bars:
            assert all(abs(width - max(bars) * n / max(mm)) < 0.5 for n, width in zip(mm, bars))
        together = [
            t["art"]["item"]
            for s in data["stories"]
            for t in s["shots"]
            if set(actors) <= set(t["cast"]) and t["art"]["item"] in actual
        ]
        if together:
            pairs.add((left, right))
        assert (
            p.locator(".ccShared .ccPanel").evaluate_all("els=>els.map(e=>e.dataset.val)")
            == together
        )
    assert len(pairs) == p.locator(".ccDuet .switches a").count()
    goto(p, data["batch"], "duet/M01/F05")
    p.select_option('[data-duet="0"]', "P04")
    p.wait_for_selector('main[data-view="duet/P04/F05"]')
    p.select_option('[data-duet="1"]', "T08")
    p.wait_for_selector('main[data-view="duet/P04/T08"]')
    assert not p.locator(".ccShared").count()
    assert "弹簧二重奏" in p.locator(".ccDuet").inner_text()
    p.locator(".ccLegend a").click()
    p.wait_for_selector('main[data-view="duet/T08/P04"]')
    p.set_viewport_size(dict(width=1366, height=925))
    print(f"QA · {len(ids)} 位住户全部两两核对，{len(pairs)} 组同框，横条与选图一致", flush=True)


def check_timeline(p, data):
    goto(p, "002", "ideas/WIND")
    p.locator("a.timeLink").click()
    p.wait_for_selector("main[data-view='timeline/WIND']")
    draft = [x for x in data["book"]["stories"] if x["series"] == "WIND"]
    seconds = {}
    for x in draft:
        start = x["viewpoint"]["start"]
        for beat in x["beats"]:
            for n in range(start, start + beat["sec"]):
                seconds.setdefault(n, {})[x["id"]] = beat["action"]
            start += beat["sec"]
    slider = p.locator("#sharedSecond")
    assert slider.input_value() == "15"
    assert set(seconds) == set(range(53))
    for n, expected in seconds.items():
        seen = slider.evaluate(
            """(el, n) => {
            el.value=n;
            el.dispatchEvent(new Event('input',{bubbles:true}));
            return [...document.querySelectorAll('.eventCards article')].map(card=>
                [card.dataset.pitch, card.querySelector('.eventMoment p').innerText])
        }""",
            n,
        )
        assert dict(seen) == expected, (n, seen)
    slider.press("Home")
    assert slider.input_value() == "0"
    slider.press("ArrowRight")
    assert p.locator(".eventScale output").inner_text() == "00:01"
    for width in (320, 390, 768, 1366):
        p.set_viewport_size(dict(width=width, height=844))
        for i, x in enumerate(draft):
            p.locator(".eventTrack").nth(i).click()
            at = x["viewpoint"]["cue"]
            assert slider.input_value() == str(at)
            assert p.locator(".eventTrack[data-live=true]").count() == len(seconds[at])
            assert p.locator(".eventCards .reviewBtn.state0").count() == len(seconds[at])
            assert x["viewpoint"]["match"] in p.locator(".eventCards").inner_text()
            decoded(p)
    p.set_viewport_size(dict(width=1366, height=925))
    print("QA · 53 秒共同时钟、四个视角、键盘与四档屏宽通过", flush=True)


def inspect_real(browser, entry):
    source = ROOT / "batches/002"
    data = build(source)
    assert index_current(source, data), "有新回执或改稿，先执行 publish 002"
    p, errors = start(browser, entry.resolve().as_uri() + "#/002/home")
    p.wait_for_selector(".sillCover")
    decoded(p)
    count = 0
    shots = 0
    completed = 0
    files = {i["item"]: i for i in data["images"]}
    expected = set()
    keys = sorted(files)

    featured = data["project"].get("featured", [])
    if featured:
        lead = next(x for x in data["stories"] if x["id"] == featured[0])
        active = data["project"]["display"].get(lead["cover"], lead["cover"])
        assert p.locator(".coverImage img").get_attribute("src").endswith(files[active]["file"])
        for link in (".coverImage", ".sillCover .primary"):
            assert p.locator(link).get_attribute("href").endswith("/story/" + lead["id"])
        picks = p.locator(".storyTile .jacket").evaluate_all(
            "xs=>xs.map(x=>x.href.split('/').pop())"
        )
        assert picks[: len(featured) - 1] == featured[1:]
        assert lead["id"] not in picks and len(picks) == len(set(picks))

    def visit(path):
        goto(p, "002", path)

    if p.locator("#batch").count():
        assert p.locator("#batch optgroup").count() >= 2
        assert (
            p.locator("#batch option:checked").get_attribute("title")
            == "等雨停 / CLOUD3D-1 / SQ4-1"
        )
        assert p.locator(".brand .mark").inner_text() == "窗"
        assert "住户" in p.locator("nav").inner_text()
        p.select_option("#batch", "001")
        p.wait_for_selector(".folioHead")
        assert not p.locator(".ccPage").count()
        assert not p.locator(".reviewBtn:not(.state0)").count()
        p.select_option("#batch", "002")
        p.wait_for_selector(".sillCover")
    check_navigation(p, data)
    check_rehearsal(p, data)
    check_pairs(p, data)
    check_duets(p, data)
    check_timeline(p, data)
    print("QA · 全卷翻页、单页打印、按秒试读和选版对照通过", flush=True)
    for person in data["cast"]:
        visit("cast/" + person["id"])
        amount = len([k for k in keys if k.startswith(person["id"] + "-")])
        assert p.locator(".looks article").count() == amount
        assert p.locator(".bioCover").get_attribute("data-val") == person["ref"]
        if amount and person["ref"] in files:
            assert p.locator(".comparePic").first.get_attribute("data-val") == person["ref"]
        selected = data["book"].get("performances", {}).get(person["id"], [])
        track = p.locator(".ccActing article")
        assert track.count() == len(selected)
        for idx, item in enumerate(selected):
            panel = item["panel"]
            expected_item = data["project"]["display"].get(panel, panel)
            tile = track.nth(idx)
            assert tile.locator("button").get_attribute("data-val") == expected_item
            ep, number = panel.split("-")
            assert tile.locator("a").get_attribute("href").endswith(f"/shots/{ep}/{int(number)}")
            assert item["direction"] in tile.inner_text()
    for s in data["stories"]:
        eid = s["id"]
        done = True
        for pg in s["pages"]:
            visit("story/" + eid + "/" + str(pg["number"]))
            cells = p.locator(".ccCell")
            assert cells.count() == len(pg["panels"])
            assert cells.evaluate_all("els=>els.map(e=>e.dataset.panel)") == pg["panels"]
            assert (
                p.locator(".ccPage").evaluate(
                    "e=>getComputedStyle(e).gridTemplateColumns.split(' ').length"
                )
                == 2
            )
            p.locator("#letters").click()
            assert p.locator(".ccLines:visible").count() == 0
            p.locator("#letters").click()
            assert p.locator(".ccLines p:visible").count() == sum(
                len(t["dialogue"]) for t in s["shots"] if t["page"] == pg["number"]
            )
            count += 1
            for idx, key in enumerate(pg["panels"]):
                actual = data["project"]["display"].get(key, key)
                if actual not in files:
                    done = False
                    assert cells.nth(idx).locator(".ccMissing").count()
                    continue
                image = cells.nth(idx).locator(".ccPanel")
                assert image.get_attribute("data-val") == actual
                assert image.locator("img").evaluate(
                    "el=>el.naturalWidth===el.naturalHeight && el.naturalWidth>=1024"
                )
                image.click()
                zoom = p.locator("#modal[open]")
                assert (
                    zoom.locator(".canvas img").get_attribute("src").endswith(files[actual]["file"])
                )
                dependents = [
                    key for key, row in files.items() if files[actual]["file"] in row["refs"]
                ]
                buttons = zoom.locator(".ccUsage button").evaluate_all(
                    "els=>els.map(x=>x.dataset.val)"
                )
                assert dependents == buttons, actual
                zoom.locator(".source summary").click()
                assert files[actual]["prompt"] in zoom.locator(".source").inner_text()
                zoom.locator("button[data-do=size]").click()
                assert zoom.locator(".canvas.full").count()
                p.keyboard.press("Escape")
                shots += 1
        for t in s["shots"]:
            visit(f"shots/{eid}/{t['number']}")
            text = p.locator(".ccScript").inner_text()
            for field in (
                "entry",
                "exit",
                "scale",
                "angle",
                "action",
                "composition",
                "sound",
                "match",
                "move",
                "expression",
                "emotion",
            ):
                assert t[field] in text, (t["id"], field)
            expected.add(t["id"])
            actual = t["art"]["item"]
            if actual not in files:
                continue
            assert t["art"]["sha256"] == files[actual]["sha256"]
            refs = p.locator(".ccRefs img").evaluate_all(
                "els=>els.map(i=>i.getAttribute('src').split('002/').pop())"
            )
            assert refs == files[actual]["refs"]
            assert p.locator(".ccVariants article").count() == sum(
                i["target"] == t["id"] for i in files.values()
            )
        if done:
            completed += 1

    used = {ep["sourceStory"] for ep in data["stories"]}
    drafts = [i for i in data["book"]["stories"] if i["id"] not in used]
    if drafts:
        visit("pitch")
        p.locator(".ccHead a[href$='/ideas']").click()
        p.wait_for_selector("main[data-view='ideas']")
        assert p.locator(".ccPitches article h2").all_text_contents() == [
            d["title"] for d in drafts
        ]
        for n, pitch in enumerate(drafts):
            item = p.locator(".ccPitches article").nth(n)
            beats = pitch.get("beats", [])
            assert item.locator(".ccBeats li").count() == len(beats)
            if beats:
                item.locator(".ccBeats summary").click()
                assert str(sum(e["sec"] for e in beats)) + " 秒" in item.inner_text()
                assert all(e["action"] in item.inner_text() for e in beats)
        group_id = drafts[-1]["series"]
        visit("story/" + group_id)
        p.locator("a.ccMoreIdeas").click()
        p.wait_for_selector(f"main[data-view='ideas/{group_id}']")
        assert p.locator(".ccPitches article h2").all_text_contents() == [
            d["title"] for d in drafts if d["series"] == group_id
        ]
    for path in ("world", "story", "pitch", "shelf", "proof"):
        visit(path)
        assert p.locator("main .reviewBtn:not(.state0)").count() == 0
        if path == "shelf":
            total = p.locator("main .shelf article").count()
            assert p.locator("main .state0").count() == total
            assert not p.locator("main .comment").count()
        if path == "proof":
            assert p.locator(".ledger img").count() == len(keys)
    for width in (320, 390, 768):
        p.set_viewport_size(dict(width=width, height=848))
        for path in (
            "home",
            "cast",
            "cast/G07",
            "story",
            "story/E01",
            "pair/E03/1",
            "shots/E01/2",
            "world",
            "pitch",
            "ideas",
            "shelf",
        ):
            visit(path)
    assert p.evaluate("localStorage.length") == 0
    assert not errors, errors
    p.context.close()
    p, errors = start(browser, (source / "reader.html").as_uri(), 390)
    decoded(p)
    printed_stories = [
        s for s in data["stories"] if all(t["art"]["item"] in files for t in s["shots"])
    ]
    assert p.locator(".grid").count() == sum(len(s["pages"]) for s in printed_stories)
    panels = [t["id"] for s in printed_stories for t in s["shots"]]
    assert p.locator("figure").evaluate_all("els=>els.map(e=>e.dataset.panel)") == panels
    print("QA · 已核对真实版面与图源，检查整卷打印", flush=True)
    printed = printed_pages(p)
    assert printed == p.locator(".grid").count()
    p.locator("label[for=clean]").click()
    assert p.locator("figcaption:visible").count() == 0
    assert not errors, errors
    p.context.close()
    print(
        f"{entry.name} · {completed} 完整集，印刷 {printed} 页，含制作中 {count} 个分页，已出图 {shots} 格，{len(keys)} 张原图，{total} 个待审版本，正式库为空。",
        flush=True,
    )


def main():
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as tmp:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            if "--only-real" not in sys.argv:
                exercise(browser, Path(tmp))
            if "--only-qa" not in sys.argv:
                inspect_real(browser, ROOT / "index.html")
                snapshot = ROOT / "snapshots/002-review.html"
                if snapshot.is_file():
                    inspect_real(browser, snapshot)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
