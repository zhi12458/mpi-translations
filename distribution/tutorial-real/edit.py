import functools
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from pointer import pointfilters

base = Path(os.environ["D"])
d = base / "實錄素材"
out = base / "實錄版"
raw = d / "raw"
ping = subprocess.check_output(
    ["fc-match", "-f", "%{file}", "PingFang TC"], stderr=subprocess.DEVNULL, text=True
)


@functools.lru_cache(None)
def font(sz, b=False):
    return ImageFont.truetype(ping, sz, index=10 if b else 2)


def text(p, xy, s, size, color, b=False, a="lt", limit=0):
    while limit and p.textlength(s, font=font(size, b)) > limit:
        size -= 1
    p.text(xy, s, font=font(size, b), fill=color, anchor=a)


def read(name):
    return json.loads((raw / (name + ".json")).read_text())


def screen(name, t):
    rows = [x for x in read(name) if x[0] <= t]
    if not rows:
        rows = read(name)[:1]
    _, lines, _cx, _cy = rows[-1]
    if any("Task" in line or "/Users/" in line or "https:" in line for line in lines):
        raise ValueError("畫面含私人位置或網址，請重新錄製")
    term = Image.new("RGB", (1440, 900), "#112935")
    p = ImageDraw.Draw(term)
    shell = name in ("file", "paste")
    n = 30 if shell else 39
    y = 64 if shell else 180
    for i, line in enumerate(lines):
        if (
            not line
            or i > 15
            and name == "file"
            and ("GPT-" in line or "warning" in line)
        ):
            continue
        if "~/Downloads/" in line or "warnings" in line or "for agents" in line:
            continue
        if name == "paste" and t < 3 and i > 14:
            continue
        line = line.rstrip()
        if not line:
            continue
        accent = line.lstrip().startswith(("»", "›", "安裝完成", "審校服務"))
        yy = y + i * (40 if shell else 72)
        if accent:
            p.rounded_rectangle(
                (23, yy - 6, 1415, yy + 36 if shell else yy + 51), 7, "#214756"
            )
        clr = (
            "#a1f4d7"
            if accent
            else ("#96b2bc" if line.lstrip().startswith("/") else "#eff6f5")
        )
        text(p, (47, yy), line, n, clr, accent, limit=1340)
        if name == "file" and line.startswith("»") and "Ask Codex" not in line:
            x = 52 + p.textlength(line, font=font(n, True))
            p.rectangle((x, yy - 1, x + 3, yy + 30), fill="#a1f4d7")
    return term


def shots(folder):
    return sorted((raw / folder).glob("*.jpg"))


guide = shots("guide")


def scenes(k):
    def term(name, *timed):
        return [(at, screen(name, t)) for at, t in timed]

    def shot(*items):
        return [(at, Image.open(p).convert("RGB")) for at, p in items]

    def g(*items):
        return shot(*[(at, guide[i]) for at, i in items])

    if k == "g0":
        return g((0, 1))
    if k == "g1":
        return g((0, 1), (0.25, 2), (0.93, 3))
    if k == "g2":
        return g((0, 3), (0.38, 4), (0.9, 5))
    if k == "paste":
        return term("paste", (0, 2.47), (0.4, 3.09))
    if k == "paste2":
        return term("paste", (0, 3.09))
    if k == "key":
        f = Image.new("RGB", (1440, 900), "#e7eee7")
        img = Image.open(base / "media/dialog.png").convert("RGBA")
        img = img.resize((1080, 453), Image.Resampling.LANCZOS)
        f.paste(img, (180, 224), img)
        return [(0, f)]
    if k == "connect":
        return term("connect", (0, 0.7), (0.25, 2.1), (0.96, 7.1))
    if k == "done":
        return term("connect", (0, 7.1))
    if k == "check":
        return term(
            "check",
            *[
                (at, t)
                for at, t in [
                    (0, 0.05),
                    (0.23, 0.636),
                    (0.32, 0.65),
                    (0.54, 0.8),
                    (0.68, 1.2),
                ]
            ],
        )
    if k == "g3":
        return g((0, 5), (0.32, 6), (0.35, 7), (0.38, 8))
    if k == "file0":
        return term("file", (0, 2.9), (0.69, 3.09), (0.78, 3.81))
    if k == "file1":
        return term("file", (0, 3.81), (0.26, 4.66), (0.52, 5.3))
    if k == "file2":
        return term("file", (0, 5.3), (0.13, 7.1), (0.74, 9.2))
    if k == "file3":
        return term(
            "file", (0, 9.2), (0.13, 10.33), (0.21, 10.86), (0.29, 11.4), (0.37, 12)
        )
    if k == "voice":
        return g((0, 8))
    if k == "voice2":
        return term("file", (0, 9.2))
    if k == "voice3":
        return g((0, 8), (0.42, 9), (0.88, 10))
    if k == "classify":
        return term(
            "classify",
            (0, 0.05),
            (0.12, 0.14),
            (0.23, 0.2),
            (0.34, 0.28),
            (0.45, 0.32),
            (0.82, 0.6),
        )
    if k == "consent":
        return term("classify", (0, 0.6))
    if k in ("folder", "end"):
        return g((0, 10))
    if k == "article":
        return shot(
            (0, shots("sample")[2]),
            (0.57, shots("sample")[3]),
            (0.61, shots("sample")[4]),
        )
    if k in ("slides", "handout"):
        z = 4 if k == "slides" else 2
        return shot(
            (0, shots("page" + str(z))[-1]), (0.32, shots("page" + str(z + 1))[-1])
        )
    if k == "map":
        return shot((0, shots("page6")[-1]))
    raise ValueError(k)


