# Родословная · Российская империя и СССР

Навык для ИИ, который помогает найти сведения о предках, проверить родственные связи и собрать семейную книгу. Начать можно с одного имени, названия деревни или подписи на обороте фотографии.

**[Скачать навык ZIP](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/empire-ussr-genealogy.zip)** · [Инструкция для чата](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/empire-ussr-genealogy.md) · [Полистать книгу в PDF](demo/example.pdf) · [История выпусков](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases)

## Как начать

1. **Подключите навык** подходящим для вашего помощника способом.
   - **Codex, Claude Code, Gemini CLI, GitHub Copilot и другие приложения с поддержкой Agent Skills.** Импортируйте ZIP, если доступна такая функция, или распакуйте папку `empire-ussr-genealogy` целиком в каталог навыков. Внутри неё должен лежать `SKILL.md`. Откройте новый сеанс.
   - **ChatGPT, Claude, Gemini, DeepSeek и другие текстовые чаты.** Приложите [файл Markdown](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/empire-ussr-genealogy.md). Если он слишком большой, начните с [основной инструкции](skills/empire-ussr-genealogy/SKILL.md) и [опросника](skills/empire-ussr-genealogy/references/intake.md).
2. **Выберите один вопрос** и напишите, что уже известно, откуда эти сведения и какие ветви семьи изучать. Точные даты можно уточнить позже. Если вы продолжаете поиск, приложите журнал проверок и открытые вопросы.
3. **Согласуйте план поиска.** Помощник предложит отдельную папку для семейных материалов, подберёт источники по месту и времени и объяснит, что можно узнать в каждом из них.

Пример первого сообщения

> Используй навык empire-ussr-genealogy. Хочу найти родителей бабушки. В 1930-х годах она работала в сельской школе под Витебском. Есть выпускная фотография и письмо с подписью. Начни с вопросов и предложи бесплатные источники. Ничего не отправляй и не оплачивай.

**Личные материалы храните отдельно от репозитория.** Для работы не нужны пароли. Перед передачей документов закройте контакты живущих людей и лишние личные сведения.

## Как выглядит семейная книга

[Скачайте интерактивную книгу](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/example.htm) и откройте её в браузере. Нажмите на имя в дереве, чтобы перейти к биографии. В главе «Под сводами храмов» найдите Рощину среди восприемников и сравните её отчество в двух экземплярах одной записи. Все персонажи учебного примера вымышлены.

![Учебное дерево трёх поколений. Сплошные линии показывают прямое родство, пунктир соединяет братьев и сестёр.](demo/cover.png)

В корне дерева находится составитель. Карточки показывают фамилии при рождении и в браке, имена и даты. Сомнительные сведения отмечены **(?)**. Пока родство не доказано, у кандидата отдельная карточка вне подтверждённой ветви. Фон дерева нарисован ИИ.

| Для кого | Что входит | Пример |
|---|---|---|
| Для исследователя | Дерево, биографии, документы, расшифровки, источники, гипотезы и ход поиска | [HTM](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/example.htm) · [PDF](demo/example.pdf) |
| Для близких | Выбранная ветвь и разрешённые семейные воспоминания | [HTM](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/example-family.htm) · [PDF](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/example-family.pdf) |
| Для публикации | Пронумерованное дерево и подготовленные обезличенные выдержки без исходных вложений | [HTM](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/example-public.htm) · [PDF](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/example-public.pdf) |

HTM работает без сети. В PDF сохраняются переходы между страницами. Для извлечения вложенных аудио и видео нужен совместимый просмотрщик. Перед публикацией проверьте подписи, метаданные и косвенные признаки, по которым можно узнать человека.

## С чего продолжить поиск

Помощник начинает с ближайшей неподтверждённой связи. После каждого источника он сообщает результат, отмечает проверенные годы и листы, сохраняет отрицательные результаты и обновляет книгу. Если бесплатные материалы исчерпаны, он предлагает учреждения по приоритету и объясняет, какие документы стоит запросить.

