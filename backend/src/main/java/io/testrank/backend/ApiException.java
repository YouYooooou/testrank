package io.testrank.backend;

public final class ApiException extends RuntimeException {
    private final int status;
    private final String code;
    public ApiException(int status, String code, String message) {
        super(message);
        this.status = status;
        this.code = code;
    }
    public int status() { return status; }
    public String code() { return code; }
    public static ApiException unavailable() {
        return new ApiException(503, "registry_unavailable", "Le registre TestRank est indisponible. Vérifie son chemin et son format.");
    }
    public static ApiException notFound() {
        return new ApiException(404, "run_not_found", "Cette exécution est introuvable.");
    }
}
