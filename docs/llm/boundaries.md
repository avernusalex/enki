# Agent boundaries

Per-agent path scopes и протокол enforcement.

---

## Allowed / Forbidden paths

| Агент | Может писать (Edit/Write) | Запрещено писать | Read везде | Bash |
|-------|---------------------------|-------------------|------------|------|
| Coordinator | везде (обычно делегирует) | — | да | да |
| Planner | — | весь репо | да | read-only |
| Architect | `docs/llm/decisions/**` | весь src/tests/deploy | да | read-only |
| Test-writer (senior) | `tests/**` (включая shared test setup: фикстуры, bootstrap, базовые тест-классы, общие helper'ы — в любой форме, принятой в проекте) | `src/**`, `deploy/**`, `docs/**` | да | test runners |
| Test-writer-Junior | `tests/**` (только тестовые файлы, явно названные Planner'ом; любой shared test setup — read-only) | `src/**`, `deploy/**`, `docs/**`, shared test setup, манифесты/локфайлы | да | test runners |
| Developer (senior) | `src/**`, `services/**/src/**`, манифесты и локфайлы проекта (в любой форме для его экосистемы) | `tests/**`, `deploy/**`, `docs/**` | да | dev + test runners |
| Developer-Junior | `src/**`, `services/**/src/**` (только файлы, явно названные Planner'ом) | `tests/**`, `deploy/**`, `docs/**`, манифесты и локфайлы проекта | да | dev + test runners |
| Reviewer | — | весь репо | да | read-only. Reviewer оценивает diff во всех чейнах (`code-only`, `deploy-only`, `mixed`): в `deploy-only` это deploy-артефакты (манифесты, CI/CD config, compose, systemd, serverless) согласно `docs/llm/ops/**`. Никаких scope-ограничений на тип diff'а — Reviewer судит по плану, spec'у и контрактам ролей. |
| Fixer | только файлы из списка findings Reviewer'а (явный список от Coordinator); **никогда `tests/**`** | `tests/**` и всё остальное вне списка | да | dev + test runners |
| Auditor | `docs/llm/audit/**`, `docs/llm/ops/**`, `docs/llm/tech-debt.md` | `src/**`, `tests/**`, `deploy/**`, `k8s/**`, `helm/**`, `infra/**`, `ops/**`, `.github/**`, `docs/llm/**` outside allowed audit files | да | read-only repo inspection |
| DevOps | paths explicitly allowed by `docs/llm/ops/deployment.md` / `docs/llm/ops/builds.md` (commonly `deploy/**`, `k8s/**`, `helm/**`, `infra/**`, `ops/**`, documented CI/compose/systemd/serverless config, operational docs outside `docs/llm/**` named by ops rules) | `src/**`, `tests/**`, `docs/llm/**` | да | commands documented in `docs/llm/ops/**`, plan, or requester/Coordinator input |
| Validator | — | весь репо | да | команды, переданные Coordinator'ом (test runners, linters, typecheckers, опционально runtime/health-check); ничего деструктивного |

---

## Enforcement (post-hoc)

После возврата каждого агента Coordinator выполняет:

```bash
git status --porcelain
git diff --name-only HEAD
```

Сверяет с allowed-list агента.

**Нарушение → реакция:**

1. **Первое нарушение** — Coordinator делает `git checkout -- <out-of-scope-files>` (для tracked) или `rm` (для new), и возвращает агенту сообщение: «Ты тронул `<X>`, что вне твоего scope `<Y>`. Откатил. Сделай задачу заново только в [allowed paths]».
2. **Второе нарушение того же агента в той же задаче** — fail, эскалация пользователю.

---

## Hard prohibitions (для всех агентов кроме Coordinator)

- Никогда не делать `git push`, `git reset --hard`, `git checkout -- <чужие-файлы>` — право Coordinator'а.
- Никогда не запускать deploy/runtime mutation commands (`kubectl apply/delete/scale/patch/replace`, `helm upgrade`, `terraform apply/destroy`, `docker compose up`, system service mutations, cloud deploy commands, etc.) — право DevOps и только если это разрешено `docs/llm/ops/**` или requester/Coordinator context. R4 critical/destructive actions still require explicit user approval for the exact action, target, and scope.
- Никогда не использовать `--no-verify`, `--no-edit`, `--force` без явного разрешения пользователя.
- Никогда не модифицировать `AGENTS.md`, `CLAUDE.md`, `.claude/agents/**`, `.opencode/agents/**`, `docs/llm/pipeline.md`, `docs/llm/boundaries.md`, `docs/llm/files.md` — изменения правил pipeline только по явному запросу пользователя. При изменении агента — обязательно обновлять и `.claude/agents/<name>.md`, и `.opencode/agents/<name>.md` синхронно (см. `pipeline.md` → Поддержание parity).
- Никогда не коммитить и не пушить от себя — это право Coordinator'а после явного approve.

---

## Приоритет правил

Hard rule №1 из `AGENTS.md` («не фантазировать») **перевешивает любые scope-правила**. Лучше вернуть `CLARIFICATION REQUIRED`, чем «угадаю в рамках scope».

Если внутри scope не хватает данных для уверенного решения — это clarification, не «допишу как смогу».
