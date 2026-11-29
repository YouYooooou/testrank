package io.testrank.backend;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.channels.OverlappingFileLockException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.BiConsumer;
import org.springframework.stereotype.Service;

/** The same strict profile document is used by management and job submission. */
@Service
public class ExecutionProfileService {
    static final long MAX_BYTES = 1024 * 1024;
    static final Set<String> INPUT_FIELDS = Set.of("id", "label", "description", "project", "repository", "javaHome", "maven", "classes", "offline");
    private final TestRankProperties application;
    private final ExecutionProperties execution;
    private final ObjectMapper mapper;
    private final ObjectMapper strict;
    private final ProfilePreflight preflight;

    public record Input(String id, String label, String description, String project, String repository,
                        String javaHome, String maven, List<String> classes, boolean offline) {}
    public record ManagedProfile(String id, String label, String description, String project, String repository,
                                 String javaHome, String maven, List<String> classes, boolean offline,
                                 String mode, boolean available, String unavailableReason) {}
    public record Check(String key, String label, String status, String message) {}
    public record Validation(boolean valid, Input profile, List<Check> checks, String checkedAt) {}
    public record Configuration(String revision, List<ManagedProfile> profiles) {}
    public record Saved(String revision, ManagedProfile profile) {}
    public record Revision(String revision) {}
    public record Edit(String revision, Input profile) {}
    record Snapshot(String revision, byte[] bytes, List<Input> profiles) {}

    public ExecutionProfileService(TestRankProperties application, ExecutionProperties execution, ObjectMapper mapper) {
        this.application = application; this.execution = execution; this.mapper = mapper;
        this.strict = mapper.copy().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
        this.strict.getFactory().enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
        this.preflight = new ProfilePreflight(application, this);
    }
    Path path() { return application.resolve(execution.profiles()); }
    Path database() { return application.homePath().resolve("data/processed/web-runs/shadow.sqlite").normalize(); }
    Path evidence() { return application.homePath().resolve("data/processed/web-runs/evidence").normalize(); }
    static ApiException conflict() { return new ApiException(409, "profile_conflict", "La configuration a changé, le profil existe déjà ou une exécution l'utilise. Recharge la liste avant de recommencer."); }
    private static ApiException unavailable() { return new ApiException(503, "profile_configuration_unavailable", "La configuration locale des profils est illisible ou ne peut pas être sauvegardée. Le fichier existant est conservé."); }
    private static ApiException badRequest() { return new ApiException(400, "invalid_request", "Le document du profil contient des champs, types ou valeurs non autorisés."); }
    static Set<String> fields(JsonNode node) { Set<String> fields = new HashSet<>(); node.fieldNames().forEachRemaining(fields::add); return fields; }

