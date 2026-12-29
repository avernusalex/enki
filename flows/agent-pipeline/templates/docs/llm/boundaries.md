# Agent boundaries

Нормативная модель ответственности: категории файлов, конкретный план запуска и
проверка изменений агента. Каталоги `src/`, `tests/`, `cmd/`, `internal/` и любые
другие — возможная структура проекта, а не обязательная структура Enki.

## Источник классификации

Project-owned `docs/llm/ownership.toml` — единственный машиночитаемый источник
классификации; описательная карта и evidence остаются в `audit/codebase.md`.
Coordinator проверяет правила по репозиторию и ответам пользователя до записи.
Агенты могут предложить исправление классификации, но не меняют её ради
расширения собственных прав. `enki update` создаёт ownership только при отсутствии
и никогда не перезаписывает существующий файл. Это seed file без Template-Version;
`schema_version = 1` описывает формат данных, а не версию upstream-шаблона.

| Категория | Назначение |
|-----------|------------|
| `application_source` | Реализация приложения независимо от расположения |
| `tests` | Исполняемый тестовый контракт, включая colocated и отдельные suites |
| `test_support` | Helpers, fakes, fixtures, testdata, bootstrap, shared setup |
| `manifests_build` | Манифесты зависимостей, lockfiles, настройки сборки |
| `deployment_iac` | Deployment/runtime/IaC-артефакты |
| `documentation` | Документация |
| `agent_configuration` | Настройки агентов и нормативные правила процесса |

Domain отделяет `application` (по умолчанию), `iac`, `deployment`.
`application_source` допускает только application; deployment_iac требует явного
iac/deployment; tests/test_support — application или iac; documentation и
agent_configuration — application; manifests_build — любой из трёх domains.
Политики policy-as-code принадлежат tests/iac, а не IaC implementation.

Каждое `[[rules]]` содержит `category`, необязательный `domain`, непустой
`include = [...]`, необязательный `exclude = [...]`. Шаблоны путей case-sensitive,
POSIX, от корня репозитория. `*`, `?`, `[...]` работают внутри одного компонента
через fnmatchcase; отдельный компонент `**` — ноль или больше компонентов.
`**/*_test.go` включает тест в корне Go-модуля. `**` внутри имени компонента,
absolute paths, backslash, пустые компоненты, `.` и `..` запрещены.
Это собственный явно ограниченный формат ownership, не Git ignore и не синтаксис
permissions какого-либо адаптера.

Правило совпало, если есть include и нет его собственного exclude. Собираются
все пары category/domain: одна уникальная пара — классификация, ноль — unknown,
несколько разных — ambiguous. Unknown и ambiguous запрещают запись. Порядок
правил не даёт приоритета; одинаковые пары не конфликтуют. Exclude только
вычитает совпадение, он не присваивает новую категорию. Широкое source/tests
правило должно явно исключать colocated tests и test support, описанные другими
правилами. План не разрешает конфликт классификации.

Файл со смешанной ответственностью требует clarification или отдельно
согласованного рефакторинга. Нельзя считать любой файл вне tests кодом приложения,
а каталог реализации не отменяет семантику тестов и helpers внутри него.
Стартовый seed — совместимый пример для src/tests; проект проверяет и адаптирует
его правила. Он не определяет структуру нового проекта за пользователя.

## Максимальные права ролей

Каждая запись дополнительно ограничена конкретными путями из плана. План может
сужать права, но не разрешать запрещённую категорию или domain.

