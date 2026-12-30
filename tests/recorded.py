"""What the browser tests draw with: recorded by the tests of what really gives it, and compared with it ever after."""
import json
import os
import pathlib

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "panel"


def recorded(name: str, got, *, fixed: dict | None = None) -> None:
    """`got` is what the file has; UPDATE_PANEL_FIXTURES=1 writes it instead. `fixed`: keys that differ each time,
    wherever they are, with what is written for them."""
    def still(x):
        if isinstance(x, dict):
            return {k: fixed[k] if fixed and k in fixed else still(v) for k, v in x.items()}
        return [still(v) for v in x] if isinstance(x, (list, tuple)) else x

    text = json.dumps(still(got), indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    path = FIXTURES / f"{name}.json"
    if os.environ.get("UPDATE_PANEL_FIXTURES"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    assert path.read_text() == text, "run with UPDATE_PANEL_FIXTURES=1 after a deliberate change"
