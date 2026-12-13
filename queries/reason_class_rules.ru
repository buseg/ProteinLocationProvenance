# make reason, phase 2: the defined classes, inverse properties and property chains of the locx ontology.
# scripts/reason.py runs these blocks over all data graphs together (%DATA% = the data graphs, the ontology graph for
# the types of value individuals, and the inferred graph) and repeats them until no block adds a triple. Rule names are
# those of the OWL 2 RL profile (W3C OWL 2 Profiles, section 4.3); the two marked "beyond OWL 2 RL" are sound for this
# ontology but not part of the profile. Only class expressions used inside an owl:equivalentClass definition of the
# locx ontology are evaluated (each block follows owl:equivalentClass from a named class down to the expression); the anonymous class expressions an individual is
# found to belong to are temporary and removed from the inferred graph at the end, only the named classes are kept.

PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
PREFIX xsd:  <http://www.w3.org/2001/XMLSchema#>
PREFIX obo:  <http://purl.obolibrary.org/obo/>
PREFIX locx: <http://example.org/locx/>

#-- cls-oo: the members of an enumerated class (owl:oneOf) are instances of it
INSERT { GRAPH <urn:locx:graph:inferred> { ?m a ?c } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n owl:equivalentClass ?c . ?c owl:oneOf ?l . ?l rdf:rest*/rdf:first ?m . }
}

#-- prp-inv: x p y gives y q x when q is the inverse of p (both directions)
INSERT { GRAPH <urn:locx:graph:inferred> { ?y ?q ?x } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { { ?q owl:inverseOf ?p } UNION { ?p owl:inverseOf ?q } }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x ?p ?y . FILTER isIRI(?y) }
}

#-- prp-spo2: a property chain of two properties (x p1 y, y p2 z gives x p z)
INSERT { GRAPH <urn:locx:graph:inferred> { ?x ?p ?z } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?p owl:propertyChainAxiom ?l . ?l rdf:first ?p1 ; rdf:rest ?l2 . ?l2 rdf:first ?p2 ; rdf:rest rdf:nil . }
  VALUES ?g1 { %DATA% }
  GRAPH ?g1 { ?x ?p1 ?y }
  VALUES ?g2 { %DATA% }
  GRAPH ?g2 { ?y ?p2 ?z }
}

#-- cls-hv2: x p v gives x a R for a restriction R = (p hasValue v) used in a definition
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?r } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n0 owl:equivalentClass ?e0 . ?e0 (owl:intersectionOf|owl:unionOf|owl:someValuesFrom|rdf:first|rdf:rest)* ?r . ?r owl:hasValue ?v ; owl:onProperty ?p . }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x ?p ?v }
}

#-- cls-svf1: x p y and y a D give x a R for a restriction R = (p someValuesFrom D) used in a definition (D a class;
#   a datatype restriction is handled by dt-facet)
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?r } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n0 owl:equivalentClass ?e0 . ?e0 (owl:intersectionOf|owl:unionOf|owl:someValuesFrom|rdf:first|rdf:rest)* ?r . ?r owl:someValuesFrom ?d ; owl:onProperty ?p . FILTER NOT EXISTS { ?d owl:onDatatype ?any } }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x ?p ?y }
  VALUES ?g2 { %DATA% }
  GRAPH ?g2 { ?y a ?d }
}

#-- dt-facet (beyond OWL 2 RL): x p v gives x a R for R = (p someValuesFrom (integer >= n)) when v >= n
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?r } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n0 owl:equivalentClass ?e0 . ?e0 (owl:intersectionOf|owl:unionOf|owl:someValuesFrom|rdf:first|rdf:rest)* ?r . ?r owl:someValuesFrom ?d ; owl:onProperty ?p .
                                    ?d owl:onDatatype xsd:integer ; owl:withRestrictions/rdf:rest*/rdf:first/xsd:minInclusive ?n . }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x ?p ?v }
  FILTER (isLiteral(?v) && ?v >= ?n)
}

#-- svf-part-of (beyond OWL 2 RL): a location individual of GO class C is in R = (part of someValuesFrom D) when C
#   lies below a member of D through GO's is_a and part_of axioms with at least one part_of step (part of is
#   transitive, so a part of a part of D is a part of D). Evaluated from the members of D downwards (fast).
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?r } }
WHERE {
  { SELECT DISTINCT ?r ?c WHERE {
      { SELECT DISTINCT ?r ?root WHERE {
          GRAPH <urn:locx:graph:ontology> { ?n0 owl:equivalentClass ?e0 . ?e0 (owl:intersectionOf|owl:unionOf|owl:someValuesFrom|rdf:first|rdf:rest)* ?r .
                                            ?r owl:onProperty obo:BFO_0000050 ; owl:someValuesFrom ?d .
                                            OPTIONAL { ?d owl:unionOf/rdf:rest*/rdf:first ?member } }
          BIND (COALESCE(?member, ?d) AS ?root) } }
      GRAPH <urn:locx:graph:go> { ?b (rdfs:subClassOf|rdfs:subClassOf/owl:someValuesFrom)* ?root .
                                  ?s owl:someValuesFrom ?b ; owl:onProperty obo:BFO_0000050 .
                                  ?a rdfs:subClassOf ?s .
                                  ?c (rdfs:subClassOf|rdfs:subClassOf/owl:someValuesFrom)* ?a . }
  } }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x a ?c }
}

#-- cls-avf (with cax-sco): x a C, C rdfs:subClassOf (p allValuesFrom D) and x p y give y a D (C and D named classes;
#   e.g. every claim of a context-free assertion is a context-free claim, the assertion of a conflicting verdict is
#   context-free; a value that is also in a class disjoint with D shows in reason_disjoint.rq)
INSERT { GRAPH <urn:locx:graph:inferred> { ?y a ?d } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?c rdfs:subClassOf ?r . ?r owl:allValuesFrom ?d ; owl:onProperty ?p . FILTER (isIRI(?c) && isIRI(?d)) }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x a ?c }
  VALUES ?g2 { %DATA% }
  GRAPH ?g2 { ?x ?p ?y . FILTER isIRI(?y) }
}

#-- cls-uni: a member of one class of a union is a member of the union
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?u } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n0 owl:equivalentClass ?e0 . ?e0 (owl:intersectionOf|owl:unionOf|owl:someValuesFrom|rdf:first|rdf:rest)* ?u . ?u owl:unionOf/rdf:rest*/rdf:first ?m . }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x a ?m }
}

#-- cls-int1: a member of every class of an intersection is a member of the intersection
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?i } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n0 owl:equivalentClass ?e0 . ?e0 (owl:intersectionOf|owl:unionOf|owl:someValuesFrom|rdf:first|rdf:rest)* ?i . ?i owl:intersectionOf ?l . ?l rdf:first ?first . }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x a ?first }
  FILTER NOT EXISTS {
    GRAPH <urn:locx:graph:ontology> { ?l rdf:rest*/rdf:first ?m . }
    FILTER NOT EXISTS { VALUES ?g3 { %DATA% } GRAPH ?g3 { ?x a ?m } }
  }
}

#-- cax-eqc: a member of a class expression is a member of the named class defined by it
INSERT { GRAPH <urn:locx:graph:inferred> { ?x a ?n } }
WHERE {
  GRAPH <urn:locx:graph:ontology> { ?n owl:equivalentClass ?e . FILTER isIRI(?n) }
  VALUES ?g { %DATA% }
  GRAPH ?g { ?x a ?e }
}
