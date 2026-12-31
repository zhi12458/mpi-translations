"""Exercise the packaged post-edit validator with synthetic receipts only."""

import hashlib
import json
import runpy
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check(root):
    scripts = root / "skills/mpi-strategy-t1-codex/scripts"
    code = runpy.run_path(str(scripts / "validate_post_translation_editing.py"))
    locks = code["load_upstream_model_locks"]()
    source, target = "a" * 64, "b" * 64

    def validate(project, stage_to_change=None, **changes):
        receipts = []
        for stage in code["UPSTREAM_INHERITANCE_STAGES"]:
            if stage in locks:
                identity = dict(locks[stage], kind="model", role=stage,
                                request_or_session_id="synthetic-session")
                if identity["provider"] == "openai-codex":
                    identity.update(model="gpt-99-test", reasoning_effort="high")
                if stage == stage_to_change:
                    identity.update(changes)
            else:
                identity = dict(kind="tool", tool_name="fixture", tool_version="1",
                                command_or_config_sha256="c" * 64)
            common = dict(stage=stage, source_sha256=source, scope="full_document", status="PASS")
            artifact = dict(common, schema_version=1, gate="t1_codex_upstream_completion",
                            target_sha256=target, complete=True, execution_identity=identity)
            payload = json.dumps(artifact).encode()
            path = project / (stage + ".json")
            path.write_bytes(payload)
            receipts.append(dict(
                common, artifact=path.name, artifact_sha256=hashlib.sha256(payload).hexdigest(),
                baseline_target_sha256=target, reused_without_rerun=True,
                role_or_tool_identity_matches_recorded_configuration=True,
            ))
        code["validate_upstream_reuse"](
            project, {"upstream_reuse_receipts": receipts},
            source_hash=source, baseline_hash=target,
        )

    with TemporaryDirectory() as tmp:
        project = Path(tmp).resolve()
        validate(project)
        owner = "translation_and_self_review"
        validate(project, owner, model="gpt-5.6-sol")
        for stage, change in [
            (owner, dict(model="runtime-selected-gpt")),
            (owner, dict(model="")),
            (owner, dict(reasoning_effort="runtime-supported")),
            (owner, dict(request_or_session_id="")),
            (owner, dict(provider="deepseek")),
            (owner, dict(execution_surface="other")),
            ("source_analysis", dict(model="gpt-99-test")),
            ("bilingual_review_round_1", dict(reasoning_effort="low")),
        ]:
            try:
                validate(project, stage, **change)
            except code["PostTranslationEditingError"]:
                continue
            raise AssertionError((stage, change))
    print("Codex model and independent review checks passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
