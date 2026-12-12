"""Run blinded paired trials against a local LM Studio model and synthetic data."""

import argparse
import json
import random
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from scripts.temporal_cases import CASES, evidence, extra_cases, identity, seed
from src.core.generation_experiment import fingerprint, render_variant
from src.core.generation_prompt import resolve_sections
from src.services.db_service import DatabaseService
from src.services.generation_embeddings import LoopbackSession
from src.services.llm_provider import get_provider_settings_from_qsettings
from src.services.prompt_builder import PromptBuilder
from src.services.providers.lmstudio_provider import LMStudioProvider
from src.services.rag_service import RAGService

BASELINE = Path(__file__).resolve().parents[1] / "tests/fixtures/temporal_baseline.json"


def freeze(db: DatabaseService, path: str, index: int, old: str) -> dict[str, Any]:
    """Freeze paired evidence from one synthetic world revision."""
    name, day, question, _ = CASES[index]
    kind = "entity" if day is not None else "event"
    root = db.get_event(identity(name)) if day is None else None
    date = day if day is not None else root.lore_date if root else None
    builder = PromptBuilder()
    task = (
        question
        + " Answer in one short sentence using only the supplied evidence. Say uncertain when timing is unclear."
    )
    details = "Name: " + name + (f"\nViewing day: {day}" if day is not None else "")
    template = builder.construct_sections(
        details,
        task,
        include_rag_placeholder=True,
        include_authoring_placeholder=True,
        object_type=kind,
    )
    facts = evidence(db, name, day)
    hits = [
        {
            "name": n,
            "type": "reference",
            "object_type": "entity",
            "object_id": identity(n),
            "text_content": "Description: " + text,
        }
        for n, text in (
            ("Northwatch", "An old account calls Mara the ruler."),
            ("Ilyra", "A portrait hangs in the hall."),
            ("Bay", "A harbor with three bridges."),
            ("Council", "An undated note mentions Northwatch."),
        )
        if n != name
    ]
    rag = RAGService(path)
    prose = rag.format_hits(hits, "none")
    legacy = rag.format_hits(hits, "legacy")
    qualified = (
        prose
        if root and root.attributes.get("_temporal_v2")
        else rag.format_hits(hits, "qualified", date)
    )
    if rag.last_error:
        raise RuntimeError(rag.last_error)
    prompts = {}
    for key, text in (("C", legacy), ("D", prose), ("E", qualified)):
        slots = {"authoring": facts, "retrieved": "[Retrieved Context]\n" + text}
        sections = resolve_sections(template, slots)
        prompts[key] = builder.render_prompt(sections)
    for key, excluded in (("A", ["authoring", "retrieved"]), ("B", ["retrieved"])):
        prompts[key] = render_variant(
            prompts["E"], slots, {"exclude": excluded}, sections=sections
        )
    prompts["old"] = builder.render_prompt(
        resolve_sections(template, {"authoring": old})
    )
    return {
        "prompts": prompts,
        "hits": hits,
        "facts": facts,
        "prose": prose,
        "relations": [r.to_dict() for rows in rag.relationships.values() for r in rows],
    }


def prepare() -> list[dict[str, Any]]:
    """Prepare an isolated synthetic database without accessing a user world."""
    baseline = json.loads(BASELINE.read_text(encoding="utf8"))
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "trial.kraken")
        db = DatabaseService(path)
        db.connect()
        try:
            seed(db)
            trials = []
            for index in range(len(CASES)):
                if CASES[index][0] == "Vale":
                    extra_cases(db)
                trials.append(freeze(db, path, index, baseline[index]))
            return trials
        finally:
            db.close()


def run(folder: Path) -> None:
    """Run or resume an immutable randomized trial manifest."""
    folder.mkdir(parents=True, exist_ok=True)
    frozen = folder / "frozen.json"
    if not frozen.exists():
        frozen.write_text(json.dumps(prepare(), indent=2), encoding="utf8")
    inputs = json.loads(frozen.read_text(encoding="utf8"))
    settings = get_provider_settings_from_qsettings("lmstudio")
    if not settings.get("generation_model"):
        raise ValueError("Configure a local generation model first")
    provider = LMStudioProvider(
        model=settings["generation_model"],
        generate_url=settings["generate_url"],
        embed_url=settings["embed_url"],
        api_key=settings.get("api_key"),
        request_session=LoopbackSession(),
        timeout=120,
        max_retries=1,
    )
    jobs = [
        (case, variant, repeat)
        for case, item in enumerate(inputs)
        for variant in item["prompts"]
        for repeat in range(3)
    ]
    random.Random(97161).shuffle(jobs)
    key = {
        "model": settings["generation_model"],
        "temperature": 0.3,
        "max_tokens": 64,
        "snapshot": fingerprint(inputs),
        "jobs": jobs,
    }
    manifest = folder / "key.json"
    if manifest.exists() and manifest.read_text() != json.dumps(key):
        raise ValueError("Use a new folder for changed conditions")
    manifest.write_text(json.dumps(key))
    output = folder / "blind.jsonl"
    done = (
        {
            json.loads(line)["id"]
            for line in output.read_text(encoding="utf8").splitlines()
        }
        if output.exists()
        else set()
    )
    with output.open("a", encoding="utf8") as stream:
        for i, (case, variant, _) in enumerate(jobs):
            if i in done:
                continue
            start = time.perf_counter()
            reply = provider.generate(
                inputs[case]["prompts"][variant], max_tokens=64, temperature=0.3
            )
            row = {
                "id": i,
                "case": case,
                "seconds": time.perf_counter() - start,
                **{k: reply[k] for k in ("text", "model", "usage", "finish_reason")},
            }
            stream.write(json.dumps(row) + "\n")
            stream.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    run(parser.parse_args().folder)
