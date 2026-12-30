"""无声短篇的选角约束。分场只适用于主动采用选角表的这一批，不改变旧世界。"""

from catalog import digest, read, require
from dispatch import check_id
from timing import root_item

GROUPS = ("幻想生物", "拟人静物", "寻常动物")


def check_cast(casting, actors, label):
    require(
        isinstance(actors, list)
        and len(set(actors)) == len(actors)
        and set(actors) <= casting.keys(),
        label + " 有未登记或重复演员",
    )
    require(len({casting[k]["group"] for k in actors}) <= 1, label + " 不可跨类选角")


def check_table(book, run):
    table = book.get("casting", {})
    bound = run.get("library", {}).get("casting")
    if bound:
        require(digest(table) == bound, "定妆引用已绑定选角表，不可换组或更换参考")
    if "casting" not in book:
        return
    require(table and set(table) == set(run["scope"]["cast"]), "选角表与演员范围不符")
    for actor, row in table.items():
        check_id(actor)
        require(
            row["group"] in GROUPS and all(row[k].strip() for k in ("why", "sign", "can", "limit")),
            "缺少分类或动作边界 " + actor,
        )
        require(
            row["studies"]
            and all(
                key.startswith(actor + "-") and usage.strip()
                for key, usage in row["studies"].items()
            ),
            "定妆来源或用途有误 " + actor,
        )
    for story in book["stories"]:
        check_cast(table, story["cast"], story["id"])
    for prop in book["props"]:
        require(prop.get("passive") is True, "主动表演的物件须作为演员登记 " + prop["id"])


def check_inputs(folder, run, book, item, refs):
    """主角、同篇其他格和上游参考都按演员归属检查，不能借空景或转引混用。"""
    if "casting" not in book:
        require(not run.get("library", {}).get("casting"), "缺选角表")
        return
    check_table(book, run)
    table = book["casting"]
    library = run.get("library", {}).get("assets", {})
    scope = run["scope"]

    def actors(key):
        owner = check_id(root_item(key).split("-")[0])
        if owner in table:
            return {owner}
        if owner in scope["sets"] + scope["props"]:
            return set()
        require(owner in scope["stories"], "参考来源须为已知演员、单集或普通场景道具")
        ep = read(folder / "stories" / (owner + ".json"))
        check_cast(table, ep["cast"], owner)
        pitch = next((s for s in book["stories"] if s["id"] == ep["sourceStory"]), None)
        require(pitch and pitch["cast"] == ep["cast"], "单集与提案选角不符 " + owner)
        panel = next((p for p in ep["panels"] if p["id"] == root_item(key)), None)
        require(panel and set(panel["cast"]) <= set(ep["cast"]), "画格选角超出本篇 " + key)
        return set(panel["cast"])

    allowed = actors(item)
    pending = list(refs)
    visited = set()
    while pending:
        ref = pending.pop()
        if ref in visited:
            continue
        visited.add(ref)
        if ref in library:
            source = library[ref]["sourceItem"]
        else:
            source = ref
            pending.extend(run["plan"][ref]["refs"])
        guests = actors(source)
        check_cast(table, sorted(allowed | guests), item + " 参考 " + source)
        require(guests <= allowed, item + " 参考包含未选演员 " + source)
