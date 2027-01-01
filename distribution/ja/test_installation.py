"""Exercise the shipped installer under an isolated home without reading credentials."""
from pathlib import Path
import os
import runpy
import subprocess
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
        text = dest.read_text(encoding="utf-8")
        assert "C＋OMP＋DeepSeek" in text
        assert "未同意则暂停" in text
        assert "流程與例外同意" in (first / SKILL / "SKILL.md").read_text(encoding="utf-8")
        assert "OMP 仅用于 DeepSeek" in text and "由 Codex 直接调用" in text
        assert (first / SKILL / "scripts/mpi_deepseek.py").read_bytes() == (ROOT / "distribution/app/mpi_deepseek.py").read_bytes()
        assert "幫我更換 API Key" in text and "帮我检查 API Key 是否有效" in text
        assert text.index("mpi_keys.py") < text.index("mpi_update.py")
        assert "ja PROVIDER" in text and "deepseek 或 sakana" in text
        manager = first / SKILL / "scripts/mpi_keys.py"
        sample = "synthetic-credential-for-installation-test"
        for provider in ("deepseek", "sakana"):
            status = subprocess.run(
                [first / "env" / data["PY"], "-I", "-X", "utf8", "-B", manager, "ja", provider, "--status"],
                env={**os.environ, "DEEPSEEK_API_KEY": sample, "SAKANA_API_KEY": sample},
                capture_output=True, check=True, timeout=20)
            assert "未联网验证".encode() in status.stdout
            assert sample.encode() not in status.stdout + status.stderr
        assert manager.read_bytes() == (ROOT / "distribution/app/mpi_keys.py").read_bytes()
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
            latest = dest.read_bytes()
            try:
                install(home, payload, digest)
            except RuntimeError as exc:
                assert "不降级" in str(exc)
            else:
                raise AssertionError("downgraded a newer release")
            assert dest.read_bytes() == latest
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
