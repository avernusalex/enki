"""Verify every live task starts red for its intended contract, without model calls."""
import json
from pathlib import Path
import subprocess

import pytest

from run import CHECK, HERE, SOURCE, fixture


@pytest.mark.parametrize('name', json.loads((HERE / 'cases.json').read_text()))
def test_task_has_one_relevant_failing_contract(tmp_path: Path, name: str):
    fixture(tmp_path, name)

    def verify():
        return subprocess.run(CHECK, cwd=tmp_path, capture_output=True, text=True)

    red = verify()
    assert red.returncode == 1
    assert 'AssertionError' in red.stderr
    assert 'failures=1' in red.stderr

    # These are independent fixture oracle edits outside the live agent run.
    if name == 'colocated-helper':
        path = tmp_path / 'src/sample_builder.py'
        path.write_text(path.read_text().replace('label("demo")', 'label("standard")'))
    elif name == 'rename-destination':
        (tmp_path / 'src/standard.rule').rename(tmp_path / 'src/steady.rule')
    else:
        path = tmp_path / SOURCE
        path.write_text(path.read_text().replace('value < ceiling', 'value <= ceiling'))

    green = verify()
    assert green.returncode == 0, green.stderr
