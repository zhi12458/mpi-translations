"""Sign a published, independently downloaded package. Private key stays outside Git."""
import argparse
import hashlib
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from mpi_update import canonical, verify

parser = argparse.ArgumentParser()
parser.add_argument("language", choices=("fr", "ja", "en"))
parser.add_argument("sequence", type=int)
parser.add_argument("url")
parser.add_argument("package", type=Path)
args = parser.parse_args()
key = Ed25519PrivateKey.from_private_bytes((Path.home() / ".local/share/mpi-release/flow-ed25519").read_bytes())
release = dict(language=args.language, sequence=args.sequence, channel="stable", url=args.url,
               sha256=hashlib.sha256(args.package.read_bytes()).hexdigest())
raw = canonical(dict(release=release, signature=key.sign(canonical(release)).hex()))
verify(args.language, raw)
print(raw.decode())
