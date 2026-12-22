"""The shipped client is plain JavaScript and does not need a build step."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    ROOT / "src" / "flask_fragments" / "static" / "fx.js",
    ROOT / "src" / "flask_fragments" / "static" / "fx.min.js",
]


def test_client_files_are_syntax_clean_and_csp_friendly():
    node = shutil.which("node")
    assert node, "node is required to syntax-check fx.js"
    readable = SOURCES[0].read_text(encoding="utf-8")
    mini = SOURCES[1].read_text(encoding="utf-8")
    assert len(mini) < len(readable)
    for path, text in zip(SOURCES, (readable, mini), strict=True):
        subprocess.run([node, "--check", str(path)], check=True)
        assert "eval(" not in text
        assert "new Function" not in text
        assert "document.write" not in text
        assert "0.1.0" in text
        assert "IntersectionObserver" in text
        assert "AbortController" in text
    assert readable.count(".innerHTML") == 1
    assert 'createElement("template")' in readable or "createElement('template')" in readable
