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
| iac-test-writer | `tests/iac/**`, `policies/**` (IaC-тесты, policy-as-code бандлы, тестовые фикстуры — terraform plan JSON, ansible inventories для проверки, helm values fixtures, kubectl manifests fixtures, conftest/OPA политики) | `src/**`, `tests/**` вне `tests/iac/**`, `terraform/**`, `ansible/**`, `puppet/**`, `chef/**`, `helm/**`, `k8s/**`, `infra/**`, `pulumi/**`, `cloudformation/**`, `crossplane/**`, IaC локфайлы, `docs/**`, `deploy/**` | да | IaC plan/dry-run/policy/lint commands из `docs/llm/ops/iac.md` (`terraform plan/validate/fmt`, `ansible-playbook --check --diff`, `helm template`, `helm lint`, `kubectl diff`, `kubectl apply --dry-run`, `pulumi preview`, `conftest test`, `checkov`, `tfsec`, `tflint`, `ansible-lint`, `kube-linter`, `kubesec`, тест-фреймворки terratest/kitchen/molecule/inspec); только read-only и против disposable-target |
| iac-developer | `terraform/**`, `ansible/**`, `puppet/**`, `chef/**`, `helm/**`, `k8s/**`, `infra/**`, `pulumi/**`, `cloudformation/**`, `crossplane/**` и связанные IaC локфайлы (`*.tflock`, `*.terraform.lock.hcl`, `Chart.lock`, `requirements.yml`, `roles.yml`, `Berksfile.lock`, `Puppetfile.lock`, `Pulumi.yaml`/`Pulumi.lock`); явный список путей из плана Planner'а | `tests/iac/**`, `policies/**`, `src/**`, `tests/**`, `docs/**` | да | IaC validate/plan/converge commands из `docs/llm/ops/iac.md` (`terraform fmt/validate/plan`, `ansible-playbook --check`, `helm template/lint`, `kubectl apply --dry-run=server`, `pulumi preview`, конвергентные прогоны против disposable-target — `kind`/`k3d`/`localstack`/`molecule docker`/`vagrant`); apply против реальной инфры запрещён |
| Reviewer | — | весь репо | да | read-only. Reviewer оценивает diff во всех чейнах (`code-only`, `deploy-only`, `iac`, `mixed`): в `deploy-only` это deploy-артефакты (манифесты, CI/CD config, compose, systemd, serverless, IaC-обвязка вне `iac` чейна) согласно `docs/llm/ops/**`; в `iac` это IaC source + locks + policies. Никаких scope-ограничений на тип diff'а — Reviewer судит по плану, spec'у и контрактам ролей. |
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
- Никогда не запускать deploy/runtime/IaC mutation commands (`kubectl apply/delete/scale/patch/replace`, `helm install/upgrade/uninstall/rollback`, `terraform apply/destroy/import/state mv/state rm`, `opentofu apply/destroy`, `pulumi up/destroy/refresh`, `ansible-playbook` без `--check`, `puppet apply` против non-disposable, `chef-client` против non-disposable, `aws cloudformation create/update/delete-stack`, `aws cloudformation execute-change-set`, `docker compose up`, system service mutations, cloud deploy commands, etc.) — право DevOps и только если это разрешено `docs/llm/ops/**` (включая `docs/llm/ops/iac.md` для IaC apply) или requester/Coordinator context. R4 critical/destructive actions still require explicit user approval for the exact action, target, and scope. iac-test-writer и iac-developer работают только против disposable-target из `docs/llm/ops/iac.md` и никогда не вызывают apply/destroy/import.
- Никогда не использовать `--no-verify`, `--no-edit`, `--force` без явного разрешения пользователя.
- Никогда не модифицировать `AGENTS.md`, `CLAUDE.md`, `.claude/agents/**`, `.opencode/agents/**`, `docs/llm/pipeline.md`, `docs/llm/boundaries.md`, `docs/llm/files.md` — изменения правил pipeline только по явному запросу пользователя. При изменении агента — обязательно обновлять и `.claude/agents/<name>.md`, и `.opencode/agents/<name>.md` синхронно (см. `pipeline.md` → Поддержание parity).
- Никогда не коммитить и не пушить от себя — это право Coordinator'а после явного approve.

---

## Приоритет правил

Hard rule №1 из `AGENTS.md` («не фантазировать») **перевешивает любые scope-правила**. Лучше вернуть `CLARIFICATION REQUIRED`, чем «угадаю в рамках scope».

Если внутри scope не хватает данных для уверенного решения — это clarification, не «допишу как смогу».
