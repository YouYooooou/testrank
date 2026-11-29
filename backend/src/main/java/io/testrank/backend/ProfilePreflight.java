package io.testrank.backend;

import static io.testrank.backend.ExecutionProfileService.*;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

/** Fixed, bounded, read-only Git probes. Maven and Java are never invoked. */
final class ProfilePreflight {
    private final TestRankProperties application;
    private final ExecutionProfileService profiles;
    ProfilePreflight(TestRankProperties application, ExecutionProfileService profiles) { this.application = application; this.profiles = profiles; }
    Validation validate(Input raw) {
        List<Check> checks = new ArrayList<>();
        List<String> errors = profiles.syntax(raw);
        checks.add(new Check("syntax", "Informations du profil", errors.isEmpty() ? "ok" : "error", errors.isEmpty() ? "Identifiant, projet et sélection de classes valides." : String.join(" ", errors)));
        Input normalized = null;
        if (errors.isEmpty()) {
            try {
                normalized = profiles.resolved(raw);
                String reason = profiles.basicUnavailable(normalized);
                checks.add(new Check("paths", "Dépôt et outils locaux", reason == null ? "ok" : "error", reason == null ? "Les chemins sont distincts et les fichiers Python, Maven et JDK sont présents. Aucun outil de test n'a été exécuté." : reason));
                if (reason == null) gitChecks(Path.of(normalized.repository()), checks);
            } catch (IllegalArgumentException invalid) { checks.add(new Check("paths", "Chemins locaux", "error", "Un chemin est invalide.")); }
        }
        checks.add(new Check("execution_scope", "Limites de cette validation", "warning", "Cette vérification ne compile pas le projet et n'exécute ni Maven ni Java. Les dépendances, les noms de classes et leur compatibilité réelle restent à vérifier lors d'une exécution."));
        boolean valid = checks.stream().noneMatch(check -> check.status().equals("error"));
        return new Validation(valid, valid ? normalized : null, List.copyOf(checks), Instant.now().toString());
    }
    private void gitChecks(Path repository, List<Check> checks) {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
        try {
            String root = git(repository, deadline, null, 0, "rev-parse", "--show-toplevel").text().trim();
            if (!Path.of(root).toRealPath().equals(repository)) throw new IOException("root");
            git(repository, deadline, null, 0, "ls-files", "--error-unmatch", "--", "pom.xml");
            checks.add(new Check("git_root", "Racine Git et POM suivi", "ok", "Le dépôt est une racine Git et son pom.xml est suivi."));
        } catch (IOException invalid) { checks.add(new Check("git_root", "Racine Git et POM suivi", "error", "Le dossier doit être la racine d'une copie Git contenant un pom.xml suivi.")); return; }
        try {
            String parent = git(repository, deadline, null, 0, "rev-parse", "--verify", "HEAD^1").text().trim();
            if (!parent.matches("[0-9a-f]{40}|[0-9a-f]{64}")) throw new IOException("parent");
            checks.add(new Check("git_parent", "Commit et parent", "ok", "Le commit courant possède un premier parent pour calculer le changement."));
        } catch (IOException invalid) { checks.add(new Check("git_parent", "Commit et parent", "error", "Le commit courant doit posséder un parent Git accessible.")); }
        try {
            String dirty = git(repository, deadline, null, 0, "status", "--porcelain=v1", "--untracked-files=no").text();
            String flags = git(repository, deadline, null, 0, "ls-files", "-v", "-z").text();
            GitResult sparse = git(repository, deadline, null, -1, "config", "--bool", "--get", "core.sparseCheckout");
            if (!dirty.isEmpty() || Arrays.stream(flags.split("\0")).anyMatch(entry -> !entry.isEmpty() && (Character.isLowerCase(entry.charAt(0)) || entry.charAt(0) == 'S'))
                    || !List.of(0, 1).contains(sparse.exit()) || sparse.text().trim().equals("true")) throw new IOException("tree");
            checks.add(new Check("git_tree", "Fichiers suivis propres", "ok", "L'index et les fichiers suivis sont propres, sans sparse checkout ni marqueur masquant des changements."));
        } catch (IOException invalid) { checks.add(new Check("git_tree", "Fichiers suivis propres", "error", "Valide ou restaure les changements suivis et désactive sparse checkout, assume-unchanged et skip-worktree avant d'exécuter.")); }
        try {
            if (!git(repository, deadline, null, 0, "ls-files", "--", "target").text().isEmpty()) throw new IOException("tracked target");
            String output = git(repository, deadline, "target/surefire-reports/.testrank-output-check\0", 0, "check-ignore", "-v", "-z", "--stdin").text();
            String[] parts = output.split("\0");
            if (parts.length < 4) throw new IOException("ignore output");
            Path rule = repository.resolve(parts[0]).normalize(); noLinks(rule);
            if (!rule.startsWith(repository) || !Files.isRegularFile(rule) || !rule.getFileName().toString().equals(".gitignore")) throw new IOException("external ignore");
            git(repository, deadline, null, 0, "ls-files", "--error-unmatch", "--", repository.relativize(rule).toString());
            checks.add(new Check("git_outputs", "Sorties Maven isolées", "ok", "target n'est pas suivi et les rapports Surefire sont exclus par un .gitignore suivi du dépôt."));
        } catch (IOException invalid) { checks.add(new Check("git_outputs", "Sorties Maven isolées", "error", "Retire target des fichiers suivis et ignore target/surefire-reports avec un .gitignore suivi dans ce dépôt.")); }
        try {
            String value = git(repository, deadline, null, 0, "rev-parse", "--git-path", "testrank-capture.lock").text().trim();
            Path lock = repository.resolve(value).normalize();
            if (Files.exists(lock, java.nio.file.LinkOption.NOFOLLOW_LINKS)) throw new IOException("capture lock");
            checks.add(new Check("capture_lock", "Verrou de capture", "ok", "Aucun verrou de capture TestRank n'est présent."));
        } catch (IOException invalid) { checks.add(new Check("capture_lock", "Verrou de capture", "error", "Un verrou de capture est présent ou n'a pas pu être contrôlé. Vérifie les processus propriétaires avant de relancer.")); }
    }
    private record GitResult(int exit, byte[] bytes) { String text() { return new String(bytes, StandardCharsets.UTF_8); } }
    private GitResult git(Path repository, long deadline, String input, int expected, String... arguments) throws IOException {
        List<String> command = new ArrayList<>(List.of("git", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-C", repository.toString()));
        command.addAll(List.of(arguments));
        long remaining = Math.min(TimeUnit.SECONDS.toMillis(3), TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime()));
        if (remaining <= 0) throw new IOException("Git validation deadline");
        Process process = new ProcessBuilder(command).redirectErrorStream(true).start();
        CompletableFuture<byte[]> output = CompletableFuture.supplyAsync(() -> {
            try { return process.getInputStream().readNBytes(2 * 1024 * 1024 + 1); }
            catch (IOException invalid) { throw new java.io.UncheckedIOException(invalid); }
        });
        try {
            try (var stream = process.getOutputStream()) { if (input != null) stream.write(input.getBytes(StandardCharsets.UTF_8)); }
            if (!process.waitFor(remaining, TimeUnit.MILLISECONDS)) throw new IOException("Git validation timeout");
            byte[] bytes = output.get(1, TimeUnit.SECONDS);
            if (bytes.length > 2 * 1024 * 1024 || (expected >= 0 && process.exitValue() != expected)) throw new IOException("Git validation failed");
            return new GitResult(process.exitValue(), bytes);
        } catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); throw new IOException("Git validation interrupted", interrupted); }
        catch (java.util.concurrent.ExecutionException | java.util.concurrent.TimeoutException invalid) { throw new IOException("Git validation output unavailable", invalid); }
        finally {
            if (process.isAlive()) { process.descendants().forEach(ProcessHandle::destroyForcibly); process.destroyForcibly(); }
            try { process.getInputStream().close(); } catch (IOException ignored) { }
        }
    }
}
