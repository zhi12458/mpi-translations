"""Exercise the shipped installer under an isolated home without reading credentials."""
from pathlib import Path
import os
import runpy
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from build import build, ROOT, SKILL


def check(tmp):
    setup = tmp / "mpi_ja_setup.py"
    build(setup)
    data = runpy.run_path(str(setup))
    home = tmp / "日语 テスト"
    home.mkdir()
    dest = home / ".agents/skills/mpi-translate-ja/SKILL.md"
    sibling = dest.parent.parent / "mpi-translate-fr/SKILL.md"
    sibling.parent.mkdir(parents=True)
    sibling.write_bytes(b"unrelated")
    install, payload, digest = data["install"], data["PAYLOAD"], data["DIGEST"]
    with patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home),
                                 "CODEX_HOME": str(home / ".codex")}):
        try:
            install(home, payload, "broken")
        except ValueError:
            pass
        else:
            raise AssertionError("damaged payload")
        assert not dest.exists()
        first = install(home, payload, digest, with_omp=os.environ.get('MPI_TEST_OMP') == '1')
        assert 'C＋OMP＋DeepSeek' in dest.read_text(encoding='utf-8')
        assert first == install(home, payload, digest)
        assert dest.read_bytes() == (first / "entry.md").read_bytes()
        assert (first / "AGENTS.md").is_file()
        for group in ["references", "scripts", "assets", "vendor", "agents"]:
            for f in (ROOT / SKILL / group).iterdir():
                if f.is_file() and not f.name.startswith("."):
                    assert (first / SKILL / group / f.name).read_bytes() == f.read_bytes(), f
        assert len(list((home / ".mpi-ja").glob("demo-*/样稿/*.docx"))) == 4
        before = dest.read_bytes()
        with patch("subprocess.run", side_effect=RuntimeError("injected")):
            try:
                install(home, payload, digest)
            except RuntimeError as exc:
                assert str(exc) == "injected"
            else:
                raise AssertionError("self-check failure ignored")
        assert dest.read_bytes() == before
        if os.environ.get("MPI_TEST_OMP") == "1":
            sys.path.insert(0, str(ROOT / "distribution/updates"))
            from test_updates import exercise
            exercise(home, "ja", setup.read_bytes())
            dest.write_bytes(before)
        # Simulate an upgrade and verify the prior release still works on rollback.
        (first / "id").write_text("old-release", encoding="ascii")
        upgraded = install(home, payload, digest)
        assert upgraded != first and (first / "entry.md").read_bytes() == before
        dest.write_bytes(before)
        assert data["active"](home, home / ".mpi-ja", dest.parent) == first
        dest.write_bytes(b"custom")
        try:
            install(home, payload, digest)
        except FileExistsError:
            pass
        else:
            raise AssertionError("overwrote custom entry")
        assert dest.read_bytes() == b"custom" and sibling.read_bytes() == b"unrelated"
    print(sys.platform, "installation and preservation checks passed")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        check(Path(temp))
