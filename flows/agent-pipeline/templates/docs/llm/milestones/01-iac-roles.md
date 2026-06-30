# Milestone 01 — IaC pipeline (roles, flow, boundaries, auditor, devops handoff)

## Type

`code-only`

## Version

`0.1.9`

## Goal

Расширить Enki agent-pipeline под infra-роль (Ansible / Terraform / Puppet /
Helm / k8s manifests), сохранив фирменную дисциплину: contract-first («тесты
до кода»), boundary-enforcement, anti-hallucination, R0–R4 risk-framing.
Закрыть пробелы #1 (нет IaC-роли) и #2 (нет infra-эквивалента TDD) из обсуждения
профиля «Linux Infrastructure TeamLead».

## Acceptance Criteria

- [ ] AC-1. Два новых агента существуют в трёх форматах: `iac-test-writer` и
      `iac-developer`. Body system-prompt'а идентичен между Claude / OpenCode /
      Codex (parity-гейт зелёный).
- [ ] AC-2. `iac-test-writer` имеет аналог Test Level Taxonomy для инфры:
      **plan-as-contract** (`terraform plan` / dry-run), **converge-idempotence**
      (molecule второй прогон = 0 changed), **state-verification**
      (testinfra/inspec против реальных fact-ов), **policy-as-code**
      (conftest/OPA/checkov/tflint/ansible-lint).
- [ ] AC-3. `iac-developer` имеет аналог Code Quality Bar для инфры:
      idempotency, blast radius, state-locking, provider/role pins, secret
      handling, drift-discipline.
- [ ] AC-4. Оба новых агента в Hard Rules **дословно** наследуют от DevOps
      запрет mutation-команд: `terraform apply/destroy`, `ansible-playbook` без
      `--check`, `kubectl apply/delete/patch/scale`, `helm install/upgrade`,
      `puppet apply`. Apply — только DevOps после Validator.
- [ ] AC-5. `pipeline.md` содержит четвёртую цепочку `iac` с явным порядком:
      Planner → [Architect?] → iac-test-writer → iac-developer → Reviewer →
      [Fixer?] → Validator → [DevOps apply?]. Таблица моделей содержит две новые
      строки. Таблица «передача контекста» — две новые строки.
- [ ] AC-6. `boundaries.md` содержит две новые строки: `iac-test-writer` →
      `tests/iac/**`, `policies/**`; `iac-developer` → `terraform/**`,
      `ansible/**`, `puppet/**`, `helm/**`, `k8s/**`, `infra/**`.
- [ ] AC-7. `devops.md` (×3 формата) содержит секцию **IaC handoff**: как
      принять артефакт от iac-цепочки (`terraform plan` файл / готовый
      плейбук / готовый chart) и применить с R3/R4 gate.
- [ ] AC-8. `auditor.md` (×3 формата) содержит routing-row для категории `iac` →
      `docs/llm/audit/iac.md`.
- [ ] AC-9. `docs/llm/audit/README.md` routing-table содержит строку для
      категории `iac`. `Read order` обновлён.
- [ ] AC-10. Создан `docs/llm/audit/iac.md` (Template-Version 1, versioned
      project-owned seed).
- [ ] AC-11. Создан `docs/llm/ops/iac.md` (Template-Version 1, versioned
      project-owned seed). `ops/README.md` Read order обновлён.
- [ ] AC-12. `docs/llm/files.md` содержит строки на всех новых агентов и оба
      новых docs/llm файла. `scripts/check_files_map.py` зелёный.
- [ ] AC-13. `docs/llm/commands.md` документирует `enki iac` как отдельную
      команду верхнего уровня.
- [ ] AC-14. `tests/test_sync_file.py` зелёный, включая новый тест на
      классификацию `audit/iac.md` и `ops/iac.md` как project-owned.
- [ ] AC-15. `pyproject.toml` версия `0.1.9`.
- [ ] AC-16. `CHANGELOG.md` 0.1.9 описывает: новые роли, новый flow, DevOps
      handoff, Auditor расширение, новые audit/ops seed-файлы.
- [ ] AC-17. Все 6 верификационных гейтов зелёные: `pytest`, `agent parity
      (13/13)`, `files.md drift-guard`, оба инсталлера компилируются, codex TOML
      парсятся, AGENTS.md root == template.

## Scope

### In

- `flows/agent-pipeline/templates/.claude/agents/iac-test-writer.md` (new)
- `flows/agent-pipeline/templates/.claude/agents/iac-developer.md` (new)
- `flows/agent-pipeline/templates/.opencode/agents/iac-test-writer.md` (new)
- `flows/agent-pipeline/templates/.opencode/agents/iac-developer.md` (new)
- `flows/agent-pipeline/templates/.codex/agents/iac-test-writer.toml` (new)
- `flows/agent-pipeline/templates/.codex/agents/iac-developer.toml` (new)
- `flows/agent-pipeline/templates/.claude/agents/devops.md` — добавить IaC
  handoff section
