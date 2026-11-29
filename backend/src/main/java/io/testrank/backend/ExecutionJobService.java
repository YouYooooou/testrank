package io.testrank.backend;

import static io.testrank.backend.ExecutionController.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.annotation.PreDestroy;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Autowired;

/** One owned worker at a time; HTTP clients choose only a server-side profile ID. */
@Service
public class ExecutionJobService {
    private static final Set<String> ACTIVE = Set.of("queued", "running", "cancelling");
    private static final Set<String> TERMINAL = Set.of("succeeded", "tests_failed", "failed", "cancelled", "interrupted");
    private static final String PROFILE_ID = "[A-Za-z0-9][A-Za-z0-9_-]{0,63}";
    private static final long MAX_RESULT_BYTES = 32L * 1024 * 1024;
    private final TestRankProperties application;
    private final ExecutionProperties configuration;
    private final ObjectMapper mapper;
    private final ExecutionProfileService profileStore;
    private final Map<String, State> states = new LinkedHashMap<>();
    private final ExecutorService executor = Executors.newSingleThreadExecutor(task -> {
        Thread thread = new Thread(task, "testrank-execution-worker"); thread.setDaemon(true); return thread;
    });
    private boolean closing;
    private String recoveryBlocked;

    private record AllowedProfile(Profile view, ObjectNode worker) {}
    private static final class State {
        final String id, profileId, profileLabel, project, createdAt;
        String status = "queued", startedAt, finishedAt, message = "Exécution en attente.", runId;
        Integer exitCode;
        Counts counts;
        boolean cancelRequested, manualCleanupRequired;
        Long workerPid;
        String workerStartedAt, requestSha256;
        JsonNode result;
        State(String id, String profileId, String profileLabel, String project, String createdAt) {
            this.id = id; this.profileId = profileId; this.profileLabel = profileLabel; this.project = project; this.createdAt = createdAt;
        }
    }

    public ExecutionJobService(TestRankProperties application, ExecutionProperties configuration, ObjectMapper mapper) {
        this(application, configuration, mapper, new ExecutionProfileService(application, configuration, mapper));
    }
    @Autowired
    public ExecutionJobService(TestRankProperties application, ExecutionProperties configuration, ObjectMapper mapper, ExecutionProfileService profileStore) {
        this.application = application; this.configuration = configuration; this.mapper = mapper;
        this.profileStore = profileStore;
        recover();
    }

    private Path jobsRoot() { return application.homePath().resolve("data/processed/web-jobs").normalize(); }
    private Path database() { return application.homePath().resolve("data/processed/web-runs/shadow.sqlite").normalize(); }
    private Path evidence() { return application.homePath().resolve("data/processed/web-runs/evidence").normalize(); }
    private Path worker() { return application.homePath().resolve("ml/scripts/run_dashboard_job.py").normalize(); }
    private Path python() { return application.resolve(configuration.python()); }
    private Path directory(State state) { return jobsRoot().resolve(state.id); }
    private static String now() { return Instant.now().toString(); }
    private static ApiException failure(String message) { return new ApiException(503, "execution_unavailable", message); }
    private static ApiException missingJob() { return new ApiException(404, "job_not_found", "Cette exécution demandée est introuvable."); }

    private static void noLinks(Path path) throws IOException {
        for (Path current = path; current != null; current = current.getParent()) {
            if (!Files.exists(current, LinkOption.NOFOLLOW_LINKS)) continue;
            if (Files.isSymbolicLink(current)) throw new IOException("Linked execution path");
            if (!current.toRealPath().equals(current.toAbsolutePath().normalize())) throw new IOException("Aliased execution path");
        }
    }

    private JsonNode readJson(Path path, long maximum) throws IOException {
        noLinks(path);
        if (!Files.isRegularFile(path) || Files.size(path) <= 0 || Files.size(path) > maximum) throw new IOException("Invalid JSON evidence file");
        return mapper.readTree(Files.readAllBytes(path));
    }

