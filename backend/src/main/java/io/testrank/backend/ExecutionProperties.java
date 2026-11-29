package io.testrank.backend;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties(prefix = "testrank.execution")
public record ExecutionProperties(
        @DefaultValue("data/processed/application-web/execution-profiles.json") String profiles,
        @DefaultValue("data/processed/tools/rank-api-venv/Scripts/python.exe") String python) {}
