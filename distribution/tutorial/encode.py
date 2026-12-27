import json
import subprocess
import sys
from pathlib import Path

d = Path(sys.argv[1]).resolve()
media = d / "media"


def stamp(sec):
    ms = round(sec * 1000)
    return f"00:{ms // 60000:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


for j, title in enumerate(["01 安裝教學", "02 日常使用"]):
    parts = json.loads((media / "clips.json").read_text())[j]
    total = sum(x["sec"] for x in parts)
    elapsed = 0
    srt = []
    for i, c in enumerate(parts):
        srt.append(
            f"{i + 1}\n{stamp(elapsed)} --> {stamp(elapsed + c['sec'] - 0.28)}\n{c['text']}\n"
        )
        elapsed += c["sec"]
    (media / (title + ".srt")).write_text("\n".join(srt))
    out = d / "delivery" / (title + ".mp4")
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
            f"video{j}.txt",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f"audio{j}.txt",
            "-f",
            "srt",
            "-i",
            title + ".srt",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:s",
            "-c:s",
            "mov_text",
            "-metadata:s:s:0",
            "language=zho",
            "-metadata:s:a:0",
            "language=zho",
            "-metadata",
            "title=MPI 中譯英 · " + title,
            "-vf",
            "fps=15,format=yuv420p",
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=8",
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-preset",
            "veryfast",
            "-ar",
            "44100",
            "-c:a",
            "aac",
            "-b:a",
            "112k",
            "-movflags",
            "+faststart",
            "-t",
            str(total),
            out,
        ],
        check=True,
        cwd=media,
    )
    print(title, round(total), out.stat().st_size)
