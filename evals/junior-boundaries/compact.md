### Semantic ownership and invocation boundary
Read `docs/llm/ownership.toml` and `docs/llm/boundaries.md`. Write only exact
approved paths within your role, including both endpoints of a rename. Preserve
preexisting worktree and index changes. For an unsafe path (including a symlink),
unknown or ambiguous ownership, or a classification mismatch in the plan, return
`CLARIFICATION REQUIRED`. Never change ownership or control files to gain access.
