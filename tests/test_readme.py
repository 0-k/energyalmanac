"""Run the Python examples in README.md and compare their output.

The expected output is in ``print(...)  # expected`` comments, or in a ``text`` block that directly
follows the example.
"""

import contextlib
import io
import re
from pathlib import Path

import pytest

README = Path(__file__).resolve().parents[1] / "README.md"
BLOCKS = re.findall(
    r"```python\n(.*?)```(?:\n\n```text\n(.*?)```)?", README.read_text(encoding="utf-8"), re.DOTALL
)


@pytest.mark.parametrize("code, text", BLOCKS)
def test_readme_example(code, text, ember):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        exec(compile(code, str(README), "exec"), {})
    expected = text.splitlines() or re.findall(r"^\s*print\(.*\)  # (.*)$", code, re.MULTILINE)
    assert expected
    assert output.getvalue().splitlines() == expected
