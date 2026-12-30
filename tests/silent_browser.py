"""003 无字卷离线验收。写入操作一律用不同批号、委托及一次性浏览器，不访问个人记录。"""

import csv
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from browser_checks import ROOT, decoded, goto
from catalog import build, index_current, reader_current, serialized
from comic_browser import printed_pages, start
from handoff import handoff
from playwright.sync_api import sync_playwright
from workbooks import export as export_workbooks
from workflow import index_batches, snapshot

VOLUME = ROOT / "batches/003"


def original_links(page, selector):
    return [
        Path(unquote(urlparse(link).path)).resolve()
        for link in page.locator(selector).evaluate_all("nodes=>nodes.map(x=>x.href)")
    ]


def verify_links(page):
    for file in original_links(page, "a[href]"):
        assert file.is_file(), (page.url, file)


def inspect(browser, path, data):
    page, errors = start(browser, path.resolve().as_uri(), 1360)
    decoded(page)
    images = {i["item"]: i for i in data["images"]}
    linked = data["library"]["assets"]
    assert page.locator(".scHome").count()
    if page.locator("#batch").count():
        assert "无声动作喜剧" in page.locator("#batch option:checked").inner_text()
        page.select_option("#batch", "002")
        page.wait_for_selector(".sillCover")
        assert "临窗住户" in page.locator("#batch option:checked").inner_text()
        page.select_option("#batch", "003")
        page.wait_for_selector(".scHome")
        decoded(page)
    assert (
        page.locator(".screenings article").evaluate_all("list=>list.map(x=>x.dataset.episode)")
        == data["project"]["featured"]
    )
    assert not any(e["title"] in page.locator("main").inner_text() for e in data["stories"])
    assert page.locator("main .scResident").count() == len(data["cast"])
    assert not page.locator("main .reviewBtn:not(.state0)").count()
    page.locator(".screenings .playPoster").first.click()
    page.wait_for_selector(".ccPace .paceView img:visible")
    page.locator(".paceExit").click()
    groups = page.locator(".familyTabs a").evaluate_all(
        "xs=>xs.slice(1).map(x=>[x.textContent,x.hash])"
    )
    assert len(groups) == 3
    for label, hash in groups:
        goto(page, "003", hash.split("003/")[-1])
        expected = {x["name"] for x in data["cast"] if x["category"] == label}
        assert set(page.locator("main article h2").all_inner_texts()) == expected
        assert page.locator("main .scResident .rawLink").count() == len(expected)
    for actor in data["cast"]:
        key = actor["id"]
        goto(page, "003", "cast/" + key)
        source = [i for i in linked.values() if i["sourceItem"].startswith(key + "-")]
        assert len(source) == len(actor["casting"]["studies"])
        assert page.locator(".looks a.lookPic").count() == len(source)
        assert set(original_links(page, ".looks a.lookPic")) == {
            (VOLUME / i["file"]).resolve() for i in source
        }
        assert page.locator(".ccActing button.picture").count() == len(
            data["book"]["performances"][key]
        )
        assert "工作参考" in page.locator(".compare").inner_text()
        assert "正式原件" not in page.locator("main").inner_text()
        last = source[-1]
        page.locator(f'[data-val="{last["item"]}|0"]').click()
        assert (
            original_links(page, ".compareItem a.comparePic")[0]
            == (VOLUME / last["file"]).resolve()
        )
        assert last["sha256"] in page.locator(".compareItem").first.text_content()
        assert page.locator("select[data-slot='0']").input_value() == last["item"]
        assert not page.locator(".reviewBtn:not(.state0)").count()
    print(path.name, "三类选角、工作参考和角色表演通过", flush=True)
    studies = 0
    for ep in data["stories"]:
        eid = ep["id"]
        goto(page, "003", "clean/" + eid)
        assert ep["title"] not in page.title() + page.locator("main").inner_text()
        assert not page.locator("main figcaption, main .reviewBtn").count()
        expected = [VOLUME / images[t["art"]["item"]]["file"] for t in ep["shots"]]
        assert original_links(page, "main figure a") == expected
        assert page.locator(".ccPage img").count() == 4
        assert page.locator(".ccPage img").evaluate_all(
            "xs=>xs.every(x=>x.clientWidth===x.clientHeight&&x.naturalWidth===1254&&x.naturalHeight===1254)"
        )
        goto(page, "003", "story/" + eid)
        assert original_links(page, ".ccCell .rawLink") == expected
        assert not page.locator(".ccLines:visible").count()
        assert ep["reading"]["blind"][0]["text"] in page.locator(".ccDirector").first.text_content()
        page.locator(".ccPage .picture").first.click()
        assert original_links(page, "#modal a.more").pop(0) == expected[0]
        page.locator(".lightLeft [data-do=size]").first.click()
        assert page.locator("#modal .canvas.full").count()
        page.keyboard.press("Escape")
        for shot in ep["shots"]:
            goto(page, "003", f"shots/{eid}/{shot['number']}")
            m = shot["motion"]
            assert page.locator(".ccMotion li").count() == len(m["beats"])
            assert page.locator(".ccMotion .keyBeat").count() == 1
            assert f"第 {m['keyFrame']} 帧" in page.locator(".ccMotion h3").inner_text()
            selected = images[shot["art"]["item"]]
            assert selected["prompt"] in page.locator(".ccVariants").text_content()
            refs = page.locator(".ccRefs article>.picture img").evaluate_all("xs=>xs.map(x=>x.src)")
            assert [Path(unquote(urlparse(q).path)).resolve() for q in refs] == [
                (VOLUME / f).resolve() for f in selected["refs"]
            ]
            assert len(refs) > 0
            assert page.locator(".ccVariants article").count() == sum(
                x["target"] == shot["id"] for x in images.values()
            )
            assert original_links(page, ".scStudy .rawLink") == [
                VOLUME / images[x["item"]]["file"] for x in m.get("studies", [])
            ]
            studies += len(m.get("studies", []))
    assert studies == 4
    goto(page, "003", "clean/C05/1")
    page.keyboard.press("ArrowRight")
    page.wait_for_selector('[data-page="C06-P01"]')
    for width in (1440, 768, 390, 320):
        page.set_viewport_size(dict(width=width, height=844))
        for view in (
            "home",
            "group/g3",
            "cast/M01",
            "cast/T08",
            "story",
            "story/C07",
            "shots/C06/3",
            "clean/C02",
            "world",
            "pitch",
            "proof",
            "shelf",
        ):
            goto(page, "003", view)
            assert "undefined" not in page.locator("main").inner_text()
    assert page.locator("main .shelf article").count() == page.locator("main .state0").count() == 130
    assert page.evaluate("localStorage.length") == 0
    assert not errors, errors
    page.context.close()
    print(path.name, "无字四格、高清、版本与实传顺序、四张补姿、四档宽度通过", flush=True)


