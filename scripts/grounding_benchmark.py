"""Freeze production prompts before running randomized local paired trials."""

import argparse
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from scripts.grounding_cases import WRITING_START, seed
from src.core.generation_experiment import fingerprint
from src.services.generation_embeddings import LoopbackSession
from src.services.generation_experiments import GenerationExperiments
from src.services.llm_provider import get_provider_settings_from_qsettings
from src.services.providers.lmstudio_provider import LMStudioProvider


def freeze(folder: Path, arms: str) -> None:
    """Capture immutable provider inputs from the shared preparation path."""
    folder.mkdir(exist_ok=True, parents=True)
    exp = GenerationExperiments()
    for i in range(72):
        path = folder / f"{i}.kraken"
        fixture = folder / f"{i}.json"
        if not fixture.exists():
            if path.exists():
                raise ValueError("Incomplete fixture")
            fixture.write_text(json.dumps(seed(path, i)), encoding="utf8")
        case = json.loads(fixture.read_text(encoding="utf8"))
        for arm in arms:
            start = time.perf_counter()
            entry = exp._prepare(
                case["snapshot"],
                dict(case["args"], grounding_variant=arm),
                str(path),
                {"_embedding": {"provider": "offline", "st_model": "test"}},
                maps=True,
            )
            data = dict(
                prompt=entry["baseline"],
                parameters=entry["parameters"],
                diagnostics=entry["prepared"].get("diagnostics", {}),
                ms=(time.perf_counter() - start) * 1000,
            )
            out = folder / f"{i}{arm}.json"
            if out.exists():
                old = json.loads(out.read_text(encoding="utf8"))
                if any(old[k] != data[k] for k in ("prompt", "parameters")):
                    raise ValueError(f"Changed frozen conditions {out}")
            else:
                out.write_text(json.dumps(data), encoding="utf8")


def run(folder: Path, phase: str, secondary: str) -> None:
    """Resume a randomized phase only with unchanged model and prompts."""
    settings = get_provider_settings_from_qsettings("lmstudio")
    model = (
        secondary
        if phase in ("secondary", "extended")
        else settings["generation_model"]
    )
    if not model:
        raise ValueError("A local model is required")
    inputs = {}
    for i in range(72):
        case = json.loads((folder / f"{i}.json").read_text(encoding="utf8"))
        if case["heldout"] == (phase == "dev"):
            continue
        for arm in "AE" if phase in ("secondary", "extended") else "ABCDE":
            inputs[f"{i}{arm}"] = json.loads(
                (folder / f"{i}{arm}.json").read_text(encoding="utf8")
            )
    if phase == "extended":
        for data in inputs.values():
            data["parameters"]["max_tokens"] = max(
                1024, data["parameters"]["max_tokens"]
            )
    run_inputs(folder, phase, inputs, settings, model)


def run_inputs(
    folder: Path,
    phase: str,
    inputs: dict[str, Any],
    settings: dict[str, Any],
    model: str,
) -> None:
    """Dispatch a frozen matrix to the same loopback provider in shuffled order."""
    jobs = list(inputs) * 3
    random.Random(9712).shuffle(jobs)
    manifest = folder / f"{phase}-key.json"
    key = json.dumps(dict(model=model, jobs=jobs, inputs=fingerprint(inputs)))
    if manifest.exists() and manifest.read_text() != key:
        raise ValueError("Run conditions changed")
    manifest.write_text(key)
    output = folder / f"{phase}.jsonl"
    done = (
        {
            json.loads(line)["id"]
            for line in output.read_text(encoding="utf8").splitlines()
        }
        if output.exists()
        else set()
    )

    if phase == "extended":
        # Reuse the writing results. Their automatic budget is unchanged.
        done.update(
            idx for idx, job in enumerate(jobs) if int(job[:-1]) >= WRITING_START
        )

    def trial(idx: int) -> dict[str, Any]:
        provider = LMStudioProvider(
            model=model,
            generate_url=settings["generate_url"],
            embed_url=settings["embed_url"],
            api_key=settings.get("api_key"),
            request_session=LoopbackSession(),
            timeout=180,
            max_retries=1,
        )
        data = inputs[jobs[idx]]
        p = data["parameters"]
        start = time.perf_counter()
        reply = provider.generate(
            data["prompt"], max_tokens=p["max_tokens"], temperature=p["temperature"]
        )
        return dict(
            id=idx,
            case=int(jobs[idx][:-1]),
            seconds=time.perf_counter() - start,
            **{k: reply[k] for k in ("text", "model", "usage", "finish_reason")},
        )

    with output.open("a", encoding="utf8") as stream, ThreadPoolExecutor(4) as pool:
        for fut in as_completed(
            pool.submit(trial, i) for i in range(len(jobs)) if i not in done
        ):
            stream.write(json.dumps(fut.result()) + "\n")
            stream.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "phase",
        choices=["baseline", "freeze", "dev", "heldout", "secondary", "extended"],
    )
    parser.add_argument("--secondary", default="")
    args = parser.parse_args()
    if args.phase in ("baseline", "freeze"):
        freeze(args.folder, "A" if args.phase == "baseline" else "ABCDE")
    else:
        run(args.folder, args.phase, args.secondary)
