package io.testrank.maven;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.apache.maven.plugin.AbstractMojo;
import org.apache.maven.plugins.annotations.Mojo;
import org.apache.maven.plugins.annotations.Parameter;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URI;
import java.net.URL;
import java.util.HashSet;
import java.util.Set;
import java.util.regex.Pattern;

/** Retrieves the suggested order for a stored decision while Maven controls test execution. */
@Mojo(name = "rank", threadSafe = true, requiresProject = true)
public final class RankMojo extends AbstractMojo {
    private static final int TIMEOUT_MS = 1500;
    private static final int MAX_RESPONSE_BYTES = 2 * 1024 * 1024;
    private static final Pattern RUN_ID = Pattern.compile("[A-Za-z0-9][A-Za-z0-9_.-]{0,99}");
    private static final Pattern SHA256 = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern CLASS_NAME =
            Pattern.compile("[A-Za-z_$][A-Za-z0-9_$]*(?:\\.[A-Za-z_$][A-Za-z0-9_$]*)+");
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);

    /** Full URL of the TestRank ranking route. */
    @Parameter(property = "testrank.endpoint", defaultValue = "http://127.0.0.1:8765/rank")
    private String endpoint;

    /** ID of the stored test decision. */
    @Parameter(property = "testrank.runId")
    private String runId;

    /** SHA-256 of the stored test decision. */
    @Parameter(property = "testrank.decisionSha256")
    private String decisionSha256;

    /** Optional expected SHA-256 of the model. */
    @Parameter(property = "testrank.modelSha256")
    private String modelSha256;

    /** Optional expected SHA-256 of the registry snapshot. */
    @Parameter(property = "testrank.snapshotSha256")
    private String snapshotSha256;

    /** Skip this goal. */
    @Parameter(property = "testrank.skip", defaultValue = "false")
    private boolean skip;

    @Override
    public void execute() {
        if (skip) {
            getLog().info("[TestRank] shadow: desactive");
            return;
        }
        if (!matches(RUN_ID, runId) || !matches(SHA256, decisionSha256) ||
                (modelSha256 != null && !matches(SHA256, modelSha256)) ||
                (snapshotSha256 != null && !matches(SHA256, snapshotSha256))) {
            unavailable("reference de decision ou empreinte invalide");
            return;
        }
        try {
            JsonNode response = requestRank(rankUrl(endpoint));
            validateRank(response);
            JsonNode scores = response.path("scores");
            getLog().info("[TestRank] shadow: " + scores.size() + " classes, decision " + runId);
            getLog().info("[TestRank] modele=" + response.path("model_sha256").asText()
                    + " registre=" + response.path("snapshot_sha256").asText());
            for (int i = 0; i < scores.size(); i++) {
                JsonNode entry = scores.get(i);
                getLog().info("[TestRank] " + (i + 1) + ". " + entry.path("classname").asText()
                        + " score=" + entry.path("score").doubleValue());
            }
        } catch (RankUnavailable problem) {
            unavailable(problem.getMessage());
        } catch (IOException problem) {
            unavailable(problem.getClass().getSimpleName());
        }
    }

    private void unavailable(String reason) {
        getLog().warn("[TestRank] classement indisponible (" + reason + "). Maven poursuit les tests habituels.");
    }

    private static boolean matches(Pattern pattern, String value) {
        return value != null && pattern.matcher(value).matches();
    }

    private static URL rankUrl(String endpoint) throws IOException {
        URI uri;
        try {
            uri = URI.create(endpoint == null ? "" : endpoint);
        } catch (IllegalArgumentException invalid) {
            throw new RankUnavailable("adresse invalide");
        }
        if (!"http".equals(uri.getScheme()) || !"127.0.0.1".equals(uri.getHost())
                || !"/rank".equals(uri.getRawPath()) || uri.getRawQuery() != null
                || uri.getRawFragment() != null || uri.getRawUserInfo() != null
                || (uri.getPort() != -1 && (uri.getPort() < 1 || uri.getPort() > 65535))) {
            throw new RankUnavailable("adresse attendue http://127.0.0.1:port/rank");
        }
        return uri.toURL();
    }

    private JsonNode requestRank(URL url) throws IOException {
        ObjectNode document = JSON.createObjectNode();
        document.put("run_id", runId);
        document.put("decision_sha256", decisionSha256);
        byte[] body = JSON.writeValueAsBytes(document);

        HttpURLConnection connection = (HttpURLConnection) url.openConnection(Proxy.NO_PROXY);
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(TIMEOUT_MS);
            connection.setReadTimeout(TIMEOUT_MS);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream stream = connection.getOutputStream()) {
                stream.write(body);
            }

            int status = connection.getResponseCode();
            if (status != HttpURLConnection.HTTP_OK) {
                throw new RankUnavailable("HTTP " + status);
            }
            String contentType = connection.getContentType();
            if (contentType == null || !"application/json".equalsIgnoreCase(contentType.split(";", 2)[0].trim())) {
                throw new RankUnavailable("type de reponse inattendu");
            }
            byte[] response = readResponse(connection);
            try {
                return JSON.readTree(response);
            } catch (IOException malformed) {
                throw new RankUnavailable("JSON de classement invalide");
            }
        } finally {
            connection.disconnect();
        }
    }

    private static byte[] readResponse(HttpURLConnection connection) throws IOException {
        if (connection.getContentLengthLong() > MAX_RESPONSE_BYTES) {
            throw new RankUnavailable("reponse trop volumineuse");
        }
        long deadline = System.nanoTime() + TIMEOUT_MS * 1_000_000L;
        try (InputStream stream = connection.getInputStream();
             ByteArrayOutputStream buffer = new ByteArrayOutputStream()) {
            byte[] chunk = new byte[8192];
            int size;
            while ((size = stream.read(chunk)) != -1) {
                if (System.nanoTime() > deadline) {
                    throw new RankUnavailable("delai de lecture depasse");
                }
                if (size > MAX_RESPONSE_BYTES - buffer.size()) {
                    throw new RankUnavailable("reponse trop volumineuse");
                }
                buffer.write(chunk, 0, size);
            }
            return buffer.toByteArray();
        }
    }

    private void validateRank(JsonNode response) throws RankUnavailable {
        if (response == null || !response.isObject()) {
            throw new RankUnavailable("reponse de classement invalide");
        }
        JsonNode version = response.path("schema_version");
        if (!version.isIntegralNumber() || !version.canConvertToInt() || version.intValue() != 1
                || !runId.equals(response.path("run_id").textValue())
                || !decisionSha256.equals(response.path("decision_sha256").textValue())
                || !validDigest(response.path("model_sha256"), modelSha256)
                || !validDigest(response.path("snapshot_sha256"), snapshotSha256)) {
            throw new RankUnavailable("identite ou empreinte de reponse invalide");
        }

        JsonNode scores = response.path("scores");
        JsonNode order = response.path("order");
        if (!scores.isArray() || !order.isArray() || scores.size() == 0 || scores.size() > 1000
                || scores.size() != order.size()) {
            throw new RankUnavailable("liste de classes invalide");
        }
        Set<String> classes = new HashSet<>();
        double previous = 1.0;
        for (int i = 0; i < order.size(); i++) {
            String name = order.get(i).textValue();
            JsonNode score = scores.get(i).path("score");
            if (name == null || name.length() > 500 || !matches(CLASS_NAME, name) || !classes.add(name)
                    || !name.equals(scores.get(i).path("classname").textValue())
                    || !score.isNumber()) {
                throw new RankUnavailable("liste de classes ou score invalide");
            }
            double value = score.doubleValue();
            if (!Double.isFinite(value) || value < 0.0 || value > previous) {
                throw new RankUnavailable("score ou rang invalide");
            }
            previous = value;
        }
    }

    private static boolean validDigest(JsonNode node, String expected) {
        String digest = node.textValue();
        return matches(SHA256, digest) && (expected == null || expected.equals(digest));
    }

    private static final class RankUnavailable extends IOException {
        private RankUnavailable(String reason) {
            super(reason);
        }
    }
}
