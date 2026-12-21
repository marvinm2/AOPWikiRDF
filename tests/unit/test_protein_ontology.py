"""Unit tests for protein_ontology promapping download + fallback.

Covers the QC-relevant resilience behavior: a transient proconsortium.org
outage (the 2026-06-06 ``Errno 111 Connection refused`` that crashed the
Test Python Conversion run) must degrade to a local copy instead of aborting
the whole conversion, but a total absence of any usable copy must still fail.
"""

from pathlib import Path
from unittest import mock

import pytest

from aopwiki_rdf.mapping.protein_ontology import download_and_parse_promapping

# Two PR rows: one HGNC mapping, one UniProtKB mapping (with a trailing token
# after the comma, which the parser must strip).
SAMPLE_PROMAPPING = (
    "PR:000001\tHGNC:1234\tis_a\n"
    "PR:000002\tUniProtKB:P12345,Homo sapiens\tis_a\n"
)
PROLIST = ["pr:000001", "pr:000002"]


def _write(path: Path, text: str = SAMPLE_PROMAPPING) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_download_failure_falls_back_to_local_copy(tmp_path):
    """When every download attempt fails, a bundled fallback copy is parsed."""
    out_dir = tmp_path / "data-test"
    out_dir.mkdir()
    fallback = _write(tmp_path / "bundled-promapping.txt")

    with mock.patch(
        "aopwiki_rdf.mapping.protein_ontology.fetch_to_file",
        side_effect=ConnectionRefusedError(111, "Connection refused"),
    ), mock.patch(
        "aopwiki_rdf.mapping.protein_ontology.time.sleep"
    ):
        result = download_and_parse_promapping(
            promapping_url="https://proconsortium.org/download/current/promapping.txt",
            data_dir=out_dir,
            prolist=PROLIST,
            max_retries=2,
            fallback_paths=[fallback],
        )

    assert result["pro_hgnclist"] == ["hgnc:1234"]
    assert result["pro_uniprotlist"] == ["uniprot:P12345"]
    assert set(result["prodict"]) == {"pr:000001", "pr:000002"}


def test_download_failure_prefers_output_dir_cache(tmp_path):
    """A cached copy already in the output dir is used before the fallback."""
    out_dir = tmp_path / "data"
    out_dir.mkdir()
    _write(out_dir / "promapping.txt")  # cached prior download
    # Fallback points at a DIFFERENT (empty-of-target) file; must not be used.
    other = _write(tmp_path / "other.txt", "PR:000099\tHGNC:9999\tis_a\n")

    with mock.patch(
        "aopwiki_rdf.mapping.protein_ontology.fetch_to_file",
        side_effect=OSError("boom"),
    ), mock.patch("aopwiki_rdf.mapping.protein_ontology.time.sleep"):
        result = download_and_parse_promapping(
            promapping_url="https://example.invalid/promapping.txt",
            data_dir=out_dir,
            prolist=PROLIST,
            max_retries=1,
            fallback_paths=[other],
        )

    assert result["pro_hgnclist"] == ["hgnc:1234"]  # from the cache, not `other`


def test_download_failure_without_any_copy_hard_fails(tmp_path):
    """No download and no local copy anywhere -> SystemExit (cannot proceed)."""
    out_dir = tmp_path / "data-test"
    out_dir.mkdir()

    with mock.patch(
        "aopwiki_rdf.mapping.protein_ontology.fetch_to_file",
        side_effect=ConnectionRefusedError(111, "Connection refused"),
    ), mock.patch("aopwiki_rdf.mapping.protein_ontology.time.sleep"):
        with pytest.raises(SystemExit):
            download_and_parse_promapping(
                promapping_url="https://proconsortium.org/download/current/promapping.txt",
                data_dir=out_dir,
                prolist=PROLIST,
                max_retries=1,
                fallback_paths=[tmp_path / "does-not-exist.txt"],
            )


