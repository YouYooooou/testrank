package io.testrank.maven;

import org.apache.maven.execution.MavenSession;
import org.apache.maven.artifact.DependencyResolutionRequiredException;
import org.apache.maven.project.MavenProject;
import org.apache.maven.model.Plugin;
import org.apache.maven.model.PluginExecution;
import org.codehaus.plexus.util.xml.Xpp3Dom;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.maven.plugin.AbstractMojo;
import org.apache.maven.plugin.MojoExecutionException;
import org.apache.maven.plugin.MojoFailureException;
import org.apache.maven.plugins.annotations.Mojo;
import org.apache.maven.plugins.annotations.Parameter;
import org.apache.maven.plugins.annotations.ResolutionScope;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Arrays;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Map;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** Creates a fresh decision and supervises a separate Maven test invocation. */
@Mojo(name = "run", requiresProject = true, requiresDirectInvocation = true,
        requiresDependencyResolution = ResolutionScope.TEST)
public final class RunMojo extends AbstractMojo {
    /** Exact absolute Python executable containing the ranking dependencies. */
    @Parameter(property = "testrank.python")
    private File python;

    /** TestRank checkout containing the Python supervisor. */
    @Parameter(property = "testrank.home")
    private File home;

    /** Stable project identity used to select admissible earlier observations. */
    @Parameter(property = "testrank.project", defaultValue = "${project.groupId}:${project.artifactId}")
    private String project;

    /** Optional explicit selection; otherwise discover standard JUnit 4 tests. */
    @Parameter(property = "testrank.classes")
    private String classes;

    /** shadow observes the proposed order; reorder applies it with JUnit 4. */
    @Parameter(property = "testrank.mode", defaultValue = "shadow")
    private String mode;

    @Parameter(property = "testrank.model")
    private File model;

    @Parameter(property = "testrank.modelSha256")
    private String modelSha256;

    @Parameter(property = "testrank.database")
    private File database;

    @Parameter(property = "testrank.outputDir")
    private File outputDir;

    @Parameter(property = "testrank.skip", defaultValue = "false")
    private boolean skip;

    @Parameter(defaultValue = "${project.basedir}", readonly = true, required = true)
    private File repository;

    @Parameter(defaultValue = "${maven.home}", readonly = true, required = true)
    private File mavenHome;

    @Parameter(defaultValue = "${java.home}", readonly = true, required = true)
    private File javaHome;

    @Parameter(defaultValue = "${session}", readonly = true, required = true)
    private MavenSession session;

    @Parameter(defaultValue = "${project}", readonly = true, required = true)
    private MavenProject mavenProject;

    @Override
    public void execute() throws MojoExecutionException, MojoFailureException {
        if (skip) {
            getLog().info("[TestRank] run: desactive");
            return;
        }
        requireDirectGoal();
        if (!"shadow".equals(mode) && !"reorder".equals(mode)) {
            throw new MojoFailureException("testrank.mode doit etre shadow ou reorder.");
        }
        if (python == null || !python.isAbsolute() || !python.isFile()) {
            throw new MojoFailureException("testrank.python doit designer un executable Python absolu existant.");
        }
        if (home == null || project == null || project.trim().isEmpty()) {
            throw new MojoFailureException("testrank.home et testrank.project sont requis.");
        }
        boolean automatic = classes == null;
        if (!automatic && classes.trim().isEmpty()) {
            throw new MojoFailureException("testrank.classes ne peut pas etre vide; omettre le parametre pour decouvrir les tests.");
        }
        Path script = home.toPath().toAbsolutePath().normalize().resolve("ml/scripts/run_maven_ranking.py");
        if (!Files.isRegularFile(script)) {
            throw new MojoFailureException("Superviseur TestRank introuvable: " + script);
        }
        boolean windows = System.getProperty("os.name", "").toLowerCase(Locale.ROOT).startsWith("windows");
        File maven = new File(mavenHome, windows ? "bin/mvn.cmd" : "bin/mvn");
        File selectedJavaHome = javaHome;
        if ("jre".equalsIgnoreCase(javaHome.getName()) && javaHome.getParentFile() != null
                && new File(javaHome.getParentFile(), windows ? "bin/javac.exe" : "bin/javac").isFile()) {
            selectedJavaHome = javaHome.getParentFile();
        }
        List<String> command = new ArrayList<>();
        command.add(python.getAbsolutePath());
        command.add("-B");
        command.add(script.toString());
        command.add("--repository");
        command.add(repository.getAbsolutePath());
        command.add("--project");
        command.add(project);
        if (automatic) {
            command.add("--discovery-config-base64");
            command.add(Base64.getEncoder().encodeToString(automaticDiscoveryConfiguration().getBytes(StandardCharsets.UTF_8)));
        } else {
            command.add("--tests");
            command.add(classes);
        }
        command.add("--maven");
        command.add(maven.getAbsolutePath());
        command.add("--java-home");
        command.add(selectedJavaHome.getAbsolutePath());
        command.add("--mode");
        command.add(mode);
        if (automatic || "reorder".equals(mode)) {
            try {
                command.add("--junit-classpath");
                command.add(String.join(File.pathSeparator, mavenProject.getTestClasspathElements()));
            } catch (DependencyResolutionRequiredException unavailable) {
                throw new MojoExecutionException("Classpath de test indisponible.", unavailable);
            }
        }
        if (session.getRequest().isOffline()) {
            command.add("--offline");
        }
        addPath(command, "--model", model);
        if (modelSha256 != null) {
            command.add("--model-sha256");
            command.add(modelSha256);
        }
        addPath(command, "--database", database);
        addPath(command, "--output-dir", outputDir);
        runSupervisor(command);
    }