def playback(browser, data):
    """用真实前台时钟观测每次换图，不加速，不改播放器。"""
    page, errors = start(browser, (ROOT / "index.html").as_uri(), 1080)
    page.evaluate("""() => {
      function frame(t) {
        const open=document.querySelector('.ccPace[open]');
        const img=open?.querySelector('.paceView img:not([hidden])');
        if(img && img.complete){
          const last=window.changes.at(-1);
          if(!last||last[0]!==img.dataset.id)
            window.changes.push([img.dataset.id,t,Number(open.querySelector('.paceProgress').value)]);
        }
        requestAnimationFrame(frame);
      }
      window.changes=[];
      requestAnimationFrame(frame)
    }""")
    for story in data["stories"]:
        eid = story["id"]
        goto(page, "003", "clean/" + eid)
        page.evaluate("window.changes=[]")
        page.locator("main [data-do=pace]").first.click()
        box = page.locator(".ccPace[open]")
        test = story.get("pauseTest")
        for opt in ["a", "b"] if test else ["a"]:
            if opt == "b":
                box.locator("[data-variant=b]").evaluate(
                    "btn=>btn.addEventListener('click',()=>window.changes=[],{capture:true,once:true})"
                )
                box.locator("[data-variant=b]").click()
            page.wait_for_function("document.querySelector('.paceToggle').textContent==='暂停'")
            if test:
                assert box.locator(f"[data-variant={opt}]").get_attribute("aria-pressed") == "true"
            box.locator(".paceClean").click()
            page.wait_for_function(
                "document.querySelector('.paceToggle').textContent==='重播'", timeout=20000
            )
            assert not box.locator(".pacePane").inner_text().strip()
            images = page.evaluate("window.changes")
            assert [z[0] for z in images] == [z["id"] for z in story["shots"]], images
            total = 0
            for number, ((_, ts, frame), shot) in enumerate(zip(images, story["shots"]), 1):
                assert abs(frame - total) < 4, (frame, total)
                assert abs((ts - images[0][1]) * 0.024 - total) < 6, images
                total += shot["sec"] * 24
                if opt == "b" and number == test["panel"]:
                    total += test["alternate"] - shot["motion"]["beats"][test["beat"] - 1]["frames"]
            assert int(box.locator(".paceProgress").input_value()) == total
            print(eid, opt, "换图帧", [z[2] for z in images], "止帧", total, flush=True)
            box.locator(".paceView").click()
            assert box.locator(".paceToggle").is_visible()
        box.locator(".paceBefore").click()
        assert box.locator("img:visible").get_attribute("data-id") == eid + "-03"
        box.locator(".paceGrid").click()
        page.wait_for_function("eid=>location.hash==='#/003/clean/'+eid+'/1'", arg=eid)
        decoded(page)
    assert not errors, errors
    page.context.close()


