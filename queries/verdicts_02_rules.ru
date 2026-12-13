# Verdicts step 2: the outcome of each verdict (needs step 1), applied in order; each rule only touches verdicts
# without an outcome yet. GOA rows and assertions are both localization statements with locx:polarity (GOA NOT =
# locx:Absent). Too-generic GO terms are stated in the locx ontology (graph ontology). The GOA rows the outcome rests
# on get locx:goaMatch. A GOA NOT row counts against a present assertion only when its relation (RO) is a location
# relation (locx:locationRelation in the ontology: located in, part of); "NOT is active in" or "NOT colocalizes with"
# does not say the protein is absent (queries/verdicts_03_disagreement.ru tags those as a qualifier mismatch).
#
#                 present assertion                          absent assertion
# Error           no valid claim (sanity check)              same
# Uninformative   T is too generic                           same
# Controversial   GOA has rows on both sides: one as for     same
#                 Consistent and one as for Conflicting
# Conflicting     absent GOA row on T or broader whose       present GOA row on T or narrower
#                 relation is a location relation
# Consistent      present GOA row on T or narrower           absent GOA row on T or broader
# Refinement      present GOA rows only on broader terms     -
#                 that are not too generic
# Novel           anything else                              anything else
#
# An assertion is context-dependent when its claims state a condition (locx:contextDependent, set by the RDF build;
# cancer cells count as a condition). For those, three outcomes take a context-specific form: Refinement ->
# ContextSpecificRefinement, Novel -> ContextSpecificNovel, Conflicting -> ContextSpecificConflict. A conflict is
# therefore always about a context-free assertion (axiom on locx:ConflictingVerdict in the ontology).

PREFIX rdf:      <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX locx: <http://example.org/locx/>
PREFIX obo:  <http://purl.obolibrary.org/obo/>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dcterms: <http://purl.org/dc/terms/>
PREFIX prov: <http://www.w3.org/ns/prov#>

# Error
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome locx:Error } }
WHERE {
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a . }
  FILTER NOT EXISTS { GRAPH <%RUN_GRAPH%> { ?c locx:asserts ?a ; locx:valid true . } }
} ;

# Uninformative
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome locx:Uninformative } }
WHERE {
  GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:location/rdf:type ?t . }
  GRAPH <urn:locx:graph:ontology>   { ?t locx:tooGeneric true . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?any } }
} ;

# Controversial: GOA has rows on both sides along the lineage, one that would make the assertion consistent and one
# that would make it conflicting (the curated literature disagrees); the rows of both sides become goaMatch.
# Any context kind.
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome locx:Controversial ; locx:goaMatch ?g } }
WHERE {
  {
    GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a . }
    GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Present . }
    FILTER EXISTS { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower ?ga . }
                    GRAPH <urn:locx:graph:goa-human> { ?ga locx:polarity locx:Present . } }
    FILTER EXISTS { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaBroader ?go . }
                    GRAPH <urn:locx:graph:goa-human> { ?go locx:polarity locx:Absent ; locx:relation ?ro . }
                    GRAPH <urn:locx:graph:ontology>  { ?ro locx:locationRelation true . } }
    { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower ?g . }
      GRAPH <urn:locx:graph:goa-human> { ?g locx:polarity locx:Present . } }
    UNION
    { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaBroader ?g . }
      GRAPH <urn:locx:graph:goa-human> { ?g locx:polarity locx:Absent ; locx:relation ?rel . }
      GRAPH <urn:locx:graph:ontology>  { ?rel locx:locationRelation true . } }
  } UNION {
    GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a . }
    GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Absent . }
    FILTER EXISTS { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaBroader ?ga . }
                    GRAPH <urn:locx:graph:goa-human> { ?ga locx:polarity locx:Absent . } }
    FILTER EXISTS { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower ?go . }
                    GRAPH <urn:locx:graph:goa-human> { ?go locx:polarity locx:Present . } }
    { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaBroader ?g . }
      GRAPH <urn:locx:graph:goa-human> { ?g locx:polarity locx:Absent . } }
    UNION
    { GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower ?g . }
      GRAPH <urn:locx:graph:goa-human> { ?g locx:polarity locx:Present . } }
  }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?any } }
} ;

# Conflicting (context-free) or context-specific conflict
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?o ; locx:goaMatch ?g } }
WHERE {
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:contextDependent ?cd . }
  BIND (IF(?cd, locx:ContextSpecificConflict, locx:Conflicting) AS ?o)
  {
    GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Present . }
    GRAPH <urn:locx:graph:verdicts>   { ?v locx:goaSame|locx:goaBroader ?g . }
    GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Absent ; locx:relation ?rel . }
    GRAPH <urn:locx:graph:ontology>   { ?rel locx:locationRelation true . }
  } UNION {
    GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Absent . }
    GRAPH <urn:locx:graph:verdicts>   { ?v locx:goaSame|locx:goaNarrower ?g . }
    GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Present . }
  }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?any } }
} ;

