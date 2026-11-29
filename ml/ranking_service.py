"""Serve rankings for decisions from a pinned, read-only TestRank snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import uvicorn

from .scripts.evaluate_comparisons import _decision
from .scripts.prospective_features import _check_registry
from .scripts.rank_tests import _check_model, score_decision
from .scripts.target_snapshot import file_sha256, readonly_snapshot


SHA256 = r"^[0-9a-f]{64}$"
RUN_ID = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$"
MAX_REQUEST_BYTES = 2048


class RankRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    run_id: str = Field(min_length=1, max_length=100, pattern=RUN_ID)
    decision_sha256: str = Field(min_length=64, max_length=64, pattern=SHA256)


class Score(BaseModel):
    classname: str
    score: float


class RankResponse(BaseModel):
    schema_version: int
    run_id: str
    model_sha256: str
    snapshot_sha256: str
    decision_sha256: str
    scores: list[Score]
    order: list[str]


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("Duplicate JSON field")
        fields[key] = value
    return fields


def _invalid_constant(value: str):
    raise ValueError(f"Invalid JSON constant: {value}")


async def _read_rank_request(request: Request) -> RankRequest:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "expected_application_json")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_REQUEST_BYTES:
            raise HTTPException(413, "request_too_large")
        body.extend(chunk)
    try:
        value = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_fields, parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        raise HTTPException(400, "invalid_json") from None
    try:
        return RankRequest.model_validate(value)
    except ValidationError:
        raise HTTPException(422, "invalid_decision_reference") from None


def _load_model(path: Path, expected: str) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Model SHA-256 differs from the configured digest")
    model = json.loads(raw)
    _check_model(model)
    if model.get("status") != "pilot":
        raise ValueError("Expected a pilot model")
    return model


def _load_decisions(path: Path, expected: str) -> dict[str, dict]:
    if file_sha256(path) != expected:
        raise ValueError("Snapshot SHA-256 differs from the configured digest")
    with readonly_snapshot(path) as database:
        _check_registry(database)
        rows = database.execute(
            "SELECT r.run_id, r.project, r.repository, r.head_sha, r.pom_sha256, r.begun_at, r.begun_at_ns, "
            "d.payload_sha256 FROM runs r JOIN decisions d ON r.run_id = d.run_id"
        )
        decisions = {
            row["run_id"]: {
                "run_id": row["run_id"], "payload_sha256": row["payload_sha256"],
                "payload": _decision(database, dict(row)),
            }
            for row in rows
        }
    if file_sha256(path) != expected:
        raise ValueError("Snapshot changed during service startup")
    return decisions


def create_app(model_path: Path, model_sha256: str, snapshot_path: Path, snapshot_sha256: str) -> FastAPI:
    """Load local artifacts once. Request data can only identify a stored decision."""
    if any(not re.fullmatch(SHA256, digest) for digest in (model_sha256, snapshot_sha256)):
        raise ValueError("Configured SHA-256 values must contain 64 lowercase hexadecimal characters")
    model = _load_model(model_path, model_sha256)
    decisions = _load_decisions(snapshot_path, snapshot_sha256)
    app = FastAPI(title="TestRank", version="1")

    @app.get("/health")
    def health():
        return {"status": "ok", "model_status": model["status"],
                "model_sha256": model_sha256, "snapshot_sha256": snapshot_sha256}

    @app.post(
        "/rank",
        response_model=RankResponse,
        openapi_extra={"requestBody": {"required": True, "content": {
            "application/json": {"schema": RankRequest.model_json_schema()},
        }}},
        responses={400: {"description": "Invalid JSON"}, 404: {"description": "Decision absent"},
                   409: {"description": "Different decision digest"}, 413: {"description": "Request too large"},
                   415: {"description": "Unsupported media type"}, 422: {"description": "Invalid or unscorable decision"}},
    )
    async def rank(request: Request):
        reference = await _read_rank_request(request)
        decision = decisions.get(reference.run_id)
        if decision is None:
            raise HTTPException(404, "decision_not_found")
        if decision["payload_sha256"] != reference.decision_sha256:
            raise HTTPException(409, "decision_sha256_mismatch")
        if decision["payload"] is None:
            raise HTTPException(422, "comparison_plan_missing")
        try:
            ranked = score_decision(model, decision)
        except ValueError:
            raise HTTPException(422, "decision_not_scoreable") from None
        return {"schema_version": 1, "model_sha256": model_sha256, "snapshot_sha256": snapshot_sha256, **ranked}

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--model-sha256", required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in 1..65535")
    try:
        app = create_app(args.model, args.model_sha256, args.snapshot, args.snapshot_sha256)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as exc:
        parser.exit(1, f"Ranking service startup failed: {exc}\n")
    uvicorn.run(app, host="127.0.0.1", port=args.port, timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