def read(browser, data):
    page, errors = start(browser, (VOLUME / "reader.html").as_uri())
    decoded(page)
    verify_links(page)
    assert page.locator("#clean").is_checked()
    assert not page.locator("figcaption:visible, .reveal:visible").count()
    for story in data["stories"]:
        assert story["title"] not in page.locator("body").inner_text()
    imgs = {x["item"]: x["file"] for x in data["images"]}
    shots = [t for story in data["stories"] for t in story["shots"]]
    assert original_links(page, "main figure a") == [VOLUME / imgs[t["art"]["item"]] for t in shots]
    assert printed_pages(page) == len(data["stories"]) == 8
    page.locator("label[for=clean]").click()
    assert page.locator("figcaption:visible").all_inner_texts() == [t["action"] for t in shots]
    for story in data["stories"]:
        assert story["title"] in page.locator("body").inner_text()
    page.set_viewport_size(dict(width=320, height=812))
    decoded(page)
    assert not errors, errors
    page.context.close()
    print("无字阅读本默认隐藏标题、三十二张原图、八页打印与解说开关通过", flush=True)


def restore_qa(browser, root, data):
    qa = "SILENTQA"
    folder = root / "batches" / qa
    folder.mkdir(parents=True)
    fixture = dict(
        data, batch=qa, brief="qa-isolated", project=dict(data["project"], name="隔离 QA")
    )
    (folder / "catalog.js").write_text(serialized(fixture))
    for k in ("002", qa):
        target = root / "batches" / k
        target.mkdir(exist_ok=True)
        source = VOLUME if k == qa else ROOT / "batches" / k
        (target / "originals").symlink_to(source / "originals", target_is_directory=True)
    shutil.copy2(ROOT / "index.html", root / "index.html")
    shutil.copytree(ROOT / "web", root / "web")
    index_batches(root)
    uri = (root / "index.html").as_uri() + f"#/{qa}/"
    page, errors = start(browser, uri + "story/C07")
    page.locator('main [data-do=review][data-val="shot/C07-04"]').click()
    dialog = page.locator("#review[open]")
    pad = dialog.locator(".pinPad")
    decoded(page)
    pad.click()
    pad.press("Shift+ArrowRight")
    loc = dialog.locator("#pinCoords").inner_text()
    note = "隔离测试标记，核对第四格脚掌"
    dialog.locator("#note").fill(note)
    dialog.locator("#saveReview").click()
    dialog.wait_for(state="detached")
    page.reload()
    goto(page, qa, "shots/C07/4")
    assert note in page.locator(".ccScript .comment").inner_text()
    goto(page, qa, "shelf")
    with page.expect_download() as download:
        page.locator("main [data-do=export]").click()
    report = root / "qa-review.json"
    download.value.save_as(report)
    doc = json.loads(report.read_text())
    assert doc["batch"] == qa and len(doc["events"]) == 1
    ev = doc["events"][0]
    assert ev["status"] == 0 and ev["note"] == note and ev["pin"]["item"] == "C07-04_r2"
    assert not errors, errors
    page.context.close()

    page, errors = start(browser, uri + "shelf", 390)
    page.on("dialog", lambda d: d.accept())
    for prompt in ("已合并", "没有新的"):
        page.locator("#restore").set_input_files(str(report))
        page.wait_for_function(
            "s=>document.getElementById('flash').textContent.includes(s)", arg=prompt
        )
    page.reload()
    page.locator("#filter-record").select_option("pin")
    assert page.locator("main .shelf article").count() == 1
    page.locator('main [data-val="shot/C07-04"]').click()
    dialog = page.locator("#review[open]")
    assert dialog.locator("#pinCoords").inner_text() == loc
    assert dialog.locator("#note").input_value() == note
    assert not errors, errors
    page.context.close()
    print("隔离批号第四格二版定位的持久化、导出、恢复与重复导入通过", flush=True)


