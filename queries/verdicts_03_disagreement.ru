# Verdicts step 3: disagreement types (needs step 2 and the context categories in graph contexts).
#
# qualifier_mismatch  present assertion; GOA has a NOT row on T or a broader term whose relation is not a location
#                     relation (e.g. NOT is active in): not counted as a conflict by step 2, tagged here (any outcome)
# perturbation_only   a context-specific conflict or context-specific novel verdict every valid claim of whose
#                     assertion has a context of category perturbation (knockdown, mutant, inhibitor ...): the
#                     location of an altered protein
# Whether a disagreement is explained by context is no longer a type: claims with a condition make their own
# assertions, and those get the context-specific outcomes (verdicts_02_rules.ru).

PREFIX locx: <http://example.org/locx/>

# qualifier mismatch
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:QualifierMismatch } }
WHERE {
  GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a ; locx:goaSame|locx:goaBroader ?g . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Present . }
  GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Absent ; locx:relation ?rel . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:ontology> { ?rel locx:locationRelation true . } }
} ;

# perturbation only: every valid claim of a context-dependent assertion has a perturbation context
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:PerturbationOnly } }
WHERE {
  VALUES ?o { locx:ContextSpecificConflict locx:ContextSpecificNovel }
  GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a ; locx:outcome ?o . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:contextDependent true . }
  FILTER NOT EXISTS {
    GRAPH <%RUN_GRAPH%> { ?c locx:asserts ?a ; locx:valid true . }
    FILTER NOT EXISTS {
      GRAPH <%RUN_GRAPH%>             { ?c locx:hasContext ?x . }
      GRAPH <urn:locx:graph:contexts> { ?x locx:contextCategory locx:Perturbation . }
    }
  }
}
