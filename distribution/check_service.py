"""Public release acceptance probes. Sends fixed test strings only; never submits selected user files."""

import json
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
project = Path(sys.argv[2]).resolve()
if sys.argv[3:] != ["--public-fixtures"]:
    raise SystemExit("Explicit --public-fixtures required. Consumes DeepSeek quota.")


def cli(*parts, ok=True):
    result = subprocess.run(
        [sys.executable, "-B", root / "mpi.py", project, *parts],
        check=ok,
        capture_output=True,
        encoding="utf-8",
    )
    if not ok:
        assert result.returncode and "PermissionError" in result.stderr
        return None
    return json.loads(result.stdout)


if cli("status")["consent"]:
    raise SystemExit("Use an isolated test project without existing permission.")
zh = "正念练习\n正念帮助我们如实观察身心。"
en = "Mindfulness Practice\nMindfulness helps us observe body and mind as they are."
cases = {
    "article": (zh, en),
    "handout": (
        "正念练习\n学习要求\n阅读《正念练习》。\n思考题\n正念如何帮助我们？",
        "Mindfulness Practice\n[Study Requirements]\nRead Mindfulness Practice.\n[Reflection Questions]\nHow does mindfulness help us?",
    ),
    "slides": (zh, en),
    "map": (zh, en),
}
results = {}
try:
    for path in sorted((project / "MPI-譯稿").glob("*/source.json")):
        task = path.parent
        kind = json.loads(path.read_bytes())["route_hint"]
        source, target = cases[kind]
        packet = task / "review" / "probe.txt"
        packet.write_text(
            f"Public software check. Independently check the title and body of this short {kind} for bilingual accuracy, register, natural English and completeness. For map, line 1 is root and line 2 its child. Give concise findings and verdict, no more than 100 words.\nSOURCE\n{source}\nTARGET\n{target}\n",
            encoding="utf8",
        )
        args = ("review", task, "bilingual_review", packet)
        if not results:
            cli(*args, ok=False)
            cli("authorize", "--explicit-consent")
        assert cli("status")["consent"]
        result = cli(*args)
        results[kind] = result
        print(kind, result["receipt_id"], flush=True)
    assert set(results) == set(cases)
finally:
    cli("revoke")
    assert not cli("status")["consent"]
    (project / "probe-results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )
