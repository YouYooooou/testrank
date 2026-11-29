package io.testrank.backend;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.http.converter.HttpMessageNotReadableException;

@RestControllerAdvice
public class ApiAdvice {
    @ExceptionHandler(ApiException.class)
    public ResponseEntity<ApiDtos.Error> api(ApiException failure) {
        return ResponseEntity.status(failure.status()).body(new ApiDtos.Error(failure.code(), failure.getMessage()));
    }
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    public ResponseEntity<ApiDtos.Error> invalidParameter(MethodArgumentTypeMismatchException failure) {
        return ResponseEntity.badRequest().body(new ApiDtos.Error("invalid_filter", "Les filtres ou la pagination sont invalides."));
    }
    @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class})
    public ResponseEntity<ApiDtos.Error> invalidBody(Exception failure) {
        return ResponseEntity.badRequest().body(new ApiDtos.Error("invalid_request", "Le profil demandé est invalide."));
    }
}
