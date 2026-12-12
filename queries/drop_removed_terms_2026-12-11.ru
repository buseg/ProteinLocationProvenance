# One-off cleanup (2026-12-11): remove the triples of properties taken out of the ontology, so the graphs match it
# without rebuilding them (the builders no longer write them).
#   locx:contextDependent (support)   the defined class locx:ContextDependentAssertion says the same, via the reasoner
#   locx:contextKind (run)            the extraction slot of a free-text context; its category replaces it
#   locx:duplicateCount, locx:repairRound (run), locx:servedName (run)   not read by anything
PREFIX locx: <http://example.org/locx/>
DELETE WHERE { GRAPH <urn:locx:graph:support> { ?s locx:contextDependent ?o } } ;
DELETE WHERE { GRAPH <%RUN_GRAPH%> { ?s locx:contextKind ?o } } ;
DELETE WHERE { GRAPH <%RUN_GRAPH%> { ?s locx:duplicateCount ?o } } ;
DELETE WHERE { GRAPH <%RUN_GRAPH%> { ?s locx:repairRound ?o } } ;
DELETE WHERE { GRAPH <%RUN_GRAPH%> { ?s locx:servedName ?o } }
