package io.testrank.backend;

import java.nio.file.Path;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "testrank")
public record TestRankProperties(String home, String registry, String rankingUrl, String model,
                                 String modelSha256, String split) {
    public Path homePath() { return Path.of(home).toAbsolutePath().normalize(); }
    public Path resolve(String path) {
        Path value = Path.of(path);
        return (value.isAbsolute() ? value : homePath().resolve(value)).toAbsolutePath().normalize();
    }
    public Path registryPath() { return resolve(registry); }
}
