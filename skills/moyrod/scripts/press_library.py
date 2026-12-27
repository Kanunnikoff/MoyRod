"""Закрытая библиотека. Индекс отделён от книги и от журнала ручной сверки."""

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path

from evidence import require, valid_id
from names import fold
from plates import read, sha
from press_pages import extract
from reading import modern
from workspace import safe

SCHEMA = """
CREATE TABLE IF NOT EXISTS issues(
 code TEXT PRIMARY KEY,title TEXT,year INTEGER,number TEXT,source TEXT,stamp TEXT,meta TEXT,
 UNIQUE(title,year,number));
CREATE TABLE IF NOT EXISTS pages(
 id INTEGER PRIMARY KEY,issue TEXT REFERENCES issues(code),position INTEGER,locator TEXT,
 literal TEXT,blocks TEXT,quality TEXT,revised TEXT,checked INTEGER DEFAULT 0,
 UNIQUE(issue,position));
CREATE TABLE IF NOT EXISTS edits(
 id INTEGER PRIMARY KEY,page INTEGER REFERENCES pages(id),body TEXT,quality TEXT,note TEXT,
 at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(original,corrected,tokenize='unicode61 remove_diacritics 0');
CREATE VIRTUAL TABLE IF NOT EXISTS lexicon USING fts5vocab(words,'row');
CREATE TABLE IF NOT EXISTS queries(
 id INTEGER PRIMARY KEY,phrase TEXT,mode INTEGER,at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS checks(
 query INTEGER REFERENCES queries(id),page INTEGER REFERENCES pages(id),hits INTEGER,
 revision INTEGER,PRIMARY KEY(query,page));
CREATE INDEX IF NOT EXISTS by_page ON checks(page,revision);
CREATE INDEX IF NOT EXISTS by_query ON queries(phrase,mode);
CREATE INDEX IF NOT EXISTS by_edit ON edits(page);
"""
QUALITY = {"сверено", "частично", "неразборчиво", "нет текста", "не проверено"}
MAX_DISTANCE = 2
LOOKALIKES = str.maketrans("acekopxybhmtiіѣ", "асекорхуьнмтиие")
LOCATE = """SELECT p.*,i.title,i.year,i.number,i.source,i.meta FROM pages p JOIN issues i ON p.issue=i.code """
REVISION = "COALESCE((SELECT max(e.id) FROM edits e WHERE e.page=p.id),0)"


@contextmanager
def library(folder):
    require(
        folder.is_dir() and not folder.is_symlink(),
        "Сначала создайте папку исследования",
    )
    require(
        Path(__file__).resolve().parents[1]
        not in (folder.resolve(), *folder.resolve().parents),
        "Храните библиотеку вне установленного навыка",
    )
    root = safe(folder, "press")
    root.mkdir(exist_ok=True, mode=0o700)
    path = safe(root, "library.sqlite3")
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        with db:
            # Один снимок состояния для чтения, поиска и отметки изученных полос.
            db.execute("BEGIN IMMEDIATE")
            yield db


def normalize(s):
    # Убираем перенос только между буквами в соседних строках одного блока.
    body = re.sub(r"(?<=[^\W\d_])[-‐\u00ad][ \t]*\r?\n[ \t]*(?=[^\W\d_])", "", s)
    return " ".join(re.findall(r"[^\W_]+", fold(modern(body.replace("\u00ad", "")))))


def paths(base, item):
    for filename in item["files"]:
        path = safe(base, filename)
        require(path.is_file(), "Нет исходника " + filename)
        yield path


