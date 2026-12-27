"""Граф обезличенных совпадений. Связи в родословную автоматически не переносятся."""

import argparse, math, re
from collections import defaultdict
from itertools import combinations
from deskio import load, emit

EXAMPLE = {
    "root": "M1",
    "build": "GRCh37",
    "people": [
        {"id": "M1", "consent": True},
        {"id": "M2", "consent": True, "branch": "B1", "refs": ["S1"]},
        {"id": "M3", "consent": True},
        {"id": "M4", "consent": True},
    ],
    "pairs": [
        {"a": "M1", "b": "M2", "cm": 74, "segments": [[2, 2, 40]]},
        {"a": "M1", "b": "M3", "cm": 30, "segments": [[2, 5, 28]]},
        {"a": "M2", "b": "M3", "segments": [[2, 10, 35]]},
        {"a": "M1", "b": "M4"},
    ],
}


def valid(v, prefix):
    return isinstance(v, str) and re.fullmatch(prefix + "[1-9][0-9]{0,5}", v)


def intervals(items):
    # Слияние пересечений только внутри одной пары и одной хромосомы.
    by = defaultdict(list)
    for chrom, left, right in items:
        if not all(type(v) == int for v in [chrom, left, right]) or not (
            1 <= chrom <= 22 and 0 <= left < right
        ):
            raise ValueError("Недопустимые координаты")
        by[chrom].append((left, right))
    out = {}
    for k, values in by.items():
        lines = []
        for l, r in sorted(values):
            if lines and l < lines[-1][1]:
                lines[-1][1] = max(lines[-1][1], r)
            else:
                lines.append([l, r])
        out[k] = lines
    return out


def intersect(a, b):
    for chrom in sorted(a.keys() & b.keys()):
        x, y = a[chrom], b[chrom]
        i = j = 0
        while i < len(x) and j < len(y):
            l = max(x[i][0], y[j][0])
            r = min(x[i][1], y[j][1])
            if l < r:
                yield [chrom, l, r]
            if x[i][1] < y[j][1]:
                i += 1
            else:
                j += 1


def completeness(row):
    # Считаем позиции родословной, а не уникальных предков. Повторный
    # предок может занимать два места в одном поколении.
    result = []
    for n, k in enumerate(row.get("slots", []), 1):
        if n > 12 or type(k) != int or not 0 <= k <= 2**n:
            raise ValueError("Проверьте заполненность поколений")
        result.append(dict(generation=n, known=k, possible=2**n, missing=2**n - k))
    return result


def quality(pair):
    rows = pair.get("metrics", [])
    if not rows:
        return {"largest_cm": None}
    if len(rows) != len(pair.get("segments", [])):
        raise ValueError("Для каждого интервала нужна одна пара показателей")
    sizes = []
    density = []
    for (_, lo, hi), (size, markers) in zip(pair["segments"], rows, strict=True):
        if (
            type(markers) != int
            or markers < 1
            or type(size) not in (float, int)
            or not math.isfinite(size)
            or size <= 0
        ):
            raise ValueError("Проверьте длину в сМ и число маркеров")
        sizes.append(size)
        density.append(round(markers * 1_000_000 / (hi - lo), 2))
    if "cm" in pair and max(sizes) > pair["cm"]:
        raise ValueError("Участок больше общей длины")
    return dict(
        largest_cm=max(sizes), markers_per_mb=density, reported_cm=pair.get("cm")
    )


def compare(data):
    root = data["root"]
    people = {}
    profiles = {}
    coverage = {}
    details = []
    adj = defaultdict(set)
    edges = {}
    cm = {}
    if data.keys() - {"people", "root", "build", "pairs"}:
        raise ValueError("Лишние поля")
    for row in data["people"]:
        key = row["id"]
        if (
            row.keys() - {"id", "consent", "branch", "refs", "profiles", "slots"}
            or row.get("consent") is not True
            or not valid(key, "M")
            or key in people
        ):
            raise ValueError("Проверьте согласия и обезличивание")
        if "branch" in row and (not valid(row["branch"], "B") or not row.get("refs")):
            raise ValueError("Ветвь требует документа")
        if not all(valid(x, "S") for x in row.get("refs", [])):
            raise ValueError("Нужны коды документов")
        if not isinstance(row.get("profiles", []), list) or not isinstance(
            row.get("slots", []), list
        ):
            raise ValueError("Проверьте списки")
        for code in row.get("profiles", []):
            if not valid(code, "P") or code in profiles:
                raise ValueError("Профиль уже учтён или не обезличен")
            profiles[code] = key
        coverage[key] = completeness(row)
        people[key] = row
    if root not in people:
        raise ValueError("Нет корневого человека")
    for pair in data["pairs"]:
        a, b = [profiles.get(pair[x], pair[x]) for x in ("a", "b")]
        key = frozenset((a, b))
        if (
            pair.keys() - {"a", "b", "segments", "cm", "metrics"}
            or len(key) != 2
            or key in edges
            or not key <= people.keys()
        ):
            raise ValueError("Проверьте пару")
        if pair.get("segments") and data.get("build") not in ("GRCh37", "GRCh38"):
            raise ValueError("Уточните сборку")
        if "cm" in pair:
            v = pair["cm"]
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError("Проверьте сумму")
            cm[key] = v
        edges[key] = intervals(pair.get("segments", []))
        details.append(dict(pair=[a, b], **quality(pair)))
        adj[a].add(b)
        adj[b].add(a)
    groups = []
    left = adj[root].copy()
    overlaps = []
    while left:
        todo = [min(left)]
        group = set()
        while todo:
            k = todo.pop()
            if k not in left:
                continue
            left.remove(k)
            group.add(k)
            todo.extend(adj[k] & left)
        labels = sorted({people[v]["branch"] for v in group if "branch" in people[v]})
        groups.append(
            {
                "members": sorted(
                    group, key=lambda v: (-cm.get(frozenset((root, v)), 0), v)
                ),
                "documented": labels,
                "check": "сверить разные линии"
                if len(labels) > 1
                else "построить две цепочки по актам",
            }
        )
    for a in sorted(adj[root]):
        for b in sorted(adj[a] & adj[root]):
            if a >= b:
                continue
            x, y, z = [edges[frozenset(k)] for k in combinations((root, a, b), 2)]
            shared = list(intersect(intervals(intersect(x, y)), z))
            if shared:
                overlaps.append({"codes": [root, a, b], "candidate_intervals": shared})
    # Отсутствие пары означает, что сведения не поступили.
    possible = len(adj[root]) * (len(adj[root]) - 1) // 2
    known = sum(len(adj[root] & adj[k]) for k in adj[root]) // 2
    from itertools import islice

    todo = list(
        islice(
            ([a, b] for a, b in combinations(sorted(adj[root]), 2) if b not in adj[a]),
            50,
        )
    )
    return {
        "coverage": coverage,
        "metrics": details,
        "untested": possible - known,
        "check_pairs": todo,
        "groups": groups,
        "overlaps": overlaps,
        "unlinked": sorted(people.keys() - adj[root] - {root}),
        "status": "hypothesis",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", nargs="?")
    p.add_argument("--out")
    p.add_argument("--example", action="store_true")
    a = p.parse_args()
    if not a.example and not a.file:
        p.error("Укажите обезличенную выборку")
    emit(EXAMPLE if a.example else compare(load(a.file)), a.out)


if __name__ == "__main__":
    main()