def test_successful_download_is_parsed(tmp_path):
    """The happy path still writes to the output dir and parses it."""
    out_dir = tmp_path / "data-test"
    out_dir.mkdir()

    def fake_fetch(url, filename, timeout):
        _write(Path(filename))
        return filename, None

    with mock.patch(
        "aopwiki_rdf.mapping.protein_ontology.fetch_to_file",
        side_effect=fake_fetch,
    ):
        result = download_and_parse_promapping(
            promapping_url="https://proconsortium.org/download/current/promapping.txt",
            data_dir=out_dir,
            prolist=PROLIST,
        )

    assert result["pro_hgnclist"] == ["hgnc:1234"]
    assert (out_dir / "promapping.txt").is_file()


# ---- --pro-hgnc-only (#114) ----

# One organism-neutral PR term with all three kinds of row (the NCBIGene and
# UniProtKB rows here are a mouse gene and protein, as promapping.txt lists them),
# one PR term with only an is_a UniProtKB row, and one species-specific term
# (hERG, human) whose only exact row is its own accession.
MIXED_PROMAPPING = (
    "PR:000013056\tHGNC:9232\tis_a\n"
    "PR:000013056\tNCBIGene:19013\tis_a\n"
    "PR:000013056\tUniProtKB:P23204\tis_a\n"
    "PR:000099999\tUniProtKB:P99999\tis_a\n"
    "PR:Q12809\tUniProtKB:Q12809\texact\n"
    "PR:Q12809\tUniProtKB:Q12809-4\tis_a\n"
)
MIXED_PROLIST = ["pr:000013056", "pr:000099999", "pr:Q12809"]


def _parse_local(tmp_path, **kwargs):
    out_dir = tmp_path / "data"
    out_dir.mkdir()
    _write(out_dir / "promapping.txt", MIXED_PROMAPPING)
    with mock.patch(
        "aopwiki_rdf.mapping.protein_ontology.fetch_to_file",
        side_effect=OSError("offline"),
    ), mock.patch("aopwiki_rdf.mapping.protein_ontology.time.sleep"):
        return download_and_parse_promapping(
            promapping_url="https://example.invalid/promapping.txt",
            data_dir=out_dir,
            prolist=MIXED_PROLIST,
            max_retries=1,
            **kwargs,
        )


def test_default_keeps_every_kind_of_row(tmp_path):
    result = _parse_local(tmp_path)
    assert result["prodict"]["pr:000013056"] == [
        "hgnc:9232", "ncbigene:19013", "uniprot:P23204"]
    assert result["prodict"]["pr:000099999"] == ["uniprot:P99999"]
    assert result["prodict"]["pr:Q12809"] == ["uniprot:Q12809", "uniprot:Q12809-4"]
    assert result["pro_ncbigenelist"] == ["ncbigene:19013"]
    assert result["pro_uniprotlist"] == [
        "uniprot:P23204", "uniprot:P99999", "uniprot:Q12809", "uniprot:Q12809-4"]


def test_hgnc_only_drops_ncbigene_and_is_a_uniprot_rows(tmp_path):
    result = _parse_local(tmp_path, hgnc_only=True)
    assert result["prodict"] == {"pr:000013056": ["hgnc:9232"], "pr:Q12809": ["uniprot:Q12809"]}
    assert result["pro_hgnclist"] == ["hgnc:9232"]
    assert result["pro_ncbigenelist"] == []
    # The exact row of a species-specific term to its own accession stays.
    assert result["pro_uniprotlist"] == ["uniprot:Q12809"]
    assert result["pro_match_type"] == {
        "pr:000013056": {"hgnc:9232": "is_a"},
        "pr:Q12809": {"uniprot:Q12809": "exact"},
    }


def test_hgnc_only_flag_reaches_the_config():
    from run_conversion import build_config
    assert build_config([]).pro_hgnc_only is False
    assert build_config(["--pro-hgnc-only"]).pro_hgnc_only is True


# ---- real sockets: a server that hangs, and one that cuts the transfer ----