def ingest(db, manifest, models=None, lang="rus"):
    rows = read(manifest)
    require(isinstance(rows, list) and rows, "Нужен список изданий")
    result = []
    for r in rows:
        key = r["id"]
        require(
            valid_id(key)
            and type(r["year"]) is int
            and 1400 <= r["year"] <= 2100
            and all(r[k].strip() for k in ("title", "number", "source"))
            and isinstance(r["files"], list),
            "Укажите код, издание, год, номер, источник и список файлов",
        )
        base = manifest.resolve().parent
        files = list(paths(base, r))
        require(len(files) == len(set(files)), "Один файл дважды в номере")
        require(
            bool(files) != bool(r.get("missing", "").strip()),
            "Укажите либо файлы, либо причину отсутствия номера",
        )
        opts = r.get("options", {})
        signature = {**r, "hashes": [sha(f) for f in files], "lang": lang}
        if models and files:
            # Перенос исходников в новую папку сам по себе не меняет текст.
            # При смене модели повторную сверку проводим в отдельной копии.
            require(re.fullmatch(r"[\w+-]+", lang), "Проверьте код языка")
            signature["models"] = [
                sha(models / (key + ".traineddata")) for key in lang.split("+")
            ]
        meta = json.dumps(signature, ensure_ascii=False, sort_keys=True)
        stamp = hashlib.sha256(meta.encode()).hexdigest()
        old = db.execute("SELECT * FROM issues WHERE code=?", (key,)).fetchone()
        if old and old["stamp"] == stamp:
            result.append({"id": key, "repeat": True})
            continue
        if old:
            require(
                not json.loads(old["meta"])["files"]
                and files
                and all(r[k] == old[k] for k in ("title", "number", "year")),
                "Нельзя заменить изученный выпуск. Новую копию зарегистрируйте с отдельным обозначением.",
            )
            db.execute("DELETE FROM issues WHERE code=?", (key,))
        db.execute(
            "INSERT INTO issues VALUES(?,?,?,?,?,?,?)",
            (key, r["title"], r["year"], r["number"], r["source"], stamp, meta),
        )
        count = 0
        require(
            set(r.get("file_options", {})) <= set(r["files"]),
            "Настройки заданы для неизвестного файла",
        )
        for file_index, path in enumerate(files):
            local_opts = {
                **opts,
                **r.get("file_options", {}).get(r["files"][file_index], {}),
            }
            before = count
            for physical, body, blocks in extract(path, local_opts, models, lang):
                count += 1
                quality = (
                    "нет текста"
                    if not body.strip()
                    else "частично"
                    if any(b.get("unread") for b in blocks)
                    else "не проверено"
                )
                body = body if body.strip() else ""
                locator = json.dumps([file_index, physical])
                body = body.replace("\x00", "")
                pid = db.execute(
                    "INSERT INTO pages(issue,position,locator,literal,blocks,quality) VALUES(?,?,?,?,?,?)",
                    (
                        key,
                        count,
                        locator,
                        body,
                        json.dumps(blocks, ensure_ascii=False),
                        quality,
                    ),
                ).lastrowid
                db.execute(
                    "INSERT INTO words(rowid,original,corrected) VALUES(?,?,?)",
                    (pid, normalize(body), ""),
                )
            require(count > before, "В файле не найдено страниц")
            require(
                sha(path) == signature["hashes"][file_index],
                "Исходник изменился во время чтения",
            )
        require(count or not files, "Нет извлекаемых страниц")
        expected = r.get("expected", count)
        require(
            type(expected) is int and expected >= count,
            "Неверное ожидаемое число страниц",
        )
        result.append({"id": key, "pages": count})
    return result


def page(db, key, n):
    row = db.execute(LOCATE + "WHERE p.issue=? AND p.position=?", (key, n)).fetchone()
    require(row, "Неизвестная страница")
    item = dict(row)
    meta = json.loads(item.pop("meta"))
    file_index, physical = json.loads(item.pop("locator"))
    item.update(
        file=meta["files"][file_index],
        physical=physical,
        sha256=meta["hashes"][file_index],
        blocks=json.loads(row["blocks"]),
    )
    item["edits"] = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM edits WHERE page=? ORDER BY id", (item["id"],)
        )
    ]
    return item


