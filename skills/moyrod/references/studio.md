# Мой Род · рабочая страница

Распакуйте MoyRod.zip и откройте терминал в папке moyrod с файлом SKILL.md. Папка семьи должна находиться отдельно от кода. Используйте Python от 3.10, виртуальное окружение и команды ниже. Если в вашей системе команда называется python3, используйте её. Для Windows после создания окружения можно заменить python на путь к Scripts/python.exe внутри него.

    python -m venv ../rod-env
    source ../rod-env/bin/activate
    python -m pip install -r scripts/requirements.txt
    python -m playwright install chromium
    python scripts/studio.py doctor

Две команды установки требуют сети. Вместо установки Chromium можно указать путь к уже установленному Chrome через --browser у doctor, build и print. Проверка doctor смотрит версии библиотек, наличие исполняемого файла и возможности SQLite. Работоспособность браузера проверьте сборкой учебного проекта.

## Пробная сборка

Во всех командах заменяйте ../Example и ../Family на выбранные пути. Для путей с пробелами используйте кавычки.

    python scripts/studio.py demo ../Example
    python scripts/studio.py status ../Example
    python scripts/studio.py build ../Example

Откройте ../Example/index.htm. Перейдите из плана к человеку, найдите его по году или прежней фамилии, сверьте источники. Отдельно просмотрите кандидатов и ответы учреждений. Вся страница работает без сети. Учебные расхождения оставлены намеренно. Сводка отражает основную версию при последней сборке и стандартную очередь на час. Внешний файл плана к ней автоматически не подключается.

## Собственное исследование

    python scripts/studio.py start ../Family --root "Составитель"
    python scripts/studio.py build ../Family
    python scripts/studio.py plan ../Family --minutes 40
    python scripts/studio.py guide
    python scripts/studio.py guide book

Начните с псевдонима. Имя в командной строке может остаться в истории терминала. При продолжении существующего проекта пропустите start, сделайте независимую копию всей папки и проверьте status и build с --check. Не заменяйте рабочие файлы учебными. Начинайте изменения с команды workspace begin ../Family. После сверки примените build ../Family --apply. Команда build без --apply не заменяет действующий черновик. Если у проекта уже есть собственный index.htm, сохраните его под другим именем до сборки. Для просмотра памятки выберите build ../Family --resume. Правила редактирования и восстановления приведены в разделах book и reliability.

Рабочая страница index.htm пересобирается вместе с book.htm, book.pdf и памяткой. Если подключён учёт писем, есть переход в dashboard.htm. При сбое проверки сохраните черновик и устраните указанную причину. Старое издание не отражает новых сведений. Не пересылайте папку исследования или index.htm. Для передачи близким см. memory.

## Выбор инструмента

Команды после studio.py принимают те же параметры, что и соответствующая программа. Справка выводится через --help.

| Команда | Программа и назначение |
|---|---|
| start, build | project.py и book.py для проекта и проверки книги |
| import, plan | exchange.py для просмотра GEDCOM и strategy.py для собственной очереди |
| team, watch | collaborate.py для ответов близких и watch.py для сравнения открытых каталогов |
| language, early | languages.py для вариантов написания и ancestry.py для ранних переписей |
| print | pressbook.py для пробного макета |
| office, workspace, research, planner | Одноимённые программы переписки, истории, исследования и планирования |
| scans, inventories, parish, population | Снимки, описи, приходские записи и население |
| fates, migration, economy, press, heritage | Служба и судьба, переселения, хозяйство, периодика и воспоминания |

Пример разбора без применения изменений. Письмо или ответ на вопрос храните в отдельной частной папке. Команда team ask создаёт файл и ничего не посылает.

    python scripts/studio.py import ../Family ../input.ged
    python scripts/studio.py plan ../Family --gedcom ../input.ged --minutes 40
    python scripts/studio.py team ask ../Family P1 A1 "Как датирована запись?" ../question.json

В текстовом чате начните с MoyRod-Lite.md. Добавляйте только указанные там разделы из MoyRod-Modules.zip или используйте полное руководство MoyRod.md. Справка guide выводит соответствующую главу без запуска исследования.
