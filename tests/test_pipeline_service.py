"""Tests for pipeline service, output_dir isolation, and SyncTaskQueue."""

import dataclasses
from pathlib import Path

from openpyxl import load_workbook
import pytest

import config
from core.queue import SyncTaskQueue
from modules.pipeline import service as pipeline_service
from montos import GestorMontos


@pytest.fixture
def isolated_pipeline_env(tmp_path: Path, synthetic_template: Path, monkeypatch):
    """Redirect CONFIG, JOB_ROOT, and CWD to tmp_path so repo files are never touched."""
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    montos_db = tmp_path / "montos.db"

    g = GestorMontos(str(montos_db))
    g.registrar_monto("2026", "01", 2120.0)
    g.registrar_monto("2026", "02", 2200.0)
    g.close()

    patched_cfg = dataclasses.replace(
        config.CONFIG,
        plantilla_path=str(synthetic_template),
        ruta_montos_retroactivos=str(montos_db),
    )
    monkeypatch.setattr(config, "CONFIG", patched_cfg)
    monkeypatch.setattr(pipeline_service, "CONFIG", patched_cfg)
    monkeypatch.setattr("modules.activos.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.cmp.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.cmp_custom.service.CONFIG", patched_cfg)
    monkeypatch.setattr("modules.retroactivos.service.CONFIG", patched_cfg)
    monkeypatch.setattr("core.jobs.JOB_ROOT", jobs_dir)
    monkeypatch.setenv("TEMPLATE_PATH", str(synthetic_template))
    monkeypatch.chdir(tmp_path)

    return {"jobs_dir": jobs_dir, "tmp_path": tmp_path, "montos_db": montos_db}


def test_single_option_activos(isolated_pipeline_env, synthetic_libro: Path):
    res = pipeline_service.run_pipeline(
        synthetic_libro,
        {"options": {"activos": True}, "monto": 2500.0, "anio": "2026"},
        job_id="job-activos",
    )
    assert res["status"] == "completed"
    assert res["counts"]["activos"] == 2
    out_xlsx = isolated_pipeline_env["jobs_dir"] / "job-activos" / res["artifact_name"]
    assert out_xlsx.exists()
    wb = load_workbook(out_xlsx)
    try:
        assert wb["ACTIVOS"].cell(9, 2).value == "12345678"
        assert wb["ACTIVOS"].cell(10, 2).value == "87654321"
    finally:
        wb.close()


def test_single_option_cmp(isolated_pipeline_env, synthetic_libro: Path):
    res = pipeline_service.run_pipeline(
        synthetic_libro,
        {"options": {"cmp": True}, "anio": "2026"},
        job_id="job-cmp",
    )
    assert res["counts"]["cmp"] == 1
    out_xlsx = isolated_pipeline_env["jobs_dir"] / "job-cmp" / res["artifact_name"]
    wb = load_workbook(out_xlsx)
    try:
        assert wb["CMP"].cell(9, 3).value == "11223344"
    finally:
        wb.close()


def test_single_option_cmp_custom(isolated_pipeline_env, synthetic_libro: Path):
    res = pipeline_service.run_pipeline(
        synthetic_libro,
        {
            "options": {"cmp_custom": True},
            "entradas_cmp_custom": [
                {"cedula": "99999999", "dependencia": "HOSPITAL", "observaciones": "PERMISO"}
            ],
        },
        job_id="job-cmp-custom",
    )
    assert res["counts"]["cmp_custom"] == 0
    assert any("log_cmp_custom=" in w for w in res["warnings"])
    job_dir = isolated_pipeline_env["jobs_dir"] / "job-cmp-custom"
    logs = list(job_dir.glob("log_cmp_custom_*.txt"))
    assert len(logs) == 1


def test_single_option_retroactivos(isolated_pipeline_env, synthetic_libro: Path):
    res = pipeline_service.run_pipeline(
        synthetic_libro,
        {
            "options": {"retroactivos": True},
            "anio": "2026",
            "entradas_retroactivos": [
                {"cedula": "12345678", "motivo": "DEUDA PENDIENTE POR REACTIVACIÓN", "meses": ["01", "02"]}
            ],
        },
        job_id="job-retro",
    )
    assert res["counts"]["retroactivos"] == 1
    out_xlsx = isolated_pipeline_env["jobs_dir"] / "job-retro" / res["artifact_name"]
    wb = load_workbook(out_xlsx)
    try:
        assert wb["RETROACTIVOS"].cell(9, 3).value == "12345678"
    finally:
        wb.close()


def test_combined_four_option_pass_and_strict_output_dir_isolation(isolated_pipeline_env, synthetic_libro: Path):
    tmp_path = isolated_pipeline_env["tmp_path"]
    before_cwd_files = {p.name for p in tmp_path.iterdir()}

    res = pipeline_service.run_pipeline(
        synthetic_libro,
        {
            "options": {
                "activos": True,
                "cmp": True,
                "cmp_custom": True,
                "retroactivos": True,
            },
            "monto": 2500.0,
            "anio": "2026",
            "entradas_cmp_custom": [
                {"cedula": "12345678", "dependencia": "HOSPITAL CENTRAL", "observaciones": "SUSPENDIDO"}
            ],
            "entradas_retroactivos": [
                {"cedula": "12345678", "motivo": "DEUDA PENDIENTE POR REACTIVACIÓN", "meses": ["01"]}
            ],
        },
        job_id="job-all-4",
    )

    assert res["counts"]["activos"] == 2
    assert res["counts"]["cmp"] == 1
    assert res["counts"]["cmp_custom"] == 1
    assert res["counts"]["retroactivos"] == 1

    job_dir = isolated_pipeline_env["jobs_dir"] / "job-all-4"
    assert (job_dir / res["artifact_name"]).exists()
    assert len(list(job_dir.glob("log_cmp_custom_*.txt"))) == 1

    # Verify zero files leaked into CWD (tmp_path)
    after_cwd_files = {p.name for p in tmp_path.iterdir()}
    assert after_cwd_files == before_cwd_files


def test_sync_task_queue_fifo_ordering_and_exception_isolation():
    q = SyncTaskQueue()
    q.start()
    order: list[int] = []

    def ok_task(val: int) -> int:
        order.append(val)
        return val * 10

    def failing_task() -> None:
        order.append(-1)
        raise RuntimeError("boom")

    try:
        f1 = q.submit(ok_task, 1)
        f2 = q.submit(failing_task)
        f3 = q.submit(ok_task, 2)
        f4 = q.submit(ok_task, 3)

        assert f1.result(timeout=5) == 10
        with pytest.raises(RuntimeError, match="boom"):
            f2.result(timeout=5)
        assert f3.result(timeout=5) == 20
        assert f4.result(timeout=5) == 30
        assert order == [1, -1, 2, 3]
    finally:
        q.shutdown(wait=True)