def review(db, key, n, quality, note, body=None):
    previous = page(db, key, n)
    pid = previous["id"]
    require(
        note.strip() and quality in QUALITY,
        "Укажите результат сверки с подлинником и пояснение",
    )
    new = previous["revised"] if body is None else body
    require(new is None or new.strip(), "Исправление не должно быть пустым")
    db.execute(
        "INSERT INTO edits(page,body,quality,note) VALUES(?,?,?,?)",
        (pid, new, quality, note),
    )
    db.execute(
        "UPDATE pages SET revised=?,quality=?,checked=? WHERE id=?",
        (new, quality, quality == "сверено", pid),
    )
    db.execute(
        "UPDATE words SET corrected=? WHERE rowid=?", (normalize(new or ""), pid)
    )
    return page(db, key, n)


def distance(a, b, limit):
    # Полоса динамического программирования вокруг главной диагонали.
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = {k: k for k in range(limit + 1)}
    for i, x in enumerate(a, 1):
        row = {0: i}
        for j in range(max(1, i - limit), min(len(b), i + limit) + 1):
            row[j] = min(
                prev.get(j, limit) + 1,
                row.get(j - 1, limit) + 1,
                prev.get(j - 1, limit + 1) + (x != b[j - 1]),
            )
        prev = row
    return prev.get(len(b), limit + 1)


def candidates(db, phrase, mode):
    yield phrase, "поисковая форма", 0
    if mode:
        require(
            " " not in phrase and 4 <= len(phrase) <= 64,
            "Для нечёткого поиска укажите одну фамилию от 4 до 64 букв",
        )
        for (term,) in db.execute(
            "SELECT term FROM lexicon WHERE length(term) BETWEEN ? AND ?",
            (len(phrase) - mode, len(phrase) + mode),
        ):
            if term == phrase:
                continue
            cost = distance(term, phrase, mode)
            if term.translate(LOOKALIKES) == phrase.translate(LOOKALIKES):
                yield term, "похожие знаки", cost
            elif cost <= mode:
                yield term, "сходное написание", cost


def search(db, term, mode=0, context=()):
    phrase = normalize(term)
    require(
        phrase and len(phrase) <= 256 and 0 <= mode <= MAX_DISTANCE, "Проверьте запрос"
    )
    hits = defaultdict(list)
    for variant, reason, cost in candidates(db, phrase, mode):
        # Запрос состоит только из нормализованных слов. Операторы FTS
        # из пользовательской строки никогда не интерпретируются как выражения.
        for r in db.execute(
            """SELECT rowid,snippet(words,-1,'‹','›','…',23) AS excerpt,
          highlight(words,0,'‹','›') AS raw, highlight(words,1,'‹','›') AS fixed
          FROM words WHERE words MATCH ?""",
            ('"' + variant + '"',),
        ):
            hits[r[0]].append(
                {
                    "match": variant,
                    "reason": reason,
                    "distance": cost,
                    "context": r[1],
                    "layers": [
                        label
                        for label, s in zip(
                            ("исходный", "исправленный"), r[2:], strict=True
                        )
                        if "‹" in s
                    ],
                }
            )
    qid = db.execute(
        "INSERT INTO queries(phrase,mode) VALUES(?,?)", (phrase, mode)
    ).lastrowid
    output = []
    checked = []
    for r in db.execute(
        "SELECT p.id,p.issue,p.position,p.quality,i.title,i.year,i.number,i.source,"
        + REVISION
        + " AS revision FROM pages p JOIN issues i ON i.code=p.issue WHERE length(trim(p.literal))>0 OR p.revised IS NOT NULL ORDER BY i.year,p.issue,p.position"
    ):
        found = hits.get(r["id"], [])
        checked.append((qid, r["id"], len(found), r["revision"]))
        if found:
            # Контекст относится только к окну совпадения. Он влияет на очередь
            # проверки, но не подтверждает личность и не скрывает других тёзок.
            clues = [
                term
                for term in context
                if normalize(term)
                and any(
                    " " + normalize(term) + " " in " " + normalize(v["context"]) + " "
                    for v in found
                )
            ]
            output.append({**dict(r), "variants": found, "clues": clues})
    output.sort(
        key=lambda row: (
            min(v["distance"] for v in row["variants"]),
            -len(row["clues"]),
            row["quality"] != "сверено",
        )
    )
    db.executemany("INSERT INTO checks VALUES(?,?,?,?)", checked)
    total = db.execute("SELECT count(*) FROM pages").fetchone()[0]
    return {
        "query": term,
        "searched": len(checked),
        "without_text": total - len(checked),
        "candidates": output,
    }


