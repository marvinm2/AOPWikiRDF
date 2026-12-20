"""Classes for the InChIKey and CompTox cross-reference nodes (``--type-xref-nodes``, #133).

Every other chemical identifier node in the main file is an instance of the CHEMINF
identifier class whose IRI also links the chemical to it (``chebi:... a
cheminf:000407``). The InChIKey and CompTox nodes carried only ``dc:source`` and a
label, so ``chemical cheminf:000059 ?x`` ended in an untyped resource and tools that
derive shapes from typed resources (VoID partitions, rdfsolve) did not see the link.

Both classes were checked against CHEMINF and neither is obsolete:

* ``CHEMINF_000059`` "InChIKey", a subclass of "identifying descriptor";
* ``CHEMINF_000568`` "DSSTOX substance identifier", "Database identifier used by the
  USA EPA CompTox Dashboard", a subclass of "centrally registered identifier symbol".
  Every CompTox node in the dataset is a DTXSID, which is that identifier.

The ``purl.uniprot.org`` targets stay untyped on purpose: they are UniProt's own
resources, typed ``up:Protein`` in UniProt's data, and the ``identifiers.org`` node
this file owns already has a type.
"""

INCHIKEY_CLASS = "cheminf:000059"
COMPTOX_CLASS = "cheminf:000568"

# Both IRIs are predicates on the chemical as well, which the comment says: a reader
# of the class would otherwise not know (same wording as EXTERNAL_TERM_COMMENTS).
XREF_CLASS_COMMENTS = (
    (INCHIKEY_CLASS, "On a chemical: its InChIKey node (an identifiers.org IRI). "
                     "Also the class of those nodes."),
    (COMPTOX_CLASS, "On a chemical: its CompTox Dashboard substance node (an identifiers.org "
                    "IRI ending in a DTXSID). Also the class of those nodes."),
)


def xref_type_clause(enabled: bool, xref_class: str) -> str:
    """The ``a <class> ;`` clause that opens a cross-reference block, or ``''``."""
    return f"\ta\t{xref_class} ;\n" if enabled else ""
