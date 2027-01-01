"""Probe Oh My Pi capabilities and install a verified stable binary if missing."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import tempfile
from urllib.request import urlopen


# The installer ships the shared module alongside this file.
if not Path(__file__).with_name("mpi_deepseek.py").is_file():
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "distribution/app"))
from mpi_deepseek import check, deepseek


def download(destination):
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}
    machine = arch.get(platform.machine().lower())
    system = platform.system().lower()
    if not machine or system not in ("windows", "darwin"):
        raise ValueError("请先安装本平台的 Oh My Pi")
    name = f"omp-{system}-{machine}" + (".exe" if system == "windows" else "")
    base = "https://github.com/can1357/oh-my-pi/releases/latest/download/"
    with urlopen(base + "SHA256SUMS.txt", timeout=45) as f:
        lines = f.read().decode("utf-8").splitlines()
    matches = [parts[0] for line in lines if len(parts := line.split()) == 2 and parts[1] == name]
    if len(matches) != 1 or not re.fullmatch(r"[0-9a-f]{64}", matches[0]):
        raise ValueError("无法从 OMP 官方清单确认唯一的安装文件摘要")
    url = base + name
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        path = Path(tmp) / destination.name
        with urlopen(url, timeout=180) as response, path.open("xb") as out:
            shutil.copyfileobj(response, out)
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != matches[0]:
                raise ValueError("OMP 下载校验失败")
        path.chmod(0o700)
        check(path)
        if destination.exists():
            raise FileExistsError(destination)
        path.rename(destination)


def runtime(install=False):
    name = "omp.exe" if os.name == "nt" else "omp"
    private = Path.home() / ".mpi-fr/bin" / name
    found = shutil.which(name)
    exe = Path(found).absolute() if found else private
    if not exe.is_file():
        if not install:
            raise FileNotFoundError("未找到 Oh My Pi，请先运行 omp_fr.py --install")
        download(private)
    return exe, check(exe)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true")
    print(*runtime(parser.parse_args().install))
