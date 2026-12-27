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


def library(lang):
    """Личные папки не читаем. Текст справочников не исполняется как HTML."""
    root = Path(__file__).resolve().parents[1] / "references"
    guides = {
        p.stem: p.read_text(encoding="utf-8")
        for p in sorted(root.glob("*.md"))
        if p.is_file() and not p.is_symlink()
    }
    src = json.dumps(guides, ensure_ascii=False).replace("<", r"\u003c")
    label = {
        "ru": [
            "Оригинал",
            "Перевести",
            "Для перевода нужна установленная языковая пара. Получите перевод у помощника.",
            "Черновой перевод",
        ],
        "en": [
            "Original",
            "Translate",
            "Language pair unavailable. Ask your assistant to translate this section.",
            "Machine translation",
        ],
        "uk": [
            "Оригінал",
            "Перекласти",
            "Мовна пара недоступна. Попросіть помічника перекласти розділ.",
            "Машинний переклад",
        ],
        "pl": [
            "Oryginał",
            "Przetłumacz",
            "Brak pary językowej. Poproś asystenta o przekład rozdziału.",
            "Tłumaczenie maszynowe",
        ],
        "de": [
            "Original",
            "Übersetzen",
            "Sprachpaar fehlt. Den Assistenten um Übersetzung bitten.",
            "Maschinelle Übersetzung",
        ],
    }[lang]
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>MoyRod · {terms(lang)["Руководство"]}</title>
<style>body{{margin:auto;max-width:1200px;padding:4%;font:17px/1.55 system-ui;background:#faf6ee;color:#183930}}button,select{{font:inherit;padding:8px;max-width:100%}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:2em}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}}section{{min-width:0}}</style>
<h1>{terms(lang)["Руководство"]} · MoyRod</h1><details><summary>{terms(lang)["Начало"]}</summary><pre>{escape(manual(lang))}</pre></details>
<select aria-label="{terms(lang)["Руководство"]}" id="topic"></select> <button id="go">{label[1]}</button><p id="notice" role="status"></p>
<main><section><h2>{label[0]}</h2><pre lang="ru" id="source"></pre></section><section><h2>{label[3]}</h2><pre id="copy"></pre></section></main>
<script id="data" type="application/json">{src}</script>
""" + r"""
<script>
const el=id=>document.getElementById(id), data=JSON.parse(el("data").textContent);
const topic=el("topic"), go=el("go"), lang=document.documentElement.lang;
for(const [id,body] of Object.entries(data))topic.add(new Option(id+" · "+body.split("\n")[0],id));
topic.onchange=()=>{el("source").textContent=data[topic.value];el("copy").textContent="";el("notice").textContent=""};
topic.value="paths";topic.onchange();
go.onclick=async()=>{
 const translators=[];
 go.disabled=topic.disabled=true;
 try{
  const chain=lang==="ru"?[]:lang==="en"?[["ru","en"]]:[["ru","en"],["en",lang]];
  for(const [sourceLanguage,targetLanguage] of chain){
   const options={sourceLanguage,targetLanguage};
   if(!window.Translator||await Translator.availability(options)!=="available")throw Error();
   translators.push(await Translator.create(options));
  }
  const lines=data[topic.value].split("\n");let fenced=false;
  const result=[];
  for(const [i,line] of lines.entries()){
   el("notice").textContent=(i+1)+" / "+lines.length;
   if(/^\s*(~~~|```)/.test(line))fenced=!fenced;
   const parts=line.split(/(`[^`]*`|https?:\/\/[^\s)]+|\]\([^)]+\))/g);
   if(!fenced)for(let j=0;j<parts.length;j+=2){
    if(!/[а-яё]/i.test(parts[j]))continue;
    for(const engine of translators)parts[j]=await engine.translate(parts[j]);
   }
   result.push(parts.join(""));
  }
  el("copy").textContent=result.join("\n");
 }catch{el("notice").textContent=FAILURE}
 finally{for(const engine of translators)engine.destroy();go.disabled=topic.disabled=false}
}
</script></html>""".replace("FAILURE", json.dumps(label[2]))


def main():
    p = argparse.ArgumentParser(description="MoyRod · Questions for a family interview")
    p.add_argument("language", choices=LANG)
    p.add_argument("--parallel", choices=LANG)
    p.add_argument("--desk", type=Path)
    p.add_argument("--out")
    p.add_argument("--manual", action="store_true")
    p.add_argument("--library", action="store_true")
    a = p.parse_args()
    if a.library:
        if not a.out or a.desk:
            p.error("--library --out FILE")
        save(a.out, library(a.language))
        return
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
