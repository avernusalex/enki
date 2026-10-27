# Pipeline

Многоагентный workflow для задач уровня майлстоуна. Coordinator оркестрирует через инструмент-специфичный механизм:

| ЛЛМ-инструмент | Coordinator | Запуск subagent'а |
|----------------|-------------|--------------------|
| Claude Code | Главный Claude в чате | `Task(subagent_type="planner", prompt=...)` |
| OpenCode | Primary agent (`build` или кастомный) | `@planner ...` или Task tool |
| Codex CLI | Главный Codex thread (рекомендуется gpt-6.1-sol, high) | `spawn_agent("planner", prompt=...)` (нативный tool) |

Pipeline и роли — **те же**. Различия только в инструмент-специфичном API. Файлы агентов — в `.claude/agents/`, `.opencode/agents/` и `.codex/agents/` с одинаковым телом system prompt'а.

---

## Триггер

```
USER: enki full <prompt>
```

`<prompt>` — либо селектор существующего майлстоуна (напр. `enki full 01`), либо цель, из которой Coordinator генерирует черновик spec. Грамматика команд и реестр флоу — в `docs/llm/commands.md`.

Coordinator:
1. Резолвит `<prompt>`: селектор → читает `docs/llm/milestones/NN-*.md`; цель → генерирует черновик майлстоуна и **подтверждает acceptance criteria** у пользователя перед запуском (нельзя выдумывать AC).
2. Если spec неоднозначен → `CLARIFICATION REQUIRED` пользователю, pipeline **не запускается**.
3. Определяет тип: `code-only` / `deploy-only` / `iac` / `mixed`.
4. Запускает соответствующую цепочку.

Команда `enki plan <prompt>` запускает только планирование (Planner, плюс Architect при эскалации), без тестов и имплементации.

Команда `enki iac <prompt>` запускает цепочку `iac` для изменений в project-declared `deployment_iac/iac` и `manifests_build/iac` независимо от каталогов. Coordinator не выбирает `iac` автоматически из `code-only` — команда явная, чтобы операции против реальной инфры не запускались по ошибке. `iac` чейн требует заполненного `docs/llm/ops/iac.md` (особенно disposable-target и allowed commands) — иначе `iac-test-writer` и `iac-developer` вернут `CLARIFICATION REQUIRED`.

---

## Цепочки

### code-only

```
Planner (opus)
   ↓ план
Coordinator: сохраняет ## Plan в файл майлстоуна
   ↓
[Architect (opus)] — только если Planner вернул эскалацию
   ↓
Test-writer (senior, sonnet) или Test-writer-Junior (haiku) — красные тесты. Уровень берётся из поля `### Test-writer level` в плане Planner'а. По умолчанию — senior.
   ↓
Coordinator: запускает тесты — все новые FAIL по правильной причине (AssertionError / ImportError)? Если нет, Test-writer переделывает.
Если Test-writer-Junior вернул блок `ESCALATE TO SENIOR TEST-WRITER` — Coordinator поднимает задачу на senior Test-writer'а без участия пользователя. Эскалация юниора не тратит раунд (см. Reviewer-loop ниже).
   ↓
Developer (senior, sonnet) или Developer-Junior (haiku) — реализация. Уровень берётся из поля `### Developer level` в плане Planner'а. По умолчанию — senior.
   ↓
Coordinator: запускает тесты и boundary_guard audit по baseline этой invocation; Developer не менял tests/test_support независимо от размещения. Нарушение → stop, сохранить delta и передать владельцу; без автоматического reset.
Если Developer-Junior вернул блок `ESCALATE TO SENIOR DEVELOPER` — Coordinator поднимает задачу на senior Developer'а без участия пользователя. Эскалация юниора не тратит раунд (см. Reviewer-loop ниже).
Senior Developer может запросить EXTENDED SCOPE в том же модуле; Coordinator проверяет classification и обновляет exact-path plan до записи. Нельзя переклассифицировать путь или выйти за category/domain ceiling; cross-module → CLARIFICATION REQUIRED. Junior-уровень EXTENDED SCOPE не использует, эскалирует на senior.
   ↓
Reviewer (opus) — approve или список фиксов
   ↓
