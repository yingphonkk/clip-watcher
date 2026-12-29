import json, time, urllib.request, urllib.parse, os
UA = "ClipWatcher/1.0 (+https://github.com/yingphonkk/clip-watcher; personal animation reference index)"
def get(path, **q):
    r = urllib.request.Request("https://www.sakugabooru.com/" + path + "?" + urllib.parse.urlencode(q), headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)
os.makedirs("data", exist_ok=True)
out = {}
try:
    tags = get("tag.json", limit=0, order="count")
    out["tags_total"] = len(tags)
    json.dump([[t["name"], t["count"], t["type"]] for t in tags if t["count"] >= 15], open("data/tags_probe.json", "w"), separators=(",", ":"))
    time.sleep(2)
    for q in ["order:score", "cgi order:score", "western order:score", "source:https://twitter.com* order:score", "source:https://x.com* order:score", "source:https://www.youtube.com* order:score", "source:https://youtu.be* order:score", "arcane order:score", "walk_cycle order:score", "animals order:score", "rating:s order:score"]:
        p = get("post.json", tags=q, limit=100)
        out[q] = [[x["id"], x["score"], x["rating"], x["file_ext"], x["source"], x["tags"]] for x in p]
        time.sleep(2)
except Exception as e:
    out["error"] = repr(e) + " " + (e.read().decode(errors="replace")[:500] if hasattr(e, "read") else "")
json.dump(out, open("data/probe.json", "w"), ensure_ascii=False, separators=(",", ":"))
