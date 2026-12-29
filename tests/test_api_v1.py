"""Integration tests for FastAPI v1 API endpoints."""

import dataclasses
import json
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
import pytest

import app as app_module
import config
from core.auth import VerifiedUser, verify_token
from montos import GestorMontos
from tests.conftest import build_synthetic_template


@pytest.fixture
def api_env(tmp_path: Path, synthetic_template: Path, monkeypatch):
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    montos_db = tmp_path / "montos.db"

    patched_cfg = dataclasses.replace(
        config.CONFIG,
        plantilla_path=str(synthetic_template),
        ruta_montos_retroactivos=str(montos_db),
    )
    monkeypatch.setattr(config, "CONFIG", patched_cfg)
    monkeypatch.setattr("core.metadata.CONFIG", patched_cfg)
    monkeypatch.setattr("core.template.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.montos.router.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.pipeline.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.activos.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.cmp.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.cmp_custom.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.retroactivos.service.CONFIG", patched_cfg)
    monkeypatch.setattr("core.jobs.JOB_ROOT", jobs_dir)
    monkeypatch.setenv("TEMPLATE_PATH", str(synthetic_template))
    monkeypatch.setenv("API_AUTH_TOKEN", "secret-test-token")
    monkeypatch.delenv("API_AUTH_DISABLED", raising=False)

    app_module.app.dependency_overrides.clear()
    with TestClient(app_module.app) as client:
        yield {
            "client": client,
            "headers": {"Authorization": "Bearer secret-test-token"},
            "jobs_dir": jobs_dir,
            "montos_db": montos_db,
            "template_path": synthetic_template,
            "tmp_path": tmp_path,
        }
    app_module.app.dependency_overrides.clear()


def test_health_open_and_v1_requires_bearer_token(api_env):
    client = api_env["client"]
    assert client.get("/health").status_code == 200

    assert client.get("/api/v1/config/metadata").status_code == 401
    assert client.get(
        "/api/v1/config/metadata",
        headers={"Authorization": "Bearer wrong-token"},
    ).status_code == 401

    ok = client.get("/api/v1/config/metadata", headers=api_env["headers"])
    assert ok.status_code == 200


def test_dependency_override_replaces_auth(api_env):
    client = api_env["client"]
    app_module.app.dependency_overrides[verify_token] = lambda: VerifiedUser(
        subject="override-user", auth_disabled=False
    )
    resp = client.get("/api/v1/montos")
    assert resp.status_code == 200