[Fixer (sonnet)] — применяет фиксы из списка Reviewer'а. Раундов dev→review→fix не больше 2. Fixer никогда не трогает tests/test_support или policy-as-code contracts независимо от расположения: если Reviewer пометил тест неверным, Coordinator ре-роутит правку на Test-writer'а, а не на Fixer'а.
   ↓
Validator (haiku) — финальный прогон переданных Coordinator'ом команд (tests + lint + typecheck, опц. runtime/health)
   ↓
Coordinator: итог пользователю
```

### deploy-only

```
Planner (opus)
   ↓ план
[Architect (opus)] — только при эскалации
   ↓
DevOps (sonnet) — изменения в deploy-артефактах согласно `docs/llm/ops/**`
   ↓
Coordinator: boundary_guard audit по baseline DevOps; exact paths и category/domain должны также быть разрешены ops rules
   ↓
Reviewer (opus) — approve или список фиксов по deploy diff (манифесты/CI/IaC-обвязка вне `iac` чейна). Reviewer-loop тот же: не больше 2 раундов.
   ↓
[Fixer (sonnet)] — фиксы из списка Reviewer'а. Fixer никогда не трогает tests/test_support или policy-as-code contracts независимо от расположения.
   ↓
Validator (haiku) — финальный прогон команд из `docs/llm/ops/**` (build/deploy verification, health-check)
   ↓
Coordinator: итог пользователю
```

### iac

```
Planner (opus)
   ↓ план (включает поле `### Pipeline type: iac` и IaC-stack из ops/iac.md)
Coordinator: сохраняет ## Plan в файл майлстоуна
   ↓
[Architect (opus)] — только при эскалации (blast-radius ≥ R3, мульти-провайдер, изменение state backend)
   ↓
iac-test-writer (sonnet) — красные IaC-тесты: plan-as-contract, policy-as-code, converge-idempotence, state-verification. Пишет только в project-declared tests/iac и test_support/iac, включая policy-as-code contracts. Junior-уровня для IaC не существует.
   ↓
Coordinator: запускает IaC-тесты — все новые FAIL по правильной причине против disposable-target? Если нет, iac-test-writer переделывает.
   ↓
iac-developer (sonnet) — IaC реализация против disposable-target. Пишет в project-declared deployment_iac/iac и manifests_build/iac. Никогда не меняет tests/test_support или policy-as-code contracts. Junior-уровня для IaC не существует.
   ↓
Coordinator: запускает IaC-тесты и boundary_guard audit по baseline iac-developer; нарушение semantic contract → stop и разбор delta без автоматического reset.
   ↓
Reviewer (opus) — approve или список фиксов (особое внимание: пиннинг, blast radius, secret references, state backend, idempotence evidence)
   ↓
[Fixer (sonnet)] — применяет фиксы. Раундов dev→review→fix не больше 2. Fixer никогда не трогает tests/test_support или policy-as-code contracts: если Reviewer пометил тест неверным, Coordinator ре-роутит правку на iac-test-writer'а.
   ↓
Validator (haiku) — финальный прогон IaC-тестов и policy-bundle против disposable-target. Сохраняет approved-artifact (terraform plan-file / helm template / kubectl diff / pulumi preview / CloudFormation change-set) с идентичностью (path + hash + git ref). **Validator FAIL в `iac` чейне — terminal**: pipeline останавливается, Coordinator эскалирует пользователю с конкретным diff'ом (расхождение plan-as-contract, drift, policy-violation, идентичность артефакта). Никакого автоматического реверса на iac-developer или iac-test-writer на этом шаге — IaC-проблема против реальной инфры требует human judgement.
   ↓
[DevOps (sonnet) — apply approved-artifact] — только если майлстоун явно просит apply против реальной среды И уровень риска подтверждён пользователем (R3 для prod IaC apply, R4 для destroy/replace). DevOps читает `docs/llm/ops/iac.md`, проходит 5-шаговый pre-apply gate из своего system prompt'а, выполняет apply, прогоняет post-apply state-verification из project-declared IaC test paths.
   ↓