    private Map<String, AllowedProfile> configuredProfiles() {
        Map<String, AllowedProfile> profiles = new LinkedHashMap<>();
        for (ExecutionProfileService.Input input : profileStore.inputs().values()) {
            String reason = recoveryBlocked == null ? profileStore.basicUnavailable(input) : recoveryBlocked;
            Profile profile = new Profile(input.id(), input.label(), input.description(), input.project(), input.repository(), input.javaHome(), input.classes(),
                    "shadow", input.offline(), reason == null, reason);
            profiles.put(input.id(), new AllowedProfile(profile, profileStore.worker(input)));
        }
        return profiles;
    }

    public synchronized void profileMutation(String profileId, Runnable commit) {
        if (states.values().stream().anyMatch(state -> state.profileId.equals(profileId) && (ACTIVE.contains(state.status) || ownedWorkerAlive(state)))) {
            throw ExecutionProfileService.conflict();
        }
        commit.run();
    }

    public synchronized List<Profile> profiles() { return configuredProfiles().values().stream().map(AllowedProfile::view).toList(); }
    public synchronized List<Job> jobs() {
        return states.values().stream().sorted(Comparator.comparing((State state) -> state.createdAt).reversed())
                .limit(50).map(state -> view(state, false)).toList();
    }
    private State state(String id) {
        try { if (!UUID.fromString(id).toString().equals(id)) throw missingJob(); }
        catch (IllegalArgumentException invalid) { throw missingJob(); }
        State state = states.get(id); if (state == null) throw missingJob(); return state;
    }
    public synchronized Job job(String id) { return view(state(id), true); }

    public synchronized Job start(String profileId) {
        if (closing) throw new ApiException(409, "execution_stopping", "Le serveur est en cours d'arrêt.");
        if (recoveryBlocked != null) throw failure(recoveryBlocked);
        AllowedProfile profile = configuredProfiles().get(profileId);
        if (profile == null) throw new ApiException(404, "profile_not_found", "Ce profil d'exécution n'est pas autorisé.");
        if (!profile.view().available()) throw failure(profile.view().unavailableReason());
        for (State previous : states.values()) {
            if (ACTIVE.contains(previous.status) || ownedWorkerAlive(previous)) throw new ApiException(409, "execution_active", "Une exécution est déjà active. Attends sa fin ou demande son annulation.");
            if (previous.profileId.equals(profileId) && previous.manualCleanupRequired) throw new ApiException(409, "execution_cleanup_required", "Une ancienne exécution de ce profil nécessite une vérification manuelle avant de recommencer.");
        }
        State state = new State(UUID.randomUUID().toString(), profileId, profile.view().label(), profile.view().project(), now());
        try {
            noLinks(jobsRoot()); Files.createDirectories(jobsRoot()); noLinks(jobsRoot());
            Path directory = directory(state); Files.createDirectory(directory);
            ObjectNode request = mapper.createObjectNode();
            request.put("schemaVersion", 1); request.put("jobId", state.id); request.put("testrankHome", application.homePath().toString());
            request.set("profile", profile.worker()); request.put("database", database().toString()); request.put("outputDir", evidence().resolve(state.id).toString()); request.put("timeoutSeconds", 300);
            byte[] bytes = mapper.writerWithDefaultPrettyPrinter().writeValueAsBytes(request);
            Files.write(directory.resolve("request.json"), bytes, StandardOpenOption.CREATE_NEW);
            state.requestSha256 = ModelService.sha256(bytes);
            persist(state); states.put(state.id, state);
            Job accepted = view(state, false);
            executor.submit(() -> execute(state));
            return accepted;
        } catch (IOException invalid) { throw failure("Impossible de préparer les fichiers de cette exécution."); }
    }

    public synchronized Job cancel(String id) {
        State state = state(id);
        if (!ACTIVE.contains(state.status)) return view(state, true);
        requestCancellation(state);
        return view(state, true);
    }
    private void requestCancellation(State state) {
        try {
            Path flag = directory(state).resolve("cancel.request");
            noLinks(flag);
            if (!Files.exists(flag)) Files.writeString(flag, now() + "\n", StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW);
            state.cancelRequested = true; state.status = "cancelling";
            state.message = "Annulation demandée. Le superviseur vérifie l'arrêt de ses processus.";
            persist(state);
        } catch (IOException failure) { throw failure("Impossible d'enregistrer la demande d'annulation."); }
    }

