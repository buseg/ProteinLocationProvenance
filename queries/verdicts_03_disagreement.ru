# Verdicts step 3: disagreement types (needs step 2 and the context categories in graph contexts).
#
# qualifier_mismatch  present assertion; GOA has a NOT row on T or a broader term whose relation is not a location
#                     relation (e.g. NOT is active in): not counted as a conflict by step 2, tagged here (any outcome)
# For conflicting and novel verdicts, from the valid claims backing the assertion and the categories of their
# free-text contexts (a context "counts" when its category is a locx:ConditionCategory in the ontology):
# unexplained         at least one claim has no context that counts
# perturbation_only   every claim has a context of category perturbation
# context_specific    every claim has a context that counts, not every claim a perturbation

PREFIX locx: <http://example.org/locx/>

# qualifier mismatch
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:QualifierMismatch } }
WHERE {
  GRAPH <urn:locx:graph:verdicts>   { ?v locx:about ?a ; locx:goaSame|locx:goaBroader ?g . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:polarity locx:Present . }
  GRAPH <urn:locx:graph:goa-human>  { ?g locx:polarity locx:Absent ; locx:relation ?rel . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:ontology> { ?rel locx:locationRelation true . } }
} ;

# unexplained: a valid claim without a context that counts
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:Unexplained } }
WHERE {
  VALUES ?o { locx:Conflicting locx:Novel }
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a ; locx:outcome ?o . }
  GRAPH <%RUN_GRAPH%>             { ?c locx:asserts ?a ; locx:valid true . }
  FILTER NOT EXISTS {
    GRAPH <%RUN_GRAPH%>             { ?c locx:hasContext ?x . }
    GRAPH <urn:locx:graph:contexts> { ?x locx:contextCategory ?cat . }
    GRAPH <urn:locx:graph:ontology> { ?cat a locx:ConditionCategory . }
  }
} ;

# perturbation only: not unexplained, and every valid claim has a perturbation context
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:PerturbationOnly } }
WHERE {
  VALUES ?o { locx:Conflicting locx:Novel }
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a ; locx:outcome ?o . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:Unexplained } }
  FILTER NOT EXISTS {
    GRAPH <%RUN_GRAPH%> { ?c locx:asserts ?a ; locx:valid true . }
    FILTER NOT EXISTS {
      GRAPH <%RUN_GRAPH%>             { ?c locx:hasContext ?x . }
      GRAPH <urn:locx:graph:contexts> { ?x locx:contextCategory locx:Perturbation . }
    }
  }
} ;

# context-specific: the remaining conflicting and novel verdicts
INSERT { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:ContextSpecific } }
WHERE {
  VALUES ?o { locx:Conflicting locx:Novel }
  GRAPH <urn:locx:graph:verdicts> { ?v locx:about ?a ; locx:outcome ?o . }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:Unexplained } }
  FILTER NOT EXISTS { GRAPH <urn:locx:graph:verdicts> { ?v locx:disagreementType locx:PerturbationOnly } }
}
