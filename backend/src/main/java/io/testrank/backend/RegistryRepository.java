package io.testrank.backend;

import static io.testrank.backend.ApiDtos.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;
import org.springframework.stereotype.Repository;

/** Reads existing evidence. No SQL initialization or write-capable connection exists here. */
@Repository
public class RegistryRepository {
    private final TestRankProperties properties;
    private final ObjectMapper mapper;
    public RegistryRepository(TestRankProperties properties, ObjectMapper mapper) {
        this.properties = properties;
        this.mapper = mapper;
    }

    Connection openReadOnly() throws SQLException {
        Path path = properties.registryPath();
        if (!Files.isRegularFile(path)) throw ApiException.unavailable();
        // mode=ro forbids implicit creation; query_only also forbids writes to
        // TEMP/attached databases on this connection.
        Connection connection = DriverManager.getConnection("jdbc:sqlite:" + path.toUri().toASCIIString() + "?mode=ro");
        try (var statement = connection.createStatement()) {
            statement.execute("PRAGMA query_only=ON");
            statement.execute("PRAGMA busy_timeout=2000");
            try (var version = statement.executeQuery("PRAGMA user_version")) {
                if (!version.next() || version.getInt(1) != 1) throw ApiException.unavailable();
            }
            try (var policy = statement.executeQuery("SELECT value_json FROM provenance WHERE scope='registry' AND key='policy'")) {
                if (!policy.next() || !"manual-local-surefire-v1".equals(json(policy.getString(1)).path("version").asText())) {
                    throw ApiException.unavailable();
                }
            }
            return connection;
        } catch (RuntimeException | SQLException failure) {
            connection.close();
            throw failure;
        }
    }

    @FunctionalInterface private interface ReadOperation<T> { T apply(Connection connection) throws SQLException; }
    private <T> T read(ReadOperation<T> operation) {
        try (Connection connection = openReadOnly()) {
            connection.setAutoCommit(false);
            return operation.apply(connection);
        } catch (SQLException failure) {
            throw ApiException.unavailable();
        }
    }

    public boolean available() {
        try { return read(connection -> true); }
        catch (ApiException failure) { return false; }
    }

    private boolean hasDecisions(Connection connection) throws SQLException {
        try (var statement = connection.prepareStatement("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?")) {
            statement.setString(1, "decisions");
            try (var result = statement.executeQuery()) { return result.next(); }
        }
    }

    private String runsSql(Connection connection) throws SQLException {
        boolean decisions = hasDecisions(connection);
        return "SELECT r.*,a.class_count,a.test_count,a.failures,a.errors,a.skipped,a.duration_seconds,"
                + (decisions ? "d.payload_sha256" : "NULL AS payload_sha256")
                + " FROM runs r LEFT JOIN (SELECT p.run_id,COUNT(o.observation_id) AS class_count,"
                + "SUM(o.testcase_count) AS test_count,SUM(o.failures) AS failures,SUM(o.errors) AS errors,"
                + "SUM(o.skipped) AS skipped,SUM(o.duration_seconds) AS duration_seconds"
                + " FROM run_reports p LEFT JOIN observations o USING(report_id) GROUP BY p.run_id) a USING(run_id)"
                + (decisions ? " LEFT JOIN decisions d USING(run_id)" : "");
    }

    private static String runStatus(String state, Integer exitCode, long failures, long errors) {
        return switch (state) {
            case "begun" -> "running";
            case "aborted" -> "aborted";
            case "no_reports_nonzero_exit" -> "no_reports";
            default -> failures > 0 || errors > 0 || (exitCode != null && exitCode != 0) ? "failed" : "passed";
        };
    }

    private static Integer nullableInt(ResultSet result, String field) throws SQLException {
        int value = result.getInt(field);
        return result.wasNull() ? null : value;
    }
    private static Double nullableDouble(ResultSet result, String field) throws SQLException {
        double value = result.getDouble(field);
        return result.wasNull() ? null : value;
    }
    private RunSummary summary(ResultSet result) throws SQLException {
        String state = result.getString("state");
        Integer exitCode = nullableInt(result, "exit_code");
        long failures = result.getLong("failures"), errors = result.getLong("errors");
        String end = result.getString("observed_available_at");
        if (end == null) end = result.getString("aborted_at");
        return new RunSummary(result.getString("run_id"), result.getString("project"), result.getString("head_sha"),
                result.getString("begun_at"), end, state, runStatus(state, exitCode, failures, errors), exitCode,
                result.getLong("report_count"), result.getLong("class_count"), result.getLong("test_count"),
                failures, errors, result.getLong("skipped"), nullableDouble(result, "duration_seconds"),
                result.getString("payload_sha256") != null);
    }

