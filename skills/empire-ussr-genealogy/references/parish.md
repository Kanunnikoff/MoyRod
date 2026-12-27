# Работа с приходскими документами

Прочти [методику](church.md). Все операции локальные. Команды читают уже внесённые выписки. Снимки сначала обрабатывай средствами главы о рукописях. Для наглядности ниже S указывает на каталог навыка, D на новую папку вымышленной семьи. В рабочем проекте пропусти demo.

```sh
python "$S/scripts/parish.py" "$D" demo
python "$S/scripts/parish.py" "$D" guide Польша
python "$S/scripts/parish.py" "$D" report
python "$S/scripts/parish.py" "$D" search Рощина --role godparent
python "$S/scripts/parish.py" "$D" compare BirthA BirthB
python "$S/scripts/parish.py" "$D" places L1 1912 --faith Православие
python "$S/scripts/parish.py" "$D" maiden P7
python "$S/scripts/parish.py" "$D" names Георгий
python "$S/scripts/parish.py" "$D" terms восприем
python "$S/scripts/parish.py" "$D" easter 1912 julian --offset 3
python "$S/scripts/parish.py" "$D" latin 1895 7bris 12 gregorian
python "$S/scripts/parish.py" "$D" world 7208 1 1 september
python "$S/scripts/parish.py" "$D" alternatives marriage
python "$S/scripts/parish.py" "$D" export "$D/tables" --gedcom "$D/parish-selection.json"
python "$S/scripts/book.py" "$D" --check
python "$S/scripts/book.py" "$D"
```

guide ищет в местном справочнике. При отсутствии слова выводит весь перечень. Для saints ИМЯ ГОД ФАЙЛ составь по выбранному изданию список вида `[{"name":"Иван","saint":"Условный пример","source":"Учебный лист 1","style":"julian","month":3,"day":21}]`. Для переходящей памяти замени month и day на offset в сутках от Пасхи. Результат включает все найденные варианты. Выбор святого и календаря остаётся за исследователем. Стили world — september, march, ultramarch и january. В расчётах Пасхи julian и gregorian обозначают две пасхалии. Для западной расчёт с 1583 года. Выход gregorian и границы в отчёте приведены по новому стилю.

## Формат версии 1

Данные в parish.json рядом с family.json. [Учебный набор](../assets/parish-example.json) содержит также sources. При создании примера они попадают в family.json. В реальном проекте заранее внеси источники, людей, снимки и места в соответствующие разделы черновика. Не передавай sources в команду import.

Общее у всех строк — уникальный id, ссылки refs на источники, locator с листом или страницей, необязательный media с индексом разрешённого изображения от нуля. По умолчанию строка скрыта. После проверки разрешений и обезличивания поставь include равным true для показа в полной книге, включая зависимые строки. Все поля текста однострочные, без контактов. Различай код источника и общую линию происхождения origin для его копий.