def stamp(t):
    t = round(t * 1000)
    return f"00:{t // 60000:02}:{t // 1000 % 60:02},{t % 1000:03}"


movies = json.loads((d / "films.json").read_text())
for j, parts in enumerate(movies, 1):
    if len(sys.argv) > 1 and str(j) != sys.argv[1]:
        continue
    title = ["安裝教學", "日常使用"][j - 1]
    name = f"0{j} " + title
    v = []
    a = []
    sr = []
    total = 0
    for i, (k, head, cap, source, sub, uid, duration) in enumerate(parts):
        sr.append(
            f"{i + 1}\n{stamp(total)} --> {stamp(total + duration - 0.12)}\n{sub}\n"
        )
        a.append(f"file '{uid}.wav'")
        total += duration
        frames = scenes(k)
        for z, (at, im) in enumerate(frames):
            frame = Image.new("RGB", (1920, 1080), "#103b37")
            p = ImageDraw.Draw(frame)
            text(p, (58, 70), "MPI    /    中譯英", 33, "#b6ddc6", True)
            text(p, (58, 144), f"0{j}    {title}", 39, "#ffffff", True)
            p.line((58, 218, 357, 218), "#55847b", 2)
            text(p, (58, 315), f"{i + 1:02}   /   {len(parts):02}", 29, "#eab97d", True)
            text(p, (55, 387), head, 58, "#ffffff", True, limit=335)
            for n, s in enumerate(
                cap.replace("⌘", "Command +").replace("Ctrl V", "Ctrl + V").split("\n")
            ):
                text(p, (58, 486 + 58 * n), s, 35, "#b6ddc6", limit=339)
            text(p, (58, 822), "橙圈提示操作位置", 24, "#eab97d")
            text(p, (58, 872), "中文合成旁白", 26, "#aed1c3")
            text(p, (1858, 48), source, 28, "#d2ebdd", a="rm")
            im = ImageOps.contain(im, (1408, 880), Image.Resampling.LANCZOS)
            frame.paste(im, (450 + (1408 - im.width) // 2, 83 + (880 - im.height) // 2))
            p.rectangle((0, 976, 1920, 1080), "#092d2b")
            text(p, (960, 1025), sub, 40, "white", True, "mm", 1810)
            filename = f"{uid}-{z}.png"
            frame.save(d / filename, compress_level=2)
            span = duration * ((frames[z + 1][0] if z + 1 < len(frames) else 1) - at)
            v.extend([f"file '{filename}'", f"duration {span:.6f}"])
    v.append(v[-2])
    (d / f"v{j}").write_text("\n".join(v))
    (d / f"a{j}").write_text("\n".join(a))
    (out / (name + ".srt")).write_text("\n".join(sr))
    print(name, total, flush=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f"v{j}",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f"a{j}",
            "-i",
            "pointer.png",
            "-t",
            str(total),
            "-filter_complex",
            pointfilters(d, parts),
            "-map",
            "[v]",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-threads",
            "5",
            "-preset",
            "veryfast",
            "-crf",
            "15",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            out / (name + ".mp4"),
        ],
        cwd=d,
        check=True,
    )
