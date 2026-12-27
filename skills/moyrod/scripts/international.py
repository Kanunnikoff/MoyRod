"""Параллельные вопросы на языке собеседника."""

import argparse
from pathlib import Path
from deskio import load, save
from html import escape
import json, re

LANG = load(Path(__file__).resolve().parents[1] / "assets/welcome.json")


def card(language, parallel=None):
    first = LANG[language]
    if not parallel:
        return "\n\n".join(first)
    return "\n\n".join(a + "\n" + b for a, b in zip(first, LANG[parallel], strict=True))


LOCAL = load(Path(__file__).resolve().parents[1] / "assets/local.json")


def terms(lang):
    return LOCAL[lang]["terms"]


def translate(template, lang):
    words = terms(lang)
    words = {
        **words,
        "МОЙ РОД": "MoyRod",
        "ЛИЧНЫЙ АРХИВ": words["Личный архив"].upper(),
    }
    pattern = "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
    return re.sub(
        pattern, lambda m: words[m[0]], template.replace('lang="ru"', f'lang="{lang}"')
    )


def manual(lang):
    sections = [
        terms(lang)["Замените D на папку проекта. Добавьте --help к любой команде."]
    ]
    for commands, desc in LOCAL[lang]["topics"].items():
        sections.append(commands + "\n" + desc)
    return "\n\n".join(sections)


def desk(book, lang):
    from mission import index

    t = terms(lang)
    # Список не содержит писем. Все сведения о семье передаём только как
    # экранированный текст. Код страницы не получает произвольных адресов.
    entries = [[t[group], title, body, pid] for group, title, body, pid in index(book)]
    data = json.dumps(entries, ensure_ascii=False).replace("<", r"\u003c")
    options = "".join(
        f"<option>{escape(v)}</option>" for v in dict.fromkeys(x[0] for x in entries)
    )
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>{escape(book.d["title"])}</title>
<style>
body{{margin:auto;max-width:1040px;padding:4%;background:#faf6ee;color:#163e36;font:17px/1.55 system-ui;overflow-wrap:anywhere}}
h1,h2{{font:normal clamp(2rem,5vw,3.4rem)/1.1 Georgia,serif;margin:1rem 0}}
input,select,details,button{{border:1px solid #cec9bc;background:white;border-radius:.6rem;padding:.75rem;margin:.35rem 0;font:inherit;color:inherit;box-sizing:border-box;max-width:100%}}
input{{width:min(100%,30rem)}}summary,button{{cursor:pointer}}a{{color:#19554a}}
small{{color:#8a5929}}pre{{font:inherit;white-space:pre-wrap}}
</style><body><small>MoyRod · {t["Личный архив"]}</small>
<h1>{escape(book.d["title"])}</h1><a href="book.htm">{t["Открыть книгу"]} ↗</a> · <a href="book.pdf">PDF</a>
<p>{t["Сохраните эту страницу рядом с book.htm. Личные материалы остаются в этом браузере."]}</p>
<details><summary>{t["Руководство"]}</summary><pre>{escape(manual(lang))}</pre></details>
<details><summary>{t["Начало"]}</summary><pre>{escape(card(lang))}</pre></details>
<h2>{t["Поиск"]}</h2>
<input type="search" id="q" aria-label="{t["Поиск"]}" placeholder="{t["Имя, место или шифр"]}">
<select id="group" aria-label="{t["Отбор"]}"><option value="">{t["Все разделы"]}</option>{options}</select>
<p role="status">{t["Результаты"]} · <span id="count"></span></p><main></main>
<script type="application/json" id="rows">{data}</script>
<script>
const el=id=>document.getElementById(id), rows=JSON.parse(el("rows").textContent);
const fold=s=>s.toLowerCase().normalize("NFC").replace(/[ёѣ]/g,"е").replaceAll("і","и").replaceAll("ъ","");
function show(){{
 const query=fold(el("q").value).trim().split(/\\s+/), group=el("group").value;
 const box=document.querySelector("main");box.replaceChildren();
 for(const [kind,title,body,pid] of rows){{
  if((group && kind!==group)|| !query.every(q=>fold(title+" "+body).includes(q)))continue;
  const item=document.createElement("details"), label=document.createElement("summary");
  label.textContent=kind+" · "+title; item.append(label,document.createTextNode(body));
  if(pid){{const a=document.createElement("a");a.href="book.htm#person-"+encodeURIComponent(pid);a.textContent=" ↗ "+title;item.append(a)}}
  box.append(item)
 }}
 el("count").textContent=box.childElementCount
}}
el("q").oninput=el("group").onchange=show;show()
</script></body></html>"""


def main():
    p = argparse.ArgumentParser(description="MoyRod · Questions for a family interview")
    p.add_argument("language", choices=LANG)
    p.add_argument("--parallel", choices=LANG)
    p.add_argument("--desk", type=Path)
    p.add_argument("--out")
    p.add_argument("--manual", action="store_true")
    a = p.parse_args()
    if a.desk:
        from book import read_project

        if not a.out:
            p.error("--out")
        save(a.out, desk(read_project(a.desk)[0], a.language))
        return
    if a.manual:
        print(manual(a.language))
        return
    print(card(a.language, a.parallel))


if __name__ == "__main__":
    main()
