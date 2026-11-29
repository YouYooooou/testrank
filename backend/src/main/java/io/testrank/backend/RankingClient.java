package io.testrank.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.stereotype.Service;

/** Only stored decision references are sent to the Python ranker. */
@Service
public class RankingClient {
    private final TestRankProperties properties;
    private final RegistryRepository registry;
    private final ObjectMapper mapper;
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2))
            .followRedirects(HttpClient.Redirect.NEVER).build();
    public RankingClient(TestRankProperties properties, RegistryRepository registry, ObjectMapper mapper) {
        this.properties = properties;
        this.registry = registry;
        this.mapper = mapper;
    }
    private URI endpoint(String path) {
        URI base = URI.create(properties.rankingUrl());
        if (!"http".equals(base.getScheme()) || !("127.0.0.1".equals(base.getHost()) || "localhost".equals(base.getHost()))
                || base.getRawUserInfo() != null || base.getRawQuery() != null || base.getRawFragment() != null
                || !(base.getPath().isEmpty() || base.getPath().equals("/"))) {
            throw unavailable();
        }
        return base.resolve(path);
    }
    public boolean available() {
        try {
            var request = HttpRequest.newBuilder(endpoint("/health")).timeout(Duration.ofSeconds(2)).GET().build();
            var response = client.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200 || response.body().length() > 65536) return false;
            JsonNode health = mapper.readTree(response.body());
            return "ok".equals(health.path("status").asText())
                    && properties.modelSha256().equals(health.path("model_sha256").asText())
                    && registry.snapshotSha256().equals(health.path("snapshot_sha256").asText());
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt(); return false;
        } catch (IOException | RuntimeException unavailable) { return false; }
    }
    public ApiDtos.Ranking replay(String id) {
        RegistryRepository.DecisionReference decision = registry.decision(id);
        if (!decision.scorable()) throw unscorable();
        String snapshot = registry.snapshotSha256();
        try {
            String body = mapper.writeValueAsString(Map.of("run_id", id, "decision_sha256", decision.sha256()));
            var request = HttpRequest.newBuilder(endpoint("/rank")).timeout(Duration.ofSeconds(5))
                    .header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body)).build();
            var response = client.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() == 422) throw unscorable();
            if (response.statusCode() != 200 || response.body().length() > 1_048_576) throw unavailable();
            JsonNode value = mapper.readTree(response.body());
            if (value.path("schema_version").asInt() != 1 || !id.equals(value.path("run_id").asText())
                    || !properties.modelSha256().equals(value.path("model_sha256").asText())
                    || !decision.sha256().equals(value.path("decision_sha256").asText())
                    || !snapshot.equals(value.path("snapshot_sha256").asText())
                    || !snapshot.equals(registry.snapshotSha256())
                    || !value.path("order").isArray() || !value.path("scores").isArray()) throw unavailable();
            List<String> order = new ArrayList<>();
            for (JsonNode name : value.path("order")) {
                if (!name.isTextual()) throw unavailable();
                order.add(name.textValue());
            }
            Set<String> candidates = new HashSet<>(decision.candidates());
            if (order.size() != decision.candidates().size() || new HashSet<>(order).size() != order.size()
                    || !new HashSet<>(order).equals(candidates)) throw unavailable();
            List<ApiDtos.Score> scores = new ArrayList<>();
            for (JsonNode score : value.path("scores")) {
                if (!score.path("classname").isTextual() || !score.path("score").isNumber()) throw unavailable();
                double number = score.path("score").doubleValue();
                if (!Double.isFinite(number) || number < 0 || number > 1) throw unavailable();
                scores.add(new ApiDtos.Score(score.path("classname").textValue(), number));
            }
            if (scores.size() != order.size()) throw unavailable();
            for (int i = 0; i < order.size(); i++) {
                if (!scores.get(i).classname().equals(order.get(i))
                        || (i > 0 && scores.get(i - 1).score() < scores.get(i).score())) throw unavailable();
            }
            return new ApiDtos.Ranking(id, properties.modelSha256(), decision.sha256(), snapshot,
                    List.copyOf(order), List.copyOf(scores), "replay", Instant.now().toString());
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt(); throw unavailable();
        } catch (IOException | IllegalArgumentException failure) { throw unavailable(); }
    }
    private static ApiException unavailable() {
        return new ApiException(503, "ranking_unavailable", "Le service de classement est indisponible ou sa réponse ne correspond pas aux preuves. Le registre reste consultable.");
    }
    private static ApiException unscorable() {
        return new ApiException(422, "score_unavailable", "Cette décision historique ne contient pas les informations nécessaires au modèle actuel. Ses résultats restent consultables.");
    }
}
