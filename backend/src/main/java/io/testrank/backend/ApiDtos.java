package io.testrank.backend;

import com.fasterxml.jackson.annotation.JsonUnwrapped;
import java.util.List;

public final class ApiDtos {
    private ApiDtos() {}
    public record RunSummary(String id, String project, String commitSha, String startedAt, String finishedAt,
                             String state, String status, Integer exitCode, long reportCount, long classCount,
                             long testCount, long failures, long errors, long skipped, Double durationSeconds,
                             boolean decisionAvailable) {}
    public record Testcase(String name, String status, Double durationSeconds) {}
    public record Observation(String classname, long testCount, long failures, long errors, long skipped,
                              Double durationSeconds, String status, List<Testcase> testcases) {}
    public record RunDetail(@JsonUnwrapped RunSummary summary, String repository, String decisionSha256,
                            String decisionRecordedAt, String observedAvailableAt, List<String> candidateClasses,
                            List<Observation> observations, String mode) {}
    public record RunsPage(List<RunSummary> items, long total, int page, int size) {}
    public record Project(String id, String name, String owner, long runCount, long testCount,
                          long failureCount, long errorCount, long classObservationCount, String lastRunAt,
                          long failedRunCount) {}
    public record DailyActivity(String date, long runs, long tests, long failures, long errors) {}
    public record Source(String registryName, boolean readOnly) {}
    public record Overview(long projectCount, long runCount, long completedRunCount, long failedRunCount,
                           long noReportRunCount, long classObservationCount, long testCount,
                           long failureCount, long errorCount, long skippedCount,
                           List<RunSummary> recentRuns, List<DailyActivity> dailyActivity, Source source) {}
    public record Model(String status, int featureCount, long trainingRows, long positiveTrainingRows,
                        long validationRows, long testRows, long validationPositiveRows, long testPositiveRows,
                        String sha256, List<String> limitations) {}
    public record Health(String status, boolean registryAvailable, boolean rankingServiceAvailable, boolean readOnly) {}
    public record Score(String classname, double score) {}
    public record Ranking(String runId, String modelSha256, String decisionSha256, String snapshotSha256,
                          List<String> order, List<Score> scores, String kind, String calculatedAt) {}
    public record Error(String code, String message) {}
}