def report(db, terms=(), mode=0):
    years = defaultdict(
        lambda: {
            "found": 0,
            "missing": 0,
            "reviewed": 0,
            "pages": 0,
            "checked": 0,
            "matched_pages": 0,
            "pending": 0,
        }
    )
    issues = []
    for issue in db.execute("SELECT * FROM issues ORDER BY year,title,number"):
        meta = json.loads(issue["meta"])
        key = issue["code"]
        pages = list(
            db.execute(
                "SELECT p.position,p.quality,p.checked,EXISTS(SELECT 1 FROM checks c WHERE c.page=p.id AND hits>0 AND revision="
                + REVISION
                + ") AS hit FROM pages p WHERE p.issue=? ORDER BY position",
                (key,),
            )
        )
        todo = [r[0] for r in pages if not r["checked"]]
        gap = meta.get("expected", len(pages)) - len(pages)
        stats = years[(issue["title"], issue["year"])]
        stats["found"] += bool(pages)
        stats["missing"] += not pages
        stats["reviewed"] += bool(pages) and not todo and not gap
        stats["pages"] += len(pages)
        stats["checked"] += len(pages) - len(todo)
        stats["matched_pages"] += sum(p["hit"] for p in pages)
        stats["pending"] += sum(p["hit"] and not p["checked"] for p in pages)
        issues.append(
            {
                "id": key,
                "source": issue["source"],
                "missing": meta.get("missing", ""),
                "gap": gap,
                "todo": todo,
                "quality": {r[0]: r[1] for r in pages},
                "matched": [r[0] for r in pages if r["hit"]],
                "number": issue["number"],
                "year": issue["year"],
                "title": issue["title"],
            }
        )
    prior = {
        (r[0], r[1]) for r in db.execute("SELECT DISTINCT phrase,mode FROM queries")
    }
    wanted = prior | {(normalize(t), mode) for t in terms if normalize(t)}
    queue = []
    for phrase, degree in sorted(wanted):
        require(phrase, "Пустой запрос")
        # Новая фамилия, новый выпуск или правка страницы ставят её в очередь.
        rows = db.execute(
            "SELECT p.issue,p.position FROM pages p WHERE NOT EXISTS(SELECT 1 FROM checks c JOIN queries q ON q.id=c.query WHERE q.phrase=? AND q.mode=? AND c.page=p.id AND c.revision="
            + REVISION
            + ") ORDER BY p.issue,p.position",
            (phrase, degree),
        )
        by_issue = defaultdict(list)
        for key, n in rows:
            by_issue[key].append(n)
        if by_issue:
            queue.append({"term": phrase, "distance": degree, "pages": dict(by_issue)})
    details = [
        dict(row)
        for row in db.execute(
            "SELECT q.phrase,q.mode,p.issue,COUNT(*) AS pages,SUM(c.hits>0) AS matched_pages FROM queries q JOIN checks c ON q.id=c.query JOIN pages p ON p.id=c.page WHERE c.revision="
            + REVISION
            + " AND q.id=(SELECT MAX(other.id) FROM queries other WHERE other.phrase=q.phrase AND other.mode=q.mode) GROUP BY q.id,p.issue"
        )
    ]
    return {
        "coverage": details,
        "years": [{"title": k[0], "year": k[1], **v} for k, v in years.items()],
        "issues": issues,
        "searched": sorted(prior),
        "queue": queue,
    }
