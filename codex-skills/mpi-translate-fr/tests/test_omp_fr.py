"""No live downloads or model calls."""
import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import omp_fr
import mpi_deepseek


class OmpAvailability(unittest.TestCase):
    def test_compatible_versions(self):
        help_output = " ".join((*mpi_deepseek.FLAGS, "--print", "--mode", "--model", "--thinking"))
        for version in (b"omp/old", b"omp/new"):
            with patch.object(mpi_deepseek.subprocess, "check_output", side_effect=[version, help_output.encode()]):
                self.assertEqual(omp_fr.check("test"), version.decode())

    def test_unverified_binary_never_runs(self):
        file = b"0" * 64 + b"  omp-windows-x64.exe\n"
        for checksum in (file, file * 2, b""):
            with TemporaryDirectory() as tmp, patch.object(omp_fr.platform, "machine", return_value="AMD64"), \
                    patch.object(omp_fr.platform, "system", return_value="Windows"), \
                    patch.object(omp_fr, "urlopen", side_effect=[io.BytesIO(checksum), io.BytesIO(b"damaged")]), \
                    patch.object(omp_fr, "check") as check:
                path = Path(tmp) / "omp.exe"
                with self.assertRaises(ValueError):
                    omp_fr.download(path)
                check.assert_not_called()
                self.assertFalse(path.exists())