# Consistent
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome locx:Consistent ; locx:goaMatch ?g } }
WHERE {
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a . }
  {
    GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Present . }
    GRAPH <urn:locx:graph:verdicts>   { ?v locx:goaSame|locx:goaNarrower ?g . }
    GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Present . }
  } UNION {
    GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Absent . }
    GRAPH <urn:locx:graph:verdicts>   { ?v locx:goaSame|locx:goaBroader ?g . }
    GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Absent . }
  }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?any } }
} ;

# Refinement (present only): present GOA rows only on broader terms that are not too generic; context-specific
# refinement for a context-dependent assertion
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?o ; locx:goaMatch ?g } }
WHERE {
  GRAPH <urn:locx:graph:assertions> { ?a locx:contextDependent ?cd . }
  BIND (IF(?cd, locx:ContextSpecificRefinement, locx:Refinement) AS ?o)
  GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a ; locx:goaBroader ?g . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Present . }
  GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Present ; locx:location/rdf:type ?u . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:ontology> { ?u locx:tooGeneric true . } }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?any } }
} ;

# Novel, or context-specific novel for a context-dependent assertion
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?o } }
WHERE {
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:contextDependent ?cd . }
  BIND (IF(?cd, locx:ContextSpecificNovel, locx:Novel) AS ?o)
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:outcome ?any } }
} ;

# Strongest evidence: the GO evidence category (locx:EvidenceCategory in the ontology) of the strongest GOA row behind the outcome.
# A row is in a category when its ECO term lies under an ECO class in the definition of the category's class of GOA rows
# (locx:evidenceClass, e.g. locx:ExperimentalEcoAnnotation = evidence some ECO_0000006; rdfs:subClassOf* in graph eco),
# unless a more specific category's class also holds it (high-throughput is under experimental in ECO but its own
# category in the GO guide); locx:evidenceRank orders the categories (1 = strongest).
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:strongestEvidence ?category } }
WHERE {
  { SELECT ?v (MIN(?rank) AS ?best) WHERE {
      GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaMatch ?g . }
      GRAPH <urn:locx:graph:goa-human> { ?g locx:evidence/rdf:type ?ev . }
      GRAPH <urn:locx:graph:ontology>  { ?c locx:evidenceClass ?cls ; locx:evidenceRank ?rank .
                                         ?cls owl:equivalentClass/owl:intersectionOf/rdf:rest*/rdf:first ?r .
                                         ?r owl:onProperty locx:evidence ; owl:someValuesFrom ?d .
                                         OPTIONAL { ?d owl:unionOf/rdf:rest*/rdf:first ?m } BIND (COALESCE(?m, ?d) AS ?root) }
      GRAPH <urn:locx:graph:eco>       { ?ev rdfs:subClassOf* ?root . }
      FILTER NOT EXISTS {
        GRAPH <urn:locx:graph:ontology> { ?c2 locx:evidenceClass ?cls2 . ?cls2 rdfs:subClassOf+ ?cls .
                                          ?cls2 owl:equivalentClass/owl:intersectionOf/rdf:rest*/rdf:first ?r2 .
                                          ?r2 owl:onProperty locx:evidence ; owl:someValuesFrom ?d2 .
                                          OPTIONAL { ?d2 owl:unionOf/rdf:rest*/rdf:first ?m2 } BIND (COALESCE(?m2, ?d2) AS ?root2) }
        GRAPH <urn:locx:graph:eco>      { ?ev rdfs:subClassOf* ?root2 . }
      }
    } GROUP BY ?v }
  GRAPH <urn:locx:graph:ontology> { ?category locx:evidenceRank ?best . }
} ;

# Curated from the same paper: a GOA row linked to the assertion cites one of the papers its claims come from
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:curatedFromSamePaper true } }
WHERE {
  GRAPH <urn:locx:graph:verdicts>  { ?v locx:about ?a ; locx:goaSame|locx:goaNarrower|locx:goaBroader ?g . }
  GRAPH <urn:locx:graph:goa-human> { ?g dcterms:source ?paper . }
  GRAPH <%RUN_GRAPH%>              { ?c locx:asserts ?a ; prov:wasDerivedFrom ?paper . }
} ;

INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:curatedFromSamePaper false } }
WHERE {
  GRAPH <urn:locx:graph:verdicts> { ?v a locx:Verdict . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:curatedFromSamePaper true } }
}