def test_config_metadata_returns_domain_metadata(api_env):
    resp = api_env["client"].get("/api/v1/config/metadata", headers=api_env["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert "meses_abreviados" in body
    assert "motivos_retroactivo" in body
    assert "motivos_cmp" in body
    assert "periodo_actual" in body
    assert "anio" in body["periodo_actual"] and "mes" in body["periodo_actual"]
    assert "plantilla_path" not in body
    assert "ruta_montos_retroactivos" not in body


def test_montos_get_and_put_persist_in_sqlite(api_env):
    client = api_env["client"]
    headers = api_env["headers"]

    r1 = client.get("/api/v1/montos", headers=headers)
    assert r1.status_code == 200
    assert r1.json() == {"datos": {}}

    r2 = client.put(
        "/api/v1/montos",
        headers=headers,
        json={"anio": "2026", "mes": "3", "monto": 3100.5},
    )
    assert r2.status_code == 200
    assert r2.json()["datos"]["2026"]["03"] == 3100.5

    r3 = client.get("/api/v1/montos", headers=headers)
    assert r3.status_code == 200
    assert r3.json()["datos"]["2026"]["03"] == 3100.5


def test_template_status_and_download(api_env):
    client = api_env["client"]
    headers = api_env["headers"]

    status_resp = client.get("/api/v1/template/status", headers=headers)
    assert status_resp.status_code == 200
    data = status_resp.json()
    assert data.get("valid") is True
    assert data["sha256"]
    assert data["size_bytes"] > 0
    assert set(data["required_sheets"]) == {"ACTIVOS", "CMP", "RETROACTIVOS"}

    dl_resp = client.get("/api/v1/template/download", headers=headers)
    assert dl_resp.status_code == 200
    wb = load_workbook(BytesIO(dl_resp.content))
    try:
        assert {"ACTIVOS", "CMP", "RETROACTIVOS"}.issubset(set(wb.sheetnames))
    finally:
        wb.close()


def test_template_put_rejects_corrupted_and_missing_sheets_and_accepts_valid(api_env):
    client = api_env["client"]
    headers = api_env["headers"]
    tpl_path: Path = api_env["template_path"]
    original_bytes = tpl_path.read_bytes()

    # 1. Corrupted xlsx
    bad_resp = client.put(
        "/api/v1/template",
        headers=headers,
        files={"file": ("corrupt.xlsx", b"not-a-zip-file", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_resp.status_code in (400, 422)
    assert tpl_path.read_bytes() == original_bytes

    # 2. Missing required sheets
    wb_missing = Workbook()
    wb_missing.active.title = "ACTIVOS"
    buf = BytesIO()
    wb_missing.save(buf)
    wb_missing.close()
    miss_resp = client.put(
        "/api/v1/template",
        headers=headers,
        files={"file": ("missing.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert miss_resp.status_code in (400, 422)
    assert tpl_path.read_bytes() == original_bytes

    # 3. Valid replacement creates backup in temp backups/
    new_tpl = build_synthetic_template(api_env["tmp_path"] / "new_tpl.xlsx")
    wb_new = load_workbook(new_tpl)
    wb_new["ACTIVOS"].cell(1, 1, "UPDATED_MARKER")
    buf_valid = BytesIO()
    wb_new.save(buf_valid)
    wb_new.close()

    ok_resp = client.put(
        "/api/v1/template",
        headers=headers,
        files={"file": ("valid.xlsx", buf_valid.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["backup_path"] is not None
    assert Path(body["backup_path"]).exists()
    assert str(api_env["tmp_path"]) in body["backup_path"]


def test_process_validation_errors(api_env, synthetic_libro: Path):
    client = api_env["client"]
    headers = api_env["headers"]
    libro_bytes = synthetic_libro.read_bytes()

    # Missing monto_mes_actual / monto when activos=True and absent from SQLite -> 422
    r_missing_monto = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", libro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"payload": json.dumps({"options": {"activos": True}})},
    )
    assert r_missing_monto.status_code == 422

    # Missing historical months in SQLite when retroactivos=True -> 422
    r_missing_retro = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", libro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={
            "payload": json.dumps({
                "options": {"activos": False, "retroactivos": True},
                "anio": "2026",
                "entradas_retroactivos": [{"cedula": "12345678", "motivo": "DEUDA", "meses": ["01", "02"]}],
            })
        },
    )
    assert r_missing_retro.status_code == 422


def test_process_success_and_job_downloads_and_path_traversal(api_env, synthetic_libro: Path):
    client = api_env["client"]
    headers = api_env["headers"]

    g = GestorMontos(str(api_env["montos_db"]))
    g.registrar_monto("2026", "01", 2100.0)
    g.close()

    payload = {
        "options": {"activos": True, "cmp_custom": True},
        "monto": 2500.0,
        "anio": "2026",
        "entradas_cmp_custom": [
            {"cedula": "99999999", "dependencia": "HOSPITAL", "observaciones": "PERMISO"}
        ],
    }
    resp = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", synthetic_libro.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"payload": json.dumps(payload)},
    )
    assert resp.status_code == 200
    summary = resp.json()
    job_id = summary["job_id"]
    assert summary["status"] == "completed"
    assert summary["counts"]["activos"] == 2

    # Download main xlsx
    dl = client.get(f"/api/v1/jobs/{job_id}/download", headers=headers)
    assert dl.status_code == 200
    wb = load_workbook(BytesIO(dl.content))
    try:
        assert wb["ACTIVOS"].cell(9, 2).value == "12345678"
    finally:
        wb.close()

    # Download generated .txt artifact (log_cmp_custom_*.txt)
    job_dir = api_env["jobs_dir"] / job_id
    txt_files = list(job_dir.glob("*.txt"))
    assert len(txt_files) >= 1
    art_resp = client.get(f"/api/v1/jobs/{job_id}/artifacts/{txt_files[0].name}", headers=headers)
    assert art_resp.status_code == 200
    assert "LOG CMP CUSTOM" in art_resp.text

    # Path traversal rejection (HTTP + direct _resolve_job_artifact for dot segments)
    from fastapi import HTTPException
    from core.jobs import _resolve_job_artifact

    trav_job = client.get("/api/v1/jobs/..%2F..%2Fetc/download", headers=headers)
    assert trav_job.status_code in (400, 404)
    for bad_id in (".", "..", "../foo", "a/b"):
        with pytest.raises(HTTPException) as exc_info:
            _resolve_job_artifact(bad_id)
        assert exc_info.value.status_code == 400

    # artifact_name traversal against an existing artifact name should be rejected (400/404), not served (200)
    trav_art = client.get(f"/api/v1/jobs/{job_id}/artifacts/..%2F{txt_files[0].name}", headers=headers)
    assert trav_art.status_code in (400, 404)


def test_cors_does_not_combine_wildcard_origin_with_credentials():
    cors_mw = [m for m in app_module.app.user_middleware if "CORSMiddleware" in str(m.cls)]
    assert len(cors_mw) == 1
    kwargs = cors_mw[0].kwargs
    if "*" in kwargs.get("allow_origins", []):
        assert kwargs.get("allow_credentials") is False


def test_process_pipeline_validation_monto_mes_actual_and_sqlite_fallback(api_env, synthetic_libro: Path, monkeypatch):
    client = api_env["client"]
    headers = api_env["headers"]
    libro_bytes = synthetic_libro.read_bytes()

    # Invalid payload field types -> 422 via PipelinePayload validation
    bad_payload = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", libro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"payload": json.dumps({"options": {"activos": True}, "monto_mes_actual": -10})},
    )
    assert bad_payload.status_code == 422

    # monto_mes_actual accepted
    ok_explicit = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", libro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"payload": json.dumps({"options": {"activos": True}, "monto_mes_actual": 2750.0})},
    )
    assert ok_explicit.status_code == 200
    assert ok_explicit.json()["counts"]["activos"] == 2

    # Fallback to SQLite current period when monto & monto_mes_actual omitted
    from processor_fechas import ProcesadorFechas
    anio_cur, mes_cur = ProcesadorFechas.obtener_periodo_actual()
    g = GestorMontos(str(api_env["montos_db"]))
    g.registrar_monto(anio_cur, mes_cur, 2900.0)
    g.close()

    ok_fallback = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", libro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"payload": json.dumps({"options": {"activos": True}})},
    )
    assert ok_fallback.status_code == 200
    assert ok_fallback.json()["counts"]["activos"] == 2

    # Verify TEMPLATE_PATH env is respected even if CONFIG.plantilla_path points to missing file
    bad_cfg = dataclasses.replace(config.CONFIG, plantilla_path=str(api_env["tmp_path"] / "nonexistent.xlsx"))
    monkeypatch.setattr("modules.pipeline.service.CONFIG", bad_cfg)
    ok_tpl_env = client.post(
        "/api/v1/process",
        headers=headers,
        files={"file": ("libro.xlsx", libro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"payload": json.dumps({"options": {"activos": True}, "monto_mes_actual": 2750.0})},
    )
    assert ok_tpl_env.status_code == 200
