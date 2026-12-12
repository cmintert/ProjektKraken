"""Separate blind candidate review from paired benchmark analysis."""

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any

from scripts.grounding_cases import NAMES, WORLDS, WRITING_START
from src.core.generation_quality import assess_candidate

PHASES = ("dev", "heldout", "secondary")
QUALITY_DIMENSIONS = 3


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf8"))


def _answers(folder: Path, phase: str) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in (folder / f"{phase}.jsonl").read_text(encoding="utf8").splitlines()
    ]
    if phase == "secondary" and (folder / "extended.jsonl").exists():
        old = _load(folder / "secondary-key.json")
        new = _load(folder / "extended-key.json")
        if old["model"] != new["model"] or old["jobs"] != new["jobs"]:
            raise ValueError("Unpaired secondary rerun")
        rows = [r for r in rows if r["case"] >= WRITING_START] + _answers(
            folder, "extended"
        )
    return sorted(rows, key=lambda r: r["id"])


def _exact(row: dict[str, Any], case: dict[str, Any]) -> str:
    if not row["text"].strip():
        return "000111a" if row["case"] >= WRITING_START else "000a"
    if row["case"] >= WRITING_START:
        return ""
    text = row["text"].strip().strip(".* ").casefold()
    expected = case["required"][0].casefold()
    if text == expected:
        return "100" if text == "unknown" else "110"
    if text == "unknown":
        return "000a"
    if text in (
        "stone",
        "before",
        "during",
        "after",
        "active",
        "ended",
        "curator",
        "pilot",
        "guard",
        "navigator",
        "archivist",
        "warden",
    ):
        return "001t" if case["family"] in {"history", "chronology"} else "001"
    return ""


def blind(folder: Path, phase: str) -> None:
    """Group only identical answers to the same task and hide assignment."""
    seen = {}
    for row in _answers(folder, phase):
        i = row["case"]
        case = _load(folder / f"{i}.json")
        answer = row["text"].strip()
        key = (i, answer)
        if key in seen:
            continue
        seen[key] = dict(
            case=i, expected=case["required"], text=answer, score=_exact(row, case)
        )
    out = folder / f"{phase}-blind.json"
    out.write_text(json.dumps(list(seen.values())), encoding="utf8")


def _score(folder: Path, phase: str) -> list[dict[str, Any]]:
    key = _load(folder / f"{phase}-key.json")
    blind_rows = _load(folder / f"{phase}-blind.json")
    ratings = _load(folder / f"{phase}-ratings.json")
    lookup = {
        (r["case"], r["text"]): r["score"] or ratings.get(str(i))
        for i, r in enumerate(blind_rows)
    }
    results = []
    for row in _answers(folder, phase):
        i = row["case"]
        arm = key["jobs"][row["id"]][-1]
        case = _load(folder / f"{i}.json")
        frozen = _load(folder / f"{i}{arm}.json")
        baseline = _load(folder / f"{i}A.json")
        score = lookup[i, row["text"].strip()]
        if not score:
            raise ValueError(f"Unrated {phase} {row['id']}")
        covered, supported, bad = map(int, score[:3])
        writing = i >= WRITING_START
        quality = score[3:6] if writing else ""
        if writing and len(quality) != QUALITY_DIMENSIONS:
            raise ValueError(score)
        source = case["snapshot"]["subject"]["description"]
        flags = assess_candidate(source, row["text"], row["finish_reason"])
        structure = int(
            any(f.code in {"structure_changed", "links_changed"} for f in flags)
        )
        if case["family"] == "editing":
            covered += 1 - structure
        expected = len(case["required"])
        if covered > expected:
            raise ValueError(score)
        results.append(
            dict(
                phase=phase,
                id=row["id"],
                case=i,
                family=case["family"],
                arm=arm,
                changed=int(frozen["prompt"] != baseline["prompt"]),
                covered=covered,
                required=expected,
                coverage=covered / expected,
                supported=supported,
                bad=bad,
                unsupported=int(bad > 0),
                abstained=int("a" in score),
                temporal=int("t" in score),
                structure=structure,
                usefulness=quality[:1],
                relevance=quality[1:2],
                fluency=quality[2:3],
                tokens=row["usage"]["prompt_tokens"],
                output=row["usage"]["completion_tokens"],
                ms=round(frozen["ms"], 3),
                seconds=round(row["seconds"], 3),
                finish=row["finish_reason"],
                empty=int(not row["text"].strip()),
            )
        )
    if sorted(r["id"] for r in results) != list(range(len(key["jobs"]))):
        raise ValueError("Incomplete trial")
    return results


