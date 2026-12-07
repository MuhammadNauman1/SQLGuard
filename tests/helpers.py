"""Shared test helpers: import the skill's scripts and run their CLIs in-process."""
import contextlib
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "sql-change-guardian"
SCRIPTS = SKILL_DIR / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

EXPECT_RE = re.compile(r"--\s*expect:\s*(HIGH|MEDIUM|LOW)\s+([\w-]+)")


def run_cli(main, *args):
    """Run a script's main() and capture (exit_code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main([str(a) for a in args])
        except SystemExit as exc:  # argparse errors
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def expected_findings(text: str) -> set:
    """Collect '-- expect: SEVERITY rule-id' annotations as (line, severity, rule)."""
    return {(i, *m.groups()) for i, line in enumerate(text.splitlines(), 1) for m in EXPECT_RE.finditer(line)}
