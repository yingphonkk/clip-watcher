"""Build the search index that the site reads (data branch, index.json).

It lists clips from Sakugabooru by their public JSON API: id, votes, tags and where the clip came from.
No clip or picture is copied; the site links back to each post and to the original on X or YouTube.
robots.txt there allows search indexes (search=yes) and forbids AI training, so never feed this to a model.

  python3 tools/build_index.py full     every tag, series and animator again (weekly)
  python3 tools/build_index.py fresh    only what is new or on X, merged into the last index (nightly)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SITE = "https://www.sakugabooru.com/"
UA = "ClipWatcher/1.0 (+https://github.com/yingphonkk/clip-watcher; personal animation reference index)"
OUT = "out/index.json"
PAUSE = float(os.environ.get("PAUSE", "1.5"))
MOTION = """character_acting fighting running walk_cycle dancing crying creatures animals flying falling sports performance
instruments food vehicle mecha henshin henkei gattai crowd hair fabric wind liquid fire smoke explosions lightning sparks debris ice beams
missiles smears impact_frames background_animation rotation morphing cgi 3d_background rotoscope genga live_action stop_motion western
eastern web flipbook title_animation""".split()
DEEP = "character_acting fighting running walk_cycle dancing crying creatures animals flying falling cgi western fabric hair web".split()
ALWAYS = """league_of_legends arcane valorant overwatch genshin_impact honkai:_star_rail honkai_impact_3rd spider-man spider-verse
kung_fu_panda_series castlevania avatar_series the_legend_of_korra star_wars_visions hades_(video_game)_series dungeon_and_fighter
monster_strike arknights tom_and_jerry looney_tunes""".split()
SKIP = {"settei", "storyboard", "layout", "correction", "character_design", "illustration", "background_design", "concept_art",
        "timesheet", "tagme", "mechanical_design", "screencap", "shiage", "color_script", "test", "sprite", "comparison"}
XS = ["source:https://twitter.com*", "source:https://x.com*"]
TUBE = ["source:https://www.youtube.com*", "source:https://youtu.be*"]
fails = 0


def get(path, **q):
    global fails
    url = SITE + path + "?" + urllib.parse.urlencode(q)
    for turn in range(4):
        time.sleep(PAUSE * (1 + 8 * turn))
        try:
            r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(r, timeout=60) as f:
                return json.load(f)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print("  retry", turn, path, q.get("tags", ""), repr(e)[:120], flush=True)
    fails += 1
    if fails > 8:
        sys.exit("the site is not answering; keeping the last index")
    return []


def source(s):
    """x:<user>/<id>, y:<video>, a page address, or #<episode>"""
    s = (s or "").strip()
    m = re.search(r"(?:twitter|x)\.com/(\w{1,15})/status(?:es)?/(\d{5,25})", s)
    if m:
        return f"x:{m[1]}/{m[2]}"
    m = re.search(r"(?:youtu\.be/|youtube\.com/(?:shorts/|embed/|watch\?(?:\S*&)?v=))([\w-]{11})(?![\w-])", s)
    if m:
        return "y:" + m[1]
    m = re.match(r"https?://\S{4,140}", s)
    if m:
        return m[0]
    m = re.match(r"#0*(\d{1,4})\b", s)
    return "#" + m[1] if m else ""


def alive(kind, ref):
    """Is the original still up? True, False, or None when nobody can tell."""
    if kind == "x":
        url = "https://publish.x.com/oembed?omit_script=1&url=" + urllib.parse.quote("https://x.com/" + ref.replace("/", "/status/"), safe="")
    else:
        url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote("https://www.youtube.com/watch?v=" + ref, safe="")
    for turn in range(3):
        time.sleep(PAUSE / 4 * (1 + 20 * turn))
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as f:
                f.read()
                return True
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 410):
                return False
        except (urllib.error.URLError, TimeoutError):
            pass
    return None