Coordinator: итог пользователю
```

### mixed

`code-only до Validator → DevOps → финальный Validator`. Финальный Validator проверяет, что задеплоено и поды живы.

---

## Обязательный gate каждой invocation

Planner готовит конкретный allowed-list: path, category, domain, assigned role,
включая новые/удаляемые пути и оба конца rename. Coordinator формирует отдельный
JSON-план для каждой роли/активной фазы по boundaries.md. План не может расширить
category/domain ceilings; source/tests могут находиться в одном пакете.

Перед любой ролью (включая read-only) Coordinator валидирует её план и вызывает
`.enki/boundary_guard.py snapshot`. План, baseline и записанный digest находятся
вне checkout и вне editable scope агента; для audit применяется доверенный guard.
На весь интервал snapshot → agent → audit допускается один writer. После роли
обязателен `.enki/boundary_guard.py audit`: tracked/untracked/ignored, index и
worktree, добавления, удаления и оба rename endpoints. Неизменённая старая грязь
не принадлежит агенту. Policy/plan/HEAD tampering и unknown/ambiguous пути не
принимаются. Кеши/артефакты направляются вне checkout либо явно согласовываются.

Read-only роли имеют пустой allowed-list. Сбой или DENY останавливает цепочку;
сохраняются preexisting changes и agent delta, автоматические checkout/reset/rm
запрещены. При конкурентном вмешательстве attribution неопределён — stop и
согласование, а не обвинение агента. Host sandbox/approvals — отдельный слой;
этот gate не является per-role OS sandbox. Полный контракт и CLI — boundaries.md.

---

## Протокол CLARIFICATION

На любом шаге агент может вернуть:

```
CLARIFICATION REQUIRED
Вопросы:
1. ...
2. ...
Что я НЕ буду делать до ответа:
- ...
```

Coordinator:
1. Останавливает pipeline.
2. Передаёт вопросы пользователю в чат **дословно**, без перефразирования.
3. Дожидается ответа.
4. Возобновляет с того же шага, передавая агенту обновлённый контекст.

Никаких «я угадаю исходя из контекста».

---

## Передача контекста между агентами

Каждый агент получает СВОЮ слепленную Coordinator'ом prompt-нагрузку — **не всю историю чата**.

| Агент | Получает |
|-------|----------|
| Planner | spec майлстоуна + relevant code paths (через Glob) |
| Architect | план + конкретный пункт эскалации |
| Test-writer (senior) | spec + plan + exact paths + category/domain тестов и test_support + `Test-writer level: senior` маркер |
| Test-writer-Junior | spec + plan + явный список разрешённых тестовых файлов от Planner'а + `Test-writer level: junior` маркер |
| Developer (senior) | план + tests (как контракт) + relevant project-declared application paths + `Developer level: senior` маркер |
| Developer-Junior | план + tests (как контракт) + явный список разрешённых файлов от Planner'а + `Developer level: junior` маркер |
| iac-test-writer | spec + plan + `docs/llm/ops/iac.md` + `docs/llm/audit/iac.md` + exact paths + category/domain IaC tests/test_support и policies + disposable-target spec |
| iac-developer | план + IaC tests (как контракт) + `docs/llm/ops/iac.md` + relevant IaC paths + disposable-target spec |
| Reviewer | план + полный diff + spec |
| Fixer | список фиксов от Reviewer + diff |
| DevOps | план + `docs/llm/ops/**` (rules) + `docs/llm/audit/**` (если аудит проведён, фактическое состояние сервисов/инфры) + paths манифестов и deploy-артефактов; для `iac` apply — approved-artifact + `docs/llm/ops/iac.md` + risk-level approval. Никакой жёсткой привязки к `kubectl` — runtime-фактология читается из ops/audit-файлов проекта. |
| Validator | команды для запуска + ожидаемый результат |

История диалога с пользователем НЕ пробрасывается в subagent'ов — только релевантный технический контекст.

---

## Reviewer-loop

### Glossary

- **Attempt** — одна попытка одной роли выполнить задачу (один прогон Developer'а, один прогон Reviewer'а, один прогон Fixer'а, и т.д.).
- **Round** — полный цикл Developer/Fixer → Reviewer → (опц. Fixer). Лимит — 2 раунда на майлстоун (в `code-only`, `deploy-only`, `iac`, `mixed` чейнах).
- **Escalation** — возврат агентом блока `CLARIFICATION REQUIRED`, `ESCALATE TO SENIOR <ROLE>`, `ESCALATE TO ARCHITECT`, или (для Senior Developer/Test-writer) `EXTENDED SCOPE: <files> — <reason>`.

### Раунды

- Раунд 1: Developer → Reviewer → (Fixer)
- Раунд 2: повторный Reviewer → (Fixer)
- Раунд 3: эскалация пользователю с конкретным списком противоречий

Цель — не зацикливаться. Несхождение за 2 круга = проблема в spec/плане, не в исполнении.

### Что НЕ тратит раунд

- `ESCALATE TO SENIOR DEVELOPER` от Developer-Junior → Coordinator ре-роутит на senior Developer'а. Это **не** тратит раунд.
- `ESCALATE TO SENIOR TEST-WRITER` от Test-writer-Junior → Coordinator ре-роутит на senior Test-writer'а. Это **не** тратит раунд.
- `CLARIFICATION REQUIRED` от любого агента → pipeline остановлен до ответа пользователя. Это **не** тратит раунд.
- `ESCALATE TO ARCHITECT` от Planner'а → Coordinator поднимает дизайн-вопрос на Architect'а. Это **не** тратит раунд.
- `EXTENDED SCOPE: <files> — <reason>` от Senior Developer'а в пределах того же модуля → Coordinator валидирует scope, продолжает с расширенным allowed-list. Это **не** тратит раунд.

### Что тратит раунд

- Reviewer вернул findings → Fixer применил → повторный Reviewer. Это один полный раунд.
- Reviewer вернул findings, помеченные как test-bug → Coordinator ре-роутит на Test-writer'а (а не Fixer'а) → повторный Reviewer. Это один полный раунд.

---

## Модели

В 0.1.14 модели и уровни reasoning фиксированы для каждой роли. Planner
выбирает только junior/senior; динамический выбор model/effort отложен до
следующего релиза. Обозначения opus/sonnet/haiku в схемах выше — семейства,
точные версии и effort заданы в таблице и конфигурациях ролей.

| Агент | Claude Code (`model` + `effort`) | OpenCode (`model` + `effort`) | Codex CLI (`model` + `model_reasoning_effort`) |
|-------|--------------------------------|------------------------------|-----------------------------------------------|
| Coordinator | `claude-opus-5-5` + `high` | `anthropic/claude-opus-5-5` + `high` | `gpt-6.1-sol` + `high` |
| Planner | `claude-opus-5-5` + `high` | `anthropic/claude-opus-5-5` + `high` | `gpt-6.1-sol` + `high` |
| Architect | `claude-opus-5-5` + `high` | `anthropic/claude-opus-5-5` + `high` | `gpt-6-astra` + `high` |
| Test-writer (senior) | `claude-sonnet-5-5` + `high` | `anthropic/claude-sonnet-5-5` + `high` | `gpt-6.1-sol` + `high` |
| Test-writer-Junior | `claude-haiku-5-5` + `medium` | `anthropic/claude-haiku-5-5` + `medium` | `gpt-6-luna` + `high` |
| Developer (senior) | `claude-sonnet-5-5` + `medium` | `anthropic/claude-sonnet-5-5` + `medium` | `gpt-6.1-sol` + `medium` |
| Developer-Junior | `claude-haiku-5-5` + `medium` | `anthropic/claude-haiku-5-5` + `medium` | `gpt-6-luna` + `high` |
| iac-test-writer | `claude-sonnet-5-5` + `high` | `anthropic/claude-sonnet-5-5` + `high` | `gpt-6.1-sol` + `high` |
| iac-developer | `claude-sonnet-5-5` + `medium` | `anthropic/claude-sonnet-5-5` + `medium` | `gpt-6.1-sol` + `medium` |
| Reviewer | `claude-opus-5-5` + `high` | `anthropic/claude-opus-5-5` + `high` | `gpt-6.1-sol` + `high` |
| Fixer | `claude-sonnet-5-5` + `medium` | `anthropic/claude-sonnet-5-5` + `medium` | `gpt-6-luna` + `high` |
| DevOps | `claude-sonnet-5-5` + `medium` | `anthropic/claude-sonnet-5-5` + `medium` | `gpt-6.1-sol` + `medium` |
| Auditor | `claude-sonnet-5-5` + `medium` | `anthropic/claude-sonnet-5-5` + `medium` | `gpt-6.1-sol` + `medium` |
| Validator | `claude-haiku-5-5` + `medium` | `anthropic/claude-haiku-5-5` + `medium` | `gpt-6-luna` + `high` |

Coordinator — основной чат, а не установленный subagent: его строка задаёт
рекомендуемые стартовые настройки. Файлы ролей не переключают модель и effort
уже открытого чата; их выбирают в настройках/при запуске соответствующего клиента.

Astra используется для архитектурных решений; Sol — для планирования,
реализации, аудита и ревью; Luna — для узких задач с явным контрактом.
У Claude роли распределены между Opus, Sonnet и Haiku с закреплёнными ID 5.5.
Effort задан явно: high для архитектуры, планирования, ревью и авторов тестов;
medium для остальных Claude-ролей. Уровни разных моделей не эквивалентны.
Fable и альтернативные профили в этот релиз не включены.

OpenCode использует провайдер `anthropic`: поля `effort` и
`thinking: { type: adaptive }` в YAML frontmatter передаются как model options.
Старые `temperature` удалены для совместимости с новыми Claude-моделями.
Нужен клиент/provider SDK с поддержкой выбранных моделей и этих параметров;
проверка конфигураций не подтверждает доступ аккаунта или выполненный LLM-вызов.

Источники, проверенные 2026-10-19:
- [Codex models](https://learn.chatgpt.com/docs/models).
- [Claude Code subagents: model и effort](https://code.claude.com/docs/en/sub-agents).
- [Claude model IDs](https://platform.claude.com/docs/en/models/overview).
- [OpenCode agent model options](https://opencode.ai/docs/agents/#additional).
- [Anthropic AI SDK: effort и adaptive thinking](https://ai-sdk.dev/providers/ai-sdk-providers/anthropic).

---

## Поддержание parity между инструментами

При любом изменении агента (system prompt, scope, model) **обновлять все три файла**:
- `.claude/agents/<name>.md` — для Claude Code
- `.opencode/agents/<name>.md` — для OpenCode
- `.codex/agents/<name>.toml` — для Codex CLI

Тело system prompt'а должно быть **идентичным** между всеми тремя файлами:
- В Claude Code и OpenCode это текст после YAML frontmatter'а.
- В Codex CLI это значение поля `developer_instructions` (TOML triple-quoted string).

Различается только frontmatter (инструмент-специфичный формат).

Если файлы разойдутся — это нарушение parity. Reviewer обязан проверять синхронность при изменениях в `.claude/agents/**`, `.opencode/agents/**` или `.codex/agents/**`.

Codex CLI использует `.codex/config.toml` для поддерживаемых настроек `[agents]`. Subagents наследуют sandbox/approvals родителя; directory permission profiles и role default_permissions не являются semantic enforcement. Все адаптеры используют общий guard-протокол из boundaries.md; ownership patterns не переводятся в vendor permission globs.

## Отчёт каждого запуска команды

Все принятые команды `enki` (`full`, `plan`, `iac`, `audit`, `sync`) используют
общий lifecycle из `docs/llm/reporting.md`. Это обёртка над выбранным flow.
Coordinator создаёт run до работы, регистрирует вызов до snapshot и результат
после audit. Повторный вызов получает новый invocation ID и причину возврата.

После всех проверок, обновления state и подготовки ответа Coordinator вызывает
`finish` и публикует интерактивный отчёт последним действием. Измерение закрыто
до генерации/публикации отчёта: Coordinator показан завершённым в пределах этой
границы. Паузы и ошибки тоже создают отчёт; после ответа пользователя продолжается
тот же run с новой эпохой. Данные не изменяются при повторном открытии отчёта.

## Выбор уровня и выполнение

Критерии назначения junior/senior находятся в `docs/llm/level-selection.md`.
Planner оценивает их при подготовке плана; Coordinator валидирует назначение
перед dispatch. Исполнитель не проводит повторную классификацию сложности.
Он проверяет фактический контракт и разрешённые границы: противоречие требует
уточнения, новая запрещённая операция или неудачная первая попытка junior —
передачи Coordinator для маршрутизации. Пересмотр плана или новые факты
запускают повторную оценку у Planner/Coordinator. Пороговые значения, модели,
права записи и single-attempt policy этим переносом не изменяются.
