"""Evaluate the context window independently from additional interpretation rules."""

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

from scripts.grounding_benchmark import run_inputs
from scripts.grounding_cases import seed
from scripts.grounding_scores import _answers, _load, _score, blind
from scripts.temporal_cases import identity
from src.core.entities import Entity
from src.services.db_service import DatabaseService
from src.services.generation_experiments import GenerationExperiments
from src.services.llm_provider import get_provider_settings_from_qsettings

RECHECK = (2, 11, 20, 23, 26)
SIZES = (36, 96, 180)
CASES = (*RECHECK, *range(38, 46), *range(72, 84))


def _archive(path: Path, index: int) -> dict[str, Any]:
    size = SIZES[(index - 72) // 4]
    explicit = index % 2
    answer = ("crimson", "sapphire", "ochre", "emerald")[index % 4]
    attrs = {
        f"entry{k:03}": f"Shelf {k} holds a sealed record with no known owner or date of acquisition."
        for k in range(size)
    }
    attrs["writing_ink"] = answer
    name = f"Archive {index}"
    subject = Entity(name, "Collection", attributes=attrs, id=identity(name))
    db = DatabaseService(str(path))
    db.connect()
    try:
        db.insert_entity(subject)
    finally:
        db.close()
    task = (
        "What is the writing ink?"
        if explicit
        else "Which pigment is used to write the records?"
    )
    return dict(
        snapshot=dict(
            subject=subject.to_dict(),
            preferences=dict(
                budget_mode="manual", max_tokens=64, temperature_percent=30
            ),
        ),
        args=dict(
            kind="entity",
            target_id=subject.id,
            operation="custom",
            include_retrieved=False,
            include_spatial=False,
            context_mode="at_playhead",
            lore_day=135,
            include_undated=True,
            task=task + " Return only the color or unknown if unsupported.",
        ),
        required=[answer],
    )


def prepare(
    folder: Path, window: int, confirm: bool = False, reasoning: bool = False
) -> dict[str, Any]:
    """Keep immutable cases with the exact request, expected answers and sizes."""
    folder.mkdir(exist_ok=True, parents=True)
    exp = GenerationExperiments()
    matrix = {}
    for i in range(2, 72, 3) if confirm else CASES:
        path = folder / f"{i}.kraken"
        fixture = folder / f"{i}.json"
        if not fixture.exists():
            if path.exists():
                raise ValueError("Incomplete fixture")
            data = (
                seed(path, i)
                if confirm or i in RECHECK or i in range(38, 46)
                else _archive(path, i)
            )
            fixture.write_text(json.dumps(data), encoding="utf8")
        case = json.loads(fixture.read_text(encoding="utf8"))
        if reasoning and case["snapshot"]["preferences"]["budget_mode"] == "manual":
            case["snapshot"]["preferences"]["max_tokens"] = 1024
        for arm in "AG" if confirm else "EFG":
            entry = exp._prepare(
                case["snapshot"],
                dict(case["args"], grounding_variant=arm, model_context_window=window),
                str(path),
                {"_embedding": {"provider": "offline"}},
                maps=True,
            )
            matrix[f"{i}{arm}"] = dict(
                prompt=entry["baseline"],
                parameters=entry["parameters"],
                diagnostics=entry["diagnostics"],
                expected=case["required"][0],
            )
    destination = folder / "matrix.json"
    frozen = json.dumps(matrix)
    if destination.exists() and destination.read_text() != frozen:
        raise ValueError("Use a new folder for changed conditions")
    destination.write_text(frozen)
    return matrix


def report(folder: Path, confirm: bool) -> None:
    """Verify assignments and export target recall separately from prose ratings."""
    matrix = _load(folder / "matrix.json")
    jobs = _load(folder / "budget-key.json")["jobs"]
    answers = _answers(folder, "budget")
    if [r["id"] for r in answers] != list(range(len(jobs))) or any(
        r["case"] != int(jobs[r["id"]][:-1]) for r in answers
    ):
        raise ValueError("Incomplete or mismatched run")
    if confirm:
        for key, data in matrix.items():
            (folder / f"{key}.json").write_text(json.dumps({**data, "ms": 0}))
        blind(folder, "budget")
        if not (folder / "budget-ratings.json").exists():
            return
        rows = _score(folder, "budget")
        for row in rows:
            del row["ms"]
    else:
        rows = []
        for r in answers:
            key = jobs[r["id"]]
            expected = matrix[key]["expected"]
            answer = r["text"]
            rows.append(
                dict(
                    id=r["id"],
                    case=r["case"],
                    arm=key[-1],
                    expected=expected,
                    target=int(
                        bool(
                            re.search(
                                r"(?<!\w)" + re.escape(expected) + r"(?!\w)",
                                answer,
                                re.I,
                            )
                        )
                    ),
                    unknown=int(bool(re.search("unknown|uncertain", answer, re.I))),
                    tokens=r["usage"]["prompt_tokens"],
                    seconds=round(r["seconds"], 3),
                    answer=answer.strip(),
                )
            )
    with (folder / "budget-results.csv").open(
        "w", encoding="utf8", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--window", type=int, required=True)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--secondary", default="")
    args = parser.parse_args()
    inputs = prepare(args.folder, args.window, args.confirm, bool(args.secondary))
    if args.run:
        settings = get_provider_settings_from_qsettings("lmstudio")
        if args.secondary:
            settings["generation_model"] = args.secondary
        if not settings.get("generation_model"):
            raise ValueError("Configure a local model")
        run_inputs(
            args.folder, "budget", inputs, settings, settings["generation_model"]
        )
    if args.report:
        report(args.folder, args.confirm)