    private void execute(State state) {
        Process process = null;
        try {
            synchronized (this) {
                if (state.cancelRequested) {
                    state.status = "cancelled"; state.finishedAt = now(); state.message = "Exécution annulée avant son lancement."; persist(state); return;
                }
                state.status = "running"; state.startedAt = now(); state.message = "Maven est supervisé localement en mode observation.";
                persist(state);
            }
            noLinks(worker()); noLinks(python());
            if (!Files.isRegularFile(worker()) || !Files.isRegularFile(python())) throw new IOException("Missing configured worker");
            verifyRequest(state);
            ProcessBuilder builder = new ProcessBuilder(python().toString(), "-B", worker().toString(), "--request",
                    directory(state).resolve("request.json").toString(), "--job-dir", directory(state).toString());
            builder.directory(application.homePath().toFile()).redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.appendTo(directory(state).resolve("worker.log").toFile()));
            builder.environment().put("PYTHONIOENCODING", "utf-8"); builder.environment().put("PYTHONUNBUFFERED", "1");
            process = builder.start();
            synchronized (this) {
                state.workerPid = process.pid(); state.workerStartedAt = process.toHandle().info().startInstant().map(Instant::toString).orElse(null); persist(state);
            }
            int exit = process.waitFor();
            synchronized (this) {
                state.exitCode = exit; state.finishedAt = now();
                JsonNode result = readResult(state);
                applyResult(state, result); persist(state);
            }
        } catch (Exception failure) {
            if (failure instanceof InterruptedException) Thread.currentThread().interrupt();
            synchronized (this) {
                state.status = failure instanceof InterruptedException ? "interrupted" : "failed";
                state.finishedAt = now(); state.manualCleanupRequired = process != null;
                state.message = process == null ? "Le superviseur n'a pas pu démarrer. Consulte son journal."
                        : "Le superviseur s'est terminé sans résultat exploitable. Vérifie ses processus avant de relancer ce profil.";
                if (process != null && process.isAlive()) {
                    try { requestCancellation(state); } catch (ApiException ignored) { /* The persisted cleanup guard remains conservative. */ }
                    state.status = "interrupted";
                }
                try { persist(state); } catch (IOException ignored) { /* Never kill unconfirmed descendants because metadata failed. */ }
            }
        }
    }

    private void verifyRequest(State state) throws IOException {
        Path request = directory(state).resolve("request.json");
        JsonNode document = readJson(request, 2 * 1024 * 1024);
        if (!state.id.equals(document.path("jobId").asText()) || !state.profileId.equals(document.path("profile").path("id").asText())
                || !state.requestSha256.equals(ModelService.sha256(Files.readAllBytes(request)))) throw new IOException("Execution request changed");
    }
    private JsonNode readResult(State state) throws IOException {
        verifyRequest(state);
        JsonNode result = readJson(directory(state).resolve("result.json"), MAX_RESULT_BYTES);
        if (!result.isObject() || !result.path("schemaVersion").isIntegralNumber() || result.path("schemaVersion").asInt() != 1
                || !TERMINAL.contains(result.path("status").asText()) || !result.path("manualCleanupRequired").isBoolean()
                || !result.path("message").isTextual() || result.path("message").asText().length() > 5000
                || (result.has("jobId") && !state.id.equals(result.path("jobId").asText()))
                || !(result.path("summary").isNull() || result.path("summary").isObject())
                || !result.path("observations").isArray() || !(result.path("ranking").isNull() || result.path("ranking").isObject())) throw new IOException("Invalid worker result");
        JsonNode runId = result.path("runId");
        if (!(runId.isNull() || (runId.isTextual() && runId.asText().matches("[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")))) throw new IOException("Invalid captured run ID");
        counts(result.path("counts"));
        if (result.path("status").asText().equals("succeeded") && (state.exitCode == null || state.exitCode != 0
                || result.path("counts").path("failures").asLong() > 0 || result.path("counts").path("errors").asLong() > 0)) {
            throw new IOException("Successful result contradicts process exit or observed failures");
        }
        return result;
    }
    private static Counts counts(JsonNode node) throws IOException {
        if (node.isNull()) return null;
        for (String key : List.of("observations", "tests", "failures", "errors", "skipped")) {
            if (!node.path(key).isIntegralNumber() || !node.path(key).canConvertToLong() || node.path(key).asLong() < 0) throw new IOException("Invalid execution count");
        }
        long tests = node.path("tests").asLong(), failures = node.path("failures").asLong(), errors = node.path("errors").asLong(), skipped = node.path("skipped").asLong();
        if (failures > tests || errors > tests - failures || skipped > tests - failures - errors) throw new IOException("Contradictory execution counts");
        return new Counts(node.path("observations").asLong(), tests, failures, errors, skipped);
    }
    private static void applyResult(State state, JsonNode result) throws IOException {
        state.result = result; state.status = result.path("status").asText(); state.message = result.path("message").asText();
        state.runId = result.path("runId").isNull() ? null : result.path("runId").asText();
        state.counts = counts(result.path("counts")); state.manualCleanupRequired = result.path("manualCleanupRequired").booleanValue();
    }

    private Job view(State state, boolean details) {
        return new Job(state.id, state.profileId, state.profileLabel, state.project, state.status, state.createdAt, state.startedAt,
                state.finishedAt, state.exitCode, state.message, state.runId, state.counts, state.cancelRequested, state.manualCleanupRequired,
                details ? logTail(state) : "", details ? state.result : null);
    }
    private String logTail(State state) {
        Path log = directory(state).resolve("worker.log");
        try {
            noLinks(log); if (!Files.isRegularFile(log)) return "";
            try (var channel = Files.newByteChannel(log, StandardOpenOption.READ)) {
                channel.position(Math.max(0, channel.size() - 64 * 1024)); ByteBuffer buffer = ByteBuffer.allocate(64 * 1024);
                while (buffer.hasRemaining() && channel.read(buffer) > 0) { }
                return new String(buffer.array(), 0, buffer.position(), StandardCharsets.UTF_8);
            }
        } catch (IOException invalid) { return "Journal momentanément indisponible."; }
    }
    private void persist(State state) throws IOException {
        ObjectNode document = mapper.valueToTree(view(state, false)); document.put("schemaVersion", 1);
        if (state.workerPid == null) document.putNull("workerPid"); else document.put("workerPid", state.workerPid);
        document.put("workerStartedAt", state.workerStartedAt); document.put("requestSha256", state.requestSha256);
        Path temporary = directory(state).resolve("job-" + UUID.randomUUID() + ".tmp");
        noLinks(directory(state));
        Files.write(temporary, mapper.writerWithDefaultPrettyPrinter().writeValueAsBytes(document), StandardOpenOption.CREATE_NEW);
        try { Files.move(temporary, directory(state).resolve("job.json"), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING); }
        catch (AtomicMoveNotSupportedException unsupported) { Files.move(temporary, directory(state).resolve("job.json"), StandardCopyOption.REPLACE_EXISTING); }
    }
    private static boolean ownedWorkerAlive(State state) {
        if (state.workerPid == null) return false;
        return ProcessHandle.of(state.workerPid).filter(ProcessHandle::isAlive).map(handle ->
                state.workerStartedAt == null || handle.info().startInstant().map(Instant::toString).filter(state.workerStartedAt::equals).isPresent()).orElse(false);
    }

    private synchronized void recover() {
        if (!Files.exists(jobsRoot(), LinkOption.NOFOLLOW_LINKS)) return;
        try {
            noLinks(jobsRoot());
            try (var directories = Files.list(jobsRoot())) {
                List<Path> paths = directories.filter(Files::isDirectory).limit(1001).toList();
                if (paths.size() > 1000) throw new IOException("Too many saved jobs");
                for (Path directory : paths) {
                    String id = directory.getFileName().toString();
                    try { if (!UUID.fromString(id).toString().equals(id)) continue; } catch (IllegalArgumentException invalid) { continue; }
                    if (!Files.exists(directory.resolve("job.json"), LinkOption.NOFOLLOW_LINKS)) {
                        Path request = directory.resolve("request.json");
                        if (!Files.exists(request, LinkOption.NOFOLLOW_LINKS)) continue;
                        JsonNode pending = readJson(request, 2 * 1024 * 1024);
                        if (!id.equals(pending.path("jobId").asText())) throw new IOException("Unbound partial request");
                        State partial = new State(id, text(pending.path("profile"), "id", false), text(pending.path("profile"), "label", false),
                                text(pending.path("profile"), "project", false), Files.getLastModifiedTime(request).toInstant().toString());
                        partial.status = "interrupted"; partial.finishedAt = now(); partial.manualCleanupRequired = true;
                        partial.requestSha256 = ModelService.sha256(Files.readAllBytes(request));
                        partial.message = "La préparation de cette demande est incomplète. Vérifie ses preuves et ses processus avant de relancer le profil.";
                        persist(partial); states.put(id, partial); continue;
                    }
                    JsonNode node = readJson(directory.resolve("job.json"), 1024 * 1024);
                    if (!id.equals(node.path("id").asText()) || node.path("schemaVersion").asInt() != 1) throw new IOException("Invalid saved job");
                    State state = new State(id, text(node, "profileId", false), text(node, "profileLabel", false), text(node, "project", false), text(node, "createdAt", false));
                    state.status = text(node, "status", false);
                    if (!ACTIVE.contains(state.status) && !TERMINAL.contains(state.status)) throw new IOException("Unknown saved job status");
                    state.startedAt = nullableText(node, "startedAt"); state.finishedAt = nullableText(node, "finishedAt");
                    state.message = text(node, "message", true); state.runId = nullableText(node, "runId");
                    state.cancelRequested = node.path("cancelRequested").asBoolean(); state.manualCleanupRequired = node.path("manualCleanupRequired").asBoolean();
                    state.exitCode = node.path("exitCode").isInt() ? node.path("exitCode").intValue() : null;
                    state.workerPid = node.path("workerPid").isIntegralNumber() ? node.path("workerPid").longValue() : null;
                    state.workerStartedAt = nullableText(node, "workerStartedAt"); state.requestSha256 = text(node, "requestSha256", false);
                    state.counts = counts(node.path("counts"));
                    if (ACTIVE.contains(state.status)) {
                        boolean neverLaunched = state.status.equals("queued") && state.startedAt == null && state.workerPid == null;
                        state.status = "interrupted"; state.finishedAt = now(); state.manualCleanupRequired = !neverLaunched;
                        state.message = neverLaunched ? "Le serveur a redémarré avant le lancement de cette demande."
                                : "Le serveur a redémarré pendant cette exécution. L'arrêt de ses processus n'est pas confirmé : une vérification manuelle est nécessaire.";
                        persist(state);
                    } else if (Files.isRegularFile(directory.resolve("result.json")) && !(state.status.equals("failed") && state.manualCleanupRequired)) {
                        state.result = readResult(state);
                    }
                    states.put(id, state);
                }
            }
        } catch (IOException | RuntimeException invalid) {
            recoveryBlocked = "Les preuves d'une ancienne exécution sont illisibles. Les nouveaux lancements sont bloqués jusqu'à vérification du dossier des demandes ; l'historique reste consultable.";
        }
    }

    @PreDestroy public void close() {
        synchronized (this) {
            if (closing) return; closing = true;
            for (State state : states.values()) if (ACTIVE.contains(state.status)) {
                try { requestCancellation(state); }
                catch (ApiException failure) { state.manualCleanupRequired = true; }
            }
            executor.shutdown();
        }
        try { executor.awaitTermination(30, TimeUnit.SECONDS); }
        catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); }
        synchronized (this) {
            for (State state : states.values()) if (ACTIVE.contains(state.status)) {
                state.status = "interrupted"; state.manualCleanupRequired = true; state.finishedAt = now();
                state.message = "Le serveur s'arrête. L'annulation a été demandée ; l'arrêt des processus reste à confirmer.";
                try { persist(state); } catch (IOException ignored) { }
            }
        }
    }
    private static Set<String> fields(JsonNode object) {
        Set<String> fields = new HashSet<>(); object.fieldNames().forEachRemaining(fields::add); return fields;
    }
    private static String text(JsonNode node, String key, boolean emptyAllowed) throws IOException {
        JsonNode field = node.path(key);
        if (!field.isTextual() || field.textValue().length() > 5000 || (!emptyAllowed && field.textValue().isBlank())) throw new IOException("Invalid configured text");
        return field.textValue();
    }
    private static String nullableText(JsonNode node, String key) throws IOException { return node.path(key).isNull() ? null : text(node, key, true); }
}
