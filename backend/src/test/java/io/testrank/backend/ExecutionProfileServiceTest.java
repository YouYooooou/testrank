package io.testrank.backend;

import static io.testrank.backend.ExecutionProfileService.*;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.channels.FileChannel;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class ExecutionProfileServiceTest {
    @TempDir Path temporary;
    private final ObjectMapper mapper = new ObjectMapper();
    private Path home, repository, source, frozen;
    private TestRankProperties application;
    private ExecutionProperties execution;
    private ExecutionProfileService profiles;
    private ExecutionJobService jobs;
    private MockMvc mvc;
    private String frozenSha;

    @BeforeAll static void canonicalSocketDirectory() throws Exception {
        Path sockets = Path.of("target", "jvm-tmp").toAbsolutePath(); Files.createDirectories(sockets);
        System.setProperty("jdk.net.unixdomain.tmpdir", sockets.toRealPath().toString());
    }
    @BeforeEach void prepare() throws Exception {
        home = temporary.toRealPath(); repository = home.resolve("repository"); Files.createDirectories(repository);
        Files.writeString(repository.resolve("pom.xml"), "<project/>\n"); Files.writeString(repository.resolve(".gitignore"), "target/\n");
        git("init", "-q"); git("config", "core.autocrlf", "false"); git("add", "."); commit("Initial fixture");
        git("-c", "user.name=Profile Tests", "-c", "user.email=fixture@example.invalid", "commit", "--allow-empty", "-qm", "Parented fixture");
        Path jdk = home.resolve("jdk/bin"); Files.createDirectories(jdk);
        String extension = System.getProperty("os.name", "").toLowerCase().startsWith("windows") ? ".exe" : "";
        Files.write(jdk.resolve("java" + extension), new byte[]{0}); Files.write(jdk.resolve("javac" + extension), new byte[]{0});
        Files.writeString(home.resolve("mvn.cmd"), "@echo off\necho forbidden > NEVER-EXECUTE-MAVEN\nexit /b 99\n");
        Files.createDirectories(home.resolve("ml/scripts")); Files.writeString(home.resolve("ml/scripts/run_dashboard_job.py"), ExecutionJobServiceTest.WORKER);
        Path workspace = Path.of(System.getProperty("user.dir")).toRealPath(); if (!Files.isDirectory(workspace.resolve("ml"))) workspace = workspace.getParent();
        Path python = workspace.resolve("data/processed/tools/rank-api-venv/Scripts/python.exe");
        Assumptions.assumeTrue(Files.isRegularFile(python), "Local Python fixture executable is required");
        frozen = home.resolve("frozen.sqlite"); Files.writeString(frozen, "immutable historical source"); frozenSha = ModelService.sha256(Files.readAllBytes(frozen));
        source = home.resolve("configuration/profiles.json");
        application = new TestRankProperties(home.toString(), frozen.toString(), "http://127.0.0.1:8765", "unused", "a".repeat(64), "unused");
        execution = new ExecutionProperties("configuration/profiles.json", python.toRealPath().toString());
        bind();
    }
    private void bind() {
        profiles = new ExecutionProfileService(application, execution, mapper);
        jobs = new ExecutionJobService(application, execution, mapper, profiles);
        mvc = MockMvcBuilders.standaloneSetup(new ExecutionProfileController(profiles, jobs), new ExecutionController(jobs)).setControllerAdvice(new ApiAdvice()).build();
    }
    private Input input(String id) { return new Input(id, "Tests · " + id, "Description française", "owner@Fixture", "repository", "jdk", "mvn.cmd", List.of("fixture.SuccessTest"), true); }
    private String body(Input input) throws Exception { return mapper.writeValueAsString(input); }
    private String edit(String revision, Input input) throws Exception { return mapper.writeValueAsString(Map.of("revision", revision, "profile", input)); }
    private String create(Input input) throws Exception {
        String result = mvc.perform(post("/api/execution-profiles").contentType("application/json").content(edit(profiles.configuration().revision(), input)))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        return mapper.readTree(result).path("revision").asText();
    }
    private void git(String... arguments) throws Exception {
        List<String> command = new ArrayList<>(List.of("git", "--no-optional-locks", "-C", repository.toString())); command.addAll(List.of(arguments));
        Process process = new ProcessBuilder(command).redirectErrorStream(true).start();
        byte[] output = process.getInputStream().readAllBytes();
        assertThat(process.waitFor(5, TimeUnit.SECONDS)).isTrue();
        assertThat(process.exitValue()).withFailMessage(new String(output)).isZero();
    }
    private void commit(String message) throws Exception { git("-c", "user.name=Profile Tests", "-c", "user.email=fixture@example.invalid", "commit", "-qm", message); }
    @AfterEach void cleanup() throws Exception {
        if (jobs != null) jobs.close();
        if (frozen != null) assertThat(ModelService.sha256(Files.readAllBytes(frozen))).isEqualTo(frozenSha);
        if (home != null) assertThat(home.resolve("NEVER-EXECUTE-MAVEN")).doesNotExist();
    }

    @Test void preflightIsReadOnlyAndClearlyDoesNotCompile() throws Exception {
        byte[] index = Files.readAllBytes(repository.resolve(".git/index")); byte[] pom = Files.readAllBytes(repository.resolve("pom.xml"));
        mvc.perform(post("/api/execution-profiles/validate").contentType("application/json").content(body(input("first"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.valid").value(true))
                .andExpect(jsonPath("$.profile.repository").value(repository.toString()))
                .andExpect(jsonPath("$.checks[?(@.key == 'execution_scope')].status").value("warning"));
        assertThat(Files.readAllBytes(repository.resolve(".git/index"))).isEqualTo(index);
        assertThat(Files.readAllBytes(repository.resolve("pom.xml"))).isEqualTo(pom);
        assertThat(source).doesNotExist(); assertThat(repository.resolve("target")).doesNotExist();
    }
    @Test void crudCreatesBackupsAndRestartPreservesConfigurationAndOldJobs() throws Exception {
        String firstRevision = create(input("first")); byte[] original = Files.readAllBytes(source);
        Input changed = new Input("first", "Nouveau libellé", "Description", "owner@Fixture", "repository", "jdk", "mvn.cmd", List.of("fixture.SuccessTest"), true);
        String response = mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(firstRevision, changed)))
                .andExpect(status().isOk()).andExpect(jsonPath("$.profile.label").value("Nouveau libellé")).andReturn().getResponse().getContentAsString();
        String revision = mapper.readTree(response).path("revision").asText();
        try (var files = Files.list(source.getParent().resolve("backups"))) { List<Path> backups = files.toList(); assertThat(backups).hasSize(1); assertThat(Files.readAllBytes(backups.get(0))).isEqualTo(original); }
        assertThat(new ExecutionProfileService(application, execution, mapper).configuration().revision()).isEqualTo(revision);
        ExecutionController.Job accepted = jobs.start("first"); long deadline = System.nanoTime() + Duration.ofSeconds(8).toNanos();
        while (Set.of("queued", "running", "cancelling").contains(jobs.job(accepted.id()).status()) && System.nanoTime() < deadline) Thread.sleep(20);
        assertThat(jobs.job(accepted.id()).status()).isEqualTo("succeeded");
        mvc.perform(delete("/api/execution-profiles/first").contentType("application/json").content(mapper.writeValueAsString(Map.of("revision", revision))))
                .andExpect(status().isOk());
        assertThat(profiles.configuration().profiles()).isEmpty(); assertThat(jobs.job(accepted.id()).status()).isEqualTo("succeeded");
        JsonNode saved = mapper.readTree(Files.readAllBytes(source)); assertThat(ExecutionProfileService.fields(saved)).containsExactlyInAnyOrder("schemaVersion", "profiles");
    }
    @Test void staleDuplicateAndImmutableIdCannotOverwriteCurrentConfiguration() throws Exception {
        String old = profiles.configuration().revision(), current = create(input("first")); byte[] bytes = Files.readAllBytes(source);
        mvc.perform(post("/api/execution-profiles").contentType("application/json").content(edit(current, input("first")))).andExpect(status().isConflict());
        mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(old, input("first")))).andExpect(status().isConflict());
        mvc.perform(delete("/api/execution-profiles/first").contentType("application/json").content(mapper.writeValueAsString(Map.of("revision", old)))).andExpect(status().isConflict());
        mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(current, input("renamed")))).andExpect(status().isUnprocessableEntity());
        assertThat(Files.readAllBytes(source)).isEqualTo(bytes);
    }
    @Test void strictTypesFieldsDuplicatesAndClassLimitAreRejected() throws Exception {
        String valid = body(input("first"));
        for (String invalid : List.of(valid.replace("\"offline\":true", "\"offline\":\"true\""), valid.replace("\"id\":\"first\"", "\"id\":\"first\",\"id\":\"second\""),
                valid.substring(0, valid.length() - 1) + ",\"command\":\"whoami\"}", valid + " {}")) {
            mvc.perform(post("/api/execution-profiles/validate").contentType("application/json").content(invalid)).andExpect(status().isBadRequest());
        }
        Input tooMany = new Input("first", "Label", "", "owner@Fixture", "repository", "jdk", "mvn.cmd", java.util.stream.IntStream.range(0, 1001).mapToObj(i -> "fixture.Test" + i).toList(), true);
        mvc.perform(post("/api/execution-profiles/validate").contentType("application/json").content(body(tooMany))).andExpect(status().isBadRequest());
        assertThat(source).doesNotExist();
    }
    @Test void dirtyTreeIndexFlagsAndCaptureLockAreReportedAndBlockSave() throws Exception {
        Files.writeString(repository.resolve("pom.xml"), "modified\n");
        assertThat(profiles.validate(input("first")).checks()).anyMatch(check -> check.key().equals("git_tree") && check.status().equals("error"));
        mvc.perform(post("/api/execution-profiles").contentType("application/json").content(edit(profiles.configuration().revision(), input("first"))))
                .andExpect(status().isUnprocessableEntity()).andExpect(jsonPath("$.code").value("profile_invalid"));
        git("checkout", "--", "pom.xml"); git("update-index", "--assume-unchanged", "pom.xml");
        assertThat(profiles.validate(input("first")).valid()).isFalse(); git("update-index", "--no-assume-unchanged", "pom.xml");
        Path lock = repository.resolve(".git/testrank-capture.lock"); Files.writeString(lock, "owned fixture");
        assertThat(profiles.validate(input("first")).checks()).anyMatch(check -> check.key().equals("capture_lock") && check.status().equals("error"));
        assertThat(Files.readString(lock)).isEqualTo("owned fixture"); assertThat(source).doesNotExist();
    }
    @Test void untrackedIgnoreRulesAndTrackedTargetAreRejected() throws Exception {
        Files.writeString(repository.resolve(".gitignore"), "# no target rule\n"); git("add", ".gitignore"); commit("Remove tracked output ignore");
        Files.writeString(repository.resolve(".git/info/exclude"), "target/\n");
        assertThat(profiles.validate(input("first")).checks()).anyMatch(check -> check.key().equals("git_outputs") && check.status().equals("error"));
        Files.writeString(repository.resolve(".gitignore"), "target/\n"); Files.createDirectories(repository.resolve("target")); Files.writeString(repository.resolve("target/tracked.txt"), "tracked");
        git("add", ".gitignore"); git("add", "-f", "target/tracked.txt"); commit("Track an unsafe output fixture");
        assertThat(profiles.validate(input("first")).valid()).isFalse();
    }
    @Test void activeJobPreventsUpdateAndDeletionWithoutChangingProfile() throws Exception {
        Input wait = new Input("first", "Wait", "", "owner@Fixture", "repository", "jdk", "mvn.cmd", List.of("fixture.WaitTest"), true);
        String revision = create(wait); byte[] bytes = Files.readAllBytes(source); ExecutionController.Job job = jobs.start("first");
        mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(revision, input("first"))))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("profile_conflict"));
        mvc.perform(delete("/api/execution-profiles/first").contentType("application/json").content(mapper.writeValueAsString(Map.of("revision", revision))))
                .andExpect(status().isConflict());
        assertThat(Files.readAllBytes(source)).isEqualTo(bytes); jobs.cancel(job.id());
    }
    @Test void activeProfileConflictTakesPriorityOverItsCaptureLockValidationError() throws Exception {
        Input wait = new Input("first", "Wait", "", "owner@Fixture", "repository", "jdk", "mvn.cmd", List.of("fixture.WaitTest"), true);
        String revision = create(wait); byte[] bytes = Files.readAllBytes(source); ExecutionController.Job job = jobs.start("first");
        Files.writeString(repository.resolve(".git/testrank-capture.lock"), "active fixture capture");
        mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(revision, input("first"))))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("profile_conflict"));
        assertThat(Files.readAllBytes(source)).isEqualTo(bytes);
        assertThat(Files.readString(repository.resolve(".git/testrank-capture.lock"))).isEqualTo("active fixture capture");
        jobs.cancel(job.id());
    }
    @Test void failedBackupAndMalformedDocumentPreserveExistingBytes() throws Exception {
        String revision = create(input("first")); byte[] bytes = Files.readAllBytes(source);
        Files.writeString(source.getParent().resolve("backups"), "not a directory");
        mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(revision, input("first"))))
                .andExpect(status().isServiceUnavailable());
        assertThat(Files.readAllBytes(source)).isEqualTo(bytes);
        Files.writeString(source, "{broken profile document");
        mvc.perform(get("/api/execution-profile-configuration")).andExpect(status().isServiceUnavailable());
        mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(revision, input("first"))))
                .andExpect(status().isServiceUnavailable());
        assertThat(Files.readString(source)).isEqualTo("{broken profile document");
    }
    @Test void writerLockAndExternalEditCasPreventLostUpdates() throws Exception {
        String revision = create(input("first")); byte[] bytes = Files.readAllBytes(source);
        Path lockPath = source.resolveSibling(source.getFileName() + ".lock");
        try (FileChannel channel = FileChannel.open(lockPath, StandardOpenOption.WRITE); var lock = channel.lock()) {
            mvc.perform(put("/api/execution-profiles/first").contentType("application/json").content(edit(revision, input("first"))))
                    .andExpect(status().isConflict());
        }
        assertThat(Files.readAllBytes(source)).isEqualTo(bytes);
        byte[] external = mapper.writeValueAsBytes(Map.of("schemaVersion", 1, "profiles", List.of(input("external"))));
        assertThatThrownBy(() -> profiles.save("first", new Edit(revision, input("first")), false, (id, commit) -> {
            try { Files.write(source, external); } catch (Exception invalid) { throw new RuntimeException(invalid); }
            commit.run();
        })).isInstanceOf(ApiException.class).satisfies(error -> assertThat(((ApiException) error).status()).isEqualTo(409));
        assertThat(Files.readAllBytes(source)).isEqualTo(external);
    }
    @Test void oneHundredProfilesLimitAndAliasedPathsAreEnforced() throws Exception {
        Files.createDirectories(source.getParent());
        List<Input> bulk = java.util.stream.IntStream.range(0, 100).mapToObj(i -> input("fixture-" + i)).toList();
        Files.write(source, mapper.writeValueAsBytes(Map.of("schemaVersion", 1, "profiles", bulk))); byte[] original = Files.readAllBytes(source);
        mvc.perform(post("/api/execution-profiles").contentType("application/json").content(edit(profiles.snapshot().revision(), input("extra"))))
                .andExpect(status().isUnprocessableEntity());
        assertThat(Files.readAllBytes(source)).isEqualTo(original);
        if (!temporary.equals(home)) {
            Input alias = new Input("alias", "Alias", "", "owner@Fixture", temporary.resolve("repository").toString(), "jdk", "mvn.cmd", List.of("fixture.SuccessTest"), true);
            assertThat(profiles.validate(alias).valid()).isFalse();
        }
    }
}
