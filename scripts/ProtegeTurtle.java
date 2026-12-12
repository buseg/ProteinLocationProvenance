import java.io.File;
import java.util.*;
import org.semanticweb.owlapi.apibinding.OWLManager;
import org.semanticweb.owlapi.formats.TurtleDocumentFormat;
import org.semanticweb.owlapi.io.FileDocumentSource;
import org.semanticweb.owlapi.model.*;

/**
 * Saves an OWL file as Turtle the way Protege does (the OWL API Turtle writer: section banners, one block per entity,
 * no hand-written comments), with the default prefix set to the ontology IRI + "#". The imported ontologies are not
 * loaded (their IRIs are passed in), so the writer declares the outside terms the ontology uses.
 * Afterwards the written file is read back and compared axiom by axiom with the input: exit 1 if an axiom, ontology
 * annotation or import is missing, or if anything other than a declaration was added.
 *
 *   java -cp OWLAPI_JARS:DIR ProtegeTurtle IN.ttl OUT.ttl IMPORT_IRI,IMPORT_IRI,...
 */
public class ProtegeTurtle {
    static OWLOntology load(OWLOntologyManager m, String file, String[] imports) throws Exception {
        OWLOntologyLoaderConfiguration c = new OWLOntologyLoaderConfiguration()
            .setMissingImportHandlingStrategy(MissingImportHandlingStrategy.SILENT);
        for (String i : imports) if (!i.isEmpty()) c = c.addIgnoredImport(IRI.create(i));
        return m.loadOntologyFromOntologyDocument(new FileDocumentSource(new File(file)), c);
    }

    static Set<Object> content(OWLOntology o) {
        Set<Object> s = new HashSet<>(o.getAxioms());
        s.addAll(o.getAnnotations());
        s.addAll(o.getImportsDeclarations());
        return s;
    }

    public static void main(String[] a) throws Exception {
        String[] imports = a.length > 2 ? a[2].split(",") : new String[0];
        OWLOntologyManager m = OWLManager.createOWLOntologyManager();
        OWLOntology o = load(m, a[0], imports);
        OWLDocumentFormat in = m.getOntologyFormat(o);
        TurtleDocumentFormat out = new TurtleDocumentFormat();
        if (in != null && in.isPrefixOWLDocumentFormat()) out.copyPrefixesFrom(in.asPrefixOWLDocumentFormat());
        IRI id = o.getOntologyID().getOntologyIRI().orElseThrow(() -> new IllegalStateException("ontology has no IRI"));
        out.setDefaultPrefix(id + "#");
        m.saveOntology(o, out, IRI.create(new File(a[1]).toURI()));

        Set<Object> before = content(o);
        Set<Object> after = content(load(OWLManager.createOWLOntologyManager(), a[1], imports));
        Set<Object> lost = new HashSet<>(before); lost.removeAll(after);
        Set<Object> added = new HashSet<>(after); added.removeAll(before);
        long declarations = added.stream().filter(x -> x instanceof OWLDeclarationAxiom).count();
        System.out.println("[ontology-format] " + before.size() + " axioms read, " + after.size() + " written; lost "
            + lost.size() + ", added " + added.size() + " (" + declarations + " declarations of terms the imports define)");
        lost.forEach(x -> System.out.println("  lost:  " + x));
        added.stream().filter(x -> !(x instanceof OWLDeclarationAxiom)).forEach(x -> System.out.println("  added: " + x));
        if (!lost.isEmpty() || declarations != added.size()) System.exit(1);
    }
}
