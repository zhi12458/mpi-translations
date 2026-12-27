import json
import os
import subprocess
import sys
from pathlib import Path

import console as c

d = c.base
rc = c.verified_installation()
p = Path(sys.executable)


def run(*args, **kw):
    return subprocess.check_output(
        [str(s) for s in args], text=True, stderr=subprocess.DEVNULL, **kw
    )


def mpi(*args):
    return json.loads(run(p, "-B", rc / "mpi.py", c.cwd, *args))


if len(sys.argv) > 1:
    if sys.argv[1] == "check":
        print("MPI   /   本機安裝檢查\n")
        print("下載檔    SHA-256 核對相符")
        home = rc / "acceptance-user"
        (home / "qa").mkdir(parents=True, exist_ok=True)
        print("\n檢查 Codex 能否找到翻譯工具…")
        env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"))
        debug = run(
            "codex", "debug", "prompt-input", "幫我翻譯", cwd=home / "qa", env=env
        )
        if "mpi-translate" not in debug:
            raise RuntimeError()
        print("Codex    已找到 mpi-translate")
        state = mpi("status")
        print("審校服務  provider_ready =", json.dumps(state["provider_ready"]))
        if not state["provider_ready"]:
            raise SystemExit("請先完成本版服務驗證")
    elif sys.argv[1] == "classify":
        print("MPI   /   檢查練習原稿\n")
        seen = set()
        for name in (
            "正念文章.docx",
            "正念學習.docx",
            "正念簡報.pptx",
            "正念導圖.xmind",
        ):
            s = c.cwd / name
            j = mpi("start", s)
            tag = j["route_hint"]
            seen.add(tag)
            print(
                j["source"].ljust(17),
                {
                    "article": "文章",
                    "handout": "課程輔材",
                    "slides": "簡報",
                    "map": "心智圖",
                }[tag],
                "  /  " + tag,
            )
        if seen != {"article", "handout", "slides", "map"}:
            raise SystemExit("未找到四類公開練習稿")
        print("\n此專案已授權 DeepSeek？", "是" if mpi("status")["consent"] else "否")
        print("原文保留在本機。")
    sys.exit()


def reset():
    c.screen.reset()


for action in ["check", "classify"]:
    reset()
    c.start(str(p), ["-u", str(Path(__file__).resolve()), action])
    c.read(65)
    c.show()
    c.close()
    if c.child.exitstatus != 0:
        raise SystemExit("錄製檢查未完成")
    c.save(action)
reset()
c.start(
    "codex", ["--no-alt-screen", "--sandbox", "workspace-write", "-a", "on-request"]
)
c.read(3)
prompt = (
    (d / "media/demo.html").read_text().split('id="prompt">')[1].split("</textarea>")[0]
)
if "https://" in prompt:
    raise ValueError("請使用隱藏連結的示範頁")
c.child.send("\x1b[200~" + prompt + "\x1b[201~")
c.read(2)
c.show()
c.save("paste")
c.close()
