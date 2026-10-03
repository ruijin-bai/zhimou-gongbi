"""Explicit production invocation of the frozen three-method TEST queue.

  python tools/run_recognition_methods.py --strict --set samples.json --manifest manifest.json --out-dir NEW_DIR
  python tools/run_recognition_methods.py --strict --set samples.json --manifest manifest.json --image-map images.json --image-root AUTHORIZED_DIR --execute --out-dir NEW_DIR

Without --execute this is a config/network-free not_run receipt, not inference.
--execute uses the existing configured AI factory. This CLI does not select a
different model, bootstrap a business dataset, read a business DB or apply facts.
The default --vision-mode joint_images sends all authorised current images in
one request for each evidence/cross-record method. Unsupported providers fail
explicitly; --vision-mode per_image_records keeps the separate historical
per-image-then-text method and is never reported as joint vision.
image-map is a JSON object of frozen image_id -> relative filename within the
explicitly authorised image-root. Every selected file must match its frozen SHA.

Production context contract (frozen before running): each context contains
image_ids/project_id/work_task_id/as_of/fact_cutoff and current_evidence,
approved_history,p6_reference lists. Each image declares scope, capture_time and
recorded_at (timezone required) plus optional capture metadata. Each source has
identity/version/content_sha256, matching scope, event_date/known_at, authority,
and data. Current claims are not approved actuals. P6 tasks require explicit
task_plan_mapping. This executor does not authorise access to supplied sources;
the normal request/caller must do that before exporting a frozen context.

Results feed the existing eval_compare compare --strict. A completed local run
proves the invocation shape, not independently labelled real accuracy, an
improvement over the baseline or a verified model bill.
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.recognition_method_service import RecognitionMethodService
from tools.eval_protocol import FORMAL_METHODS, FormalProtocolError, validate_formal


def _read(path, *, dataset=False):
    target = Path(path)
    if target.suffix.lower() not in ((".json", ".jsonl") if dataset else (".json",)):
        raise FormalProtocolError("只接受显式JSON输入")
    content = target.read_text(encoding="utf-8-sig")
    if target.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in content.splitlines() if line.strip()]
    return json.loads(content)


async def main_async(args, *, provider_factory=None):
    samples, manifest = _read(args.set, dataset=True), _read(args.manifest)
    validate_formal(samples, manifest)
    if tuple(manifest["methods"]) != FORMAL_METHODS:
        raise FormalProtocolError("生产方法ID不匹配")
    if args.execute and (not args.image_map or not args.image_root):
        raise FormalProtocolError("执行需要显式授权的image-map和image-root")
    paths = _read(args.image_map) if args.execute else {}
    if not isinstance(paths, dict) or any(not isinstance(key, str) or not isinstance(value, str) for key, value in paths.items()):
        raise FormalProtocolError("image-map须为image_id到文件名的JSON对象")
    # Reserve a fresh output directory before spending model calls; never overwrite.
    target = Path(args.out_dir)
    target.mkdir(parents=True, exist_ok=False)
    result = await RecognitionMethodService.execute(samples, manifest, image_paths=paths,
        image_root=args.image_root, execute=args.execute, methods=args.methods, provider_factory=provider_factory,
        vision_mode=args.vision_mode)
    with (target / "results.json").open("x", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"result": str(target / "results.json"), "completed": sum(row["status"] == "completed" for row in result["records"]),
        "failed": sum(row["status"] == "failed" for row in result["records"]), "not_run": sum(row["status"] == "not_run" for row in result["records"]),
        "vision_mode": result["vision_mode"], "joint_multimodal": result["capabilities"]["joint_multimodal"],
        "can_claim_real_accuracy": False}, ensure_ascii=False))
    return 0 if not any(row["status"] == "failed" for row in result["records"]) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strict", action="store_true", required=True)
    parser.add_argument("--set", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--image-map")
    parser.add_argument("--image-root")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--vision-mode", choices=("joint_images", "per_image_records"), default="joint_images")
    parser.add_argument("--methods", nargs="+", choices=FORMAL_METHODS)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    try:
        return asyncio.run(main_async(args))
    except (FormalProtocolError, FileExistsError, OSError, ValueError):
        # Do not echo source paths/content, API exceptions, or configuration.
        print("冻结输入或输出目录无效；请核对明确版本并使用新目录。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