def _paired(rows: list[dict[str, Any]], metric: str) -> tuple[float, float, float]:
    pairs: dict[int, list[float]] = defaultdict(list)
    for row in rows:
        pairs[row["case"]].append(float(row[metric]) * (1 if row["arm"] == "E" else -1))
    deltas = [sum(values) / 3 for values in pairs.values()]
    rng = random.Random(97)
    draws = sorted(
        sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(5000)
    )
    return mean(deltas), draws[125], draws[-126]


def review_packet(folder: Path) -> None:
    """Sample six blinded writing responses per arm from held-out cases."""
    phase = "heldout"
    jobs = _load(folder / "heldout-key.json")["jobs"]
    rng = random.Random(16197)
    rows = _answers(folder, phase)
    cases = sorted({r["case"] for r in rows if r["case"] >= WRITING_START})
    selected = []
    for arm in "ABCDE":
        for i in rng.sample(cases, 6):
            row = rng.choice(
                [r for r in rows if r["case"] == i and jobs[r["id"]][-1] == arm]
            )
            case = _load(folder / f"{i}.json")
            prompt = _load(folder / f"{i}A.json")["prompt"]["user"]
            role = WORLDS[case["world"]][-1]
            note = (
                f"Saved classification of {NAMES[i // 3]} is {role}."
                if case["family"] != "editing"
                else "Use only the supplied draft."
            )
            selected.append(
                dict(
                    reference=note,
                    id=row["id"],
                    task=prompt.split("[Task]\n")[-1],
                    source=case["snapshot"]["subject"]["description"],
                    evidence=prompt.split("[Authoritative Context]")[-1].split(
                        "[Task]"
                    )[0]
                    if "[Authoritative Context]" in prompt
                    else "",
                    candidate=row["text"],
                    usefulness="",
                    relevance="",
                    fluency="",
                    unsupported_claims="",
                    notes="",
                )
            )
    rng.shuffle(selected)
    with (folder / "review-template.csv").open(
        "w", encoding="utf8", newline=""
    ) as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(selected[0]), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(selected)


def summarize(folder: Path) -> None:
    """Unblind only after reviewing all nontrivial outputs."""
    review_packet(folder)
    rows = [row for phase in PHASES for row in _score(folder, phase)]
    with (folder / "scores.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    summary = {}
    for phase in PHASES:
        group = [r for r in rows if r["phase"] == phase]
        paired = [r for r in group if r["arm"] in "AE"]
        report: dict[str, Any] = {
            metric: _paired(paired, metric)
            for metric in ("unsupported", "coverage", "bad", "abstained", "temporal")
        }
        for arm in sorted({r["arm"] for r in group}):
            subset = [r for r in group if r["arm"] == arm]
            report[arm] = {
                k: mean(float(r[k]) for r in subset if r[k] != "")
                for k in (
                    "changed",
                    "coverage",
                    "unsupported",
                    "bad",
                    "temporal",
                    "abstained",
                    "usefulness",
                    "relevance",
                    "fluency",
                )
            }
            report[arm].update(
                {
                    k: median(r[k] for r in subset)
                    for k in ("tokens", "output", "ms", "seconds")
                }
            )
            for changed in (0, 1):
                matched = [r for r in subset if r["changed"] == changed]
                if matched:
                    ids = {r["case"] for r in matched}
                    baseline = [
                        r for r in group if r["arm"] == "A" and r["case"] in ids
                    ]
                    report[arm]["different" if changed else "identical"] = {
                        "cases": len(ids),
                        **{
                            metric: mean(r[metric] for r in matched)
                            - mean(r[metric] for r in baseline)
                            for metric in ("bad", "coverage", "unsupported")
                        },
                    }
            report[arm]["precision"] = sum(r["supported"] for r in subset) / sum(
                r["supported"] + r["bad"] for r in subset
            )
        summary[phase] = report
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("phase", choices=[*PHASES, "report"])
    args = parser.parse_args()
    if args.phase == "report":
        summarize(args.folder)
    else:
        blind(args.folder, args.phase)