| Роль | Разрешённые категории/domain | Дополнительные ограничения |
|------|-----------------------------|----------------------------|
| Coordinator | Согласованная задача пользователя | Владеет классификацией и control artifacts; не выдаёт полномочия из примеров |
| Planner | Нет записи | Планирование read-only |
| Architect | documentation/application | Только `docs/llm/decisions/**` |
| Test-writer | tests/application, test_support/application | Не меняет реализацию, manifests или зависимости |
| Test-writer-Junior | tests/application | Только названные тестовые файлы; без shared support, doubles, integration, async, новых зависимостей или расширения scope |
| Developer | application_source/application, manifests_build/application | Никогда tests/test_support; зависимости для тестов добавляет senior Developer по плану |
| Developer-Junior | application_source/application | Только названные файлы; без manifests/lockfiles, новых зависимостей, расширения scope; критерии назначения — level-selection.md; сохраняются hard execution limits |
| iac-test-writer | tests/iac, test_support/iac | Включая policy-as-code контракт; disposable target и команды из ops/iac.md |
| iac-developer | deployment_iac/iac, manifests_build/iac | Никогда tests/test_support; IaC dependencies — его ответственность, apply против реальной инфраструктуры запрещён |
| Reviewer | Нет записи | Проверяет полный контракт и attributable delta; review code/full — весь проект |
| Security Reviewer | Нет записи в checkout | Только согласованный scope; временные доказательные пробы во внешнем scratch по явному runtime context; без изменений реальных сред |
| Fixer | Права implementation-роли текущей фазы | Только список findings; всегда запрещены tests/test_support, включая policies и helpers |
| DevOps | deployment_iac/iac или deployment; manifests_build/deployment; ops-authorized documentation | Только подтверждённые ops/планом пути; documentation вне docs/llm; не меняет application source или тестовый контракт |
| Auditor | documentation/application | Только docs/llm/audit/**, docs/llm/ops/**, docs/llm/tech-debt.md |
| Validator | Нет записи в checkout | Проверяет готовые артефакты; команды с assertion-контрактом; IaC lifecycle только на объявленном disposable target, временное состояние только в заданном внешнем scratch |

Security Reviewer получает allowed = [] во всех существующих guard-фазах.
Внешний scratch для воспроизводящих проб не разрешает менять реализацию или
тестовый контракт проекта в копии репозитория. Его цели, команды и лимиты задаёт
Coordinator отдельным runtime context; checker не контролирует все внешние эффекты.
Документацию и результаты в файлы записывает разрешённый автор, не Security Reviewer.

Coordinator готовит candidate-artifact и его идентичность до Validator вне checkout; provider-side подготовка с изменением реального состояния — DevOps-only по ops/risk rules. Validator проверяет готовый артефакт без изменений; разрешение на disposable lifecycle не распространяется на реальные среды или backend. Внешние scratch, артефакты, target identity и разрешённые lifecycle-команды передаются отдельным runtime context Coordinator. Они не добавляются в JSON boundary_guard или его checkout-relative allowed-list; схема guard остаётся прежней.

Application authors работают в code-only, IaC authors — в iac, DevOps — в
deploy-only или согласованном iac apply. В mixed каждая invocation имеет активную
фазу code-only либо deploy-only. Fixer наследует потолок Developer, iac-developer
или DevOps соответствующей фазы; это не право редактировать тесты.
Junior-ограничения действуют и для файлов с обычным расширением исходного кода.

Ownership, guard, agent adapters и нормативные правила процесса защищены
независимо от их заявленной категории. Git metadata не является делегируемой
целью записи. Агент не меняет policy/plan/checker, чтобы пройти проверку.
Нужное новое имя в том же модуле senior Developer запрашивает через EXTENDED
SCOPE; Coordinator проверяет категорию и отдельно расширяет план до записи.
Junior не расширяет scope. Пересечение запрещённой категории — clarification.

## План конкретного запуска

Coordinator хранит JSON вне проверяемого checkout, после проверки плана Planner (в `fix`/`code` план готовит и проверяет Coordinator):

```json
{"schema_version":1,"role":"developer","chain":"code-only","allowed":[
  {"path":"internal/httpapi/handler.go","category":"application_source","domain":"application"}
]}
```

`allowed` содержит точные пути, без globs; пути новых и удаляемых файлов тоже
должны быть объявлены. При rename нужны оба пути. Несогласованные duplicates,
неподдерживаемая роль/chain, неверная category/domain или запрещённый путь
делают план непригодным целиком — не только изменённую запись.
Для Fixer это согласованный список findings, для DevOps — дополнительно
подтверждённые ops rules; checker не выдаёт runtime/cloud permissions.

При инвентаризации и в `check --path` имя файла читается буквально. Для
точного пути с квадратными скобками используйте явный признак в записи
плана, например `{"path":"app/[id]/page.tsx","literal":true,"category":"application_source"}`.
Путь должен иметь указанную классификацию в проекте. Разрешение действует
только на это имя. Оно не распространяется на `app/i/page.tsx` или
`app/d/page.tsx`. Символы `*` и `?` в разрешениях по-прежнему запрещены.
При замене файла каталогом или обратной замене укажите и удалённые,
и добавленные файлы. Сохраняются проверки предков и символьных ссылок.

## Исполняемая проверка и attribution

Один исходник `src/enki/boundaries.py` устанавливается как
`.enki/boundary_guard.py`. Пакет enki в целевом проекте для его запуска не нужен.

```bash
python3 .enki/boundary_guard.py check --root . --plan /private/tmp/enki-plan.json --path internal/httpapi/handler.go
python3 .enki/boundary_guard.py snapshot --root . --plan /private/tmp/enki-plan.json --output /private/tmp/enki-baseline.json
python3 .enki/boundary_guard.py audit --root . --plan /private/tmp/enki-plan.json --snapshot /private/tmp/enki-baseline.json --snapshot-sha256 <recorded-sha256>
```

Пути /private/tmp — примеры места вне checkout; используйте защищённое временное
место своей ОС вне writable scope делегированного агента. Все команды выдают JSON;
exit 0 — ALLOW/success, 1 — DENY, 2 — invalid input/inspection error.
Любой nonzero останавливает pipeline. SHA baseline сохраняет Coordinator вне
редактируемых агентом данных; audit исполняется доверенной копией guard либо
после независимой проверки её исходного digest.

До запуска Coordinator проверяет весь план и делает snapshot. Он фиксирует
корень Git, HEAD (включая unborn), байты policy/plan, index entries с mode/stage/OID
и worktree type/mode/content hashes. Inventory включает tracked, untracked и
ignored файлы через NUL-safe Git output; .gitignore не является разрешением
незаметно менять файл. Symlinks не обходятся; unsafe path, конфликт index и
неподдерживаемая мутация submodule/nested repo не принимаются.

После запуска audit сравнивает объединение before/after отдельно по worktree и
index. Проверяются новые/удалённые файлы, staged-only изменения, mode changes,
изменения уже dirty файла, untracked/ignored и оба конца rename (минимум delete/add).
Старая неизменённая работа не приписывается агенту. Проверяются frozen policy,
plan, digest baseline, identity репозитория и HEAD. Изменение control artifacts
или HEAD не может выдать право записи.

**Один writer на весь интервал snapshot → agent → audit.** Параллельные writers
используют отдельные worktrees. При вмешательстве пользователя или другого
процесса attribution неопределён: остановиться и согласовать delta, а не обвинять
агента. Кеши и generated files тоже являются записью: направляйте их вне checkout
или явно классифицируйте и согласовывайте. Для проверок Enki при необходимости
используйте PYTHONDONTWRITEBYTECODE=1 и pytest -p no:cacheprovider.

**Нарушение:** остановить продвижение; сохранить delta и существовавшие изменения,
выяснить источник. Нельзя автоматически git checkout/reset/rm по cumulative diff:
это может уничтожить работу пользователя. Исправление возвращается роли-владельцу;
повторное нарушение или противоречивый scope эскалируется пользователю.

## Реальные границы адаптеров

Общий guard — executable preflight и обязательный post-execution acceptance gate
Coordinator, **не OS sandbox по категориям**. Он видит сохранённое before/after
состояние; transient writes, отменённые до audit, и внешние эффекты не являются
полным filesystem journal. Hashes не защищают от противника, владеющего guard и
всеми expected digests. Sandbox/approvals клиента продолжают действовать отдельно.

- Codex: custom subagents наследуют sandbox/approvals родителя. Устаревшие
  directory profiles и agent default_permissions удалены; отдельная роль не
  получает техническую категорийную изоляцию из своего TOML. Не добавляйте обеим
  ролям broad write для internal/**. Если нужен pre-write запрет, требуется
  отдельно проверенный mediating hook или invocation sandbox.
- Claude Code: набор tools и permissions — дополнительные ограничения клиента.
  deny/ask/allow и tool globs не являются нашей классификацией; ограничения
  Edit/Write не гарантируют ограничения всех Bash writes.
- OpenCode: permission patterns имеют last-match-wins, отличающийся от unordered
  ownership. Tool permissions не заменяют проверку plan/category; широкое
  edit: allow не используется как свидетельство семантической изоляции.

Enki не переводит ownership globs в vendor globs и не имитирует их matching.
Native semantic enforcement в этом релизе не предоставляется, поэтому ему не
приписываются непроверенные гарантии. Источники и ADR:
[Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents),
[Claude permissions](https://code.claude.com/docs/en/permissions),
[OpenCode permissions](https://opencode.ai/docs/permissions/),
`docs/llm/decisions/0001-semantic-agent-boundaries.md`.

## Сохранённые запреты

Нельзя commit/push/reset без явного запроса; никакие разрешённые пути не дают
runtime/cloud полномочий. Реальные deploy/apply/destroy/import/state mutations
остаются DevOps-only по ops rules и подтверждённому уровню риска; R4 требует
явного согласия пользователя на точные действие, цель и scope. IaC authors
работают только против disposable target. Не использовать bypass/force/no-verify
без явного разрешения. Не менять agent configuration без отдельной авторизации.
При неоднозначности — CLARIFICATION REQUIRED; ownership неизвестного пути не
угадывается и не расширяется самим агентом.

## Reporting control artifacts

`run.json`, `events.jsonl`, sealed epochs and derived reports under `.enki/runs`
(or an explicit external run directory) are Coordinator-owned living state.
Do not put them in role allowed-lists or overwrite them during Enki updates.
Writes happen before snapshot or after audit, never inside an attributed role
interval. The reporting helper has no authority to broaden role grants or
runtime permissions. Sealing/report rendering is outside the measured flow's
working phase; the accounting boundary is specified in `reporting.md`.

## Level selection responsibility

`docs/llm/level-selection.md` owns eligibility criteria. Planner selects levels in milestone chains;
Coordinator selects them directly for `fix`/`code` and validates before dispatch. Executors retain every category/domain,
exact-path and content restriction but do not repeat complexity classification.
Moving assignment criteria does not broaden a role grant or authorize retries.

## Local fix workflow

`fix` and `code` reuse the `code-only` guard phase and immutable application-role grants;
it is an execution workflow marker, not another guard chain. Coordinator prepares
and validates exact invocation plans and selects levels under level-selection.md
without Planner. Developer still cannot edit tests, test support, documentation
or agent configuration. Coordinator owns authorized documentation/configuration
edits; Auditor/user maintenance of docs/llm/audit/** and docs/llm/ops/** remains.
Independent Reviewer is read-only; Coordinator performs final verification.
Reporting control writes stay outside each snapshot → invocation → audit interval.

## Task control records

Project-owned `docs/llm/tasks/**` records are Coordinator control state, already
protected by the guard. No task file is placed in a delegated author allowed-list.
CRUD, status/history/evidence updates and reporting writes happen before snapshot
or after audit. Selecting a task supplies a requirements contract, not additional
role grants. Helper `.enki/tasks.py` is managed runtime; task records are living
data preserved by updates. See tasks.md; task management is not a new guard chain.

## Code execution marker

The saved-task code workflow uses the existing code-only guard phase for every
invocation. Report/task-history flow code controls orchestration and review
routing, not permissions. Coordinator owns its short plan, level selection and
final checks. Developer/Test-writer/Reviewer ceilings and protected task records
remain unchanged; no code guard chain or broader manifest/domain grant is added.

## Standalone review execution marker

review uses the existing code-only guard phase with allowed = [] for Reviewer,
Security Reviewer and Validator. It adds no write grants, guard schema or task
execution. Project-scope analysis includes the agreed first-party inventory;
Validator runs only supplied safe test/coverage commands. Coordinator specifies
external diagnostic scratch and prepares any isolated copy before invocation;
review does not authorize source/config repairs, dependency installation or real
environment changes. Run/STATE control writes remain outside guard intervals.
