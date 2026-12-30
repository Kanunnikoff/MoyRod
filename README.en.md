# MoyRod · Family history across the Russian Empire and USSR

[Русский](README.md) · [English instructions for your assistant](skills/moyrod/references/international.md#english-operating-instructions)

Turn family recollections into a documented tree and a private illustrated book. Start with one relationship. A useful first result can be a verified birth record, an unresolved contradiction or a precise list of missing pages.

## Try it

Download [the fictional family](https://github.com/Kanunnikoff/MoyRod/releases/latest/download/MoyRod-Demo.zip) and open index.htm locally. The sample interface and many research notes are in Russian. The example contains no real family records.

- For an assistant that supports Agent Skills, download [MoyRod.zip](https://github.com/Kanunnikoff/MoyRod/releases/latest/download/MoyRod.zip) and install the moyrod folder in its skills directory. Open a fresh session.
- In a text chat, attach the [English instructions](skills/moyrod/references/international.md) and the relevant guides from [MoyRod-Modules.zip](https://github.com/Kanunnikoff/MoyRod/releases/latest/download/MoyRod-Modules.zip). Ask for an English answer.
- For local work, use Python 3.10 or later. In the extracted moyrod folder create a virtual environment, install `python -m pip install -r scripts/requirements.txt` and run `python -m playwright install chromium` if you need the PDF renderer. Install dependencies only with permission. Run `python scripts/studio.py doctor` and `python scripts/studio.py demo ../sample-family` in a new location.

> Use MoyRod to identify the parents of a schoolteacher born around 1890. Start by asking what we know. Keep living people anonymous. Show the free sources you intend to check and explain the first unresolved link. Do not send messages or spend money.

## Research and limits

Use the [command index](skills/moyrod/references/paths.md) to investigate a parish, compare households, review old handwriting, prepare an archive inquiry or check GEDCOM sources. Coverage includes FamilySearch, VGD, Russian archival guides, military databases, regional archives, libraries and local institutions. Access varies. Some services require your own browser session. An inaccessible record must stay unresolved.

Before suggesting contact with a military authority, the assistant considers potential consequences for the person making the inquiry, including conscription or mobilization. If the risk is unclear, it asks for clarification first and suggests alternative sources. Browsing public historical records requires no personal military details.

Keep your project outside the installation directory and version control. Never upload private trees or DNA files to public services. Research notes, review pages and logs may identify people even when the public book hides them. Review every export. No command guarantees identification, archive access or scheduled monitoring.

[MIT license](LICENSE)

## Research desk

Run `python scripts/studio.py mission D --place Vilnius --year 1890 --out D/plan.json`. Review the routes, then resume with `mission D --resume D/plan.json --file notes.csv --out D/results.json`. The Materials section in index.htm searches the private project and reads the results locally. Repeated files are detected by content. No record is promoted to a relative automatically.

Use `proofdesk D --out D/review.htm` to review links and export decisions. Use `international en --parallel ru` for a bilingual introduction. The full guides cover regional search, data exchange, evidence assessment, budget and privacy. [First steps](skills/moyrod/references/firststeps.md) explains installation checks and the offline exercise.

## Languages

Run `python scripts/studio.py international en --manual` for the command guide. Replace en with ru, uk, pl or de. Use `--desk D --out D/search.htm` for local search and `proofdesk D --lang en --out D/review.htm` for evidence review. Keep both private. Detailed reference texts are mostly in Russian.
