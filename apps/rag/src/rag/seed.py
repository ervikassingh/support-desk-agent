"""Write the seed policy corpus, its older versions, and the golden questions that point at it."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from fpdf import FPDF

from rag.seed_corpus import EXTRA_CASES, POLICIES, Policy, Section, Version

_REPO = Path(__file__).resolve().parents[4]
SEED_DIR = _REPO / "data" / "seed"
HISTORY_DIR = SEED_DIR / "history"
GOLDEN_PATH = Path(__file__).resolve().parents[2] / "evals" / "golden_dataset.json"

# Fixed so regenerating the corpus produces identical bytes and identical content hashes.
_FIXED_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def section_paths(title: str, version: Version) -> list[tuple[str, Section]]:
    """Header path of every section, in the form the chunker produces."""
    out = [(title, version.intro)]
    stack: list[tuple[int, str]] = []
    for section in version.sections:
        while stack and stack[-1][0] >= section.level:
            stack.pop()
        stack.append((section.level, section.heading))
        out.append((" > ".join([title, *(heading for _, heading in stack)]), section))
    return out


def _markdown(title: str, version: Version) -> str:
    lines = [f"# {title}", "", version.intro.body, ""]
    for section in version.sections:
        lines.extend([f"{'#' * section.level} {section.heading}", "", section.body, ""])
    return "\n".join(lines).strip() + "\n"


def _html(title: str, version: Version) -> str:
    parts = [
        "<!DOCTYPE html>",
        "<html>",
        f"<head><title>{title}</title></head>",
        "<body>",
        f"<h1>{title}</h1>",
        f"<p>{version.intro.body}</p>",
    ]
    for section in version.sections:
        parts.append(f"<h{section.level}>{section.heading}</h{section.level}>")
        parts.append(f"<p>{section.body}</p>")
    parts.extend(["</body>", "</html>", ""])
    return "\n".join(parts)


def _fixed_zip(data: bytes) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=_FIXED_TIME.timetuple()[:6])
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = info.external_attr
            target.writestr(fixed, source.read(info.filename))
    return out.getvalue()


def _docx(title: str, version: Version, path: Path) -> None:
    document = Document()
    props = document.core_properties
    props.created = props.modified = _FIXED_TIME.replace(tzinfo=None)
    props.last_modified_by = "rag-seed"
    props.revision = 1
    document.add_heading(title, level=1)
    document.add_paragraph(version.intro.body)
    for index, section in enumerate(version.sections):
        if index and section.level == 2:
            document.add_page_break()
        document.add_heading(section.heading, level=section.level)
        document.add_paragraph(section.body)
    buffer = io.BytesIO()
    document.save(buffer)
    path.write_bytes(_fixed_zip(buffer.getvalue()))


def _pdf(title: str, version: Version, path: Path) -> None:
    pdf = FPDF()
    pdf.set_creation_date(_FIXED_TIME)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", size=16)
    pdf.multi_cell(0, 10, f"# {title}")
    pdf.ln(2)
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, version.intro.body)
    pdf.ln(2)
    for index, section in enumerate(version.sections):
        if index and section.level == 2:
            pdf.add_page()
        pdf.multi_cell(0, 8, f"{'#' * section.level} {section.heading}")
        pdf.ln(1)
        pdf.multi_cell(0, 8, section.body)
        pdf.ln(2)
    pdf.output(str(path))


def _write(policy: Policy, version: Version, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if policy.format == "docx":
        _docx(policy.title, version, path)
    elif policy.format == "pdf":
        _pdf(policy.title, version, path)
    elif policy.format == "html":
        path.write_text(_html(policy.title, version))
    else:
        path.write_text(_markdown(policy.title, version))


def version_path(policy: Policy, version: Version) -> Path:
    if version is policy.current:
        return SEED_DIR / policy.filename
    return HISTORY_DIR / version.label / policy.filename


def _index() -> dict[str, tuple[Policy, Section]]:
    return {
        path: (policy, section)
        for policy in POLICIES
        for path, section in section_paths(policy.title, policy.current)
    }


def _stale_markers(policy: Policy, path: str, section: Section) -> list[dict]:
    """Phrases that only older, different versions of this section (or the ones it replaced) contain."""
    parent = path.rsplit(" > ", 1)[0]
    old_paths = {path, *(f"{parent} > {heading}" for heading in section.replaces)}
    markers: list[dict] = []
    for version in policy.history:
        for old_path, old in section_paths(policy.title, version):
            if old_path in old_paths and old.marker and old.body != section.body:
                marker = {"title": policy.title, "contains": old.marker}
                if marker not in markers:
                    markers.append(marker)
    return markers


def _as_json(facts) -> list:
    return [list(fact) if isinstance(fact, tuple) else fact for fact in facts]


def _case(base: dict, paths: list[str], facts: list, forbidden: list[str]) -> dict:
    index = _index()
    relevant: list[dict] = []
    stale: list[dict] = []
    for path in paths:
        policy, section = index[path]
        label = {"title": policy.title, "header_path": path}
        if section.marker:
            label["contains"] = section.marker
        relevant.append(label)
        stale.extend(marker for marker in _stale_markers(policy, path, section) if marker not in stale)
        forbidden = [*forbidden, *(fact for fact in section.stale_facts if fact not in forbidden)]
    case = {**base, "relevant": relevant}
    if facts:
        case["answer_facts"] = facts
    if forbidden:
        case["forbidden_facts"] = forbidden
    if stale:
        case["stale"] = stale
    return case


def golden_cases() -> list[dict]:
    cases = []
    for policy in POLICIES:
        for path, section in section_paths(policy.title, policy.current):
            if not section.question:
                continue
            parts = path.split(" > ")[1:] or ["effective-date"]
            changed = bool(_stale_markers(policy, path, section))
            description = f"Positive: answered by {path}."
            if changed:
                description += " The section changed between versions, so the current text has to win."
            base = {
                "id": "-".join([policy.slug, *(re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-") for p in parts)]),
                "kind": "versioned" if changed else "single_section",
                "description": description,
                "question": section.question,
                "reference_answer": section.answer or section.body,
            }
            cases.append(_case(base, [path], _as_json(section.facts), []))
    for extra in EXTRA_CASES:
        base = {key: value for key, value in extra.items() if key not in {"relevant", "answer_facts", "forbidden_facts"}}
        cases.append(
            _case(base, extra["relevant"], list(extra.get("answer_facts") or []), list(extra.get("forbidden_facts") or []))
        )
    return cases


def write_seed_files() -> list[Path]:
    """Write every version of every document and the golden set. Returns the current files."""
    written: list[Path] = []
    for policy in POLICIES:
        for version in policy.versions():
            _write(policy, version, version_path(policy, version))
        written.append(version_path(policy, policy.current))
    GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN_PATH.write_text(json.dumps(golden_cases(), indent=2) + "\n")
    return written


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def ingest_seed(*, fresh: bool = False) -> None:
    """Ingest older versions first so the current file is the newest version of its source key.

    Without `fresh`, a document that already exists only gets the current file, and only
    when it differs from the latest version. `fresh` deletes the seed documents first.
    """
    from rag.db import connection, ensure_schema
    from rag.ingest import ingest_document, reserve_document

    await ensure_schema()
    write_seed_files()
    for policy in POLICIES:
        key = policy.filename
        paths = [version_path(policy, version) for version in policy.versions()]
        async with connection() as conn:
            if fresh:
                await conn.execute("DELETE FROM documents WHERE source_key = %s", (key,))
                await conn.commit()
            result = await conn.execute(
                "SELECT content_hash FROM documents WHERE source_key = %s AND status = 'done' "
                "ORDER BY version DESC LIMIT 1",
                (key,),
            )
            latest = await result.fetchone()
        if latest is None:
            pending = paths
        elif latest["content_hash"] == _file_hash(paths[-1]):
            print(f"skipped {key}: latest version is already current")
            continue
        else:
            pending = paths[-1:]
            if len(paths) > 1:
                print(f"{key} already exists; adding the current file only. Use --fresh for its history.")
        for path in pending:
            reserved = await reserve_document(source_key=key, filename=path.name, source_uri=None)
            Path(reserved["storage_path"]).write_bytes(path.read_bytes())
            await ingest_document(reserved["id"])
            print(f"ingested {path.relative_to(SEED_DIR)} -> {reserved['id']} v{reserved['version']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Write data/seed and apps/rag/evals/golden_dataset.json")
    parser.add_argument("--ingest", action="store_true", help="Also embed the seed files into ParadeDB")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="With --ingest, delete the seed documents first so every version is ingested in order",
    )
    args = parser.parse_args()
    if args.ingest:
        asyncio.run(ingest_seed(fresh=args.fresh))
        return
    paths = write_seed_files()
    for path in paths:
        print(path)
    print(HISTORY_DIR)
    print(GOLDEN_PATH)
