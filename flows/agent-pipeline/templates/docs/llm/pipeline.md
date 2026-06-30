# Pipeline

Многоагентный workflow для задач уровня майлстоуна. Coordinator оркестрирует через инструмент-специфичный механизм:

| ЛЛМ-инструмент | Coordinator | Запуск subagent'а |
|----------------|-------------|--------------------|
| Claude Code | Главный Claude в чате | `Task(subagent_type="planner", prompt=...)` |
| OpenCode | Primary agent (`build` или кастомный) | `@planner ...` или Task tool |
| Codex CLI | Главный Codex thread (gpt-5.5) | `spawn_agent("planner", prompt=...)` (нативный tool) |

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

Команда `enki iac <prompt>` запускает цепочку `iac` для изменений в `terraform/**`, `ansible/**`, `helm/**`, `k8s/**`, `pulumi/**`, `cloudformation/**`, `puppet/**`, `chef/**`, `crossplane/**`, `infra/**` и связанных IaC локфайлах. Coordinator не выбирает `iac` автоматически из `code-only` — команда явная, чтобы операции против реальной инфры не запускались по ошибке. `iac` чейн требует заполненного `docs/llm/ops/iac.md` (особенно disposable-target и allowed commands) — иначе `iac-test-writer` и `iac-developer` вернут `CLARIFICATION REQUIRED`.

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
Coordinator: запускает тесты + `git diff --name-only` (Developer не трогал `tests/`?). Нарушение → откат + retry.
Если Developer-Junior вернул блок `ESCALATE TO SENIOR DEVELOPER` — Coordinator поднимает задачу на senior Developer'а без участия пользователя. Эскалация юниора не тратит раунд (см. Reviewer-loop ниже).
Senior Developer может расширить scope в пределах того же модуля через явный блок `EXTENDED SCOPE: <files> — <reason>`; кросс-модульное расширение → `CLARIFICATION REQUIRED`. Junior-уровень EXTENDED SCOPE не использует, эскалирует на senior.
   ↓
Reviewer (opus) — approve или список фиксов
   ↓
[Fixer (sonnet)] — применяет фиксы из списка Reviewer'а. Раундов dev→review→fix не больше 2. Fixer никогда не трогает `tests/**`: если Reviewer пометил тест неверным, Coordinator ре-роутит правку на Test-writer'а, а не на Fixer'а.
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
Coordinator: `git diff --name-only` (DevOps не вышел за scope, разрешённый `docs/llm/ops/deployment.md` / `docs/llm/ops/builds.md`?)
   ↓
Reviewer (opus) — approve или список фиксов по deploy diff (манифесты/CI/IaC-обвязка вне `iac` чейна). Reviewer-loop тот же: не больше 2 раундов.
   ↓
[Fixer (sonnet)] — фиксы из списка Reviewer'а. Fixer никогда не трогает `tests/**`.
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
iac-test-writer (sonnet) — красные IaC-тесты: plan-as-contract, policy-as-code, converge-idempotence, state-verification. Пишет только в `tests/iac/**` и `policies/**`. Junior-уровня для IaC не существует.
   ↓
Coordinator: запускает IaC-тесты — все новые FAIL по правильной причине против disposable-target? Если нет, iac-test-writer переделывает.
   ↓
iac-developer (sonnet) — IaC реализация против disposable-target. Пишет в `terraform/**`, `ansible/**`, `puppet/**`, `chef/**`, `helm/**`, `k8s/**`, `infra/**`, `pulumi/**`, `cloudformation/**`, `crossplane/**` и IaC локфайлы. Никогда не трогает `tests/**` и `policies/**`. Junior-уровня для IaC не существует.
   ↓
Coordinator: запускает IaC-тесты + `git diff --name-only` (iac-developer не трогал `tests/iac/**` и `policies/**`?). Нарушение → откат + retry.
   ↓
Reviewer (opus) — approve или список фиксов (особое внимание: пиннинг, blast radius, secret references, state backend, idempotence evidence)
   ↓
[Fixer (sonnet)] — применяет фиксы. Раундов dev→review→fix не больше 2. Fixer никогда не трогает `tests/iac/**`/`policies/**`: если Reviewer пометил тест неверным, Coordinator ре-роутит правку на iac-test-writer'а.
   ↓
Validator (haiku) — финальный прогон IaC-тестов и policy-bundle против disposable-target. Сохраняет approved-artifact (terraform plan-file / helm template / kubectl diff / pulumi preview / CloudFormation change-set) с идентичностью (path + hash + git ref). **Validator FAIL в `iac` чейне — terminal**: pipeline останавливается, Coordinator эскалирует пользователю с конкретным diff'ом (расхождение plan-as-contract, drift, policy-violation, идентичность артефакта). Никакого автоматического реверса на iac-developer или iac-test-writer на этом шаге — IaC-проблема против реальной инфры требует human judgement.
   ↓