* **communities**. name, faith, places (коды мест), from и to (годы включительно), history, category как у фактов книги, verify для версии. Дополнительно temple, chapels, diocese, district, now. Место и годы должны соответствовать исследуемой территории. places ранжирует соседей по числу указанных оснований, затем по расстоянию. Проверь подсказку по документам.
* **volumes**. community, year, section (birth, marriage, death, confession, banns, clergy, other), copy (какой экземпляр), signature, scope (фактический объём), next, state (unknown, found, partial, done, lost, missing, fragment, na), access (unknown, free, account, room, fee, closed). Для lost нужен документ. В checks укажи ожидаемые пределы range включительно для каждого ряда. У months и leaves явно перечисли просмотренные номера seen. Для numbers либо раздельных male и female программа собирает просмотренные номера из выписок. При смене нумерации заведи отдельный участок. done проверяет только заявленные ряды. Даже при отсутствии записей проверь охват по листам.
* **entries**. volume, unit (общий код только для проверенных экземпляров одной записи), text, reviewed (логическое значение), calendar (julian либо gregorian), dates (ключи birth, baptism, marriage, death, burial, date, значения ГГГГ, ГГГГ-ММ либо ГГГГ-ММ-ДД), members. Если известен лишь год ведомости, укажи date с годом документа. Не придумывай недостающую дату события. Дополнительно family (код исследуемой семьи, сохраняется между росписями), number, series, fields с парами текстовых значений, включая house для номера двора. Для неизвестного стиля сохрани исходное чтение в материалах документа до уточнения.
* **members**. name как записано, role из child, father, mother, bride, groom, dead, godparent, witness, head, wife, son, daughter, clergy, deacon, reader, signer, attestor, spouse, relative, other. По возможности укажи side, residence, estate, origin, status, absence, house, order, parents, maiden, title, note. age вида `{"value":25,"unit":"years","tolerance":1}`, допустимы months, weeks, days. person связывает с существующей биографией, actor позволяет сопоставлять упоминания внутри реестра. Оставь оба пустыми (пропусти ключи), если тождество не обосновано. Для нового тезки заведи другой код.
* **claims**. person, field (birth, marriage, death, parents, maiden либо volume), value, status, support и при необходимости against (коды выписок), reason, next. direct — документально подтверждено, indirect — подтверждено косвенно, likely — вероятно, possible — возможно, conflict — противоречие, unknown — не установлено, rejected — опровергнуто. Регистрируй состояние тома в volumes. Для прямого подтверждения события требуется указанная роль и графа в документе, для девичьей фамилии явное maiden. Для косвенного нужны хотя бы две сверенные независимые записи. Программа проверяет структуру обоснования. Исследователь сверяет содержание и точное соответствие value источнику.
* Необязательные bounds в claims. Каждый предел содержит entry, field из dates и relation (at, строго after, строго before либо age для расчёта рождения по возрасту). Обоснуй каждый предел. При неизвестном дне программа берёт внешние границы. Пустое пересечение требует оценки conflict и явных встречных доводов. Не выдавай границы за точные даты.

## Как читать результат

report содержит mentions (каждая роль), coverage (непроверенные номера и повторы), copies (расхождения по позициям, проверь перестановку строк), possible_copies (подсказки по номеру), changes (двор и состав росписей), links (восприемники и поручители), results (выводы и интервалы), issues (порядок дат и расхождения с хронологией и поимённым реестром). Для сравнения между главами укажи person. Сверяются рождение и смерть, а в хронологии также крещение и погребение. Разные даты союзов требуют проверки повторного брака вручную. В links одно событие учитывается один раз на роль и сторону. Приоритет равен числу разных событий с семьёй, делённому на число семей этого участника в сверенных выписках. Взаимность учитывает обе роли. Показатель зависит от размера выборки. Для maiden имя в биографии ожидается в порядке «Фамилия Имя Отчество». Вывод содержит доводы для проверки и не меняет дерево.

## Обновление и выгрузка

```sh
python "$S/scripts/workspace.py" begin "$D"
python "$S/scripts/parish.py" "$D" import "$D/batch.json"
python "$S/scripts/parish.py" "$D" --draft report
python "$S/scripts/parish.py" "$D" import "$D/batch.json" --rebuild
```

Партия — объект с format равным 1 и нужными массивами из четырёх таблиц. Повтор той же строки безопасен. При разных значениях одного кода исправляй черновик вручную и снова проверь. Перед --rebuild проверь остальные изменения черновика, поскольку собирается и применяется весь проект. Для обычной сборки требуется поддерживаемый браузер, при необходимости укажи --browser. Сохраняй журнал и обновляй HTM и PDF после проверки источника.

В новой папке export будут полные местные таблицы, включая скрытые строки, в CSV, Excel, JSON и SQLite. Не публикуй папку без проверки. Только по отдельному выбору --gedcom создаёт [GEDCOM](https://gedcom.io/specifications/FamilySearchGEDCOMv7.html) с допущенными людьми по правилам population.py (people) и примечаниями к указанным проверенным выпискам (entries по человеку). Не включаются остальные участники выписки и реконструкции. Если нужен только файл обмена, передавай отдельно family.ged после ручной проверки.
