import json
import os
import re
import sys
import time
from pathlib import Path

import pexpect
import pyte

base = Path(os.environ["D"]).resolve()


def verified_installation():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from make_guide import verified_build

    root = Path(os.environ["MPI_TUTORIAL_ROOT"]).resolve(strict=True)
    if not root.is_relative_to(base / "test"):
        raise ValueError("請使用建置目錄 test 下的專用測試副本")
    verified_build(base, root)
    return root


dest = base / "實錄素材"
cwd = dest / "site" / "練習原稿"
screen = pyte.Screen(84, 20)
stream = pyte.Stream(screen)


def start(cmd, args):
    global child, zero, last, frames
    frames = []
    child = pexpect.spawn(
        cmd,
        args,
        cwd=str(cwd),
        dimensions=(20, 84),
        encoding="utf-8",
        codec_errors="replace",
        env=dict(os.environ, TERM="xterm-256color", LANG="en_US.UTF-8"),
    )
    zero = time.monotonic()
    last = ""


def read(t):
    global last
    end = time.monotonic() + t
    while time.monotonic() < end:
        try:
            data = child.read_nonblocking(16384, timeout=0.04)
        except pexpect.TIMEOUT:
            continue
        except pexpect.EOF:
            break
        if "\x1b[6n" in data:
            child.send("\x1b[1;1R")
        stream.feed(
            re.sub(r"\x1b\[[?>][0-9;]*[u$mpchl]|\x1b\][^\x1b]*\x1b\\", "", data)
        )
        lines = [x.rstrip() for x in screen.display]
        if any(
            re.search(
                r"https?://gist\.|sk-[A-Za-z0-9_-]{18,}|gh[pousr]_[A-Za-z0-9]{20,}",
                line,
            )
            for line in lines
        ):
            close()
            raise ValueError("請移除連結或憑證後再錄製")
        if lines != last:
            frames.append(
                [
                    round(time.monotonic() - zero, 3),
                    lines,
                    screen.cursor.x,
                    screen.cursor.y,
                ]
            )
            last = lines


def show():
    print("\n".join(x for x in last if x).replace(str(Path.home()), "~")[:950])


def save(name):
    (dest / "raw").mkdir(parents=True, exist_ok=True)
    (dest / "raw" / (name + ".json")).write_text(json.dumps(frames, ensure_ascii=False))


def typeit(s, pause=0.2):
    for c in s:
        child.send(c)
        read(pause)


def close():
    child.close(force=True)
