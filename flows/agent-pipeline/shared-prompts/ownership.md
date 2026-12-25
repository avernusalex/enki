### Semantic ownership and invocation boundary
Read `docs/llm/ownership.toml` and `docs/llm/boundaries.md` before acting. File
categories and domains describe responsibility, not required directories. The
approved invocation plan contains exact paths and their classifications. A plan
may narrow your role but never authorize a forbidden category. Unknown or
ambiguous classification, a symlink/unsafe path, or a category mismatch means
stop with CLARIFICATION REQUIRED. Do not reclassify files, edit ownership/control
artifacts, or expand access yourself. Colocated tests and ordinary-language test
helpers remain tests/test_support even beside implementation files.
Coordinator records a trusted baseline before your invocation and audits your
persisted index/worktree delta afterward, including new, deleted, renamed,
untracked and ignored files. Both rename endpoints need authorization. Preserve
preexisting changes. Native host permissions are additional containment, not a
semantic sandbox; the mandatory guard gate is documented in boundaries.md.
