import json
import subprocess
import sys
from pathlib import Path

media = Path(sys.argv[1]) / "media"
clips = []
for line in Path(__file__).with_name("script.txt").read_text().splitlines():
    if line.startswith("#"):
        clips.append([])
        continue
    kind, title, text = line.split("|")
    ident = f"{len(clips)}-{len(clips[-1]):02}"
    wav = media / (ident + ".wav")
    temp = media / (ident + ".aiff")
    subprocess.run(
        [
            "say",
            "-v",
            "Meijia",
            "-r",
            "170",
            "-o",
            temp,
            text.replace("Codex", "扣戴克斯")
            .replace("MPI", "M P I")
            .replace("AI", "A I")
            .replace("DeepSeek", "Deep Seek"),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-i",
            temp,
            "-af",
            "apad=pad_dur=0.65",
            "-ar",
            "44100",
            "-ac",
            "1",
            wav,
        ],
        check=True,
    )
    secs = float(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                wav,
            ]
        )
    )
    clips[-1].append(
        {"id": ident, "k": kind, "title": title, "text": text, "sec": secs}
    )
(media / "clips.json").write_text(json.dumps(clips, ensure_ascii=False))
for part in clips:
    print(sum(x["sec"] for x in part))
