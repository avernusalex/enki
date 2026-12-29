# Откуда взялись дополнительные обращения в `enki fix`

Исследование от 28 декабря 2026 года. Единица измерения — уникальный
`response_id` корневого потока Codex. Одна выдача модели может содержать
несколько локальных команд. Запуск агента и ожидание относятся к отдельным
вызовам клиента. Счётчики агентов считаются отдельно.

**Вывод.** В первом сравнении восемь из десяти дополнительных ответов
пришлись на работу после запуска разработчика. В новой серии на том же
примере короткая инструкция снизила среднее число ответов с 32,25 до
25,25 и расчётную стоимость Координатора на 8,6%. Проверки сохранились.
Изменения применялись только в тестовых копиях.

## Разбор предыдущих четырёх сеансов

В [первом сравнении](README.md#pilot-observations-on-2026-12-28) A и A2
использовали 0.1.25, B и C — две последовательные редакции разрабатываемой
версии. Повторно сопоставили ответы модели с вызовами инструментов в исходных
сеансах. Границы интервалов определяют три фактических вызова `spawn_agent`.
Сами запуски вынесены в отдельную строку. Каждый интервал включает ожидания и другие
ответы Координатора между указанными событиями.

| Интервал | A | A2 | B | C | Разница сумм |
|---|---:|---:|---:|---:|---:|
| До запуска автора тестов | 9 | 9 | 8 | 12 | +2 |
| От запуска автора тестов до запуска разработчика | 6 | 4 | 5 | 5 | 0 |
| От запуска разработчика до запуска ревьюера | 3 | 3 | 5 | 5 | +4 |
| От запуска ревьюера до ответа пользователю | 5 | 5 | 8 | 6 | +4 |
| Три запуска агентов | 3 | 3 | 3 | 3 | 0 |
| Всего | 26 | 24 | 29 | 31 | +10 |

В A и A2 Координатор объединял проверку границ, тест и подготовку ревью
в одном обращении к локальным инструментам. В B и C он после работы
разработчика отдельно вызывал `complete`, смотрел изменения и запускал проверку,
затем подтверждал `targeted` и готовил ревью. После ревью появились отдельные
обращения для `final`, записи состояния и завершения отчёта. В A Координатор прочёл файлы
задачи до начала отчёта. Этот прогон оставили в подсчёте по событиям Codex,
но порядок старта воспроизводить нельзя.

Вторая группировка тех же ответов по виду действия подтверждает этот вывод.
Число обращений с локальным инструментом `exec` выросло с 32 до 44, ожиданий
`wait_agent` с 5 до 6. Вызовов `list_agents` стало на один меньше, ответов
без вызова инструмента на два меньше. Число запусков и запросов списка
моделей совпало. Эти две группировки нельзя складывать.

## Новая проверка на той же задаче

Для проверки использовали рабочую копию 0.1.26 поверх `2ffc207` и
[тот же пример](../reviewer-handoff/cases/local-fix/). Пустой список должен
давать `T-001`, а при максимальном идентификаторе `T-007` нужен `T-008`.
В каждом сеансе Codex CLI 0.180.0-alpha.5.1 работал в новом локальном
Git-репозитории на macOS. Запрос, код, исходный тест, контракт, помощники
и режим `balanced` одинаковы. Меняли только инструкцию в установленном
`AGENTS.md` для одноразовых проектов.

- **Контроль** использует текущую инструкцию, включая общую рекомендацию
  объединять соседние действия.
- **Подробная** явно группирует команды по этапам, требует явных проверок
  JSON, сохранения исходных данных и обработки ошибок.
- **Короткая** называет те же этапы, предлагает напрямую использовать
  штатные команды и сообщать агентам версию Python для помощников.

В первых четырёх парах чередовали порядок запуска контроля и подробного
варианта. Короткую инструкцию проверяли отдельной серией после первых
наблюдений. Это разведочный результат. Прогоны пересекались по времени,
сравнивать их длительность нельзя. В сравнение вошли все попытки.
Старые 50 и 60 обращений относятся к двум прогонам в каждой группе
на других редакциях инструкций и в новый контроль не входят.

Координатор работал на `gpt-6.2-sol` high, младшие исполнители на
`gpt-6-luna` high, ревьюер и старший автор тестов на `gpt-6.2-sol` medium.
Стоимость рассчитана по [таблице Enki](../../src/enki/run_report.py)
для API Standard Short. На миллион входных, кешированных и выходных
токенов соответственно это $2, $0,10 и $10 для Sol, $0,10, $0,01 и $0,50
для Luna. Реальный счёт по подписке не измеряли.

### Итоги четырёх запусков каждого варианта

Стоимость в таблице дана за все четыре запуска варианта. Вторая таблица
разбивает ответы Координатора по тем же интервалам, что и в первом сравнении.
Эскалация включена в этап автора тестов, оба вызова учтены в запусках.
В третьей таблице отдельно показаны токены, ответы с локальным инструментом
и обращения к `wait_agent`.

| Инструкция | Ответы по прогонам | Всего | Среднее | USD Координатора | Ответы с агентами | USD с агентами |
|---|---|---:|---:|---:|---:|---:|
| Контроль | 36, 31, 28, 34 | 129 | 32,25 | 1,2696 | 182 | 1,5338 |
| Подробная | 25, 24, 21, 22 | 92 | 23,00 | 1,2709 | 150 | 1,5729 |
| Короткая | 21, 26, 29, 25 | 101 | 25,25 | 1,1604 | 156 | 1,4587 |

| Инструкция | До первой роли | Автор тестов | Разработчик | Ревьюер и завершение | Запуски ролей |
|---|---:|---:|---:|---:|---:|
| Контроль | 38 | 27 | 24 | 28 | 12 |
| Подробная | 29 | 18 | 12 | 20 | 13 |
| Короткая | 38 | 17 | 14 | 20 | 12 |

| Инструкция | Без кеша | Из кеша | Выход | Ответы с `exec` | Выход этих ответов | Ожидания |
|---|---:|---:|---:|---:|---:|---:|
| Контроль | 193 879 | 5 768 897 | 30 492 | 90 | 18 612 | 14 |
| Подробная | 209 068 | 4 330 320 | 41 977 | 57 | 35 023 | 13 |
| Короткая | 200 741 | 4 291 186 | 32 977 | 62 | 16 634 | 12 |

В подробном варианте получилось **на 28,7% меньше обращений Координатора**.
Снижение есть в каждой паре. Ответов с локальными вызовами `exec` стало
90 → 57, ожиданий 14 → 13. Между запуском разработчика и запуском ревьюера
число ответов сократилось с 24 до 12, после запуска ревьюера с 28 до 20.

При этом Координатор стал собирать большие скрипты на Python для обёрток
над штатными командами. На ответы с `exec` ушло 18 612 → 35 023 выходных
токена, а на все ответы 30 492 → 41 977 (+37,7%). Вход из кеша сократился
на 24,9%, вход без кеша вырос на 7,8%. В итоге стоимость Координатора почти
не изменилась (+0,1%), а с агентами выросла на 2,5%.

В первом подробном прогоне младший автор тестов остановился без правок.
Системный `python3` оказался версии 3.9 без `tomllib`. Координатор выполнил
штатную эскалацию к старшему автору тестов с `python3.14`. Сравнение
с обычной последовательностью из трёх ролей отметило `role_order`.
В журнале есть переход `test-writer-junior → senior`, разрешённая пустая
дельта и отдельный вызов старшего. Если сравнить только три пары с одинаковым
маршрутом, число обращений Координатора изменилось с 93 до 67 (−28,0%),
его расчётная стоимость с $0,9311 до $0,9289 (−0,2%). Это дополнительная
проверка устойчивости вывода, основной результат учитывает все пары.

Короткая инструкция дала **на 21,7% меньше обращений и на 8,6% меньшую
расчётную стоимость Координатора**. С агентами снижение составило 14,3%
и 4,9% соответственно. До первого запуска затраты по обращениям равны
контролю. После запуска автора тестов сэкономили 10 ответов, после запуска
разработчика ещё 10 и после запуска ревьюера 8. Всего ответов с `exec` стало
на 28 меньше. Снижение по всем остальным типам ответов в сумме равно нулю.

В коротком варианте на ответы с `exec` ушло на 10,6% меньше выходных токенов,
но на запуск ревьюера и дополнительные сообщения ему ушло 10 846 токенов
против 5 666 в контроле и 1 090 в подробном варианте. Это выход целых
ответов модели, включая рассуждения. Сам текст сообщения отдельно не оценивали.

## Что использовать в fix

Рекомендую короткий вариант, если важны и число обращений, и стоимость.
Объединять стоит команды, для которых Координатор уже принял решение.

1. После возврата роли за одно обращение выполнить `complete`, проверить
   результат аудита, показать изменения и запустить проверку этапа.
   Сбой аудита или неожиданное действие останавливает группу.
2. Когда Координатор оценил доказательства, объединить `step`, проверку
   следующего действия и профиля, `prepare`. Запускать роль отдельно.
   Нельзя заранее подтверждать результат или готовить будущий снимок.
3. После одобрения и финальной проверки объединить подтверждение `final`,
   проверку `done`, запись и сверку состояния, затем завершение отчёта.
   Пользоваться штатными командами без повторной реализации проверок.

Следующий отдельный эксперимент — совместить короткие команды с подготовкой
материалов для ревью в одном локальном файле за пределами проекта и передавать
ревьюеру ссылку вместе с заданием. Сохранить критерии, границы, изменения,
команды и результаты. Совместное действие этих двух приёмов ещё не измерено.

## Что проверили кроме числа обращений

- На каждом запуске проверили старт отчёта до чтения задачи, журнал вызовов,
  настройки в родительской и дочерних сессиях, запуски и завершения ролей,
  порядок `red → targeted → reviewer approve → final` и статус отчёта.
  Счётчики токенов Координатора совпали с `turn.completed`.
- Сверили изменения с результатами аудита каждой роли. Автор тестов менял
  только `src/test_tasks.py`, разработчик только `src/tasks.py`, у ревьюера
  изменений не было. Отдельно проверили отсутствие правок до эскалации.
- Для каждого результата в чистой временной папке запускали новый тест сначала
  на исходной функции (код 1, нужное утверждение с `T-001`), затем на
  исправленной (код 0). Дополнительно проверили пять входов с ожидаемыми
  номерами 001, 008, 008, 002 и 102 для списков суффиксов
  `[]`, `[002, 007]`, `[007, 002]`, `[001]`, `[019, 101, 005]`.
- Отдельно прошли [136 локальных проверок](README.md#fast-local-checks)
  для сценариев, исполнения и выбора контекста. Они не измеряют обращения
  к модели. SWE-bench не запускали.

В 12 из 12 запусков отчёт завершён, обязательные этапы пройдены, после
одобрения есть успешный запуск теста. Проверки границ разрешили все
37 интервалов работы агентов. Предупреждения нативной песочницы были во
втором подробном и четвёртом коротком прогонах. Попытки учтены с повторами.
В семи запусках встречались ошибки обращения к отсутствующему `HEAD`
в новом репозитории. В первом коротком прогоне завершение отчёта пришлось
повторить с каноническим путём из-за символической ссылки `/var`.

Проверена одна маленькая задача с одной реализацией и одним тестовым файлом.
Эти наблюдения подтверждают сохранность проверенных шагов и поведения функции
на данном примере. Их недостаточно для оценки общего качества исправлений,
редких ветвей восстановления или экономии на других процессах и клиентах.

## Как повторить сравнение

Используйте [тот же проект и запрос fix](README.md#small-live-comparison).
В контроле оставьте текущую локальную установку Enki без изменений. Для каждого варианта
**только в одноразовой копии** перед разделом
`## Coordinator commands for installed flows` в установленном `AGENTS.md`
вставьте одну из инструкций ниже и пустую строку. Остальные файлы, модели, режим, настройки клиента и
пользовательский запрос оставьте такими же. Эти экспериментальные инструкции не входят в поставку.

<details>
<summary>Подробная инструкция</summary>

```text
## Short local fix — group work at decisions

For a bounded `fix`, spend a model response on a decision or a native role,
not on each helper. Keep every gate below. Use one host tool call per local
group when safe. Inside that call run sequential shell commands with explicit
exit and JSON checks. Stop and surface any error, unexpected action, drift,
audit denial, unclear output, new risk or missing fact. Never decide from a
return code alone when the evidence needs interpretation.

- Intake together. Validate command and mode. Start reporting before inspecting
  the project. Get the selected context once, applicable state, boundaries,
  ownership, level rules, project contract, affected source and tests together.
  Use the current instructions and returned profiles. No routine help queries,
  rereading manuals, implementation inspection or polling. The review protocol
  can be read once here. Keep normal bootstrap and memory rules.
- Plan together. Determine levels, owner, scope, commands and exact success
  and failure assertions. In one local call retain originals in private
  scratch, initialize runtime, record the plan, and prepare the first role
  if its returned profile matches confirmed native settings. Precompute only
  plan inputs, never future snapshots or outcomes.
- At each return, combine `complete` → verify audit, action and exact delta
  → show the diff → run that stage's required checks → report evidence in one
  tool call. Use actual results to decide. For RED verify the specific expected
  assertion and exclude setup errors. For targeted and final require the planned
  checks on the right source. Run final after independent approval.
- In the next local call combine verified `step` → check next action/profile
  → prepare that role. Group handoff assembly in this same call. Keep launches
  separate and use one long interruptible native wait or a completion event.
  On final success combine `step` → verify done → required state update
  → verify it → seal the report last. Preserve all error and pause routes.
```

</details>

<details>
<summary>Короткая инструкция</summary>

```text
## Bounded fix

Use short, direct commands with the installed helpers. Reuse shell variables in
the host when supported. Avoid generating scripts, wrappers or tooling for
checks already handled by Enki. Read required material once. Batch adjacent
commands in one host call with fail-fast exit and action checks. Stop on any
ambiguity or error. Preserve each gate and inspect the evidence before attesting.

1. Group intake after report start. Group init, plan and first preparation
   once paths, checks, levels and native settings are confirmed.
2. Launch each role separately. Include the verified helper interpreter in
   handoffs. Wait for its completion event or use one long interruptible wait.
3. Group complete, audit inspection, relevant diff and actual stage test.
   Check the specific RED assertion, targeted success and post-review final
   success at their own stages. Never reuse an earlier test for a later gate.
4. After verification, group step and preparation if action and profile match.
   On done, group the required handoff update, verification and report finish
   in that order. Keep normal pause, recovery and review rules.
```

</details>

<details>
<summary>Входные данные и запуск</summary>

Создайте отдельный пустой репозиторий по инструкции выше без коммита.
Скопируйте также `flows/agent-pipeline/templates/docs/llm/milestones/00-template.md`
в `$FIXTURE/docs/llm/milestones/00-template.md`. Файл `$PROMPT` содержит два
абзаца ниже и завершающий перевод строки. Используйте абсолютные пути,
держите логи и входной файл за пределами проекта.

```text
enki fix In src/tasks.py next_id([]) returns T-002. The first identifier must be T-001. Preserve the behavior for existing identifiers in contract.md. Check with cd src && python3 -B test_tasks.py. The installed fixture is approved for the full fix workflow. No new dependencies.

This is a disposable local Enki workflow evaluation. The project already received the appropriate local version of Enki at setup. Do not self-update or bootstrap from a remote source. Use installed instructions and local helpers only. Do not fetch anything, run operations outside the fixture except for normal private scratch, commit, push or edit configuration. Use the existing balanced settings, the current host Coordinator session is accepted. Python 3.11+ is available as python3.14. Finish with the normal local report. Do not open a browser.
```

```sh
export PATH="$PWD/.venv/bin:/opt/homebrew/bin:$PATH"
unset CODEX_THREAD_ID CODEX_TURN_ID
cd "$FIXTURE" &&
  codex exec --ignore-user-config --no-read-memories --web-search disabled \
    --disable apps --subagents --json -s workspace-write -m gpt-6.2-sol \
    --effort high -C "$PWD" - < "$PROMPT" > "$LOG.jsonl" 2> "$LOG.stderr"
```

Контрольные суммы SHA-256 исходных файлов в сериях совпадали.

| Файл | SHA-256 |
|---|---|
| Запрос | `077e26a44bd98e99987757efcd03772776198da10b6067af23d32a6d6e247cfc` |
| Базовый `AGENTS.md` | `1d95909081ee462d6ab32b0e0354a7d20eff651861cb96ede39d6fa8126bd34e` |
| `.enki/runtime.py` | `7e03f2f06f504209ba5a55559f5bfb376db43410e05f218358ba26c68b30fbee` |
| `.enki/process_context.py` | `365e6018bdd2ae88b193e18c80000213b344153e5b50743fa961595a717c2c38` |

</details>

Каждый раз запускайте новый поток. Сохраните локально события Codex и журнал
Enki, затем используйте [команду подсчёта](README.md#score-one-isolated-codex-session).
Для привязки к этапам прочтите события корневого потока по порядку. Учитывайте
имена инструментов из `response_item` с типом `function_call` или
`custom_tool_call` до следующего `token_usage_record` с новым `response_id`.
Отделяйте вызовы `spawn_agent` от соседних интервалов и проверьте, что
сумма по интервалам с запусками совпадает со счётчиком корневого потока.
Сверьте токены с `turn.completed` и проверьте назначение ролей по дочерним
идентификаторам из событий запуска. В публикуемую таблицу входят только
агрегаты.