| Задача | Где искать и что проверить |
|---|---|
| Отличить тёзок | [Имена и окружение](skills/empire-ussr-genealogy/references/analysis.md), [проверка личности](skills/empire-ussr-genealogy/references/evidence.md), [независимость источников и противоречия](skills/empire-ussr-genealogy/references/reliability.md) |
| Найти нужный архив | [Старые названия и границы](skills/empire-ussr-genealogy/references/geography.md), [архивы по регионам](skills/empire-ussr-genealogy/references/regions.md), [описи и шифры дел](skills/empire-ussr-genealogy/references/inventories.md) |
| Прочитать рукопись | [Подготовка снимков](skills/empire-ussr-genealogy/references/reading.md), [разбор почерка](skills/empire-ussr-genealogy/references/paleography.md) и [проверка полноты просмотра](skills/empire-ussr-genealogy/references/reliability.md) |
| Найти родителей или девичью фамилию | [Метрики, брачные обыски и исповедные росписи](skills/empire-ussr-genealogy/references/church.md), [сопоставление экземпляров и восстановление дат](skills/empire-ussr-genealogy/references/parish.md) |
| Проследить несколько поколений | [Ревизские сказки и ранние переписи](skills/empire-ussr-genealogy/references/revisions.md), [поимённый указатель, состав двора и семьи](skills/empire-ussr-genealogy/references/population.md) |
| Восстановить историю учёбы и работы | [Учителя и школы](skills/empire-ussr-genealogy/references/teachers.md), [профессии и краеведение](skills/empire-ussr-genealogy/references/livelihood.md), [газеты и книги](skills/empire-ussr-genealogy/references/press.md) |
| Выяснить, кто владел домом, мельницей или лавкой | [Сословия, земля и наследство](skills/empire-ussr-genealogy/references/estates.md), [владение, аренда и старые меры](skills/empire-ussr-genealogy/references/economy.md) |
| Разыскать военнослужащего или пропавшего родственника | [Служба, части, награды и потери](skills/empire-ussr-genealogy/references/service.md), [плен, репрессии и принудительный труд](skills/empire-ussr-genealogy/references/tracing.md), [сопоставление сведений о судьбе человека](skills/empire-ussr-genealogy/references/fates.md) |
| Найти след семьи после переезда | [Переселения, эвакуация и эмиграция](skills/empire-ussr-genealogy/references/mobility.md), [маршруты и семейный атлас](skills/empire-ussr-genealogy/references/migration.md) |
| Сохранить воспоминания | [Разговоры с родными](skills/empire-ussr-genealogy/references/oral.md), [фотографии и вещи](skills/empire-ussr-genealogy/references/photos.md), [подготовка издания для семьи](skills/empire-ussr-genealogy/references/memory.md) |
| Написать в учреждение | [Порядок работы и образцы запросов](skills/empire-ussr-genealogy/references/letters.md), [конструктор письма](skills/empire-ussr-genealogy/references/templates.md), [ответы, сроки и расходы](skills/empire-ussr-genealogy/references/office.md) |

[Пример реестра обращений в Excel](demo/requests.xlsx) · [Обзор обращений в браузере](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/dashboard.htm) · [Обзор в PDF](demo/dashboard.pdf)

## Источники

Помощник выбирает из [справочника источников](skills/empire-ussr-genealogy/references/sources.md) подходящие собрания и ищет дополнительные местные архивы, музеи, школы и библиотеки. Доступ к каталогу сам по себе не гарантирует доступа к снимкам. Сведения из чужих деревьев служат подсказками для проверки.

<details>
<summary><strong>Основные архивы, базы, библиотеки и региональные собрания</strong></summary>

| Направление | Основные ресурсы |
|---|---|
| Каталоги и архивы | Росархив, Архивы России, Центральный фондовый каталог, ГИС УИАД, Справочно-информационный центр федеральных государственных архивов, ЗАГС, региональные и муниципальные архивы, электронные читальные залы |
| Приходы и духовенство | Поколения Пермского края, Соборы.ру, Храмы России, Духовенство Русской Православной Церкви в ХХ веке, Азбука веры, епархиальные архивы, Matricula Online, Archion, Geneteka, JRI-Poland, LitvakSIG, Raduraksti, Saaga, ePaveldas, HisKi, SukuHaku |
| Федеральные собрания | РГАДА, РГИА, ГАРФ, РГАЭ, РГАСПИ, РГАНИ, РГАЛИ, РГАНТД, архивы кино-, фото- и фонодокументов |
| Оцифровки и генеалогические сообщества | Яндекс Поиск по архивам, FamilySearch, Всероссийское генеалогическое древо (ВГД), энциклопедия «Наши Предки», каталог «НашиПредки», Родовод, Викиисточник, Wikimedia Commons, Flickr, Internet Archive |
| Пользовательские деревья и указатели | MyHeritage, Ancestry, Geneanet, Geni, WikiTree, JewishGen, JRI-Poland, Geneteka |
| Военная история | Памяти героев Великой войны, Память народа, ОБД Мемориал, Подвиг народа, Дорога памяти, Бессмертный полк, Бессмертный полк России, Солдат.ru, Партизаны Беларуси, Книга памяти блокадного Ленинграда, РГВИА, РГВА, РГАВМФ, ЦАМО, Минобороны, военкоматы, архивы госпиталей |
| Репрессии | Открытый список, Мемориал, Возвращённые имена, Бессмертный барак, книги памяти, архивы органов безопасности, информационные центры МВД, суды, прокуратура |
| Розыск и перемещения | Российский Красный Крест, Международный комитет Красного Креста, Arolsen Archives, Bundesarchiv, Archivportal-D, Документационный центр в Дрездене, Яд Вашем, USHMM, JDC Archives |
| Библиотеки, книги и газеты | РНБ, Газеты в сети, РГБ, НЭБ, Президентская библиотека, WorldCat, Google Books, Polona, Europeana, Gallica, Periodika, региональные библиотеки и газетные подшивки |
| Фотографии, карты и захоронения | Госкаталог музейного фонда, История России в фотографиях, PastVu, ЭтоМесто, Mapire, GeoNames, Find a Grave, BillionGraves, Volksbund |
| Локальная история | Школы, интернаты, училища, вузы, музеи, общества краеведов, правопреемники предприятий, архивы личного состава, сельсоветы, колхозы, приходы, редакции и районные библиотеки |

