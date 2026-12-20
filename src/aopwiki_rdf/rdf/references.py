"""Write the cited publications to the main Turtle file (``--reference-nodes``).

The block is appended after the file has been written and, with ``--vocabulary``,
rewritten. Links and publication nodes share no triples with the rest of the file,
so nothing above the block changes.
"""

import logging
from urllib.parse import quote

from aopwiki_rdf.parser.references import build_reference_index
from aopwiki_rdf.rdf.writer import _turtle_escape

logger = logging.getLogger(__name__)

DOI_BASE = 'https://doi.org/'
PUBMED_BASE = 'https://identifiers.org/pubmed/'

# Not in prefixes.csv: each row there becomes an unconditional sh:declare line.
PREFIX_LINES = (
    '\n\n@prefix bibo: <http://purl.org/ontology/bibo/> .\n'
    f'@prefix pubmed: <{PUBMED_BASE}> .\n\n'
)

# With --enable-iri-labels, like the other terms the file uses.
TERM_LABELS = (
    'bibo:Document\ta\towl:Class ;\n\trdfs:label\t"publication" .\n'
    'bibo:doi\trdfs:label\t"DOI" .\n'
    'bibo:pmid\trdfs:label\t"PubMed ID" .\n'
    'dcterms:references\trdfs:label\t"cites publication" .\n'
    'dcterms:bibliographicCitation\trdfs:label\t"citation text" .\n\n'
)


def doi_iri(doi):
    """``<https://doi.org/...>`` with the characters an IRI cannot hold encoded."""
    return '<' + DOI_BASE + quote(doi, safe="/:;().,-_~+*!$&'=@") + '>'


def publication_iri(publication):
    """The DOI when there is one, else the PubMed ID."""
    return doi_iri(publication.doi) if publication.doi else 'pubmed:' + publication.pmids[0]


def reference_block(index, labels=False):
    """The Turtle for all publications and the links to them."""
    publications = index.publications
    iris = {key: publication_iri(p) for key, p in publications.items()}
    parts = [PREFIX_LINES]
    if labels:
        parts.append(TERM_LABELS)
    for key in sorted(publications):
        p = publications[key]
        lines = [f'{iris[key]}\ta\tbibo:Document']
        if p.doi:
            lines.append(f'bibo:doi\t"{_turtle_escape(p.doi)}"')
        if p.pmids:
            lines.append('bibo:pmid\t' + ', '.join(f'"{pmid}"' for pmid in p.pmids))
        if p.doi and p.pmids:
            lines.append('skos:exactMatch\t' + ', '.join(f'pubmed:{pmid}' for pmid in p.pmids))
        if labels:
            lines.append('rdfs:label\t"' + (f'doi:{_turtle_escape(p.doi)}' if p.doi else f'pmid:{p.pmids[0]}') + '"')
        if p.citation:
            lines.append(f'dcterms:bibliographicCitation\t"{_turtle_escape(p.citation)}"')
        parts.append(' ;\n\t'.join(lines) + ' .\n\n')
    for record, keys in index.citing.items():
        parts.append(f'{record}\tdcterms:references\t' + ', '.join(sorted(iris[k] for k in keys)) + ' .\n\n')
    return ''.join(parts)


def append_reference_nodes(filepath, xml_root, aopxml, entities, labels=False):
    """Add the publications cited by the AOPs, KEs and KERs to ``filepath``."""
    index = build_reference_index(xml_root, aopxml, entities)
    with open(filepath, 'a', encoding='utf-8') as handle:
        handle.write(reference_block(index, labels))
    return index


def append_if_enabled(config, context, filepath, entities):
    """The pipeline hook: does nothing unless ``config.reference_nodes`` is set.

    Runs after the ``--vocabulary`` rewrite, which only concerns ``aopo:`` terms.
    """
    if not getattr(config, 'reference_nodes', False):
        return None
    index = append_reference_nodes(filepath, context['xml_root'], context['aopxml_ns'],
                                   entities, labels=getattr(config, 'enable_iri_labels', False))
    context['reference_stats'] = index.stats
    return index
