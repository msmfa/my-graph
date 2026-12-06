import java.io.StringReader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;

import org.eclipse.rdf4j.model.IRI;
import org.eclipse.rdf4j.model.Literal;
import org.eclipse.rdf4j.model.Value;
import org.eclipse.rdf4j.model.ValueFactory;
import org.eclipse.rdf4j.model.impl.SimpleValueFactory;
import org.eclipse.rdf4j.model.vocabulary.XSD;
import org.eclipse.rdf4j.query.BindingSet;
import org.eclipse.rdf4j.query.TupleQuery;
import org.eclipse.rdf4j.query.TupleQueryResult;
import org.eclipse.rdf4j.query.impl.SimpleDataset;
import org.eclipse.rdf4j.repository.Repository;
import org.eclipse.rdf4j.repository.RepositoryConnection;
import org.eclipse.rdf4j.repository.sail.SailRepository;
import org.eclipse.rdf4j.rio.RDFFormat;
import org.eclipse.rdf4j.sail.memory.MemoryStore;

/**
 * Runs every stage 02 query on RDF4J (the engine GraphDB is built on) and
 * compares the rows with the ones rdflib returned. See ../cross_check.py for
 * how to run it.
 *
 * Unlike the tests, this keeps everything in one store, as GraphDB will: all
 * the named graphs, plus a second learner's graph. Each query is given only
 * the graphs named-graphs.md allows it, so a difference from rdflib would
 * also show a leak from one graph into another.
 */
public class Check {
  static final String BASE = "https://learning-platform.example/";
  static final ValueFactory VF = SimpleValueFactory.getInstance();
  static final IRI PACK = VF.createIRI(BASE + "graph/pack/fixture-differentiation/0.1.0");
  static final IRI PROPOSED = VF.createIRI(BASE + "graph/proposed/fixture-differentiation");
  static final IRI APPROACHES = VF.createIRI(BASE + "graph/approaches");
  static final IRI CATALOG = VF.createIRI(BASE + "graph/catalog");
  static final IRI ONTOLOGY = VF.createIRI(BASE + "graph/ontology");
  static final String LEARNER_ID = "l-7f3k9q2m";
  static final IRI LEARNER = VF.createIRI(BASE + "graph/learner/" + LEARNER_ID);
  static final String OTHER_ID = "l-9z9z9z9z";
  static final IRI OTHER_LEARNER = VF.createIRI(BASE + "graph/learner/" + OTHER_ID);

  /** Which graphs each folder of queries is run over (named-graphs.md). */
  static final Map<String, List<IRI>> WORLDS = Map.of(
      "pack-checks", List.of(PACK),
      "publish-checks", List.of(PACK),
      "approach-checks", List.of(APPROACHES),
      "catalog-checks", List.of(CATALOG),
      "learner-checks", List.of(LEARNER),
      "learner-pack-checks", List.of(LEARNER, PACK, APPROACHES),
      "learner-catalog-checks", List.of(LEARNER, CATALOG),
      "views", List.of(PACK, LEARNER));

  /** Which graph a broken fixture is added to. */
  static final Map<String, IRI> GRAPH_OF = Map.of(
      "pack", PACK, "learner", LEARNER, "approaches", APPROACHES, "catalog", CATALOG);

  public static void main(String[] args) throws Exception {
    Path out = Path.of(args[0]);
    List<String> expected = Files.readAllLines(Path.of(args[1]));
    int queries = 0;
    int differences = 0;
    TreeSet<String> scenarios = new TreeSet<>();
    Repository repo = null;
    String loaded = "";
    for (int i = 0; i < expected.size(); i++) {
      String[] head = expected.get(i).split("\t", -1);
      if (!head[0].equals("Q")) {
        continue;
      }
      String scenario = head[1];
      String into = head[2];
      String query = head[3];
      List<String> want = new ArrayList<>(expected.subList(i + 1, i + 1 + Integer.parseInt(head[4])));
      if (!scenario.equals(loaded)) {
        if (repo != null) {
          repo.shutDown();
        }
        repo = load(out, scenario, into);
        loaded = scenario;
        scenarios.add(scenario);
      }
      List<String> got = run(repo, out.resolve("queries").resolve(query));
      queries++;
      if (!got.equals(want)) {
        differences++;
        System.out.println("DIFFERENT: " + scenario + " " + query);
        System.out.println("  rdflib: " + want);
        System.out.println("  rdf4j:  " + got);
      }
    }
    if (repo != null) {
      repo.shutDown();
    }
    long left = mentionsAfterDelete(out);
    System.out.println(queries + " query runs over " + scenarios.size() + " sets of fixtures, "
        + differences + " differences from rdflib");
    System.out.println("statements that still mention the learner after dropping their graph: " + left);
    if (queries == 0 || differences > 0 || left > 0) {
      System.exit(1);
    }
  }

