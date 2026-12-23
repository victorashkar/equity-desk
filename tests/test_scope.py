"""The app stays on its problem: tracing a figure to its filing for one person
on one machine. Accounts, sessions and discussion threads were removed after
1.0.0 (docs/ROADMAP.md, "Design changes"); these tests keep them out."""

import importlib.util
import re
from pathlib import Path

from equity_desk.app import create_app

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "equity_desk"


def _ids(layout) -> list[str]:
    return [str(c.id) for c in layout._traverse() if getattr(c, "id", None) is not None]


def test_no_community_module_or_account_code():
    assert importlib.util.find_spec("equity_desk.community") is None
    for py in SRC.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for word in ("pbkdf2", "set_cookie", "session_user", "invite code", "waitlist"):
            assert word not in text.lower(), (py.name, word)


def test_app_has_no_sign_in_threads_or_waitlist(wh):
    app = create_app(wh, llm=None)
    ids = _ids(app.layout)
    assert not [i for i in ids if re.match(r"(cm-|community)", i)]
    outputs = " ".join(app.callback_map)
    assert "cm-" not in outputs and "community" not in outputs


def test_readme_and_how_it_works_describe_no_accounts():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    how = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    assert "Community tab" not in readme.split("\n## ")[0]
    assert not re.search(r"^## \d+\. The Community tab", how, re.M)
    assert "no user accounts" in how
