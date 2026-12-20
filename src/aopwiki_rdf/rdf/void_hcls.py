"""HCLS dataset description levels and run provenance for the VoID (#122, #123).

Adds to ``AOPWikiRDF-Void.ttl`` the three levels of the W3C HCLS community
profile (https://www.w3.org/TR/hcls-dataset/) plus a PROV-O run activity::

    :AOPWikiRDF                 summary level (the existing node, stable IRI)
      pav:hasCurrentVersion
    :AOPWikiRDF-2026.12.14      version level
      dcat:distribution
    :AOPWikiRDF.ttl, ...        distribution level (the existing subset nodes)

    :AOPWikiRDF-2026.12.14-run  prov:Activity: times, inputs, commit

Two deliberate departures from a by-the-book layout, both for consumers:

* ``:AOPWikiRDF`` keeps its ``pav:version``, ``void:subset``, partitions and so
  on, which HCLS forbids at summary level. Every known consumer names that IRI.
* ``void:triples`` stays on the three subset nodes only, and the version node is
  not a ``void:Dataset``: YummyData sums ``void:triples`` over every
  ``void:Dataset`` and would otherwise count the data twice.

Everything written here is either a constant that is recorded elsewhere in this
repository (the constants name their source, and tests/unit/test_void_hcls.py
compares them with it) or known to the pipeline at run time. A value that is not
known is left out.
"""

import datetime
import logging
import os
import re

from rdflib import Literal

logger = logging.getLogger(__name__)

BASE = "https://aopwiki.rdf.bigcat-bioinformatics.org/"

VOID_HCLS_PREFIXES = (
    "\n@prefix dctypes: <http://purl.org/dc/dcmitype/> .\n"
    "@prefix prov: <http://www.w3.org/ns/prov#> .\n"
    "@prefix vcard: <http://www.w3.org/2006/vcard/ns#> ."
)

# README.md "Licensing"; the URL is the one in data/LICENSE-DATA.
LICENSE = "https://creativecommons.org/licenses/by-sa/4.0/"
# CITATION.cff identifiers: concept DOI, all versions.
DATASET_DOI = "https://doi.org/10.5281/zenodo.13353286"
# CITATION.cff preferred-citation.
PAPER = "https://doi.org/10.1089/aivt.2021.0010"
# CITATION.cff repository-code / title / keywords.
REPOSITORY = "https://github.com/marvinm2/AOPWikiRDF"
SOFTWARE_TITLE = "AOP-Wiki XML to RDF conversion"
KEYWORDS = (
    "adverse outcome pathway", "AOP-Wiki", "RDF", "semantic web", "SPARQL",
    "toxicology", "FAIR",
)
# README.md "Maintainers": questions go to the issue tracker. No e-mail address
# is published for the dataset, so none is given.
ISSUES = REPOSITORY + "/issues"
# The creators of the dataset deposit (.github/workflows/upload-to-zenodo.yml).
CREATORS = (
    ("0000-0003-2230-0840", "Marvin Martens"),
    ("0000-0001-7542-0286", "Egon Willighagen"),
    ("0000-0002-5301-3142", "Chris Evelo"),
)
# Title of the deposit in the same workflow, and its language ("eng").
ALTERNATIVE_TITLE = "Adverse Outcome Pathway Wiki RDF"
LANGUAGE = "http://lexvo.org/id/iso639-3/eng"

TITLE = "AOP-Wiki RDF"
DESCRIPTION = (
    "Adverse Outcome Pathways, Key Events, Key Event Relationships, stressors and "
    "chemicals from the AOP-Wiki, converted to RDF from its XML export and extended "
    "with gene mappings and chemical and protein cross-references."
)
TURTLE_MEDIA_TYPE = "https://www.iana.org/assignments/media-types/text/turtle"
TURTLE_FORMAT = "http://www.w3.org/ns/formats/Turtle"

PROMAPPING_IRI = "https://proconsortium.org/download/current/promapping.txt"

DISTRIBUTIONS = (
    ("AOPWikiRDF.ttl", "main file",
     "AOPs, Key Events, Key Event Relationships, stressors and chemicals, in Turtle."),
    ("AOPWikiRDF-Enriched.ttl", "cross-references",
     "Chemical and protein cross-references to external databases, in Turtle."),
    ("AOPWikiRDF-Genes.ttl", "gene mappings",
     "Genes mentioned in Key Events and Key Event Relationships, with their "
     "identifiers in external databases, in Turtle."),
)