    /** Scope is deliberately explicit: a filter must never silently lose tests. */
    private String automaticDiscoveryConfiguration() throws MojoFailureException, MojoExecutionException {
        if (session.getProjects().size() != 1 || !mavenProject.getModules().isEmpty()
                || !"jar".equals(mavenProject.getPackaging())) {
            throw explicitSelection("la decouverte vise un seul module Maven de type jar");
        }
        if (!session.getRequest().getActiveProfiles().isEmpty() || !session.getRequest().getInactiveProfiles().isEmpty()) {
            throw explicitSelection("les profils actives/desactives par la commande ne sont pas transmis au Maven enfant");
        }
        for (String property : session.getUserProperties().stringPropertyNames()) {
            if (!property.startsWith("testrank.") && !"style.color".equals(property)) {
                throw explicitSelection("la propriete Maven " + property + " pourrait changer la selection ou la compilation");
            }
        }
        for (String property : Arrays.asList("test", "groups", "excludedGroups", "skipTests",
                "skipExec", "maven.test.skip", "maven.test.skip.exec", "surefire.includes", "surefire.excludes",
                "surefire.includesFile", "surefire.excludesFile", "skipAfterFailureCount",
                "surefire.skipAfterFailureCount", "rerunFailingTestsCount", "surefire.rerunFailingTestsCount")) {
            if (mavenProject.getProperties().containsKey(property) || session.getSystemProperties().containsKey(property)) {
                throw explicitSelection("le POM ou la JVM definit la propriete de selection " + property);
            }
        }
        try {
            File base = repository.getCanonicalFile();
            if (!new File(base, "target").equals(new File(mavenProject.getBuild().getDirectory()).getCanonicalFile())
                    || !new File(base, "target/test-classes").equals(new File(mavenProject.getBuild().getTestOutputDirectory()).getCanonicalFile())
                    || !new File(base, "target/classes").equals(new File(mavenProject.getBuild().getOutputDirectory()).getCanonicalFile())
                    || mavenProject.getTestCompileSourceRoots().size() != 1
                    || !new File(base, "src/test/java").equals(new File(mavenProject.getTestCompileSourceRoots().get(0)).getCanonicalFile())) {
                throw explicitSelection("les repertoires de compilation doivent suivre la disposition Maven standard");
            }
            Plugin surefire = mavenProject.getPlugin("org.apache.maven.plugins:maven-surefire-plugin");
            if (surefire != null) {
                if (!surefire.getDependencies().isEmpty()) {
                    throw explicitSelection("Surefire declare un provider ou une dependance personnalise");
                }
                rejectSelectionConfiguration(surefire.getConfiguration());
                for (PluginExecution execution : surefire.getExecutions()) {
                    if (!"default-test".equals(execution.getId())
                            || (execution.getPhase() != null && !"test".equals(execution.getPhase()))
                            || !execution.getGoals().equals(Arrays.asList("test"))) {
                        throw explicitSelection("une execution Surefire personnalisee peut relancer les tests");
                    }
                    rejectSelectionConfiguration(execution.getConfiguration());
                }
            }
            // Parent/default-activated profiles are already merged in this model.
            Map<String, Object> config = new LinkedHashMap<>();
            config.put("policy_version", "junit4-default-surefire-discovery-v1");
            config.put("repository", base.getPath());
            config.put("test_output_directory", new File(base, "target/test-classes").getPath());
            config.put("selection", "default-surefire-junit4");
            config.put("pom_sha256", hex(MessageDigest.getInstance("SHA-256").digest(
                    Files.readAllBytes(new File(base, "pom.xml").toPath()))));
            return new ObjectMapper().writeValueAsString(config);
        } catch (IOException | NoSuchAlgorithmException failure) {
            throw new MojoExecutionException("Impossible de verifier la configuration de decouverte.", failure);
        }
    }

