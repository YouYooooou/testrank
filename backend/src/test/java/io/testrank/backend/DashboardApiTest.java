package io.testrank.backend;

import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class DashboardApiTest {
    @TempDir Path directory;
    private final ObjectMapper mapper = new ObjectMapper();
    private TestRankProperties properties;
    private RegistryRepository registry;
    private MockMvc mvc;
    private HttpServer ranker;
    private String rankingProblem;
    private final AtomicInteger calls = new AtomicInteger();
    private String lastRequest;
    private String decisionSha;
    private String beforeSha;

    @BeforeAll static void useCanonicalSocketDirectory() throws Exception {
        // Windows JDK socket selectors fail when TEMP contains a DOS 8.3 alias.
        // The same local directory is supplied by the desktop launcher.
        Path sockets = Path.of("target", "jvm-tmp").toAbsolutePath();
        Files.createDirectories(sockets);
        System.setProperty("jdk.net.unixdomain.tmpdir", sockets.toRealPath().toString());
    }

    @BeforeEach void prepare() throws Exception {
        Path database = directory.resolve("registry evidence.sqlite");
        try (Connection connection = DriverManager.getConnection("jdbc:sqlite:" + database)) {
            var sql = connection.createStatement();
            sql.execute("PRAGMA user_version=1");
            sql.execute("CREATE TABLE runs(run_id TEXT PRIMARY KEY,project TEXT,repository TEXT,head_sha TEXT,pom_sha256 TEXT,begun_at TEXT,state TEXT,exit_code INTEGER,observed_available_at TEXT,aborted_at TEXT,report_count INTEGER)");
            sql.execute("CREATE TABLE run_reports(report_id INTEGER PRIMARY KEY,run_id TEXT)");
            sql.execute("CREATE TABLE observations(observation_id INTEGER PRIMARY KEY,report_id INTEGER,classname TEXT,testcase_count INTEGER,failures INTEGER,errors INTEGER,skipped INTEGER,duration_seconds REAL,testcases_json TEXT)");
            sql.execute("CREATE TABLE provenance(scope TEXT,key TEXT,value_json TEXT)");
            sql.execute("CREATE TABLE decisions(run_id TEXT,payload_sha256 TEXT,payload_json TEXT,recorded_at TEXT)");
            sql.execute("INSERT INTO provenance VALUES('registry','policy','{\"version\":\"manual-local-surefire-v1\"}')");
            run(connection, "passed-1", "owner@Demo", "finished_with_reports", 0, 2, "2026-11-13T10:00:00+00:00");
            run(connection, "failed-2", "owner@Demo", "finished_with_reports", 1, 1, "2026-11-14T10:00:00+00:00");
            run(connection, "missing-3", "owner@Demo", "no_reports_nonzero_exit", 1, 0, "2026-11-15T10:00:00+00:00");
            run(connection, "aborted-4", "other@Second", "aborted", null, 0, "2026-11-16T10:00:00+00:00");
            run(connection, "running-5", "other@Second", "begun", null, 0, "2026-11-17T10:00:00+00:00");
            sql.execute("INSERT INTO run_reports VALUES(1,'passed-1'),(2,'passed-1'),(3,'failed-2')");
            observation(connection, 1, "example.ATest", 2, 0, 0, 1, 0.3,
                    List.of(Map.of("name", "a", "status", "no_failure_reported", "duration_seconds", 0.1), Map.of("name", "ignored", "status", "skipped", "duration_seconds", 0.2)));
            observation(connection, 2, "example.BTest", 1, 0, 0, 0, 0.4,
                    List.of(Map.of("name", "b", "status", "no_failure_reported", "duration_seconds", 0.4)));
            observation(connection, 3, "example.BadTest", 2, 1, 1, 0, 1.2,
                    List.of(Map.of("name", "bad", "status", "failure", "duration_seconds", 0.2), Map.of("name", "error", "status", "error", "duration_seconds", 1.0)));
            String payload = mapper.writeValueAsString(Map.of("candidate_classes", List.of("example.ATest", "example.BTest"), "comparison_plan", Map.of("policy_version", "local-comparison-plan-v1")));
            decisionSha = ModelService.sha256(payload.getBytes(StandardCharsets.UTF_8));
            try (var statement = connection.prepareStatement("INSERT INTO decisions VALUES(?,?,?,?)")) {
                statement.setString(1, "passed-1"); statement.setString(2, decisionSha); statement.setString(3, payload);
                statement.setString(4, "2026-11-13T10:00:00.000001+00:00"); statement.executeUpdate();
            }
        }
        Path split = directory.resolve("split.json");
        byte[] splitBytes = mapper.writeValueAsBytes(Map.of("partitions", Map.of("train", List.of(Map.of("label", 0), Map.of("label", 1), Map.of("label", 0)),
                "validation", List.of(Map.of("label", 0), Map.of("label", 0)), "test", List.of(Map.of("label", 0)))));
        Files.write(split, splitBytes);
        byte[] model = mapper.writeValueAsBytes(Map.of("status", "pilot", "feature_names", List.of("history_count", "failure_rate"),
                "training", Map.of("rows", 3, "positive_rows", 1), "source_split_sha256", ModelService.sha256(splitBytes)));
        Files.write(directory.resolve("model.json"), model);
        ranker = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        ranker.createContext("/rank", exchange -> {
            try {
                calls.incrementAndGet();
                lastRequest = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                String digest = "digest".equals(rankingProblem) ? "0".repeat(64) : decisionSha;
                List<String> order = "duplicate".equals(rankingProblem) ? List.of("example.ATest", "example.ATest") : List.of("example.BTest", "example.ATest");
                List<Map<String, Object>> scores = List.of(Map.of("classname", order.get(0), "score", 0.8), Map.of("classname", order.get(1), "score", 0.2));
                byte[] body = mapper.writeValueAsBytes(Map.of("schema_version", 1, "run_id", "passed-1", "model_sha256", properties.modelSha256(),
                        "decision_sha256", digest, "snapshot_sha256", registry.snapshotSha256(), "order", order, "scores", scores));
                exchange.getResponseHeaders().set("Content-Type", "application/json"); exchange.sendResponseHeaders(200, body.length);
                exchange.getResponseBody().write(body);
            } finally { exchange.close(); }
        });
        ranker.createContext("/health", exchange -> {
            try {
                byte[] body = mapper.writeValueAsBytes(Map.of("status", "ok", "model_sha256", properties.modelSha256(), "snapshot_sha256", registry.snapshotSha256()));
                exchange.sendResponseHeaders(200, body.length); exchange.getResponseBody().write(body);
            } finally { exchange.close(); }
        });
        ranker.start();
        properties = new TestRankProperties(directory.toString(), database.toString(), "http://127.0.0.1:" + ranker.getAddress().getPort(),
                "model.json", ModelService.sha256(model), "split.json");
        buildMvc(properties);
        beforeSha = registry.snapshotSha256();
    }

    private void buildMvc(TestRankProperties configuration) {
        registry = new RegistryRepository(configuration, mapper);
        mvc = MockMvcBuilders.standaloneSetup(new DashboardController(registry, new ModelService(configuration, mapper),
                new RankingClient(configuration, registry, mapper))).setControllerAdvice(new ApiAdvice()).build();
    }
    private void run(Connection connection, String id, String project, String state, Integer exit, int reports, String start) throws Exception {
        try (var statement = connection.prepareStatement("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)")) {
            statement.setString(1, id); statement.setString(2, project); statement.setString(3, "C:/fixture/repository");
            statement.setString(4, "a".repeat(40)); statement.setString(5, "b".repeat(64)); statement.setString(6, start);
            statement.setString(7, state); statement.setObject(8, exit);
            statement.setString(9, state.equals("begun") || state.equals("aborted") ? null : start.replace("10:00:00", "10:01:00"));
            statement.setString(10, state.equals("aborted") ? start.replace("10:00:00", "10:00:30") : null);
            statement.setInt(11, reports); statement.executeUpdate();
        }
    }
    private void observation(Connection connection, int report, String name, int tests, int failures, int errors, int skipped, double duration, List<?> cases) throws Exception {
        try (var statement = connection.prepareStatement("INSERT INTO observations(report_id,classname,testcase_count,failures,errors,skipped,duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?)")) {
            statement.setInt(1, report); statement.setString(2, name); statement.setInt(3, tests); statement.setInt(4, failures);
            statement.setInt(5, errors); statement.setInt(6, skipped); statement.setDouble(7, duration);
            statement.setString(8, mapper.writeValueAsString(cases)); statement.executeUpdate();
        }
    }
    @AfterEach void stopRanker() { if (ranker != null) ranker.stop(0); }

    @Test void overviewAndProjectsReconcileObservedCounts() throws Exception {
        mvc.perform(get("/api/overview")).andExpect(status().isOk())
                .andExpect(jsonPath("$.projectCount").value(2)).andExpect(jsonPath("$.runCount").value(5))
                .andExpect(jsonPath("$.completedRunCount").value(2)).andExpect(jsonPath("$.failedRunCount").value(1))
                .andExpect(jsonPath("$.noReportRunCount").value(1)).andExpect(jsonPath("$.classObservationCount").value(3))
                .andExpect(jsonPath("$.testCount").value(5)).andExpect(jsonPath("$.failureCount").value(1))
                .andExpect(jsonPath("$.errorCount").value(1)).andExpect(jsonPath("$.skippedCount").value(1))
                .andExpect(jsonPath("$.source.readOnly").value(true)).andExpect(jsonPath("$.dailyActivity.length()").value(5));
        mvc.perform(get("/api/projects")).andExpect(status().isOk()).andExpect(jsonPath("$[1].id").value("owner@Demo"))
                .andExpect(jsonPath("$[1].name").value("Demo")).andExpect(jsonPath("$[1].owner").value("owner"))
                .andExpect(jsonPath("$[1].testCount").value(5)).andExpect(jsonPath("$[1].failedRunCount").value(1));
    }
    @Test void filteringPaginationAndLiteralSearchDoNotBecomeSql() throws Exception {
        mvc.perform(get("/api/runs").param("project", "owner@Demo").param("status", "failed"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1)).andExpect(jsonPath("$.items[0].id").value("failed-2"));
        mvc.perform(get("/api/runs").param("page", "1").param("size", "2"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(5)).andExpect(jsonPath("$.items.length()").value(2))
                .andExpect(jsonPath("$.items[0].id").value("missing-3"));
        mvc.perform(get("/api/runs").param("query", "' OR 1=1 --"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(0));
        mvc.perform(get("/api/runs").param("size", "0")).andExpect(status().isBadRequest());
        mvc.perform(get("/api/runs").param("status", "invented")).andExpect(status().isBadRequest());
    }
    @Test void detailUnwrapsSummaryAndPreservesIgnoredCasesAndXmlDuration() throws Exception {
        mvc.perform(get("/api/runs/passed-1")).andExpect(status().isOk()).andExpect(jsonPath("$.id").value("passed-1"))
                .andExpect(jsonPath("$.summary").doesNotExist()).andExpect(jsonPath("$.durationSeconds").value(0.7))
                .andExpect(jsonPath("$.candidateClasses.length()").value(2)).andExpect(jsonPath("$.observations.length()").value(2))
                .andExpect(jsonPath("$.observations[0].testcases[1].status").value("skipped"))
                .andExpect(jsonPath("$.decisionSha256").value(decisionSha)).andExpect(jsonPath("$.mode").value("historical"));
    }
    @Test void invalidAndUnknownRunIdsReturn404AndNoDecisionReturns422() throws Exception {
        mvc.perform(get(URI.create("/api/runs/%27%20OR%201%3D1--"))).andExpect(status().isNotFound());
        mvc.perform(get("/api/runs/unknown")).andExpect(status().isNotFound());
        mvc.perform(post("/api/runs/unknown/ranking")).andExpect(status().isNotFound());
        mvc.perform(post("/api/runs/failed-2/ranking")).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.code").value("decision_unavailable"));
        assertThat(calls.get()).isZero();
    }
    @Test void rankingOnlySendsStoredReferenceAndIsExplicitlyAReplay() throws Exception {
        mvc.perform(post("/api/runs/passed-1/ranking")).andExpect(status().isOk())
                .andExpect(jsonPath("$.runId").value("passed-1")).andExpect(jsonPath("$.kind").value("replay"))
                .andExpect(jsonPath("$.order[0]").value("example.BTest")).andExpect(jsonPath("$.scores[0].score").value(0.8))
                .andExpect(jsonPath("$.decisionSha256").value(decisionSha)).andExpect(jsonPath("$.snapshotSha256").value(beforeSha));
        JsonNode request = mapper.readTree(lastRequest);
        List<String> fields = new ArrayList<>(); request.fieldNames().forEachRemaining(fields::add);
        assertThat(fields).containsExactlyInAnyOrder("run_id", "decision_sha256");
        assertThat(registry.snapshotSha256()).isEqualTo(beforeSha);
    }
    @Test void legacyDecisionRemainsVisibleButCannotBeScored() throws Exception {
        String legacy = mapper.writeValueAsString(Map.of("candidate_classes", List.of("example.ATest", "example.BTest")));
        try (Connection connection = DriverManager.getConnection("jdbc:sqlite:" + properties.registry());
             var statement = connection.prepareStatement("UPDATE decisions SET payload_json=?,payload_sha256=? WHERE run_id='passed-1'")) {
            statement.setString(1, legacy); statement.setString(2, ModelService.sha256(legacy.getBytes(StandardCharsets.UTF_8)));
            statement.executeUpdate();
        }
        mvc.perform(get("/api/runs/passed-1")).andExpect(status().isOk()).andExpect(jsonPath("$.decisionAvailable").value(true));
        mvc.perform(post("/api/runs/passed-1/ranking")).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.code").value("score_unavailable"));
        assertThat(calls.get()).isZero();
    }
    @Test void alteredDigestOrDuplicateCandidatesRejectsRanking() throws Exception {
        rankingProblem = "digest";
        mvc.perform(post("/api/runs/passed-1/ranking")).andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("ranking_unavailable"));
        rankingProblem = "duplicate";
        mvc.perform(post("/api/runs/passed-1/ranking")).andExpect(status().isServiceUnavailable());
    }
    @Test void stoppedRankerLeavesRegistryBrowsable() throws Exception {
        ranker.stop(0); ranker = null;
        mvc.perform(post("/api/runs/passed-1/ranking")).andExpect(status().isServiceUnavailable());
        mvc.perform(get("/api/overview")).andExpect(status().isOk()).andExpect(jsonPath("$.testCount").value(5));
        mvc.perform(get("/api/health")).andExpect(status().isOk()).andExpect(jsonPath("$.registryAvailable").value(true))
                .andExpect(jsonPath("$.rankingServiceAvailable").value(false));
    }
    @Test void missingRegistryIsReportedWithoutCreatingAFile() throws Exception {
        Path missing = directory.resolve("never-created.sqlite");
        buildMvc(new TestRankProperties(properties.home(), missing.toString(), properties.rankingUrl(), properties.model(), properties.modelSha256(), properties.split()));
        mvc.perform(get("/api/overview")).andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("registry_unavailable"));
        mvc.perform(get("/api/health")).andExpect(status().isOk()).andExpect(jsonPath("$.registryAvailable").value(false));
        assertThat(missing).doesNotExist();
    }
    @Test void databaseConnectionRejectsWritesAndReadEndpointsLeaveEvidenceUnchanged() throws Exception {
        try (Connection connection = registry.openReadOnly()) {
            assertThatThrownBy(() -> connection.createStatement().execute("UPDATE runs SET project='changed'"))
                    .isInstanceOf(SQLException.class);
            assertThatThrownBy(() -> connection.createStatement().execute("CREATE TEMP TABLE unwanted(value TEXT)"))
                    .isInstanceOf(SQLException.class);
        }
        mvc.perform(get("/api/overview")).andExpect(status().isOk());
        mvc.perform(get("/api/runs/passed-1")).andExpect(status().isOk());
        assertThat(registry.snapshotSha256()).isEqualTo(beforeSha);
        assertThat(Path.of(properties.registry() + "-journal")).doesNotExist();
        assertThat(Path.of(properties.registry() + "-wal")).doesNotExist();
    }
    @Test void modelReadsPartitionSupportAndChecksArtifactDigests() throws Exception {
        mvc.perform(get("/api/model")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("pilot"))
                .andExpect(jsonPath("$.featureCount").value(2)).andExpect(jsonPath("$.trainingRows").value(3))
                .andExpect(jsonPath("$.positiveTrainingRows").value(1)).andExpect(jsonPath("$.validationRows").value(2))
                .andExpect(jsonPath("$.testRows").value(1)).andExpect(jsonPath("$.validationPositiveRows").value(0));
        Files.writeString(directory.resolve("model.json"), "changed");
        mvc.perform(get("/api/model")).andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("model_unavailable"));
    }
}
