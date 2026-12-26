"""The demo script stays runnable and keeps covering every evidence scenario.

The script itself needs the UCI dataset, so it is run by hand (output in
docs/evidence/demo-transcript.txt); this checks it parses and is complete.
"""

import re
import subprocess
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
DEMO: Final = ROOT / "scripts" / "demo.sh"


def test_demo_script_is_valid_bash() -> None:
    subprocess.run(["bash", "-n", str(DEMO)], check=True)


def test_demo_covers_every_scenario_in_order() -> None:
    steps = re.findall(r'^say "(\d)\.', DEMO.read_text(), re.MULTILINE)

    assert steps == [str(n) for n in range(1, 9)]


def test_demo_never_touches_the_real_checkout() -> None:
    text = DEMO.read_text()

    assert 'git -C "$ROOT" worktree add' in text
    assert 'cd "$WORK"' in text
    assert "trap cleanup EXIT" in text
