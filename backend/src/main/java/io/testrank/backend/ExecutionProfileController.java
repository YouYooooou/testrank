package io.testrank.backend;

import static io.testrank.backend.ExecutionProfileService.*;

import java.util.Set;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
public class ExecutionProfileController {
    private final ExecutionProfileService profiles;
    private final ExecutionJobService jobs;
    public ExecutionProfileController(ExecutionProfileService profiles, ExecutionJobService jobs) { this.profiles = profiles; this.jobs = jobs; }
    @GetMapping("/execution-profile-configuration") public Configuration configuration() { return profiles.configuration(); }
    @PostMapping(value = "/execution-profiles/validate", consumes = "application/json")
    public Validation validate(@RequestBody String body) { return profiles.validate(profiles.input(profiles.request(body, INPUT_FIELDS))); }
    @PostMapping(value = "/execution-profiles", consumes = "application/json") @ResponseStatus(HttpStatus.CREATED)
    public Saved create(@RequestBody String body) {
        Edit edit = profiles.edit(body); return profiles.save(edit.profile().id(), edit, true, jobs::profileMutation);
    }
    @PutMapping(value = "/execution-profiles/{id}", consumes = "application/json")
    public Saved update(@PathVariable String id, @RequestBody String body) { return profiles.save(id, profiles.edit(body), false, jobs::profileMutation); }
    @DeleteMapping(value = "/execution-profiles/{id}", consumes = "application/json")
    public Revision delete(@PathVariable String id, @RequestBody String body) {
        return profiles.delete(id, profiles.revision(profiles.request(body, Set.of("revision"))), jobs::profileMutation);
    }
}