Географический справочник охватывает территории всех 15 союзных республик позднего СССР, Царство Польское, Финляндию и зарубежные направления. В нём есть Архивы Беларуси, НИАБ, Укргосархив, Межархивный поисковый портал Украины, EAIS, ePaveldas, Raduraksti, Saaga, Szukaj w Archiwach, AGAD, Astia, HisKi, Узархив, Архив Президента Казахстана и другие национальные собрания. Особое внимание уделено смене границ, языков и конфессий.

</details>

<details>
<summary><strong>Какие документы стоит искать</strong></summary>

- Метрические книги всех трёх частей, брачные обыски, исповедные росписи, клировые ведомости, записи актов гражданского состояния.
- Ревизские сказки, переписные листы, писцовые и межевые книги, посемейные списки, домовые и похозяйственные книги.
- Личные дела, приказы, списки учащихся, ведомости учителей, дипломные книги, воспоминания, школьные альбомы и фотографии с оборотами.
- Призывные списки, послужные формуляры, наградные листы, донесения, сведения о плене, захоронениях и перемещённых лицах.
- Следственные дела, документы о ссылке, эвакуации и репатриации. Нотариальные акты, сведения о земле, торговле и наследовании.
- Газетные статьи, юбилейные издания, справочники, карты, письма, аудио и видео с расшифровками.

</details>

## Возможности и ограничения

- В текстовом чате можно составить план, разобрать доступные материалы и подготовить письма. Поиск в интернете, чтение снимков, работа с файлами и почтой зависят от возможностей помощника и предоставленных разрешений.
- Для сборки книги нужны файлы из ZIP, Python и браузер. Без запуска программ можно подготовить данные для последующей сборки. [Руководство по работе с книгой](skills/empire-ussr-genealogy/references/book.md) включает настройку в Windows, macOS и Linux.
- Перед отправкой помощник показывает адресата, полный текст и вложения. Отправка каждого письма и любые расходы требуют отдельного подтверждения. Уточнения по одному вопросу лучше отправлять в той же цепочке. Без подключения почты остаётся местный реестр.
- Чтение рукописей, выводы о родстве и права на материалы проверяет человек. Рабочие таблицы могут содержать закрытые сведения, даже если они исключены из книги для публикации.

## Учебный проект

Скачайте готовые наборы с вымышленными данными или соберите пример самостоятельно.

[Приходские записи](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/parish-example.zip) · [Состав семей](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/population-example.zip) · [Имущество](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/economy-example.zip) · [Маршруты](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases/latest/download/migration-example.zip)

<details>
<summary><strong>Как собрать книгу из исходного кода в macOS или Linux</strong></summary>

Запустите команды из корня репозитория с Python 3.10 или новее. Для первой установки нужен интернет. При повторной сборке выберите новое имя папки для примера.

```sh
(
set -e
S=skills/empire-ussr-genealogy
D="$HOME/family-demo"
python3 -m venv "$HOME/.venvs/family-book"
source "$HOME/.venvs/family-book/bin/activate"
python -m pip install -r "$S/scripts/requirements.txt"
python -m playwright install chromium
python "$S/scripts/parish.py" "$D" demo
python "$S/scripts/parish.py" "$D" compare BirthA BirthB
python "$S/scripts/book.py" "$D" --check
python "$S/scripts/book.py" "$D"
)
```

Откройте `book.htm` или `book.pdf` в папке `family-demo`. В учебных данных намеренно оставлены спорные факты и пробелы. Для настоящего исследования создайте отдельный проект по [инструкции](skills/empire-ussr-genealogy/references/book.md).

</details>

## Для разработчиков

[Устройство навыка](skills/empire-ussr-genealogy/SKILL.md) · [Справочники](skills/empire-ussr-genealogy/references/) · [Проверки](tests/) · [Лицензия MIT](LICENSE)

Команда `python -m unittest discover -s tests -v` запускает проверки. Команда `python package_skill.py` собирает ZIP и единый файл Markdown в `dist/`. Для расширенных проверок распознавания, архивных описей и семейных записей см. [работу со снимками](skills/empire-ussr-genealogy/references/reading.md), [описями](skills/empire-ussr-genealogy/references/inventories.md) и [медиаматериалами](skills/empire-ussr-genealogy/references/memory.md).

Историю изменений ведём в [описаниях выпусков на GitHub](https://github.com/Kanunnikoff/empire-ussr-genealogy/releases). В README поддерживаем актуальные инструкции, примеры и ссылки на руководства.
