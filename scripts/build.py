"""Build index.html (GitHub Pages) and the bare artifact page from template.html + data/site.json."""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from series_rules import ORDER, families  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEAD = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '<meta name="referrer" content="no-referrer">\n')


def _norm(s):
    return re.sub(r"（[^（）]*）|\s", "", s).upper()


def _row_units(l):
    """The By series tab's units: each row's top 5 and each series' own tier list."""
    out = {}
    for r in l["rows"]:
        out[r["label"]] = r["units"]
        for k, v in (r.get("tiers") or {}).items():
            out[r["label"] + " " + k] = v
    return out


def find_icon(icons, name):
    """Game8 spells some series differently in the unit data and the series list; match loosely."""
    if name in icons:
        return icons[name]
    n = _norm(name)
    norm = {_norm(k): v for k, v in icons.items()}
    if n in norm:
        return norm[n]
    best = max((k for k in norm if k and n.startswith(k)), key=len, default=None)
    return norm[best] if best else None


def series_meta(data):
    """English series families and a Game8 series icon for every unit on the site."""
    path = ROOT / "data/series.json"
    if not path.exists():
        return
    series = json.loads(path.read_text())
    names = {u["n"] for l in data["lists"]
             for g in (l["groups"].values() if "groups" in l else
                       [_row_units(l)] if "rows" in l else [l["tiers"]])
             for v in g.values() for u in v}
    ser, used = {}, set()
    for n in sorted(names):
        jp = series["units"].get(n, [])
        fams = families(jp)
        icons = []
        for s in jp:
            i = find_icon(series["icons"], s)
            if i and i not in [x[0] for x in icons]:
                icons.append([i, (families([s]) or [s])[0]])
        if fams:
            ser[n] = {"f": fams, "i": icons[0][0] if icons else None, "is": icons}
            used.update(fams)
    data["ser"] = ser
    data["fams"] = [f for f in ORDER if f in used]


def soshage_meta(data):
    """Official English names, thumbnails and series logos from soshage.com, keyed by the site's unit name.

    A unit gets the same soshage match on every tab; EX versions stay separate from their SSR versions.
    """
    path = ROOT / "data/soshage.json"
    if not path.exists():
        return
    from soshage import Soshage, thumb, logo, RARITY, ROLE
    S = Soshage.from_cache(path)
    series = {s["id"]: s for s in S.series}
    names = json.loads((ROOT / "data/names.json").read_text())
    jp_of = {}
    for jp, en in names.items():
        jp_of.setdefault(en, []).append(jp)
    sos, used, missing, done = {}, set(), [], {}
    gpath = ROOT / "data/series.json"
    gseries = json.loads(gpath.read_text())["units"] if gpath.exists() else {}
    by_ja = {_norm(s["ja"]): s for s in S.series if s.get("ja")}
    tag_ja = {_norm(t["ja"]): t for t in getattr(S, "tags", []) if t.get("ja")}
    for l in data["lists"]:
        if "rows" in l and l["id"] == "bytag":
            for r in l["rows"]:
                # Game8's tag name -> soshage's English tag name
                t = tag_ja.get(_norm(r["s"])) or tag_ja.get(_norm(r["s"] + "シリーズ"))
                r["en"] = t["en"] if t else r["label"]
                r["img"] = None
        elif "rows" in l:
            for r in l["rows"]:
                # Game8's series name -> soshage's English name and logo
                s = by_ja.get(_norm(r["s"]))
                r["en"] = r.get("fam") or (s["en"] if s else r["label"])
                r["img"] = logo(s) if s and s.get("logo") else (f"https://img.game8.jp/{r['logo']}/show" if r.get("logo") else None)
        for gname, g in (l["groups"].items() if "groups" in l else
                         [("", _row_units(l))] if "rows" in l else [("", l["tiers"])]):
            for v in g.values():
                for u in v:
                    tags = u["t"].split()
                    ex = "EX" in tags or (l["id"] == "strongest" and "UR" not in tags)
                    ur = not ex and "UR" in tags
                    typ = next((t for t in tags if t in ROLE), gname or None)
                    role = ROLE.get(typ)
                    # The same English name can be an EX, a UR and one or two SSR units with different types.
                    key = "|".join([u["n"], "EX" if ex else "UR" if ur else "", typ or ""])
                    u["k"] = key
                    if key in done:
                        continue
                    want = 5 if ex or "UR" in tags else next((RARITY[t] for t in tags if t in RARITY), None)
                    cands = sorted(jp_of.get(u["n"], []), key=lambda j: ("EX" in j) != ex)
                    m = next((m for m in (S.match(j, want, role=role, close=False) for j in cands) if m), None)
                    if ur and (not m or m["rarity"] != 5):
                        # soshage lists rarity-5 units under their "(EX)" name
                        m = next((x for x in (S.match(re.sub(r"[（(][^（(]*[)）]$", "", re.sub(r"画像$", "", j)) + "（EX）", 5, role=role, close=False)
                                              for j in cands) if x), m)
                    if m and ex and not m["en"].endswith("(EX)"):
                        m = next((x for x in (S.match(re.sub(r"画像$", "", j) + "（EX）", 5, role=role, close=False) for j in cands) if x), m)
                    if m and not ex and not ur and m["en"].endswith("(EX)"):
                        m = next((x for x in (S.match(j, want or 4, role=role, close=False) for j in cands) if x and not x["en"].endswith("(EX)")), m)
                    if m and (ex or ur) and m["rarity"] != 5:
                        m = None  # soshage only has a lower-rarity version so far
                    done[key] = True
                    if not m:
                        # Not on soshage yet: keep Game8's picture and use Game8's series, matched by Japanese name.
                        jp_series = gseries.get(u["n"], [])
                        ss = [by_ja[_norm(j)] for j in jp_series if _norm(j) in by_ja]
                        missing.append(u["n"])
                        if ss:
                            used.update(s["id"] for s in ss)
                            sos[key] = {"n": u["n"], "th": f"https://img.game8.jp/{u['i']}/show", "r": want or 5,
                                        "s": [[s["en"], logo(s)] for s in ss]}
                        continue
                    ss = [series[i] for i in m["series"] if i in series]
                    if not ss:
                        missing.append(u["n"])
                    used.update(s["id"] for s in ss)
                    sos[key] = {"n": re.sub(r"\s*\(EX\)$", "", m["en"]), "th": thumb(m), "r": m["rarity"], "ro": m.get("role"), "a": m.get("acq"), **({"fa": 1} if m.get("fa") else {}),
                                "s": [[s["en"], logo(s)] for s in ss]}
    data["sos"] = sos
    data["sosSeries"] = sorted({series[i]["en"] for i in used}, key=lambda x: x.casefold())
    data["sosMissing"] = missing


