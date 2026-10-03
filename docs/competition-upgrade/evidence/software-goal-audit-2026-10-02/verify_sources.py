"""Read-only replay of the bounded source/evidence audit; no business access."""
from pathlib import Path
import hashlib
import json
import subprocess


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    proof = Path(__file__).resolve().parent
    repo = proof.parents[3]
    audit = json.loads((proof / "source-audit.json").read_text(encoding="utf-8"))
    allowed = (
        "zhimou_gongbi/backend/app/", "zhimou_gongbi/backend/alembic/",
        "zhimou_gongbi/backend/tools/", "zhimou_gongbi/frontend/src/",
    )
    failures = []
    for item in audit["sources"]:
        name = item["path"]
        path = repo / name
        if not name.startswith(allowed) or not path.resolve().is_relative_to(repo) or path.is_symlink():
            raise ValueError("Source path outside the code whitelist")
        current = sha(path) if path.is_file() else None
        if current != item["sha256"]:
            failures.append({"path": name, "reason": "source differs from accepted checkpoint"})
    for item in audit["proof_documents"]:
        path = repo / item["path"]
        if not item["path"].startswith("docs/competition-upgrade/evidence/") or not path.resolve().is_relative_to(repo) or path.is_symlink():
            raise ValueError("Evidence path outside the public proof directory")
        if not path.is_file() or sha(path) != item["sha256"]:
            failures.append({"path": item["path"], "reason": "referenced proof changed or missing"})
    test = audit["test_source"]
    test_path = repo / test["path"]
    if test["path"] != "zhimou_gongbi/backend/tests/test_dictionary_mainline_governance.py" or not test_path.resolve().is_relative_to(repo) or test_path.is_symlink():
        raise ValueError("Test source outside the single-file whitelist")
    if not test_path.is_file() or sha(test_path) != test["sha256"]:
        failures.append({"path": test["path"], "reason": "dictionary guard test source changed"})
    for item in audit["checkpoints"]:
        result = subprocess.run(["git", "rev-parse", item["tag"] + "^{commit}"], cwd=repo, capture_output=True)
        if result.returncode or result.stdout.decode("ascii").strip() != item["commit"]:
            failures.append({"path": item["tag"], "reason": "local tag does not match recorded commit"})
    result = subprocess.run([
        "git", "diff", "--name-only", audit["baseline"], "--", *allowed,
    ], cwd=repo, capture_output=True, check=True)
    changed = set(result.stdout.decode("utf-8").splitlines())
    recorded = {item["path"] for item in audit["sources"]}
    for name in sorted(changed - recorded):
        failures.append({"path": name, "reason": "changed code outside recorded acceptance coverage"})
    print(json.dumps({
        "status": "passed" if not failures else "failed",
        "checked_code_files": len(recorded), "changed_code_files_since_baseline": len(changed),
        "public_proof_documents": len(audit["proof_documents"]),
        "checkpoint_tags": len(audit["checkpoints"]), "failures": failures,
        "behavior_tests_rerun": False, "original_runtime_accessed": False,
        "real_project_validation": False,
    }, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
