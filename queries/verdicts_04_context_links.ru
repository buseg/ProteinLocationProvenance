# Verdicts step 4: links from our grounded contexts (cell types, tissues) to GOA's contexts of the same statement.
# "Same statement": the grounded context belongs to a valid claim that makes assertion A, and the GOA context belongs
# to a GOA row linked to A's verdict (locx:goaSame, goaNarrower or goaBroader: same protein, same or related GO term)
# with the same polarity as A (a GOA NOT row only matches a negative assertion).
# Both sides are part_of parts (GOA writes 99% of its cell-type and tissue parts with part_of, BFO_0000050).
#   locx:goaContextSame     GOA's term = ours
#   locx:goaContextNarrower GOA's term lies below ours (more specific)
#   locx:goaContextBroader  GOA's term lies above ours
# "Below" walks the official CL and UBERON releases (graphs cl, uberon) by is_a and part_of only. Their files also
# hold develops_from and transformation_of restrictions, which a plain path through owl:someValuesFrom would follow,
# so the direct is_a / part_of steps are first collected in a temporary graph, walked with a path, and dropped at
# the end.

PREFIX locx: <http://example.org/locx/>
PREFIX obo:  <http://purl.obolibrary.org/obo/>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

DROP SILENT GRAPH <urn:locx:graph:tmp-anatomy-steps> ;

INSERT { GRAPH <urn:locx:graph:tmp-anatomy-steps> { ?x <urn:locx:tmp:up> ?y } }
WHERE {
  VALUES ?src { <urn:locx:graph:cl> <urn:locx:graph:uberon> }
  GRAPH ?src {
    { ?x rdfs:subClassOf ?y . }
    UNION
    { ?x rdfs:subClassOf ?r . ?r owl:onProperty obo:BFO_0000050 ; owl:someValuesFrom ?y . }
  }
  FILTER (isIRI(?x) && isIRI(?y))
} ;

INSERT { GRAPH <urn:locx:graph:verdicts> { ?gc locx:goaContextSame ?ctx } }
WHERE {
  GRAPH <urn:locx:graph:goa-human> { ?row locx:hasContext ?ctx . ?ctx locx:contextPart ?gp .
                                     ?gp locx:contextRelation obo:BFO_0000050 ; locx:contextTerm ?t . }
  GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower|locx:goaBroader ?row ; locx:about ?a . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:polarity ?pol . }
  GRAPH <urn:locx:graph:goa-human> { ?row locx:polarity ?pol . }
  GRAPH <%RUN_GRAPH%>              { ?claim locx:asserts ?a ; locx:hasContext ?ftc . }
  GRAPH <urn:locx:graph:context-groundings> { ?ftc locx:groundedAs ?gc . ?gc locx:contextPart ?op .
                                              ?op locx:contextRelation obo:BFO_0000050 ; locx:contextTerm ?t . }
} ;

INSERT { GRAPH <urn:locx:graph:verdicts> { ?gc locx:goaContextNarrower ?ctx } }
WHERE {
  GRAPH <urn:locx:graph:goa-human> { ?row locx:hasContext ?ctx . ?ctx locx:contextPart ?gp .
                                     ?gp locx:contextRelation obo:BFO_0000050 ; locx:contextTerm ?u . }
  GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower|locx:goaBroader ?row ; locx:about ?a . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:polarity ?pol . }
  GRAPH <urn:locx:graph:goa-human> { ?row locx:polarity ?pol . }
  GRAPH <%RUN_GRAPH%>              { ?claim locx:asserts ?a ; locx:hasContext ?ftc . }
  GRAPH <urn:locx:graph:context-groundings> { ?ftc locx:groundedAs ?gc . ?gc locx:contextPart ?op .
                                              ?op locx:contextRelation obo:BFO_0000050 ; locx:contextTerm ?t . }
  FILTER (?u != ?t)
  GRAPH <urn:locx:graph:tmp-anatomy-steps> { ?u <urn:locx:tmp:up>+ ?t . }
} ;

INSERT { GRAPH <urn:locx:graph:verdicts> { ?gc locx:goaContextBroader ?ctx } }
WHERE {
  GRAPH <urn:locx:graph:goa-human> { ?row locx:hasContext ?ctx . ?ctx locx:contextPart ?gp .
                                     ?gp locx:contextRelation obo:BFO_0000050 ; locx:contextTerm ?u . }
  GRAPH <urn:locx:graph:verdicts>  { ?v locx:goaSame|locx:goaNarrower|locx:goaBroader ?row ; locx:about ?a . }
  GRAPH <urn:locx:graph:assertions> { ?a locx:polarity ?pol . }
  GRAPH <urn:locx:graph:goa-human> { ?row locx:polarity ?pol . }
  GRAPH <%RUN_GRAPH%>              { ?claim locx:asserts ?a ; locx:hasContext ?ftc . }
  GRAPH <urn:locx:graph:context-groundings> { ?ftc locx:groundedAs ?gc . ?gc locx:contextPart ?op .
                                              ?op locx:contextRelation obo:BFO_0000050 ; locx:contextTerm ?t . }
  FILTER (?u != ?t)
  GRAPH <urn:locx:graph:tmp-anatomy-steps> { ?t <urn:locx:tmp:up>+ ?u . }
} ;

DROP SILENT GRAPH <urn:locx:graph:tmp-anatomy-steps>
