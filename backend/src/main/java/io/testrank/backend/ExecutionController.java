package io.testrank.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
import com.fasterxml.jackson.databind.deser.std.StdDeserializer;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.JsonToken;
import java.io.IOException;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
public class ExecutionController {
    private final ExecutionJobService service;
    public ExecutionController(ExecutionJobService service) { this.service = service; }

    @JsonDeserialize(using = StartRequestDeserializer.class)
    public record StartRequest(@NotBlank @Pattern(regexp = "[A-Za-z0-9][A-Za-z0-9_-]{0,63}") String profileId) {}
    public static class StartRequestDeserializer extends StdDeserializer<StartRequest> {
        public StartRequestDeserializer() { super(StartRequest.class); }
        @Override public StartRequest deserialize(JsonParser parser, DeserializationContext context) throws IOException {
            if (!parser.isExpectedStartObjectToken()) throw context.weirdStringException("", StartRequest.class, "Expected an object");
            String profile = null;
            while (parser.nextToken() != JsonToken.END_OBJECT) {
                if (parser.currentToken() != JsonToken.FIELD_NAME || !"profileId".equals(parser.currentName()) || profile != null) {
                    throw context.weirdStringException("", StartRequest.class, "Only one profileId is accepted");
                }
                if (parser.nextToken() != JsonToken.VALUE_STRING) throw context.weirdStringException("", StartRequest.class, "Expected a profile ID");
                profile = parser.getText();
            }
            return new StartRequest(profile);
        }
    }
    public record Profile(String id, String label, String description, String project, String repository,
                          String javaHome, List<String> classes, String mode, boolean offline,
                          boolean available, String unavailableReason) {}
    public record Counts(long observations, long tests, long failures, long errors, long skipped) {}
    public record Job(String id, String profileId, String profileLabel, String project, String status,
                      String createdAt, String startedAt, String finishedAt, Integer exitCode, String message,
                      String runId, Counts counts, boolean cancelRequested, boolean manualCleanupRequired,
                      String logText, JsonNode result) {}

    @GetMapping("/execution-profiles") public List<Profile> profiles() { return service.profiles(); }
    @GetMapping("/jobs") public List<Job> jobs() { return service.jobs(); }
    @GetMapping("/jobs/{id}") public Job job(@PathVariable String id) { return service.job(id); }
    @PostMapping(value = "/jobs", consumes = "application/json") @ResponseStatus(HttpStatus.ACCEPTED)
    public Job start(@Valid @RequestBody StartRequest request) { return service.start(request.profileId()); }
    @PostMapping(value = "/jobs/{id}/cancel", consumes = "application/json") @ResponseStatus(HttpStatus.ACCEPTED)
    public Job cancel(@PathVariable String id) { return service.cancel(id); }
}
