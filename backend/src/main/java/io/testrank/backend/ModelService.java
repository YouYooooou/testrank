package io.testrank.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class ModelService {
    private final TestRankProperties properties;
    private final ObjectMapper mapper;
    public ModelService(TestRankProperties properties, ObjectMapper mapper) {
        this.properties = properties;
        this.mapper = mapper;
    }
    static String sha256(byte[] bytes) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes)); }
        catch (NoSuchAlgorithmException failure) { throw new IllegalStateException(failure); }
    }
    public ApiDtos.Model describe() {
        try {
            byte[] modelBytes = Files.readAllBytes(properties.resolve(properties.model()));
            String digest = sha256(modelBytes);
            if (!digest.equals(properties.modelSha256())) throw new IOException("Model digest mismatch");
            JsonNode model = mapper.readTree(modelBytes);
            if (!"pilot".equals(model.path("status").asText()) || !model.path("feature_names").isArray()) throw new IOException("Model format mismatch");
            byte[] splitBytes = Files.readAllBytes(properties.resolve(properties.split()));
            if (!sha256(splitBytes).equals(model.path("source_split_sha256").asText())) throw new IOException("Split digest mismatch");
            JsonNode split = mapper.readTree(splitBytes).path("partitions");
            if (!split.path("train").isArray() || !split.path("validation").isArray() || !split.path("test").isArray()) throw new IOException("Missing partitions");
            long train = model.path("training").path("rows").asLong(-1);
            long trainPositive = model.path("training").path("positive_rows").asLong(-1);
            if (train != split.path("train").size() || trainPositive != positives(split.path("train"))) throw new IOException("Training support mismatch");
            return new ApiDtos.Model("pilot", model.path("feature_names").size(), train, trainPositive,
                    split.path("validation").size(), split.path("test").size(), positives(split.path("validation")), positives(split.path("test")), digest,
                    List.of("Modèle pilote : les scores servent à comparer les classes et ne sont pas des probabilités validées.",
                            "Validation et test ne contiennent aucun échec observé : le rappel des échecs reste inconnu.",
                            "Les données sont rétrospectives et portent sur deux projets ; la généralisation reste à mesurer.",
                            "Aucun temps gagné en intégration continue n'a encore été démontré."));
        } catch (IOException | IllegalArgumentException failure) {
            throw new ApiException(503, "model_unavailable", "Le modèle ou son découpage de référence est indisponible ou incohérent.");
        }
    }
    private static long positives(JsonNode rows) {
        long count = 0;
        for (JsonNode row : rows) {
            if (!row.path("label").isIntegralNumber() || (row.path("label").asInt() != 0 && row.path("label").asInt() != 1)) {
                throw new IllegalArgumentException("Unknown label");
            }
            count += row.path("label").asInt();
        }
        return count;
    }
}
