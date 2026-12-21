"""Protein Ontology promapping.txt download and parsing.

Extracted from pipeline.py lines 1050-1102.

Downloads the promapping.txt file from the Protein Consortium website and
parses protein-to-identifier mappings (HGNC, UniProt, NCBIGene) for Protein
Ontology terms that appear in the AOP-Wiki biological objects.
"""

import datetime
import logging
import os
import shutil
import stat
import time
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

# Seconds a single socket read may wait. urllib has no timeout by default, so a
# server that accepts the connection and then sends nothing blocks forever: no
# exception, so neither the retries nor the local fallback ever run. This is a
# per-read limit, not a total one, so a large file on a slow link still loads.
DEFAULT_DOWNLOAD_TIMEOUT = 60


def fetch_to_file(url, dest, timeout=DEFAULT_DOWNLOAD_TIMEOUT):
    """Download ``url`` to ``dest`` with a read timeout, all or nothing.

    The data goes to ``dest + '.part'`` and is renamed only when the transfer
    is complete, so a failed or interrupted download never leaves a truncated
    ``dest`` behind (the output-dir copy is the first fallback tried). A
    transfer shorter than its Content-Length (the server closed early) fails too.
    """
    part = str(dest) + ".part"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response, open(part, "wb") as fh:
            shutil.copyfileobj(response, fh, 1 << 20)
            expected = response.headers.get("Content-Length") if response.headers else None
        received = os.path.getsize(part)
        if expected is not None and expected.isdigit() and int(expected) != received:
            raise OSError(f"incomplete download of {url}: {received} of {expected} bytes")
        os.replace(part, dest)
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise


def download_and_parse_promapping(
    promapping_url: str,
    data_dir: Path,
    prolist: list,
    max_retries: int = 3,
    fallback_paths: list | None = None,
    timeout: float = DEFAULT_DOWNLOAD_TIMEOUT,
    skip_modified_forms: bool = False,
    hgnc_only: bool = False,
) -> dict:
    """Download promapping.txt and parse protein-to-identifier mappings.

    Column 3 of each row (``exact`` or ``is_a``) is returned in
    ``pro_match_type`` as ``{pr_id: {identifier: type}}``. With
    ``skip_modified_forms`` (``--xref-tiers``), rows whose column 2 names a
    modified form (``UniProtKB:P07711, 18-333``) are skipped instead of being cut
    to the bare accession, so a PR term for a processed form is not linked to
    the whole protein.

    With ``hgnc_only`` (``--pro-hgnc-only``, #114) only the ``HGNC:`` rows are
    kept: the ``NCBIGene:`` and ``UniProtKB:`` rows in promapping.txt come from
    every species, and the human UniProt entries already come through the
    gene -> reviewed UniProt step of ``--xref-tiers``. The ``exact`` UniProtKB
    rows stay: they map a species-specific term to its own accession
    (``PR:Q12809`` -> ``UniProtKB:Q12809``), and for those terms there is no
    HGNC row.

    Parameters
    ----------
    promapping_url:
        URL to download promapping.txt (e.g.
        ``https://proconsortium.org/download/current/promapping.txt``).
    data_dir:
        Directory to save the downloaded file.
    prolist:
        List of protein ontology keys (e.g. ``['pr:000001', ...]``) used to
        filter which mappings are retained.
    max_retries:
        Number of download attempts before degrading to a local copy. The
        proconsortium.org host is an unreliable external dependency; a single
        transient failure (e.g. ``Errno 111 Connection refused``) must not
        abort the whole conversion.
    fallback_paths:
        Ordered list of local copies to fall back to when every download
        attempt fails. Defaults to the bundled ``data/promapping.txt`` shipped
        in the repository. The output-dir copy (a cached prior download) is
        always tried first. Only when no usable local copy exists does the run
        hard-fail.
    timeout:
        Seconds a single read may wait before the attempt counts as failed.
    hgnc_only:
        Keep only the PR -> HGNC rows and the ``exact`` PR -> UniProtKB rows;
        drop PR -> NCBIGene and the ``is_a`` PR -> UniProtKB rows.

    Returns
    -------
    dict
        Keys:

        - ``prodict``: ``{pr_key: [identifier_list]}``
        - ``pro_hgnclist``: ``['hgnc:XXXX', ...]`` (protein ontology HGNC refs)
        - ``pro_uniprotlist``: ``['uniprot:XXXX', ...]``
        - ``pro_ncbigenelist``: ``['ncbigene:XXXX', ...]``
        - ``modification_time``: ``str`` (file modification time)

    Note
    ----
    The ``pro_hgnclist`` returned here contains HGNC references derived from
    the Protein Ontology mapping file.  These are *distinct* from the HGNC
    gene list used by the gene-mapping stage (built from HGNC download data).
    """
    data_dir = Path(data_dir)
    pro_filename = "promapping.txt"
    filepath = str(data_dir / pro_filename)

    if fallback_paths is None:
        # Bundled copy committed in the repository (resolved from the cwd, which
        # is the repo root in every workflow). Used as the last-known-good
        # source when the live download is unreachable.
        fallback_paths = [Path("data") / pro_filename]

    # Download (retry, then degrade to a local copy) ----------------------------
    downloaded = False
    last_exc: Exception | None = None
    for attempt in range(1, max(1, max_retries) + 1):
        try:
            logger.info(
                "Downloading protein mapping file from %s (attempt %d/%d)",
                promapping_url,
                attempt,
                max(1, max_retries),
            )
            fetch_to_file(promapping_url, filepath, timeout)
            logger.info("Successfully downloaded %s", pro_filename)
            downloaded = True
            break
        except Exception as exc:  # noqa: BLE001 -- network errors are heterogeneous
            last_exc = exc
            logger.warning(
                "Protein mapping download attempt %d/%d failed: %s",
                attempt,
                max(1, max_retries),
                exc,
            )
            if attempt < max(1, max_retries):
                time.sleep(2 * attempt)

    if not downloaded:
        # Degrade to an existing local copy: the output-dir cache first (a
        # prior good download), then any explicit fallback (the bundled repo
        # file). Hard-fail only when no usable copy exists anywhere.
        candidates = [Path(filepath)] + [Path(p) for p in fallback_paths]
        fallback = next(
            (p for p in candidates if p.is_file() and p.stat().st_size > 0),
            None,
        )
        if fallback is None:
            logger.error(
                "Failed to download protein mapping file and no local fallback "
                "available: %s",
                last_exc,
            )
            raise SystemExit(1) from last_exc
        logger.error(
            "Protein mapping download failed (%s); degrading to local copy %s",
            last_exc,
            fallback,
        )
        filepath = str(fallback)

    # File modification time ----------------------------------------------------
    try:
        file_stats = os.stat(filepath)
        modification_time = datetime.datetime.fromtimestamp(
            file_stats[stat.ST_MTIME]).isoformat(timespec="seconds")
        logger.info("Protein mapping file last modified: %s", modification_time)
    except OSError as exc:
        logger.error("Could not get file stats for %s: %s", pro_filename, exc)
        modification_time = "Unknown"

    # Parse ---------------------------------------------------------------------
    prodict: dict[str, list[str]] = {}
    match_type: dict[str, dict[str, str]] = {}
    hgnclist: list[str] = []
    uniprotlist: list[str] = []
    ncbigenelist: list[str] = []
    skipped_modified = 0
    skipped_non_hgnc = 0

    try:
        with open(filepath, "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                key = "pr:" + parts[0][3:]
                if key not in prolist:
                    continue
                col = parts[1]
                kind = parts[2].strip() if len(parts) > 2 else ""
                if skip_modified_forms and "," in col:
                    skipped_modified += 1
                    continue
                if (hgnc_only and "HGNC:" not in col
                        and not ("UniProtKB:" in col and kind == "exact")):
                    if "NCBIGene:" in col or "UniProtKB:" in col:
                        skipped_non_hgnc += 1
                    continue
                if key not in prodict:
                    prodict[key] = []

                ident = None
                if "HGNC:" in col:
                    ident = "hgnc:" + col[5:]
                    prodict[key].append(ident)
                    hgnclist.append(ident)
                if "NCBIGene:" in col:
                    ident = "ncbigene:" + col[9:]
                    prodict[key].append(ident)
                    ncbigenelist.append(ident)
                if "UniProtKB:" in col:
                    ident = "uniprot:" + col.split(",")[0][10:]
                    prodict[key].append(ident)
                    uniprotlist.append(ident)
                if ident is not None and kind:
                    # A pair listed both as exact and as is_a keeps exact.
                    if match_type.setdefault(key, {}).get(ident) != "exact":
                        match_type[key][ident] = kind

                if not prodict[key]:
                    del prodict[key]
    except IOError as exc:
        logger.error("Failed to open promapping file %s: %s", filepath, exc)
        raise SystemExit(1) from exc

    logger.info(
        "Protein mapping completed: added %d identifiers for %d Protein Ontology terms",
        len(hgnclist) + len(ncbigenelist) + len(uniprotlist),
        len(prodict),
    )
    if skipped_modified:
        logger.info("Skipped %d promapping rows for modified protein forms", skipped_modified)
    if skipped_non_hgnc:
        logger.info("Skipped %d is_a PR -> NCBIGene/UniProtKB promapping rows (--pro-hgnc-only)",
                    skipped_non_hgnc)

    return {
        "prodict": prodict,
        "pro_match_type": match_type,
        "pro_hgnclist": hgnclist,
        "pro_uniprotlist": uniprotlist,
        "pro_ncbigenelist": ncbigenelist,
        "modification_time": modification_time,
    }