  static Repository load(Path out, String scenario, String into) throws Exception {
    Repository repo = new SailRepository(new MemoryStore());
    Path good = out.resolve("fixtures/good");
    try (RepositoryConnection c = repo.getConnection()) {
      c.add(out.resolve("ontology.ttl").toFile(), null, RDFFormat.TURTLE, ONTOLOGY);
      c.add(good.resolve("pack.ttl").toFile(), null, RDFFormat.TURTLE, PACK);
      c.add(good.resolve("approaches.ttl").toFile(), null, RDFFormat.TURTLE, APPROACHES);
      c.add(good.resolve("proposed.ttl").toFile(), null, RDFFormat.TURTLE, PROPOSED);
      c.add(good.resolve("catalog.ttl").toFile(), null, RDFFormat.TURTLE, CATALOG);
      c.add(good.resolve("learner.ttl").toFile(), null, RDFFormat.TURTLE, LEARNER);
      // A second learner with different numbers, who must never show up.
      String other = Files.readString(good.resolve("learner.ttl"))
          .replace(LEARNER_ID, OTHER_ID).replace("0.9", "0.1").replace("true", "false");
      c.add(new StringReader(other), "", RDFFormat.TURTLE, OTHER_LEARNER);
      if (!scenario.equals("good")) {
        Path broken = out.resolve("fixtures/broken").resolve(scenario + ".ttl");
        c.add(broken.toFile(), null, RDFFormat.TURTLE, GRAPH_OF.get(into));
      }
    }
    return repo;
  }

  static List<String> run(Repository repo, Path query) throws Exception {
    String folder = query.getParent().getFileName().toString();
    SimpleDataset dataset = new SimpleDataset();
    for (IRI graph : WORLDS.get(folder)) {
      dataset.addDefaultGraph(graph);
    }
    List<String> rows = new ArrayList<>();
    try (RepositoryConnection c = repo.getConnection()) {
      TupleQuery prepared = c.prepareTupleQuery(Files.readString(query));
      prepared.setDataset(dataset);
      try (TupleQueryResult result = prepared.evaluate()) {
        List<String> names = new ArrayList<>(result.getBindingNames());
        Collections.sort(names);
        while (result.hasNext()) {
          BindingSet row = result.next();
          StringBuilder line = new StringBuilder("R");
          for (String name : names) {
            line.append('\t').append(plain(row.getValue(name)));
          }
          rows.add(line.toString());
        }
      }
    }
    Collections.sort(rows);
    return rows;
  }

  /** One value in a form that does not depend on how an engine writes it. */
  static String plain(Value value) {
    if (value == null) {
      return "-";
    }
    if (value.isBNode()) {
      return "(no address)";
    }
    if (value instanceof Literal literal) {
      IRI type = literal.getDatatype();
      if (XSD.BOOLEAN.equals(type)) {
        return literal.booleanValue() ? "true" : "false";
      }
      if (XSD.DECIMAL.equals(type)) {
        return literal.decimalValue().stripTrailingZeros().toPlainString();
      }
      if (XSD.DATETIME.equals(type)) {
        return Long.toString(literal.calendarValue().toGregorianCalendar().toInstant().getEpochSecond());
      }
    }
    return value.stringValue();
  }

  /** Deleting a learner is dropping one graph: nothing else may mention them. */
  static long mentionsAfterDelete(Path out) throws Exception {
    Repository repo = load(out, "good", "pack");
    try (RepositoryConnection c = repo.getConnection()) {
      c.clear(LEARNER);
      return c.getStatements(null, null, null, false).stream()
          .filter(statement -> statement.toString().contains(LEARNER_ID))
          .count();
    } finally {
      repo.shutDown();
    }
  }
}