    static void noLinks(Path path) throws IOException {
        for (Path current = path; current != null; current = current.getParent()) {
            if (!Files.exists(current, LinkOption.NOFOLLOW_LINKS)) continue;
            if (Files.isSymbolicLink(current) || !current.toRealPath().equals(current.toAbsolutePath().normalize())) throw new IOException("Linked or aliased profile path");
        }
    }
    private JsonNode parse(byte[] bytes) throws IOException {
        if (bytes.length == 0 || bytes.length > MAX_BYTES) throw new IOException("Profile document size limit");
        return strict.readTree(bytes);
    }
    JsonNode request(String body, Set<String> exactFields) {
        try {
            JsonNode node = parse(body.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            if (!node.isObject() || !fields(node).equals(exactFields)) throw new IOException("Unsupported request fields");
            return node;
        } catch (IOException invalid) { throw badRequest(); }
    }
    Input input(JsonNode node) {
        if (!node.isObject() || !fields(node).equals(INPUT_FIELDS) || !node.path("offline").isBoolean()
                || !node.path("classes").isArray() || node.path("classes").size() > 1000) throw badRequest();
        List<String> classes = new ArrayList<>();
        for (JsonNode name : node.path("classes")) {
            if (!name.isTextual() || name.textValue().length() > 500) throw badRequest();
            classes.add(name.textValue());
        }
        return new Input(text(node, "id"), text(node, "label"), text(node, "description"), text(node, "project"), text(node, "repository"),
                text(node, "javaHome"), text(node, "maven"), List.copyOf(classes), node.path("offline").booleanValue());
    }
    private static String text(JsonNode node, String field) {
        if (!node.path(field).isTextual() || node.path(field).textValue().length() > 2000) throw badRequest();
        return node.path(field).textValue();
    }
    Edit edit(String body) {
        JsonNode node = request(body, Set.of("revision", "profile"));
        return new Edit(revision(node), input(node.path("profile")));
    }
    String revision(JsonNode node) {
        String revision = text(node, "revision");
        if (!revision.matches("[0-9a-f]{64}")) throw badRequest();
        return revision;
    }
    List<String> syntax(Input input) {
        List<String> errors = new ArrayList<>();
        if (!input.id().matches("[A-Za-z0-9][A-Za-z0-9_-]{0,63}")) errors.add("L'identifiant doit contenir 1 à 64 lettres ASCII, chiffres, tirets ou soulignements.");
        if (input.label().isBlank() || input.label().length() > 2000) errors.add("Le libellé est requis.");
        if (input.project().isBlank() || input.project().length() > 200 || !input.project().equals(input.project().trim())) errors.add("Le projet est requis, sans espaces en début ou fin, et limité à 200 caractères.");
        if (input.repository().isBlank() || input.javaHome().isBlank() || input.maven().isBlank()) errors.add("Les chemins du dépôt, de Maven et du JDK sont requis.");
        if (input.classes().isEmpty() || input.classes().size() > 1000 || new HashSet<>(input.classes()).size() != input.classes().size()
                || input.classes().stream().anyMatch(name -> name.length() > 500 || !name.matches("[A-Za-z_$][A-Za-z0-9_$]*(?:\\.[A-Za-z_$][A-Za-z0-9_$]*)+"))) errors.add("Indique de 1 à 1 000 classes Java qualifiées et distinctes.");
        return errors;
    }
    Input resolved(Input input) {
        return new Input(input.id(), input.label(), input.description(), input.project(), application.resolve(input.repository()).toString(),
                application.resolve(input.javaHome()).toString(), application.resolve(input.maven()).toString(), input.classes(), input.offline());
    }
    Snapshot snapshot() {
        try {
            Path source = path(); noLinks(source);
            if (!Files.exists(source, LinkOption.NOFOLLOW_LINKS)) return new Snapshot(ModelService.sha256(new byte[0]), null, List.of());
            if (!Files.isRegularFile(source) || Files.size(source) > MAX_BYTES) throw new IOException("Unsupported profile file");
            byte[] bytes = Files.readAllBytes(source); JsonNode node = parse(bytes);
            if (!node.isObject() || !fields(node).equals(Set.of("schemaVersion", "profiles")) || !node.path("schemaVersion").isIntegralNumber()
                    || node.path("schemaVersion").intValue() != 1 || !node.path("profiles").isArray() || node.path("profiles").size() > 100) throw new IOException("Unsupported profile document");
            List<Input> profiles = new ArrayList<>(); Set<String> ids = new HashSet<>();
            for (JsonNode item : node.path("profiles")) {
                Input profile = input(item);
                if (!syntax(profile).isEmpty() || !ids.add(profile.id())) throw new IOException("Invalid configured profile");
                profiles.add(profile);
            }
            return new Snapshot(ModelService.sha256(bytes), bytes, List.copyOf(profiles));
        } catch (IOException | IllegalArgumentException | ApiException invalid) { throw unavailable(); }
    }
    Map<String, Input> inputs() {
        Map<String, Input> profiles = new LinkedHashMap<>();
        for (Input profile : snapshot().profiles()) profiles.put(profile.id(), resolved(profile));
        return profiles;
    }
    ObjectNode worker(Input input) { return mapper.valueToTree(resolved(input)); }
    String basicUnavailable(Input raw) {
        try {
            if (!syntax(raw).isEmpty()) return String.join(" ", syntax(raw));
            Input input = resolved(raw);
            if (List.of(input.repository(), input.javaHome(), input.maven()).stream().anyMatch(value -> value.length() > 2000)) return "Un chemin résolu dépasse la limite de 2 000 caractères du superviseur.";
            Path repo = Path.of(input.repository()), java = Path.of(input.javaHome()), maven = Path.of(input.maven());
            Path python = application.resolve(execution.python()), worker = application.homePath().resolve("ml/scripts/run_dashboard_job.py");
            for (Path path : List.of(repo, java, maven, python, worker, database(), evidence())) noLinks(path);
            if (!Files.isRegularFile(python)) return "L'interpréteur Python configuré est introuvable.";
            if (!Files.isRegularFile(worker)) return "Le superviseur d'exécution TestRank est introuvable.";
            if (!Files.isDirectory(repo) || !Files.isRegularFile(repo.resolve("pom.xml")) || !Files.exists(repo.resolve(".git"))) return "Le dépôt Java/Maven configuré est introuvable.";
            noLinks(repo.resolve("pom.xml"));
            if (!Files.isRegularFile(maven)) return "L'exécutable Maven configuré est introuvable.";
            String extension = System.getProperty("os.name", "").toLowerCase().startsWith("windows") ? ".exe" : "";
            if (!Files.isRegularFile(java.resolve("bin/java" + extension)) || !Files.isRegularFile(java.resolve("bin/javac" + extension))) return "Le JDK configuré est incomplet.";
            if (repo.startsWith(application.homePath().resolve("data/raw")) || database().startsWith(repo) || evidence().startsWith(repo)) return "Le dépôt et les sorties TestRank doivent utiliser des dossiers séparés, hors des données brutes.";
            if (database().equals(application.registryPath()) || (Files.exists(database()) && Files.exists(application.registryPath()) && Files.isSameFile(database(), application.registryPath()))) return "Le registre historique ne peut pas recevoir les nouvelles exécutions.";
            return null;
        } catch (IOException | IllegalArgumentException invalid) { return "Un chemin est invalide, lié ou utilise un alias non pris en charge."; }
    }
    ManagedProfile managed(Input input) {
        Input profile = resolved(input); String reason = basicUnavailable(profile);
        return new ManagedProfile(profile.id(), profile.label(), profile.description(), profile.project(), profile.repository(), profile.javaHome(),
                profile.maven(), profile.classes(), profile.offline(), "shadow", reason == null, reason);
    }
    public Configuration configuration() {
        Snapshot snapshot = snapshot(); return new Configuration(snapshot.revision(), snapshot.profiles().stream().map(this::managed).toList());
    }
    public Validation validate(Input profile) { return preflight.validate(profile); }

    public Saved save(String id, Edit edit, boolean creating, BiConsumer<String, Runnable> commitGuard) {
        if (!id.equals(edit.profile().id())) throw new ApiException(422, "profile_invalid", "L'identifiant d'un profil existant ne peut pas être modifié.");
        final ManagedProfile[] saved = new ManagedProfile[1];
        String revision = mutate(id, edit.revision(), edit.profile(), creating ? "create" : "update", commitGuard, saved);
        return new Saved(revision, saved[0]);
    }
    public Revision delete(String id, String revision, BiConsumer<String, Runnable> commitGuard) {
        return new Revision(mutate(id, revision, null, "delete", commitGuard, new ManagedProfile[1]));
    }
    private String mutate(String id, String expected, Input input, String operation, BiConsumer<String, Runnable> commitGuard, ManagedProfile[] saved) {
        Path source = path();
        try {
            noLinks(source); Files.createDirectories(source.getParent()); noLinks(source.getParent());
            Path lockPath = source.resolveSibling(source.getFileName() + ".lock"); noLinks(lockPath);
            try (FileChannel channel = FileChannel.open(lockPath, StandardOpenOption.CREATE, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
                FileLock lock;
                try { lock = channel.tryLock(); } catch (OverlappingFileLockException busy) { throw conflict(); }
                if (lock == null) throw conflict();
                try (lock) {
                    Snapshot current = snapshot();
                    if (!expected.equals(current.revision())) throw conflict();
                    boolean exists = current.profiles().stream().anyMatch(profile -> profile.id().equals(id));
                    if (operation.equals("create") && exists) throw conflict();
                    if (!operation.equals("create") && !exists) throw new ApiException(404, "profile_not_found", "Ce profil d'exécution est introuvable.");
                    // An active job owns its profile even when its capture lock
                    // would make the later read-only preflight fail validation.
                    commitGuard.accept(id, () -> {});
                    List<Input> profiles = new ArrayList<>(current.profiles());
                    if (input != null) {
                        Validation validation = validate(input);
                        if (!validation.valid()) throw new ApiException(422, "profile_invalid", "Le profil n'a pas passé les vérifications. Utilise la validation pour consulter les détails.");
                        Input normalized = validation.profile();
                        if (operation.equals("create")) profiles.add(normalized);
                        else profiles.replaceAll(profile -> profile.id().equals(id) ? normalized : profile);
                        saved[0] = managed(normalized);
                    } else profiles.removeIf(profile -> profile.id().equals(id));
                    if (profiles.size() > 100) throw new ApiException(422, "profile_invalid", "La configuration est limitée à 100 profils.");
                    byte[] next = mapper.writerWithDefaultPrettyPrinter().writeValueAsBytes(Map.of("schemaVersion", 1, "profiles", profiles));
                    if (next.length > MAX_BYTES) throw new ApiException(422, "profile_invalid", "La configuration est limitée à 1 Mio.");
                    commitGuard.accept(id, () -> replace(current, next));
                    return ModelService.sha256(next);
                }
            }
        } catch (IOException invalid) { throw unavailable(); }
    }
    private void replace(Snapshot current, byte[] next) {
        Path source = path();
        Path temporary = null;
        boolean temporaryCreated = false;
        try {
            noLinks(source);
            if (!snapshot().revision().equals(current.revision())) throw conflict();
            if (current.bytes() != null) {
                Path backups = source.getParent().resolve("backups"); noLinks(backups); Files.createDirectories(backups); noLinks(backups);
                Files.write(backups.resolve(source.getFileName() + "." + UUID.randomUUID() + ".json"), current.bytes(), StandardOpenOption.CREATE_NEW);
            }
            temporary = source.resolveSibling(source.getFileName() + "." + UUID.randomUUID() + ".tmp");
            try (FileChannel output = FileChannel.open(temporary, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
                temporaryCreated = true;
                java.nio.ByteBuffer buffer = java.nio.ByteBuffer.wrap(next);
                while (buffer.hasRemaining()) output.write(buffer);
                output.force(true);
            }
            if (!snapshot().revision().equals(current.revision())) throw conflict();
            // Refuse unsupported atomic replacement instead of risking a partial profile document.
            Files.move(temporary, source, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException invalid) { throw unavailable(); }
        finally {
            if (temporaryCreated && temporary != null) {
                try { Files.deleteIfExists(temporary); } catch (IOException ignored) { }
            }
        }
    }
}
