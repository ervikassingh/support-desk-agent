import hashlib

from rag.chunking import chunk_markdown, document_title
from rag.evals.metrics import contains_phrase
from rag.parse import parse_file
from rag.seed import POLICIES, SEED_DIR, section_paths, version_path, write_seed_files


def _chunks(policy, version):
    return chunk_markdown(parse_file(version_path(policy, version), policy.format), size=800, overlap=100)


def test_every_seed_format_keeps_its_sections():
    write_seed_files()
    expected = {
        "refunds.md": "Refunds > Window > Holiday extension",
        "shipping.txt": "Shipping > Express",
        "returns.html": "Returns > Condition > Hygiene items",
        "warranty.docx": "Warranty > Exclusions",
        "privacy.pdf": "Privacy > Invoices",
        "damaged-items.html": "Damaged and wrong items > Resolution",
    }
    kinds = {"md": "md", "txt": "txt", "html": "html", "docx": "docx", "pdf": "pdf"}
    for filename, path_label in expected.items():
        kind = kinds[filename.rsplit(".", 1)[1]]
        chunks = chunk_markdown(parse_file(SEED_DIR / filename, kind), size=200, overlap=0)
        paths = {chunk.header_path for chunk in chunks}
        assert path_label in paths, filename


def test_every_version_round_trips_with_its_markers():
    write_seed_files()
    for policy in POLICIES:
        for version in policy.versions():
            path = version_path(policy, version)
            assert document_title(parse_file(path, policy.format), "fallback") == policy.title
            by_path: dict[str, list[str]] = {}
            for chunk in _chunks(policy, version):
                by_path.setdefault(chunk.header_path, []).append(chunk.content)
            expected = section_paths(policy.title, version)
            assert set(by_path) == {header for header, _ in expected}, (policy.filename, version.label)
            for header, section in expected:
                if section.marker:
                    assert any(contains_phrase(text, section.marker) for text in by_path[header]), (
                        policy.filename,
                        version.label,
                        header,
                    )


def test_unchanged_sections_produce_identical_chunks_across_versions():
    write_seed_files()
    for policy in POLICIES:
        hashes: dict[tuple[str, str], set[str]] = {}
        for version in policy.versions():
            bodies = dict(section_paths(policy.title, version))
            for chunk in _chunks(policy, version):
                key = (chunk.header_path, bodies[chunk.header_path].body)
                hashes.setdefault(key, set()).add(hashlib.sha256(chunk.content.encode()).hexdigest())
        for key, seen in hashes.items():
            assert len(seen) == 1, (policy.filename, key[0])


def test_seed_files_are_byte_for_byte_reproducible():
    write_seed_files()
    first = {path: path.read_bytes() for path in SEED_DIR.rglob("*") if path.is_file()}
    write_seed_files()
    second = {path: path.read_bytes() for path in SEED_DIR.rglob("*") if path.is_file()}
    assert first == second