import socket  # noqa: E402
import threading  # noqa: E402
import time as _time  # noqa: E402

# The tests patch time.sleep (it is the same module object everywhere), so the
# servers stall on an Event instead.
_STOP = threading.Event()

from aopwiki_rdf.mapping.protein_ontology import fetch_to_file  # noqa: E402


def _server(handler):
    """Start a one-shot TCP server on localhost; return its URL."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def run():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=handler, args=(conn,), daemon=True).start()

    threading.Thread(target=run, daemon=True).start()
    return f"http://127.0.0.1:{srv.getsockname()[1]}/promapping.txt", srv


def _hang(conn):
    # Accept and read the request, then never answer (the 2026-12-03 hang).
    conn.recv(65536)
    _STOP.wait(30)
    conn.close()


def _truncate(conn):
    # Promise 1000 bytes, send 20, then stall.
    conn.recv(65536)
    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\nPR:000001\tHGNC:1234")
    _STOP.wait(30)
    conn.close()


def _close_early(conn):
    # Promise 1000 bytes, send 20, then close the connection.
    conn.recv(65536)
    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\nPR:000001\tHGNC:1234")
    conn.close()


def test_connection_closed_early_is_a_failed_download(tmp_path):
    dest = tmp_path / "promapping.txt"
    url, srv = _server(_close_early)
    try:
        try:
            fetch_to_file(url, str(dest), timeout=5)
        except Exception:  # noqa: BLE001 -- IncompleteRead or our OSError
            pass
        else:
            raise AssertionError("a short transfer must raise")
    finally:
        srv.close()
    assert not dest.exists()


def test_hanging_server_times_out_and_falls_back(tmp_path):
    out_dir = tmp_path / "data-test"
    out_dir.mkdir()
    fallback = _write(tmp_path / "bundled-promapping.txt")
    url, srv = _server(_hang)
    try:
        start = _time.monotonic()
        with mock.patch("aopwiki_rdf.mapping.protein_ontology.time.sleep"):
            result = download_and_parse_promapping(
                promapping_url=url, data_dir=out_dir, prolist=PROLIST,
                max_retries=2, fallback_paths=[fallback], timeout=0.5,
            )
        elapsed = _time.monotonic() - start
    finally:
        srv.close()
    assert elapsed < 10
    assert result["pro_hgnclist"] == ["hgnc:1234"]


def test_interrupted_transfer_leaves_no_partial_file(tmp_path):
    dest = tmp_path / "promapping.txt"
    url, srv = _server(_truncate)
    try:
        try:
            fetch_to_file(url, str(dest), timeout=0.5)
        except Exception:  # noqa: BLE001 -- a socket timeout, whatever its type
            pass
        else:
            raise AssertionError("a stalled transfer must raise")
    finally:
        srv.close()
    assert not dest.exists()
    assert not (tmp_path / "promapping.txt.part").exists()


def test_interrupted_transfer_does_not_clobber_the_cached_copy(tmp_path):
    out_dir = tmp_path / "data-test"
    out_dir.mkdir()
    cached = _write(out_dir / "promapping.txt")
    url, srv = _server(_truncate)
    try:
        with mock.patch("aopwiki_rdf.mapping.protein_ontology.time.sleep"):
            result = download_and_parse_promapping(
                promapping_url=url, data_dir=out_dir, prolist=PROLIST,
                max_retries=1, fallback_paths=[], timeout=0.5,
            )
    finally:
        srv.close()
    assert cached.read_text(encoding="utf-8") == SAMPLE_PROMAPPING
    assert result["pro_uniprotlist"] == ["uniprot:P12345"]


def test_fetch_to_file_writes_a_complete_download(tmp_path):
    src = _write(tmp_path / "remote.txt")
    dest = tmp_path / "promapping.txt"
    fetch_to_file(src.as_uri(), str(dest), timeout=5)
    assert dest.read_text(encoding="utf-8") == SAMPLE_PROMAPPING
    assert not (tmp_path / "promapping.txt.part").exists()
