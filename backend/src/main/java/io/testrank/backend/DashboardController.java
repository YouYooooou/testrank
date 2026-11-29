package io.testrank.backend;

import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class DashboardController {
    private final RegistryRepository registry;
    private final ModelService model;
    private final RankingClient ranking;
    public DashboardController(RegistryRepository registry, ModelService model, RankingClient ranking) {
        this.registry = registry; this.model = model; this.ranking = ranking;
    }
    @GetMapping("/overview") public ApiDtos.Overview overview() { return registry.overview(); }
    @GetMapping("/projects") public List<ApiDtos.Project> projects() { return registry.projects(); }
    @GetMapping("/runs") public ApiDtos.RunsPage runs(@RequestParam(defaultValue = "") String project,
            @RequestParam(defaultValue = "all") String status, @RequestParam(defaultValue = "") String query,
            @RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "12") int size) {
        return registry.runs(project, status, query, page, size);
    }
    @GetMapping("/runs/{id}") public ApiDtos.RunDetail detail(@PathVariable String id) { return registry.detail(id); }
    @GetMapping("/model") public ApiDtos.Model model() { return model.describe(); }
    @GetMapping("/health") public ApiDtos.Health health() {
        boolean available = registry.available();
        return new ApiDtos.Health(available ? "ok" : "degraded", available, ranking.available(), true);
    }
    @PostMapping("/runs/{id}/ranking") public ApiDtos.Ranking replay(@PathVariable String id) { return ranking.replay(id); }
}