    private List<RunSummary> allRuns(Connection connection) throws SQLException {
        List<RunSummary> runs = new ArrayList<>();
        try (var statement = connection.prepareStatement(runsSql(connection) + " ORDER BY r.begun_at DESC,r.run_id DESC");
             var result = statement.executeQuery()) {
            while (result.next()) runs.add(summary(result));
        }
        return runs;
    }

    public RunsPage runs(String project, String status, String query, int page, int size) {
        List<String> statuses = List.of("all", "passed", "failed", "no_reports", "running", "aborted");
        if (!statuses.contains(status) || page < 0 || page > 1_000_000 || size < 1 || size > 100 || query.length() > 200) {
            throw new ApiException(400, "invalid_filter", "Les filtres ou la pagination sont invalides.");
        }
        String search = query.trim().toLowerCase(Locale.ROOT);
        return read(connection -> {
            List<RunSummary> matching = allRuns(connection).stream()
                    .filter(run -> project.isBlank() || run.project().equals(project))
                    .filter(run -> "all".equals(status) || run.status().equals(status))
                    .filter(run -> search.isEmpty() || (run.id() + " " + run.project() + " " + run.commitSha()).toLowerCase(Locale.ROOT).contains(search))
                    .toList();
            long offset = (long) page * size;
            List<RunSummary> items = matching.stream().skip(offset).limit(size).toList();
            return new RunsPage(items, matching.size(), page, size);
        });
    }

    public Overview overview() {
        return read(connection -> {
            List<RunSummary> runs = allRuns(connection);
            Map<String, long[]> days = new TreeMap<>();
            for (RunSummary run : runs) {
                String date = run.startedAt().substring(0, 10);
                long[] totals = days.computeIfAbsent(date, key -> new long[4]);
                totals[0]++; totals[1] += run.testCount(); totals[2] += run.failures(); totals[3] += run.errors();
            }
            List<DailyActivity> activity = days.entrySet().stream().map(entry -> new DailyActivity(entry.getKey(),
                    entry.getValue()[0], entry.getValue()[1], entry.getValue()[2], entry.getValue()[3])).toList();
            return new Overview(runs.stream().map(RunSummary::project).distinct().count(), runs.size(),
                    runs.stream().filter(run -> run.state().equals("finished_with_reports")).count(),
                    runs.stream().filter(run -> run.status().equals("failed")).count(),
                    runs.stream().filter(run -> run.status().equals("no_reports")).count(),
                    runs.stream().mapToLong(RunSummary::classCount).sum(), runs.stream().mapToLong(RunSummary::testCount).sum(),
                    runs.stream().mapToLong(RunSummary::failures).sum(), runs.stream().mapToLong(RunSummary::errors).sum(),
                    runs.stream().mapToLong(RunSummary::skipped).sum(), runs.stream().limit(6).toList(), activity,
                    new Source(properties.registryPath().getFileName().toString(), true));
        });
    }

    public List<Project> projects() {
        return read(connection -> {
            Map<String, List<RunSummary>> groups = new TreeMap<>();
            for (RunSummary run : allRuns(connection)) groups.computeIfAbsent(run.project(), key -> new ArrayList<>()).add(run);
            return groups.entrySet().stream().map(entry -> {
                String id = entry.getKey();
                int separator = id.indexOf('@');
                if (separator < 0) separator = id.indexOf(':');
                List<RunSummary> runs = entry.getValue();
                return new Project(id, separator < 0 ? id : id.substring(separator + 1), separator < 0 ? "" : id.substring(0, separator),
                        runs.size(), runs.stream().mapToLong(RunSummary::testCount).sum(),
                        runs.stream().mapToLong(RunSummary::failures).sum(), runs.stream().mapToLong(RunSummary::errors).sum(),
                        runs.stream().mapToLong(RunSummary::classCount).sum(), runs.get(0).startedAt(),
                        runs.stream().filter(run -> run.status().equals("failed")).count());
            }).toList();
        });
    }

    static void requireId(String id) {
        if (id == null || !id.matches("[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")) throw ApiException.notFound();
    }
    public record DecisionReference(String runId, String sha256, List<String> candidates, boolean scorable) {}

    private DecisionReference decision(Connection connection, String id) throws SQLException {
        if (!hasDecisions(connection)) return null;
        try (var statement = connection.prepareStatement("SELECT payload_sha256,payload_json FROM decisions WHERE run_id=?")) {
            statement.setString(1, id);
            try (var result = statement.executeQuery()) {
                if (!result.next()) return null;
                String raw = result.getString("payload_json");
                String expected = result.getString("payload_sha256");
                if (expected == null || !expected.matches("[0-9a-f]{64}")
                        || !expected.equals(ModelService.sha256(raw.getBytes(java.nio.charset.StandardCharsets.UTF_8)))) throw ApiException.unavailable();
                JsonNode payload = json(raw);
                JsonNode candidates = payload.path("candidate_classes");
                if (!candidates.isArray() || candidates.isEmpty() || candidates.size() > 1000) throw ApiException.unavailable();
                List<String> names = new ArrayList<>();
                for (JsonNode name : candidates) {
                    if (!name.isTextual() || name.textValue().length() > 500
                            || !name.textValue().matches("[A-Za-z_$][A-Za-z0-9_$]*(?:\\.[A-Za-z_$][A-Za-z0-9_$]*)+")) throw ApiException.unavailable();
                    names.add(name.textValue());
                }
                if (new HashSet<>(names).size() != names.size()) throw ApiException.unavailable();
                return new DecisionReference(id, expected, List.copyOf(names), payload.path("comparison_plan").isObject());
            }
        }
    }