def check(posts, before):
    """Mark originals that were removed: x:… becomes x!…, y:… becomes y!…, and the site then plays the library copy.
    New ones are checked at once, the others once a week. The marks survive a rebuild because they come from the last index."""
    sure = {"x": "jack/20", "y": "jNQXAC9IVRw"}      # สองอันที่รู้ว่ายังอยู่ ถ้าอันนี้ยังตอบว่าไม่อยู่ แปลว่าเราโดนกัน ไม่ใช่โพสต์หาย
    today = int(time.time() // 86400) % 7
    def one(kind):
        known = sure[kind]
        mine = [p for p in posts if p[4].startswith(kind + ":")]
        first = not any(s.startswith(kind + "!") for s in before.values())
        todo = []
        for p in mine:
            was = before.get(p[0], "")
            if was == kind + "!" + p[4][2:]:
                p[4] = was
            if first or was[2:] != p[4][2:] or p[0] % 7 == today:
                todo.append(p)
        if not todo:
            return
        if not alive(kind, known):
            print(kind, "cannot be checked from here", flush=True)
            return
        found, unsure = {}, 0
        for p in todo:
            ok = alive(kind, p[4][2:])
            if ok is None:
                unsure += 1
                if unsure > 25:
                    break
            else:
                found[p[0]] = ok
        gone = sum(not ok for ok in found.values())
        if (len(found) > 30 and gone > .8 * len(found)) or not alive(kind, known):
            print(kind, "answers look wrong, nothing changed:", gone, "of", len(found), flush=True)
            return
        for p in todo:
            if p[0] in found:
                p[4] = kind + (":" if found[p[0]] else "!") + p[4][2:]
        print(kind, "checked", len(found), "gone", gone, "unsure", unsure, flush=True)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, sure))


def main(mode):
    tags = {t["name"]: (t["count"], t["type"]) for t in get("tag.json", limit=0, order="count")}
    if len(tags) < 5000:
        sys.exit("the tag list looks wrong; keeping the last index")
    posts, before = {}, {}
    if os.path.exists("last/index.json"):
        old = json.load(open("last/index.json", encoding="utf-8"))
        before = {p[0]: p[4] for p in old["posts"]}
        for p in old["posts"] if mode != "full" else []:
            posts[p[0]] = [p[0], p[1], p[2], [old["tags"][i][0] for i in p[3]], re.sub(r"^([xy])!", r"\1:", p[4]), p[5], p[6], p[7]]

    def day(n):
        return time.strftime("%Y-%m-%d", time.gmtime(time.time() - n * 86400))

    def by(kind, n, least):
        return [t for t, (c, k) in sorted(tags.items(), key=lambda x: -x[1][0]) if k == kind and c >= least and t != "artist_unknown"][:n]

    jobs = [(f"date:>={day(21)}", 3), (f"date:>={day(90)}", 4)] + [(s, 2) for s in XS + TUBE] + [(f"{s} date:>={day(60)}", 2) for s in XS]
    if mode == "full" or not posts:
        jobs += [("", 6)] + [(s, 8) for s in XS + TUBE] + [(t, 5 if t in DEEP else 2) for t in MOTION]
        jobs += [(f"{t} {s}", 1) for t in DEEP + ["effects", "smears", "genga", "mecha"] for s in XS]
        jobs += [(f"{t} cgi", 1) for t in DEEP if t != "cgi"]
        jobs += [(t, 1) for t in dict.fromkeys(ALWAYS + by(3, 230, 60)) if t in tags] + [(t, 1) for t in by(1, 130, 90)]
    print(mode, len(jobs), "searches,", sum(n for _, n in jobs), "pages at most", flush=True)
    for q, pages in jobs:
        for page in range(1, pages + 1):
            got = get("post.json", tags=(q + " rating:s order:score").strip(), limit=100, page=page)
            for p in got:
                names = p["tags"].split()
                if p.get("rating") != "s" or p.get("status", "active") != "active" or p.get("file_ext") not in ("mp4", "webm") or p["score"] < 12 or SKIP & set(names):
                    continue
                posts[p["id"]] = [p["id"], p["score"], p["md5"], names, source(p.get("source")), p.get("width") or 0, p.get("height") or 0, 0 if p["file_ext"] == "mp4" else 1]
            if len(got) < 100 or got[-1]["score"] < 12:
                break
    keep = sorted(posts.values(), key=lambda p: -p[1])[:32000]
    check(keep, before)
    used = {}
    for p in keep:
        for t in p[3]:
            if t != "animated":
                used[t] = used.get(t, 0) + 1
    names = sorted(used, key=lambda t: -used[t])
    at = {t: i for i, t in enumerate(names)}
    os.makedirs("out", exist_ok=True)
    data = {"at": int(time.time()), "total": tags.get("animated", (0,))[0], "tags": [[t, tags.get(t, (0, 0))[1], tags.get(t, (used[t],))[0]] for t in names],
            "posts": [[p[0], p[1], p[2], [at[t] for t in p[3] if t in at], *p[4:]] for p in keep]}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    kinds = {k: sum(p[4].startswith(k) for p in keep) for k in ("x:", "x!", "y:", "y!")}
    print(len(keep), "clips,", kinds, len(names), "tags,", os.path.getsize(OUT), "bytes,", fails, "failed", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "full")