- `flows/agent-pipeline/templates/.opencode/agents/devops.md` — то же
- `flows/agent-pipeline/templates/.codex/agents/devops.toml` — то же
- `flows/agent-pipeline/templates/.claude/agents/auditor.md` — добавить routing
  row для категории `iac`
- `flows/agent-pipeline/templates/.opencode/agents/auditor.md` — то же
- `flows/agent-pipeline/templates/.codex/agents/auditor.toml` — то же
- `flows/agent-pipeline/templates/docs/llm/pipeline.md` — chain `iac` + models
  + context-passing
- `flows/agent-pipeline/templates/docs/llm/boundaries.md` — 2 new rows
- `flows/agent-pipeline/templates/docs/llm/files.md` — new rows
- `flows/agent-pipeline/templates/docs/llm/commands.md` — `pipeline:iac` mode
- `flows/agent-pipeline/templates/docs/llm/audit/README.md` — `iac` row +
  read-order
- `flows/agent-pipeline/templates/docs/llm/audit/iac.md` (new)
- `flows/agent-pipeline/templates/docs/llm/ops/README.md` — `iac.md` in read
  order
- `flows/agent-pipeline/templates/docs/llm/ops/iac.md` (new)
- `tests/test_sync_file.py` — new test for `audit/iac.md` and `ops/iac.md`
  classification
- `pyproject.toml` — version bump 0.1.8 → 0.1.9
- `CHANGELOG.md` — 0.1.9 entry
- `docs/llm/milestones/01-iac-roles.md` — this spec

### Out

- Junior варианты `iac-developer-junior` / `iac-test-writer-junior` — не сейчас
- Incident flow (`enki incident`) — 0.1.10+
- SLI/SLO flow (`enki slo`) — 0.1.11+
- Security/compliance ops-шаблон (CIS, secret rotation как процесс) — позже
- Реальные интеграции (Atlantis, Terragrunt, конкретный CI) — это уровень
  `docs/llm/ops/iac.md` у конечного проекта, не Enki-template
- Изменения инсталлера (`PROJECT_OWNED_TEMPLATE_DIRS` уже покрывает
  `docs/llm/audit/**` и `docs/llm/ops/**` целиком — новые seed-файлы попадают
  под versioned project-owned автоматически)

## Constraints

- Body system-prompt'ов всех ролей **дословно идентичен** между тремя
  форматами; различается только frontmatter / TOML-обвязка (см.
  `docs/llm/pipeline.md` → Поддержание parity).
- Hard Rule №1 (`AGENTS.md`): новые роли не должны выдумывать команды,
  пути, состояние. Где факт не верифицирован — `CLARIFICATION REQUIRED`.
- Hard Rule №3: никаких stubs, placeholders, TODO. Если фрагмент роли не может
  быть написан полно — это CLARIFICATION к user'у, не stub в файле.
- Шаблоны новых ролей следуют каноническому скелету существующих:
  `Input → What You Do / Iteration Protocol → Test Level Taxonomy (для
  test-writer) / Code Quality Bar (для developer) → Scope (Strict) → Hard Rules
  → Anti-Patterns → Stop / Escalation → Response Format`.
- Новые audit/ops файлы соблюдают существующий шаблон (`Template-Version: 1`,
  unset-значения, audit-questions в конце).

## Validation

- Tests: `uv run pytest` — все тесты (старые 7 + новый на iac classification).
- Lint: `python3 scripts/check_agent_parity.py` — 13 ролей зелёные.
- Lint: `python3 scripts/check_files_map.py` — 0 missing / 0 stale.
- Compile: `python3 -m py_compile src/enki/cli.py scripts/sync_agent_flow.py`.
- TOML parse: все 13 `.codex/agents/*.toml` парсятся.
- Doc-doc: `diff AGENTS.md flows/agent-pipeline/templates/AGENTS.md` — 0 строк
  расхождения.

## Notes

- Открытый вопрос на 0.1.10+: нужны ли junior-варианты IaC-ролей (зависит от
  реальной эксплуатации Enki в инфра-проекте; пока преждевременно).
- DevOps в этой версии получает только секцию «IaC handoff». Полная R-gate
  логика уже была у DevOps до этой версии (R3/R4 + change plan); новые
  агенты её только наследуют через ссылку, не дублируют.
- `iac-developer` пишет в те же каталоги, что и DevOps (`terraform/**` и
  т.д.). Это допустимо потому, что фазы не пересекаются: `iac-developer`
  работает до Validator без mutation; DevOps — после Validator с mutation и
  R-gate. Эту фазовую логику фиксируем в `pipeline.md` chain `iac` и в
  Scope/Hard Rules самих ролей.