    public DecisionReference decision(String id) {
        requireId(id);
        return read(connection -> {
            try (var statement = connection.prepareStatement("SELECT 1 FROM runs WHERE run_id=?")) {
                statement.setString(1, id);
                try (var result = statement.executeQuery()) { if (!result.next()) throw ApiException.notFound(); }
            }
            DecisionReference reference = decision(connection, id);
            if (reference == null) throw new ApiException(422, "decision_unavailable", "Cette exécution ne possède pas de décision enregistrée à rejouer.");
            return reference;
        });
    }

    public RunDetail detail(String id) {
        requireId(id);
        return read(connection -> {
            RunSummary run;
            String repository, available;
            try (var statement = connection.prepareStatement(runsSql(connection) + " WHERE r.run_id=?")) {
                statement.setString(1, id);
                try (var result = statement.executeQuery()) {
                    if (!result.next()) throw ApiException.notFound();
                    run = summary(result); repository = result.getString("repository"); available = result.getString("observed_available_at");
                }
            }
            DecisionReference reference = decision(connection, id);
            String recordedAt = null;
            if (reference != null) {
                try (var statement = connection.prepareStatement("SELECT recorded_at FROM decisions WHERE run_id=?")) {
                    statement.setString(1, id);
                    try (var result = statement.executeQuery()) { if (result.next()) recordedAt = result.getString(1); }
                }
            }
            List<Observation> observations = new ArrayList<>();
            try (var statement = connection.prepareStatement("SELECT o.* FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=? ORDER BY o.classname,o.observation_id")) {
                statement.setString(1, id);
                try (var result = statement.executeQuery()) {
                    while (result.next()) {
                        List<Testcase> cases = new ArrayList<>();
                        for (JsonNode testcase : json(result.getString("testcases_json"))) {
                            JsonNode duration = testcase.path("duration_seconds");
                            cases.add(new Testcase(testcase.path("name").asText(""), testcaseStatus(testcase.path("status").asText()),
                                    duration.isNumber() ? duration.doubleValue() : null));
                        }
                        long tests = result.getLong("testcase_count"), failures = result.getLong("failures"), errors = result.getLong("errors"), skipped = result.getLong("skipped");
                        observations.add(new Observation(result.getString("classname"), tests, failures, errors, skipped,
                                nullableDouble(result, "duration_seconds"), failures + errors > 0 ? "failed" : tests == skipped ? "skipped" : "passed", List.copyOf(cases)));
                    }
                }
            }
            String mode = "historical";
            try (var statement = connection.prepareStatement("SELECT scope,key,value_json FROM provenance WHERE (scope=? AND key='executor') OR (scope='registry' AND key='plugin_mode')")) {
                statement.setString(1, id);
                try (var result = statement.executeQuery()) {
                    while (result.next()) {
                        JsonNode value = json(result.getString("value_json"));
                        if (result.getString("key").equals("plugin_mode") && List.of("shadow", "reorder").contains(value.path("mode").asText())) mode = value.path("mode").asText();
                        if (value.hasNonNull("applied_test_order")) mode = "reorder";
                    }
                }
            }
            return new RunDetail(run, repository, reference == null ? null : reference.sha256(), recordedAt, available,
                    reference == null ? List.of() : reference.candidates(), List.copyOf(observations), mode);
        });
    }

    private static String testcaseStatus(String value) {
        return switch (value) { case "failure" -> "failed"; case "error" -> "error"; case "skipped" -> "skipped"; default -> "passed"; };
    }
    private JsonNode json(String value) {
        try { return mapper.readTree(value); }
        catch (IOException | IllegalArgumentException failure) { throw ApiException.unavailable(); }
    }
    public String snapshotSha256() {
        Path path = properties.registryPath();
        if (!Files.isRegularFile(path)) throw ApiException.unavailable();
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (var stream = Files.newInputStream(path)) {
                byte[] buffer = new byte[65536]; int count;
                while ((count = stream.read(buffer)) != -1) digest.update(buffer, 0, count);
            }
            return HexFormat.of().formatHex(digest.digest());
        } catch (IOException | NoSuchAlgorithmException failure) { throw ApiException.unavailable(); }
    }
}
