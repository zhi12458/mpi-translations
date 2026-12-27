"""Record an explicitly authorized public probe in an isolated tutorial HOME."""

import sys

if sys.argv[1:] != ["--confirm-public-smoke"]:
    raise SystemExit("需明確指定 --confirm-public-smoke，將使用兩次 DeepSeek 額度。")

import console as c

rc = c.verified_installation()
c.cwd = rc
# HOME is scoped to this subprocess. The OS vault remains shared.
c.start(
    sys.executable,
    [
        "-u",
        "-B",
        "-c",
        (
            'import os, pathlib; home = pathlib.Path.cwd() / "acceptance-user"; '
            'os.environ.update(HOME=str(home), CODEX_HOME=str(home / ".codex")); '
            "import install; install.main()"
        ),
        "--confirm-public-smoke",
    ],
)
c.read(200)
c.show()
c.close()
if c.child.exitstatus != 0:
    raise SystemExit("安裝檢查未完成，請核對狀態後重新錄製。")
c.save("connect")
