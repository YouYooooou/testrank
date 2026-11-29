package io.testrank.backend;

import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class ExecutionJobServiceTest {
    @TempDir Path temporary;
    private final ObjectMapper mapper = new ObjectMapper();
    private final List<ExecutionJobService> services = new ArrayList<>();
    private Path home, frozen, jobs;
    private ExecutionJobService service;
    private ExecutionProperties execution;
    private TestRankProperties application;
    private MockMvc mvc;
    private String frozenDigest;

    static final String WORKER = """
import argparse, json, pathlib, sys, time
p=argparse.ArgumentParser(); p.add_argument('--request',required=True); p.add_argument('--job-dir',required=True); a=p.parse_args()
d=pathlib.Path(a.job_dir); q=json.loads(pathlib.Path(a.request).read_text(encoding='utf-8'))
assert set(q)=={'schemaVersion','jobId','testrankHome','profile','database','outputDir','timeoutSeconds'}
assert q['jobId']==d.name and pathlib.Path(q['database'])==pathlib.Path(q['testrankHome'])/'data/processed/web-runs/shadow.sqlite'
assert pathlib.Path(q['outputDir'])==pathlib.Path(q['testrankHome'])/'data/processed/web-runs/evidence'/q['jobId']
assert set(q['profile'])=={'id','label','description','project','repository','javaHome','maven','classes','offline'}
print('worker fixture started',flush=True); (d/'worker-entered').write_text('entered')
kind=q['profile']['classes'][0]
if kind.endswith('NoResultTest'): sys.exit(7)
if kind.endswith('WaitTest'):
    deadline=time.monotonic()+20
    while not (d/'cancel.request').exists() and time.monotonic()<deadline: time.sleep(.02)
    if not (d/'cancel.request').exists(): raise RuntimeError('cancellation never arrived')
    status='cancelled'; run_id=None; counts=None; ranking=None
else:
    time.sleep(.15); status='tests_failed' if kind.endswith('FailTest') else 'succeeded'; run_id='fixture-'+q['jobId'][:8]
    counts={'observations':1,'tests':1,'failures':int(status=='tests_failed'),'errors':0,'skipped':0}
    if kind.endswith('BadCountsTest'): counts['failures']=2
    ranking={'kind':'pre_execution','runId':run_id,'decisionSha256':'a'*64,'modelSha256':'b'*64,'recordedAt':'2026-11-19T10:00:00Z','status':'ranked','scores':[{'classname':kind,'score':.5}],'order':[kind]}
result={'schemaVersion':1,'jobId':q['jobId'],'status':status,'runId':run_id,'message':'fixture '+status,'manualCleanupRequired':False,'summary':None,'counts':counts,'observations':[],'ranking':ranking,'decisionRecordedAt':None,'processStartedAt':None}
t=d/'result.tmp';t.write_text(json.dumps(result),encoding='utf-8');t.replace(d/'result.json')
print('worker fixture finished '+status,flush=True)
sys.exit(1 if status=='tests_failed' or kind.endswith('ContradictTest') else 0)
""";

    @BeforeAll static void canonicalSocketDirectory() throws Exception {
        Path sockets = Path.of("target", "jvm-tmp").toAbsolutePath(); Files.createDirectories(sockets);
        System.setProperty("jdk.net.unixdomain.tmpdir", sockets.toRealPath().toString());
    }
    @BeforeEach void prepare() throws Exception {
        home = temporary.toRealPath(); jobs = home.resolve("data/processed/web-jobs");
        Path worker = home.resolve("ml/scripts/run_dashboard_job.py"); Files.createDirectories(worker.getParent()); Files.writeString(worker, WORKER, StandardCharsets.UTF_8);
        frozen = home.resolve("historical-frozen.sqlite"); Files.writeString(frozen, "historical fixture: must remain untouched", StandardCharsets.UTF_8);
        frozenDigest = ModelService.sha256(Files.readAllBytes(frozen));
        Path workspace = Path.of(System.getProperty("user.dir")).toRealPath();
        if (!Files.isDirectory(workspace.resolve("ml"))) workspace = workspace.getParent();
        Path python = workspace.resolve("data/processed/tools/rank-api-venv/Scripts/python.exe");
        Assumptions.assumeTrue(Files.isRegularFile(python), "Local Python fixture executable is required");
        python = python.toRealPath();
        Path repository = home.resolve("repository"); Files.createDirectories(repository.resolve(".git")); Files.writeString(repository.resolve("pom.xml"), "<project/>");
        Path java = home.resolve("jdk"); Files.createDirectories(java.resolve("bin"));
        String extension = System.getProperty("os.name", "").toLowerCase().startsWith("windows") ? ".exe" : "";
        Files.write(java.resolve("bin/java" + extension), new byte[]{0}); Files.write(java.resolve("bin/javac" + extension), new byte[]{0});
        Path maven = home.resolve("maven.cmd"); Files.writeString(maven, "fixture");
        List<Object> profiles = new ArrayList<>();
        for (String kind : List.of("success", "wait", "fail", "no-result", "contradict", "bad-counts")) {
            String classname = switch (kind) { case "wait" -> "WaitTest"; case "fail" -> "FailTest"; case "no-result" -> "NoResultTest"; case "contradict" -> "ContradictTest"; case "bad-counts" -> "BadCountsTest"; default -> "SuccessTest"; };
            profiles.add(Map.of("id", kind, "label", "Fixture " + kind, "description", "Isolated worker fixture", "project", "fixture@execution",
                    "repository", repository.toString(), "javaHome", java.toString(), "maven", maven.toString(), "classes", List.of("fixture." + classname), "offline", true));
        }
        Path profilesFile = home.resolve("profiles.json"); Files.write(profilesFile, mapper.writeValueAsBytes(Map.of("schemaVersion", 1, "profiles", profiles)));
        application = new TestRankProperties(home.toString(), frozen.toString(), "http://127.0.0.1:8765", "unused", "a".repeat(64), "unused");
        execution = new ExecutionProperties("profiles.json", python.toString());
        bind(newService());
    }
    private ExecutionJobService newService() {
        ExecutionJobService created = new ExecutionJobService(application, execution, mapper); services.add(created); return created;
    }
    private void bind(ExecutionJobService created) {
        service = created; mvc = MockMvcBuilders.standaloneSetup(new ExecutionController(created)).setControllerAdvice(new ApiAdvice()).build();
    }
    @AfterEach void cleanup() throws Exception {
        for (ExecutionJobService created : services) created.close();
        if (frozen != null && Files.exists(frozen)) assertThat(ModelService.sha256(Files.readAllBytes(frozen))).isEqualTo(frozenDigest);
    }
    private String launch(String profile) throws Exception {
        String response = mvc.perform(post("/api/jobs").contentType("application/json").content(mapper.writeValueAsString(Map.of("profileId", profile))))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.status").value("queued")).andReturn().getResponse().getContentAsString();
        return mapper.readTree(response).path("id").asText();
    }
    private ExecutionController.Job finished(String id) throws Exception {
        long deadline = System.nanoTime() + 10_000_000_000L;
        while (System.nanoTime() < deadline) {
            ExecutionController.Job job = service.job(id);
            if (!Set.of("queued", "running", "cancelling").contains(job.status())) return job;
            Thread.sleep(20);
        }
        throw new AssertionError("Fixture did not finish: " + service.job(id));
    }
    private void entered(String id) throws Exception {
        long deadline = System.nanoTime() + 5_000_000_000L;
        while (!Files.exists(jobs.resolve(id).resolve("worker-entered")) && System.nanoTime() < deadline) Thread.sleep(20);
        assertThat(jobs.resolve(id).resolve("worker-entered")).exists();
    }

    @Test void acceptedRequestRunsAsynchronouslyAndReturnsLogsAndBoundResult() throws Exception {
        mvc.perform(get("/api/execution-profiles")).andExpect(status().isOk()).andExpect(jsonPath("$[0].available").value(true)).andExpect(jsonPath("$[0].mode").value("shadow"));
        long start = System.nanoTime(); String id = launch("success");
        assertThat((System.nanoTime() - start) / 1e9).isLessThan(3);
        ExecutionController.Job completed = finished(id);
        assertThat(completed.status()).isEqualTo("succeeded"); assertThat(completed.counts().tests()).isEqualTo(1);
        assertThat(completed.logText()).contains("worker fixture started", "worker fixture finished succeeded");
        assertThat(completed.result().path("ranking").path("kind").asText()).isEqualTo("pre_execution");
        assertThat(completed.exitCode()).isZero();
        JsonNode request = mapper.readTree(Files.readAllBytes(jobs.resolve(id).resolve("request.json")));
        Set<String> fields = new HashSet<>(); request.fieldNames().forEachRemaining(fields::add);
        assertThat(fields).containsExactlyInAnyOrder("schemaVersion", "jobId", "testrankHome", "profile", "database", "outputDir", "timeoutSeconds");
        assertThat(request.path("outputDir").asText()).isEqualTo(home.resolve("data/processed/web-runs/evidence").resolve(id).toString());
        mvc.perform(get("/api/jobs")).andExpect(status().isOk()).andExpect(jsonPath("$[0].logText").value(""))
                .andExpect(jsonPath("$[0].result").isEmpty());
        mvc.perform(get("/api/jobs/" + id)).andExpect(status().isOk()).andExpect(jsonPath("$.result.status").value("succeeded"));
    }
    @Test void oneActiveJobConflictsAndCancellationPersists() throws Exception {
        String id = launch("wait"); entered(id);
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"success\"}"))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("execution_active"));
        mvc.perform(post("/api/jobs/" + id + "/cancel").contentType("application/json"))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.cancelRequested").value(true));
        assertThat(finished(id).status()).isEqualTo("cancelled");
        assertThat(jobs.resolve(id).resolve("cancel.request")).exists();
        JsonNode persisted = mapper.readTree(Files.readAllBytes(jobs.resolve(id).resolve("job.json")));
        assertThat(persisted.path("status").asText()).isEqualTo("cancelled");
        assertThat(persisted.path("manualCleanupRequired").asBoolean()).isFalse();
    }
    @Test void strictRequestRejectsPathsCommandsDuplicatesAndUnknownProfiles() throws Exception {
        for (String body : List.of("{\"profileId\":\"../repository\"}", "{\"profileId\":\"success\",\"command\":\"whoami\"}",
                "{\"profileId\":\"success\",\"profileId\":\"wait\"}", "{}", "{\"profileId\":4}")) {
            mvc.perform(post("/api/jobs").contentType("application/json").content(body)).andExpect(status().isBadRequest());
        }
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"unknown\"}"))
                .andExpect(status().isNotFound()).andExpect(jsonPath("$.code").value("profile_not_found"));
        mvc.perform(post("/api/jobs").contentType("text/plain").content("success")).andExpect(status().isUnsupportedMediaType());
        mvc.perform(get("/api/jobs/not-a-uuid")).andExpect(status().isNotFound());
        assertThat(jobs).doesNotExist();
    }
    @Test void missingWorkerMakesProfileUnavailableWithoutCreatingJob() throws Exception {
        Files.delete(home.resolve("ml/scripts/run_dashboard_job.py"));
        mvc.perform(get("/api/execution-profiles")).andExpect(status().isOk()).andExpect(jsonPath("$[0].available").value(false));
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"success\"}"))
                .andExpect(status().isServiceUnavailable());
        assertThat(jobs).doesNotExist();
    }
    @Test void testFailureAndWorkerFailureRemainDifferentStatuses() throws Exception {
        ExecutionController.Job failedTests = finished(launch("fail"));
        assertThat(failedTests.status()).isEqualTo("tests_failed"); assertThat(failedTests.counts().failures()).isEqualTo(1);
        assertThat(failedTests.manualCleanupRequired()).isFalse();
        ExecutionController.Job missingResult = finished(launch("no-result"));
        assertThat(missingResult.status()).isEqualTo("failed"); assertThat(missingResult.counts()).isNull();
        assertThat(missingResult.result()).isNull(); assertThat(missingResult.manualCleanupRequired()).isTrue();
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"no-result\"}"))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("execution_cleanup_required"));
    }
    @Test void completedJobsAndResultsSurviveServiceRestart() throws Exception {
        String id = launch("success"); assertThat(finished(id).status()).isEqualTo("succeeded"); service.close();
        bind(newService());
        assertThat(service.job(id).status()).isEqualTo("succeeded");
        assertThat(service.job(id).result().path("runId").asText()).startsWith("fixture-");
    }
    @Test void contradictoryWorkerSuccessAndInvalidCountsCannotTurnGreen() throws Exception {
        for (String profile : List.of("contradict", "bad-counts")) {
            ExecutionController.Job job = finished(launch(profile));
            assertThat(job.status()).isEqualTo("failed"); assertThat(job.manualCleanupRequired()).isTrue();
            assertThat(job.result()).isNull();
        }
    }
    @Test void unfinishedRestartDoesNotClaimConfirmedStopAndBlocksSameProfile() throws Exception {
        String id = launch("success"); finished(id); service.close();
        Path metadata = jobs.resolve(id).resolve("job.json"); ObjectNode node = (ObjectNode) mapper.readTree(Files.readAllBytes(metadata));
        node.put("status", "running"); node.putNull("workerPid"); node.putNull("workerStartedAt");
        Files.write(metadata, mapper.writeValueAsBytes(node));
        bind(newService());
        assertThat(service.job(id).status()).isEqualTo("interrupted"); assertThat(service.job(id).manualCleanupRequired()).isTrue();
        assertThat(service.job(id).message()).contains("n'est pas confirmé");
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"success\"}"))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("execution_cleanup_required"));
    }
    @Test void preDestroyCooperativelyCancelsItsWorkerAndPreservesHistory() throws Exception {
        String id = launch("wait"); entered(id); service.close();
        assertThat(service.job(id).cancelRequested()).isTrue(); assertThat(service.job(id).status()).isEqualTo("cancelled");
        assertThat(service.job(id).manualCleanupRequired()).isFalse();
        assertThat(ModelService.sha256(Files.readAllBytes(frozen))).isEqualTo(frozenDigest);
    }
    @Test void partialAndUnreadableSavedRequestsBlockLaunchWithoutBreakingReadOnlyHistory() throws Exception {
        String id = launch("success"); finished(id); service.close();
        Path metadata = jobs.resolve(id).resolve("job.json"); Files.delete(metadata);
        bind(newService());
        assertThat(service.job(id).status()).isEqualTo("interrupted"); assertThat(service.job(id).manualCleanupRequired()).isTrue();
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"success\"}"))
                .andExpect(status().isConflict());
        service.close(); Files.writeString(metadata, "{broken metadata");
        bind(newService());
        mvc.perform(get("/api/execution-profiles")).andExpect(status().isOk()).andExpect(jsonPath("$[0].available").value(false));
        mvc.perform(post("/api/jobs").contentType("application/json").content("{\"profileId\":\"success\"}"))
                .andExpect(status().isServiceUnavailable());
        assertThat(ModelService.sha256(Files.readAllBytes(frozen))).isEqualTo(frozenDigest);
    }
}