[DevOps (sonnet) — apply approved-artifact] — только если майлстоун явно просит apply против реальной среды И уровень риска подтверждён пользователем (R3 для prod IaC apply, R4 для destroy/replace). DevOps читает `docs/llm/ops/iac.md`, проходит 5-шаговый pre-apply gate из своего system prompt'а, выполняет apply, прогоняет post-apply state-verification из `tests/iac/**`.
   ↓
Coordinator: итог пользователю
```

### mixed

`code-only до Validator → DevOps → финальный Validator`. Финальный Validator проверяет, что задеплоено и поды живы.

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
| Test-writer (senior) | spec + plan + список тестовых директорий и фикстур + `Test-writer level: senior` маркер |
| Test-writer-Junior | spec + plan + явный список разрешённых тестовых файлов от Planner'а + `Test-writer level: junior` маркер |
| Developer (senior) | план + tests (как контракт) + relevant src paths + `Developer level: senior` маркер |
| Developer-Junior | план + tests (как контракт) + явный список разрешённых файлов от Planner'а + `Developer level: junior` маркер |
| iac-test-writer | spec + plan + `docs/llm/ops/iac.md` + `docs/llm/audit/iac.md` + список тестовых директорий (`tests/iac/**`, `policies/**`) + disposable-target spec |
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

| Агент | Уровень | Claude Code (`model:`) | OpenCode (`model:`) | Codex CLI (`model` + `model_reasoning_effort`) | Почему |
|-------|---------|------------------------|---------------------|-----------------------------------------------|--------|
| Coordinator | — | этот чат, Opus | primary agent, Opus | главный thread, `gpt-5.5` + `high` | Оркестрация, разрешение конфликтов |
| Planner | Opus | `opus` | `anthropic/claude-opus-4-7` | `gpt-5.5` + `high` | Дизайн-мышление |
| Architect | Opus | `opus` | `anthropic/claude-opus-4-7` | `gpt-5.5` + `xhigh` | Тяжёлые дизайн-решения |
| Test-writer (senior) | Sonnet | `sonnet` | `anthropic/claude-sonnet-4-6` | `gpt-5.4` + `medium` | TDD strict — качество тестов критично; дефолтный уровень |
| Test-writer-Junior | Haiku | `haiku` | `anthropic/claude-haiku-4-5-20251001` | `gpt-5.4-mini` + `low` | Тривиальные happy-path и expected-exception тесты по существующему паттерну; экономия ~3× на input против senior'а |
| Developer (senior) | Sonnet | `sonnet` | `anthropic/claude-sonnet-4-6` | `gpt-5.4` + `medium` | Прямая имплементация, дефолтный уровень |
| Developer-Junior | Haiku | `haiku` | `anthropic/claude-haiku-4-5-20251001` | `gpt-5.4-mini` + `low` | Тривиальные правки по существующему паттерну; экономика — ~15× дешевле senior'а на input |
| iac-test-writer | Sonnet | `sonnet` | `anthropic/claude-sonnet-4-6` | `gpt-5.4` + `medium` | IaC TDD: плотный домен (HCL/YAML/Jinja/Go-templates, провайдерные API), без junior-варианта потому что каждый IaC-тест работает с blast radius против disposable-target |
| iac-developer | Sonnet | `sonnet` | `anthropic/claude-sonnet-4-6` | `gpt-5.3-codex` + `medium` | IaC код: terraform/ansible/helm/k8s/pulumi — CLI-niche как DevOps, 30% input скидка через `gpt-5.3-codex`; без junior-варианта по той же причине, что и iac-test-writer |
| Reviewer | Opus | `opus` | `anthropic/claude-opus-4-7` | `gpt-5.5` + `high` | Качественное суждение |
| Fixer | Sonnet | `sonnet` | `anthropic/claude-sonnet-4-6` | `gpt-5.4-mini` + `medium` | Применить список правок (узкая задача) |
| DevOps | Sonnet | `sonnet` | `anthropic/claude-sonnet-4-6` | `gpt-5.3-codex` + `medium` | Манифесты + kubectl, CLI-niche, 30% input скидка |
| Validator | Haiku | `haiku` | `anthropic/claude-haiku-4-5-20251001` | `gpt-5.4-mini` + `low` | Запустить команды и вернуть статус |

Логика выбора Codex-моделей: 4 роли (Coordinator/Planner/Architect/Reviewer) на frontier `gpt-5.5` потому что там провал стоит дороже экономии токенов. Developer (senior) и Test-writer (senior) на `gpt-5.4` (SWE-Bench gap всего 0.9pp от 5.5). Developer-Junior, Test-writer-Junior, Fixer и Validator на `gpt-5.4-mini` (узкие задачи без творчества; для junior-ролей это смысл существования — резать стоимость на тривиальных правках и pattern-mirroring тестах). DevOps на `gpt-5.3-codex` ради 30% скидки на input в CLI-heavy домене.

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

Codex CLI дополнительно использует `.codex/config.toml` для глобальных `[agents]` настроек (max_threads, max_depth) и permission profiles, на которые ссылаются `.codex/agents/*.toml` через `default_permissions`. При изменении path-scope правил в `boundaries.md` — обновлять и `.codex/config.toml`.
