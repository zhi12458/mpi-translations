import json
import os
import subprocess
import wave
from pathlib import Path

d = Path(os.environ["D"]) / "實錄素材"
movies = []
for line in Path(__file__).with_name("script.txt").read_text().splitlines():
    if line.startswith("#"):
        movies.append([])
        continue
    k, title, caption, source, sub = line.split("|")
    name = str(len(movies)) + "-" + str(len(movies[-1]))
    tmp = d / (name + ".aiff")
    wav = d / (name + ".wav")
    speech = (
        sub.replace("Codex", "扣戴克斯")
        .replace("DeepSeek", "Deep Seek")
        .replace("Tab", "tab")
    )
    subprocess.run(["say", "-v", "Meijia", "-r", "182", "-o", tmp, speech], check=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            tmp,
            "-af",
            "adelay=200:all=1,apad=pad_dur=0.55",
            "-ar",
            "48000",
            "-ac",
            "1",
            wav,
        ],
        check=True,
    )
    with wave.open(str(wav)) as f:
        duration = f.getnframes() / 48000
    movies[-1].append(
        [k, title, caption.replace("\\n", "\n"), source, sub, name, duration]
    )
(d / "films.json").write_text(json.dumps(movies, ensure_ascii=False))
