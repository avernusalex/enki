# enki

Enki is the canonical home for reusable agentic development flows.

The first bundled flow is `agent-pipeline`: a multi-agent milestone workflow
with synchronized role definitions for Claude Code, OpenCode, and Codex CLI.

## Install or Update a Repo

Install the system-level CLI with uv:

```bash
uv tool install git+https://github.com/avernusalex/enki.git
```

For local Enki development:

```bash
uv tool install -e /Users/avi/repos/enki --force
```

Then, from any git repository root:

```bash
enki
```

Equivalent explicit commands:

```bash
enki install
enki update
```

The CLI clones the canonical Enki repository
`https://github.com/avernusalex/enki.git` into a temporary directory and installs
from that checkout. It writes `.enki/flow.lock` with the source commit and
copies the standalone updater to `.enki/sync_agent_flow.py` in the target
repository.

From an existing Enki checkout without installing the CLI:

```bash
python3 scripts/sync_agent_flow.py /path/to/target/repo
```

First install without a local checkout:

```bash
cd /path/to/target/repo
python3 -c "import urllib.request, runpy, sys, tempfile, pathlib; p=pathlib.Path(tempfile.mkdtemp())/'sync_agent_flow.py'; p.write_bytes(urllib.request.urlopen('https://raw.githubusercontent.com/avernusalex/enki/main/scripts/sync_agent_flow.py').read()); sys.argv=['sync_agent_flow.py','.']; runpy.run_path(str(p), run_name='__main__')"
```

After that, update from inside the target repository:

```bash
enki update
```

Install or update from a specific Enki ref:

```bash
enki update --ref v0.1.0
```

Preview changes without writing:

```bash
enki install --dry-run
```

By default the script installs `flows/agent-pipeline/templates` into the target
repository and creates a backup copy of any overwritten file under
`.enki/backups/<timestamp>/`.

Install and update also add Enki-managed paths to the target repository's local
`.git/info/exclude`, so agent definitions and `.enki/` support files remain
local by default instead of appearing as files to commit in the target project.

Check that role prompts are synchronized across supported tools:

```bash
python3 scripts/check_agent_parity.py
```

Run development-only role evals:

```bash
python3 scripts/evaluate_agent_responses.py list
python3 scripts/evaluate_agent_responses.py score \
  --role architect \
  --run-id 0.1.1-golden \
  --version 0.1.1 \
  --responses-dir evals/agent-role-evals/architect/golden
```

The eval scorer records both quality and token economics, so prompt changes can
be compared by score, total tokens, and score per 1k tokens.

For Enki development, install from the local checkout instead of GitHub:

```bash
python3 scripts/sync_agent_flow.py /path/to/target/repo --source-dir /Users/avi/repos/enki
```