# The BridgeDb databases the pipeline draws on: genes/proteins and chemicals.
_BRIDGEDB_DATATYPES = ("GeneProduct", "Metabolite")


# ---------------------------------------------------------------------------
# Collecting what the run knows
# ---------------------------------------------------------------------------


def parse_bridgedb_databases(lines):
    """Split a BridgeDb ``/properties`` response into one dict per database.

    The response is a flat ``key<TAB>value`` list in which every database starts
    at its DATASOURCENAME; keys are optional, so they cannot be matched up by
    position. Lines in any other shape (an HTML error page) are ignored.
    """
    databases = []
    for line in lines or ():
        parts = line.rstrip("\r").split("\t")
        if len(parts) != 2:
            continue
        key, value = parts[0].strip(), parts[1].strip()
        if key == "DATASOURCENAME":
            databases.append({})
        if databases and value:
            databases[-1].setdefault(key, value)
    return databases


def actions_run_url(environ=None):
    """URL of the GitHub Actions run this process is part of, or None."""
    env = os.environ if environ is None else environ
    url = "{}/{}/actions/runs/{}".format(
        env.get("GITHUB_SERVER_URL", ""), env.get("GITHUB_REPOSITORY", ""),
        env.get("GITHUB_RUN_ID", ""))
    ok = re.fullmatch(r"https://[\w.-]+/[\w.-]+/[\w.-]+/actions/runs/\d+", url)
    return url if ok else None


def release_description(config, context, metadata, bridgedb_lines=()):
    """Collect what the HCLS levels and the run activity state, or None.

    None when ``config.void_hcls`` is off, and when the dataset version cannot be
    derived from the XML file name: HCLS requires a version at version level, and
    a run that does not know it (the multi-version endpoint's builder, which also
    renames the files) would describe distributions that do not exist.
    """
    if not getattr(config, "void_hcls", False):
        return None
    version = metadata.get("dataset_version")
    if not version:
        logger.warning("No dataset version: VoID written without the HCLS levels")
        return None

    counts = metadata.get("triple_counts", {})
    sizes = {}
    for name, _, _ in DISTRIBUTIONS:
        path = os.path.join(context["filepath"], name)
        if os.path.exists(path):
            sizes[name] = os.path.getsize(path)

    return {
        "version": version,
        "xml_name": metadata["aopwikixmlfilename"],
        # Set only when this run downloaded the export, not for a local file.
        "xml_url": context.get("xml_retrieved_from"),
        "started_at": context.get("run_started_at"),
        "ended_at": datetime.datetime.now(datetime.timezone.utc),
        "date": metadata["date"],
        "commit_url": metadata.get("source_commit_url"),
        "actions_url": actions_run_url(),
        "hgnc_url": config.hgnc_download_url,
        "bridgedb_url": config.bridgedb_url,
        "bridgedb_databases": parse_bridgedb_databases(bridgedb_lines),
        "bern2": bool(config.enable_bern2),
        "sparql_endpoint": config.sparql_endpoint,
        "data_dump_base": config.data_dump_base,
        "publisher": None,  # filled in by the writer, which owns the constant
        "sizes": sizes,
        "triple_counts": counts,
    }


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def _en(text):
    return Literal(text, lang="en").n3()


def _text(text):
    return Literal(str(text)).n3()


def _datetime(value):
    """xsd:dateTime in UTC, to the second."""
    stamp = value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f'"{stamp}"^^xsd:dateTime'


def _slug(*parts):
    return re.sub(r"[^A-Za-z0-9]+", "-", " ".join(p for p in parts if p)).strip("-").lower()


def _block(g, subject, pairs):
    """Write one subject block; pairs whose object is None are skipped."""
    pairs = [(p, o) for p, o in pairs if o is not None]
    g.write(f"\n{subject}\t" + " ;\n\t".join(f"{p}\t{o}" for p, o in pairs) + " .\n")


def _version_node(release):
    return f":AOPWikiRDF-{release['version']}"


def _bridgedb_nodes(release):
    """(node, database) for each gene or chemical mapping database BridgeDb reported."""
    nodes = {}
    for db in release["bridgedb_databases"]:
        if db.get("DATATYPE") in _BRIDGEDB_DATATYPES:
            node = ":bridgedb-" + _slug(
                db["DATASOURCENAME"], db.get("SERIES"), db.get("DATASOURCEVERSION"))
            nodes.setdefault(node, db)
    return sorted(nodes.items())


