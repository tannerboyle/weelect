"""Readable official profile URLs: /official/<state>/<name-slug>.

Covers every member of Congress (data/legislators-current.json) and every state legislator / mayor in
data/state_people.json. Slugs are deterministic: lowercase ASCII kebab-case of the display name, with diacritics
stripped. If two or more people in the same state share a base slug, each gets an office suffix
(-us-senate, -us-house, -state-senate, -state-house, -legislature, -mayor); if that still collides, a short piece of
their stable ID is appended. Legacy /official/fed/<bioguide> and /official/st/<pid> URLs 301-redirect here.
"""
import json, os, re, unicodedata

ROOT = os.path.dirname(os.path.abspath(__file__))


def slugify(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    for a, b in (("\u0142", "l"), ("\u0141", "L"), ("\u00f8", "o"), ("\u00d8", "O"), ("\u0111", "d"), ("\u00e6", "ae"), ("\u00df", "ss")):
        s = s.replace(a, b)
    s = s.encode("ascii", "ignore").decode().lower()
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s)).strip("-")


def _fed_name(l):
    return l["name"].get("official_full") or f'{l["name"]["first"]} {l["name"]["last"]}'


def _short_id(kind, pid):
    return slugify(pid)[:8] if kind == "st" else slugify(pid)


def build(fed, state):
    """Returns (by_key, by_path, stats). by_key: (kind, id) -> (state, slug); by_path: (state, slug) -> (kind, id)."""
    people = []
    for l in fed:
        t = l["terms"][-1]
        people.append(("fed", l["id"]["bioguide"], t["state"].lower(), slugify(_fed_name(l)),
                       "us-senate" if t["type"] == "sen" else "us-house"))
    for p in state:
        rt = (p.get("roles") or [{}])[0].get("type", "")
        suffix = {"upper": "state-senate", "lower": "state-house", "legislature": "legislature", "mayor": "mayor"}.get(rt, slugify(rt) or "official")
        people.append(("st", p["id"], p["state"].lower(), slugify(p["name"]), suffix))

    groups = {}
    for x in people:
        groups.setdefault((x[2], x[3]), []).append(x)

    assigned = {}
    stats = {"people": len(people), "colliding_groups": 0, "disambiguated_by_office": 0, "disambiguated_by_id": 0}
    taken = set()
    # unique base slugs first
    for (state_code, base), members in groups.items():
        if len(members) == 1:
            kind, pid = members[0][0], members[0][1]
            assigned[(kind, pid)] = (state_code, base)
            taken.add((state_code, base))
    for (state_code, base), members in groups.items():
        if len(members) == 1:
            continue
        stats["colliding_groups"] += 1
        candidates = {}
        for kind, pid, _, _, suffix in members:
            candidates[(kind, pid)] = f"{base}-{suffix}"
        counts = {}
        for c in candidates.values():
            counts[c] = counts.get(c, 0) + 1
        for kind, pid, _, _, suffix in members:
            c = candidates[(kind, pid)]
            if counts[c] == 1 and (state_code, c) not in taken:
                stats["disambiguated_by_office"] += 1
            else:
                c = f"{c}-{_short_id(kind, pid)}"
                n = 2
                while (state_code, c) in taken:
                    c = f"{c}-{n}"
                    n += 1
                stats["disambiguated_by_id"] += 1
            assigned[(kind, pid)] = (state_code, c)
            taken.add((state_code, c))
    by_path = {v: k for k, v in assigned.items()}
    stats["unique_paths"] = len(by_path)
    return assigned, by_path, stats


def _load(name):
    with open(os.path.join(ROOT, "data", name)) as f:
        return json.load(f)


BY_KEY, BY_PATH, STATS = build(_load("legislators-current.json"), _load("state_people.json"))
STATES = {s for s, _ in BY_PATH}


def path_for(kind, pid):
    v = BY_KEY.get((kind, pid))
    return f"/official/{v[0]}/{v[1]}" if v else None


def lookup(state, slug):
    return BY_PATH.get((state, slug))
