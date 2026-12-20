"""Which AOPO version the registry was built from, for the VoID (#178).

``scripts/build_aopo_registry.py`` records the ontology it read in the header of
``vocab/aopo-terms.tsv`` (``# key: value`` lines). This module reads that header and
appends a few triples about it to ``AOPWikiRDF-Void.ttl``, behind
``--aopo-void-provenance``.

Kept apart from ``writer.write_void_rdf`` on purpose: the triples are appended
after the VoID is written and use full IRIs, so they need neither the VoID's prefix
block nor any change to how the rest of the VoID is laid out.
"""

from __future__ import annotations

import logging
import pathlib

from aopwiki_rdf.rdf.aopo import REGISTRY_PATH

logger = logging.getLogger(__name__)

DATASET = "https://aopwiki.rdf.bigcat-bioinformatics.org/AOPWikiRDF"
PAV = "http://purl.org/pav/"
DCTERMS = "http://purl.org/dc/terms/"
OWL = "http://www.w3.org/2002/07/owl#"


def registry_provenance(path: pathlib.Path | str = REGISTRY_PATH) -> dict[str, str]:
    """The ``# key: value`` header lines of the registry, as a dict."""
    header = {}
    with pathlib.Path(path).open(encoding="utf-8") as fh:
        for line in fh:
            if not line.startswith("#"):
                break
            key, sep, value = line[1:].strip().partition(": ")
            if sep:
                header[key.strip()] = value.strip()
    return header


def _literal(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def aopo_void_turtle(header: dict[str, str], dataset: str = DATASET) -> str:
    """Turtle (full IRIs) saying which AOPO version the dataset's terms come from.

    Empty when the header names no version IRI, so a registry without the
    provenance lines adds nothing rather than a half statement.
    """
    version = header.get("ontology_version_iri")
    if not version:
        return ""
    lines = ["", "# AOP Ontology version the AOPO terms come from (vocab/aopo-terms.tsv)",
             f"<{dataset}>\t<{PAV}importedFrom>\t<{version}> ."]
    ontology = header.get("ontology_iri")
    if ontology:
        lines.append(f"<{ontology}>\t<{DCTERMS}hasVersion>\t<{version}> .")
    details = []
    if header.get("ontology_version_info"):
        details.append(f"<{OWL}versionInfo>\t{_literal(header['ontology_version_info'])}")
    if header.get("ontology_source"):
        details.append(f"<{PAV}retrievedFrom>\t<{header['ontology_source']}>")
    if details:
        lines.append(f"<{version}>\t" + " ;\n\t".join(details) + " .")
    return "\n".join(lines) + "\n"


def append_aopo_provenance(void_path: pathlib.Path | str,
                           registry_path: pathlib.Path | str = REGISTRY_PATH) -> int:
    """Append the AOPO version triples to a written VoID file; returns lines added."""
    text = aopo_void_turtle(registry_provenance(registry_path))
    if not text:
        logger.warning("AOPO registry header names no ontology version; VoID unchanged")
        return 0
    with open(void_path, "a", encoding="utf-8") as fh:
        fh.write(text)
    logger.info("VoID: recorded AOPO %s", registry_provenance(registry_path).get(
        "ontology_version_iri"))
    return text.count(" .\n")