def write_release_description(g, release):
    """Append the HCLS levels, the data service and the run activity to the VoID.

    ``g`` is the open VoID file, whose header must carry VOID_HCLS_PREFIXES. The
    summary and distribution levels are second blocks on subjects that
    ``write_void_rdf`` has already described.
    """
    version = release["version"]
    version_node = _version_node(release)
    run_node = version_node + "-run"
    xml_node = f"<{BASE}{release['xml_name']}>"
    bridgedb_node = f"<{release['bridgedb_url']}>"
    commit = f"<{release['commit_url']}>" if release["commit_url"] else None
    created = _datetime(release["ended_at"])
    issued = f'"{release["date"]}"^^xsd:date'
    creators = ", ".join(f"<https://orcid.org/{orcid}>" for orcid, _ in CREATORS)
    publisher = f"<{release['publisher']}>"
    inputs = [xml_node, ":HGNCgenes.txt", f"<{PROMAPPING_IRI}>", bridgedb_node]
    endpoint = f"<{release['sparql_endpoint']}>"

    # --- Summary level ---
    _block(g, ":AOPWikiRDF", [
        ("a", "dctypes:Dataset"),
        ("dcterms:title", _en(TITLE)),
        ("dcterms:alternative", _en(ALTERNATIVE_TITLE)),
        ("dcterms:description", _en(DESCRIPTION)),
        ("dcterms:identifier", f'"{DATASET_DOI}"^^xsd:anyURI'),
        ("dcterms:references", f"<{PAPER}>"),
        ("dcterms:accrualPeriodicity", "freq:weekly"),
        ("dcterms:modified", created),
        ("dcat:keyword", ", ".join(_text(k) for k in KEYWORDS)),
        ("dcat:contactPoint", f"<{ISSUES}>"),
        ("foaf:page", f"<{REPOSITORY}>"),
        ("pav:hasCurrentVersion", version_node),
    ])

    # --- Version level ---
    _block(g, version_node, [
        ("a", "dctypes:Dataset, dcat:Dataset"),
        ("dcterms:title", _en(f"{TITLE}, release {version}")),
        ("dcterms:description", _en(
            f"{DESCRIPTION} This release was made from {release['xml_name']}.")),
        ("dcterms:isVersionOf", ":AOPWikiRDF"),
        ("pav:version", _text(version)),
        ("dcterms:created", created),
        ("dcterms:issued", issued),
        ("dcterms:creator", creators),
        ("dcterms:publisher", publisher),
        ("dcterms:license", f"<{LICENSE}>"),
        ("dcterms:language", f"<{LANGUAGE}>"),
        ("dcat:landingPage", f"<{REPOSITORY}>"),
        ("dcat:contactPoint", f"<{ISSUES}>"),
        ("dcat:distribution", ", ".join(f":{name}" for name, _, _ in DISTRIBUTIONS)),
        ("pav:createdWith", commit),
        ("prov:wasGeneratedBy", run_node),
        ("prov:wasDerivedFrom", ", ".join(inputs)),
    ])

    # --- Distribution level (void:triples and the licence are already there) ---
    for name, label, description in DISTRIBUTIONS:
        url = f"<{release['data_dump_base']}/{name}>"
        size = release["sizes"].get(name)
        _block(g, f":{name}", [
            ("a", "dcat:Distribution, dctypes:Dataset"),
            ("dcterms:title", _en(f"{TITLE}, {label}")),
            ("dcterms:description", _en(description)),
            ("dcterms:created", created),
            ("dcterms:issued", issued),
            ("dcterms:creator", creators),
            ("dcterms:publisher", publisher),
            ("dcterms:language", f"<{LANGUAGE}>"),
            ("dcterms:format", f"<{TURTLE_FORMAT}>"),
            ("dcterms:source", xml_node),
            ("pav:version", _text(version)),
            ("dcat:mediaType", f"<{TURTLE_MEDIA_TYPE}>"),
            ("dcat:downloadURL", url),
            ("void:dataDump", url),
            ("dcat:byteSize", f'"{size}"^^xsd:nonNegativeInteger' if size is not None else None),
            ("dcat:accessService", endpoint),
            ("prov:wasGeneratedBy", run_node),
        ])

    # --- The SPARQL endpoint ---
    _block(g, endpoint, [
        ("a", "dcat:DataService"),
        ("dcterms:title", _en("AOP-Wiki SPARQL Endpoint")),
        ("dcterms:conformsTo", "<https://www.w3.org/TR/sparql11-protocol/>"),
        ("dcat:endpointURL", endpoint),
        ("dcat:endpointDescription", f"<{release['data_dump_base']}/ServiceDescription.ttl>"),
        ("dcat:servesDataset", ":AOPWikiRDF"),
    ])

    # --- People and contact ---
    for orcid, name in CREATORS:
        _block(g, f"<https://orcid.org/{orcid}>", [("a", "foaf:Person"), ("foaf:name", _text(name))])
    _block(g, f"<{ISSUES}>", [
        ("a", "vcard:Kind"),
        ("vcard:fn", _text("AOPWikiRDF issue tracker")),
        ("vcard:hasURL", f"<{ISSUES}>"),
    ])

    _write_run(g, release, run_node, inputs, commit)
    _write_inputs(g, release, xml_node, bridgedb_node)


