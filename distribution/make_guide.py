"""Generate a private guide only after checking the downloaded candidate."""

import hashlib
import html
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def verified_build(d, installed=None):
    test = d / "test"
    dist = test / "dist"
    info = json.loads((dist / "build-info.json").read_bytes())
    installer = (dist / "mpi_setup.py").read_bytes()
    if (
        hashlib.sha256(installer).hexdigest() != info["installer_sha256"]
        or (test / "fetched.py").read_bytes() != installer
    ):
        raise ValueError("Downloaded installer differs from this build")
    if installed is not None:
        checksums = (installed / "checksums.json").read_bytes()
        if hashlib.sha256(checksums).hexdigest() != info["checksums_sha256"]:
            raise ValueError("Installed package differs from this build")
        for name, wanted in json.loads(checksums).items():
            if hashlib.sha256((installed / name).read_bytes()).hexdigest() != wanted:
                raise ValueError("Installed file differs from this build")
    return info


def make_guide(d):
    src = Path(__file__).resolve().parent
    dest = d / "delivery"
    info = verified_build(d)
    url = (d / "test/installer.url").read_text(encoding="utf-8").strip()
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "gist.githubusercontent.com"
        or "/raw/" not in parsed.path
        or any(c.isspace() for c in url)
    ):
        raise ValueError("Expected a raw Gist URL")
    template = (src / "prompt.txt").read_text(encoding="utf-8")
    prompt = template.replace("@URL@", url).replace("@HASH@", info["installer_sha256"])
    guide = (src / "guide.html").read_text(encoding="utf-8")
    demo = template.replace("@URL@", "〔影片示範，專用連結已隱藏〕").replace(
        "@HASH@", "〔檔案核對碼已隱藏〕"
    )
    dest.mkdir(exist_ok=True)
    (d / "media").mkdir(exist_ok=True)
    for f, content in (
        (dest / "安裝提示詞.txt", prompt),
        (dest / "開始使用.html", guide.replace("@PROMPT@", html.escape(prompt))),
        (d / "media/demo.html", guide.replace("@PROMPT@", html.escape(demo))),
    ):
        f.write_bytes(content.encode("utf-8"))


if __name__ == "__main__":
    make_guide(Path(sys.argv[1]))