TIER_ORDER = ["SSS", "SS", "S", "A", "B", "C", "D"]


def extra_series_rows(data, min_units=3):
    """Game8's series table covers only some series. Add a row for every other series family
    (the same families as the series filter) that has at least min_units units on the site,
    ranked from this site's own lists: UR/EX units by their UR tier first, then SSR units by
    their SSR tier. These rows have no Game8 page."""
    lists = {l["id"]: l for l in data["lists"]}
    bys = lists.get("byseries")
    gpath = ROOT / "data/series.json"
    if not bys or not gpath.exists():
        return
    gseries = json.loads(gpath.read_text())["units"]
    bys["rows"] = [r for r in bys["rows"] if not r.get("auto")]
    have = {f for r in bys["rows"] for f in families([r["s"]])}
    ranked = []  # (group, tier index, order seen, tier, unit)
    for gi, lid in enumerate(("strongest", "ssr")):
        for tier, units in (lists.get(lid, {}).get("tiers") or {}).items():
            for u in units:
                u = dict(u)
                if lid == "ssr" and not any(x in u["t"].split() for x in ("SSR", "SR", "UR", "EX")):
                    u["t"] = ("SSR " + u["t"]).strip()
                ranked.append((gi, TIER_ORDER.index(tier) if tier in TIER_ORDER else 9, len(ranked), tier, u))
    ranked.sort(key=lambda x: x[:3])
    per = {}
    for _, _, _, tier, u in ranked:
        jp = gseries.get(u["n"], [])
        for f in families(jp):
            if f in have:
                continue
            row = per.setdefault(f, {"seen": set(), "list": [], "jp": {}})
            if (u["n"], u["t"]) in row["seen"]:
                continue
            row["seen"].add((u["n"], u["t"]))
            row["list"].append((tier, u))
            for j in jp:
                if families([j]) == [f]:
                    row["jp"][j] = row["jp"].get(j, 0) + 1
    for f in ORDER:
        row = per.get(f)
        if not row or len(row["list"]) < min_units:
            continue
        tiers = {}
        for tier, u in row["list"]:
            tiers.setdefault(tier, []).append(u)
        main = max(row["jp"], key=row["jp"].get) if row["jp"] else f  # its most common series, for the logo
        bys["rows"].append({"s": main, "label": f, "fam": f, "logo": None, "page": None, "auto": 1,
                            "units": [u for _, u in row["list"][:5]],
                            "tiers": {k: tiers[k] for k in TIER_ORDER if k in tiers}})
    if any(r.get("auto") for r in bys["rows"]):
        bys["about"] = bys["about"] + ["Game8 only ranks some series. The rows after SEED Destiny cover the rest: "
                                       "they are built from this site's own tiers, UR and EX units first, then SSR units."]


def page(template="template.html"):
    data = json.loads((ROOT / "data/site.json").read_text())
    extra_series_rows(data)
    series_meta(data)
    soshage_meta(data)
    if data.get("sosMissing"):
        print("no soshage match:", ", ".join(sorted(set(data["sosMissing"]))))
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = (ROOT / template).read_text()
    assert tpl.count("/*DATA*/") == 1
    return tpl.replace("/*DATA*/", blob)


def full_doc(s):
    i = s.index("</style>") + len("</style>")
    return (HEAD + s[:i]
            + "\n<style>body{margin:0;font-size:14px}img{max-width:100%}[hidden]{display:none!important}</style>\n</head>\n<body>\n"
            + s[i:] + "\n</body>\n</html>\n")


def main():
    s = page()
    (ROOT / "artifact.html").write_text(s)
    (ROOT / "index.html").write_text(full_doc(s))
    if (ROOT / "template-preview.html").exists():
        (ROOT / "preview.html").write_text(full_doc(page("template-preview.html")))


if __name__ == "__main__":
    main()