def _write_run(g, release, run_node, inputs, commit):
    """The prov:Activity of this run, and the commit as its software agent."""
    started = release["started_at"]
    _block(g, run_node, [
        ("a", "prov:Activity"),
        ("dcterms:title", _en(f"Conversion run for {TITLE} release {release['version']}")),
        ("prov:startedAtTime", _datetime(started) if started else None),
        # The three data files are complete; only this VoID is still being written.
        ("prov:endedAtTime", _datetime(release["ended_at"])),
        ("prov:used", ", ".join(inputs)),
        ("prov:wasAssociatedWith", commit),
        # Declared in the header of AOPWikiRDF-Genes.ttl, only when BERN2 is on.
        ("prov:wasInformedBy", ":BERN2NERMapping, :RegexGeneMapping" if release["bern2"] else None),
        ("rdfs:seeAlso", f"<{release['actions_url']}>" if release["actions_url"] else None),
    ])
    if commit:
        _block(g, commit, [
            ("a", "prov:SoftwareAgent"),
            ("dcterms:title", _en(SOFTWARE_TITLE)),
            ("dcterms:isPartOf", f"<{REPOSITORY}>"),
        ])


def _write_inputs(g, release, xml_node, bridgedb_node):
    """The inputs named by prov:used, with the version each one is known by.

    HGNC and promapping publish no release number in the files; their date is the
    pav:importedOn that the linkset blocks already carry. A pav:importedOn earlier
    than the run's prov:startedAtTime means the download failed and the run used
    the cached copy.
    """
    xml_url = release["xml_url"]
    _block(g, xml_node, [
        ("a", "prov:Entity"),
        ("dcterms:title", _en(f"AOP-Wiki XML export {release['xml_name']}")),
        ("pav:version", _text(release["version"])),
        ("pav:retrievedFrom", f"<{xml_url}>" if xml_url else None),
    ])
    _block(g, ":HGNCgenes.txt", [
        ("a", "prov:Entity"),
        ("dcterms:title", _en("HGNC approved genes")),
        ("pav:retrievedFrom", f"<{release['hgnc_url']}>"),
    ])
    _block(g, f"<{PROMAPPING_IRI}>", [
        ("a", "prov:Entity"),
        ("dcterms:title", _en("Protein Ontology mapping file")),
    ])
    databases = _bridgedb_nodes(release)
    _block(g, bridgedb_node, [
        ("a", "prov:Entity"),
        ("dcterms:title", _en("BridgeDb identifier mapping service, human")),
        ("dcterms:hasPart", ", ".join(node for node, _ in databases) or None),
    ])
    for node, db in databases:
        build = db.get("BUILDDATE", "")
        date = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", build)
        _block(g, node, [
            ("a", "prov:Entity"),
            ("dcterms:title", _text(", ".join(
                x for x in ("BridgeDb " + db["DATASOURCENAME"], db.get("SERIES")) if x))),
            ("pav:version", _text(db["DATASOURCEVERSION"]) if db.get("DATASOURCEVERSION") else None),
            ("dcterms:created", f'"{"-".join(date.groups())}"^^xsd:date' if date else None),
        ])