    private void rejectSelectionConfiguration(Object value) throws MojoFailureException {
        if (value == null) {
            return;
        }
        if (!(value instanceof Xpp3Dom)) {
            throw explicitSelection("la configuration Surefire est illisible");
        }
        Xpp3Dom config = (Xpp3Dom) value;
        for (String key : Arrays.asList("includes", "excludes", "includesFile", "excludesFile", "test",
                "groups", "excludedGroups", "suiteXmlFiles", "testClassesDirectory", "dependenciesToScan",
                "skip", "skipTests", "skipExec", "properties", "junitArtifactName", "testNGArtifactName",
                "skipAfterFailureCount", "rerunFailingTestsCount", "disableXmlReport")) {
            if (config.getChild(key) != null) {
                throw explicitSelection("Surefire configure " + key);
            }
        }
    }

    private MojoFailureException explicitSelection(String reason) {
        return new MojoFailureException("Decouverte automatique indisponible: " + reason
                + ". Fournir une selection explicite avec -Dtestrank.classes=classe1,classe2.");
    }

    private static String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder();
        for (byte value : bytes) {
            result.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        }
        return result.toString();
    }

    private void requireDirectGoal() throws MojoFailureException {
        List<String> goals = session.getRequest().getGoals();
        if (goals == null || goals.size() != 1 || !goals.get(0).matches(
                "(?:testrank|io\\.testrank:testrank-maven-plugin(?::[^:]+)?):run")) {
            throw new MojoFailureException("Appeler uniquement testrank:run; le superviseur lance lui-meme les tests Maven.");
        }
    }

    private static void addPath(List<String> command, String option, File value) {
        if (value != null) {
            command.add(option);
            command.add(value.getAbsolutePath());
        }
    }

    private void runSupervisor(List<String> command) throws MojoExecutionException, MojoFailureException {
        final Process process;
        try {
            ProcessBuilder builder = new ProcessBuilder(command).directory(repository).redirectErrorStream(true);
            builder.environment().put("PYTHONIOENCODING", "utf-8");
            builder.environment().put("PYTHONUNBUFFERED", "1");
            process = builder.start();
        } catch (IOException failure) {
            throw new MojoExecutionException("Impossible de lancer le superviseur TestRank.", failure);
        }
        AtomicReference<IOException> outputFailure = new AtomicReference<>();
        Thread output = new Thread(() -> {
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    getLog().info(line);
                }
            } catch (IOException failure) {
                outputFailure.set(failure);
            }
        }, "testrank-supervisor-output");
        output.setDaemon(true);
        output.start();
        try {
            process.getOutputStream().close();
            int exitCode = process.waitFor();
            output.join();
            if (exitCode != 0) {
                throw new MojoFailureException("Le superviseur TestRank a termine avec le code " + exitCode + ". Consulter les preuves indiquees ci-dessus.");
            }
            if (outputFailure.get() != null) {
                throw new MojoExecutionException("Lecture du journal TestRank interrompue.", outputFailure.get());
            }
        } catch (InterruptedException interrupted) {
            stopSupervisor(process);
            Thread.currentThread().interrupt();
            throw new MojoExecutionException("Supervision TestRank interrompue.", interrupted);
        } catch (IOException failure) {
            stopSupervisor(process);
            throw new MojoExecutionException("Impossible de fermer l'entree du superviseur TestRank.", failure);
        }
    }

    private static void stopSupervisor(Process process) {
        process.destroy();
        try {
            if (!process.waitFor(2, TimeUnit.SECONDS)) {
                process.destroyForcibly();
            }
        } catch (InterruptedException interrupted) {
            process.destroyForcibly();
            Thread.currentThread().interrupt();
        }
    }
}
