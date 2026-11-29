package io.testrank.backend;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;

@SpringBootApplication
@EnableConfigurationProperties({TestRankProperties.class, ExecutionProperties.class})
public class TestRankApplication {
    public static void main(String[] args) {
        SpringApplication.run(TestRankApplication.class, args);
    }
}