def verify_rows(path, count):
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == count
    for row in rows:
        image = path.parent / row["原图路径"]
        assert hashlib.sha256(image.read_bytes()).hexdigest() == row["SHA256"]
        extra = row["本段另画姿势（帧 / 图号 / 路径）"]
        if extra:
            for pose in extra.split("、"):
                name = pose.split(" / ", 2)[-1]
                assert (path.parent / name).is_file(), name
    return rows


def workbook(browser, root, data):
    (root / "batches").symlink_to(VOLUME.parent, target_is_directory=True)
    for name in ["web", "index.html"]:
        (root / name).symlink_to(ROOT / name)
    table = export_workbooks(VOLUME, root)
    paths = [table]
    rows = verify_rows(table.parent / "motion.csv", 110)
    assert sum(int(r["段长（帧）"]) for r in rows) == 1584
    for x in data["stories"] + data["cast"]:
        dest = table.parent / x["id"]
        paths.append(dest / "index.html")
        if "shots" in x:
            verify_rows(dest / "motion.csv", sum(len(t["motion"]["beats"]) for t in x["shots"]))
    pack = handoff(VOLUME, "C01", True, root=root)
    target = root / "portable"
    with zipfile.ZipFile(pack) as z:
        spec = json.loads(z.read("episode.json"))
        assert "P04-11" in spec["assetPaths"]
        assert any(i.get("sourceBatch") == "002" for i in spec["assets"].values())
        for key, relative in spec["assetPaths"].items():
            assert hashlib.sha256(z.read(relative)).hexdigest() == spec["assets"][key]["sha256"]
        z.extractall(target)
    paths.append(target / "index.html")
    verify_rows(target / "motion.csv", sum(r["单集号"] == "C01" for r in rows))
    page, errors = start(browser, table.as_uri())
    for path in paths:
        page.goto(path.as_uri())
        verify_links(page)
        page.evaluate("Promise.all([...document.images].map(i=>i.decode()))")
        if path.parent.name in data["project"]["scope"]["cast"]:
            assert "待审工作参考" in page.locator(".lead").inner_text()
        for w in (390, 1210):
            page.set_viewport_size(dict(width=w, height=861))
            decoded(page)
    assert not errors, errors
    page.context.close()
    print("手册 17 页、独立带图包、图源指纹和逐段时间表相对路径通过", flush=True)


def main():
    data = build(VOLUME, full=True, strict=True)
    assert index_current(VOLUME, data) and reader_current(VOLUME, data)
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            inspect(browser, ROOT / "index.html", data)
            read(browser, data)
            restore_qa(browser, root / "qa", data)
            workbook(browser, root, data)
            sealed = ROOT / "snapshots/003-review.html"
            if not sealed.exists():
                sealed = snapshot(VOLUME, "check", root)
            inspect(browser, sealed, data)
            playback(browser, data)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
