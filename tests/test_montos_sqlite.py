"""Tests for GestorMontos SQLite WAL persistence and JSON auto-migration."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from montos import GestorMontos


def test_sqlite_uses_wal_mode(tmp_path: Path):
    db_path = tmp_path / "montos.db"
    gestor = GestorMontos(str(db_path))
    try:
        conn = sqlite3.connect(str(db_path))
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        conn.close()
        assert mode.lower() == "wal"
    finally:
        gestor.close()


def test_crud_operations_and_month_normalization(tmp_path: Path):
    db_path = tmp_path / "montos.db"
    gestor = GestorMontos(str(db_path))
    try:
        assert gestor.existe_monto("2026", "1") is False
        assert gestor.obtener_monto("2026", "01") is None

        gestor.registrar_monto("2026", "1", 1250.5)
        gestor.registrar_monto("2026", "03", 1400.0)

        assert gestor.existe_monto("2026", "01") is True
        assert gestor.obtener_monto("2026", "1") == 1250.5
        assert gestor.obtener_monto("2026", "03") == 1400.0

        # Upsert overwrites existing month
        gestor.registrar_monto("2026", "01", 1300.0)
        assert gestor.obtener_monto("2026", "01") == 1300.0

        # Missing months up to April
        assert gestor.meses_sin_monto("2026", "04") == ["02", "04"]

        assert gestor.get_datos == {"2026": {"01": 1300.0, "03": 1400.0}}
    finally:
        gestor.close()


def test_one_time_json_migration_does_not_overwrite_later_db_updates(tmp_path: Path):
    json_path = tmp_path / "montos_retroactivos.json"
    json_path.write_text(
        json.dumps({"2025": {"11": 900.0, "12": 950.0}, "2026": {"01": 1000.0}}),
        encoding="utf-8",
    )

    gestor = GestorMontos(str(json_path))
    try:
        assert gestor.obtener_monto("2025", "11") == 900.0
        assert gestor.obtener_monto("2026", "01") == 1000.0

        # Update DB after migration
        gestor.registrar_monto("2026", "01", 2222.0)
        gestor.registrar_monto("2026", "02", 2500.0)
    finally:
        gestor.close()

    # Reopen from same json_path -> SQLite already populated, must NOT revert to JSON
    reopened = GestorMontos(str(json_path))
    try:
        assert reopened.obtener_monto("2026", "01") == 2222.0
        assert reopened.obtener_monto("2026", "02") == 2500.0
        assert reopened.obtener_monto("2025", "11") == 900.0
    finally:
        reopened.close()


def test_concurrent_reads_and_writes_without_errors_or_lost_updates(tmp_path: Path):
    db_path = tmp_path / "concurrent_montos.db"
    gestor = GestorMontos(str(db_path))
    try:
        def write_month(idx: int) -> None:
            anio = str(2000 + (idx // 12))
            mes = f"{(idx % 12) + 1:02d}"
            gestor.registrar_monto(anio, mes, float(idx + 100))

        def read_snapshot(_: int) -> dict:
            return gestor.get_datos

        with ThreadPoolExecutor(max_workers=8) as pool:
            write_futs = [pool.submit(write_month, i) for i in range(48)]
            read_futs = [pool.submit(read_snapshot, i) for i in range(24)]
            for f in write_futs:
                f.result(timeout=10)
            for f in read_futs:
                snap = f.result(timeout=10)
                assert isinstance(snap, dict)

        datos = gestor.get_datos
        total_entries = sum(len(meses) for meses in datos.values())
        assert total_entries == 48
        assert gestor.obtener_monto("2000", "01") == 100.0
        assert gestor.obtener_monto("2003", "12") == 147.0
    finally:
        gestor.close()
