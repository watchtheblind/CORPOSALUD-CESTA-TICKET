"""Gestión de montos históricos de cesta ticket (SQLite WAL)."""

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class GestorMontos:
    """Persistencia de montos por (anio, mes) con API compatible."""

    def __init__(self, ruta: str):
        self._ruta = Path(ruta)
        if self._ruta.suffix.lower() == '.json':
            self._db_path = self._ruta.with_suffix('.db')
            self._json_path = self._ruta
        else:
            self._db_path = self._ruta
            self._json_path = self._ruta.with_suffix('.json')
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.execute('PRAGMA journal_mode=WAL')
        self._conn.execute('PRAGMA synchronous=NORMAL')
        self._init_db()
        self._auto_migrate_if_needed()

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS montos (
                    anio TEXT NOT NULL,
                    mes TEXT NOT NULL,
                    monto REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (anio, mes)
                )
                '''
            )
            self._conn.commit()

    def _auto_migrate_if_needed(self) -> None:
        with self._lock:
            count = self._conn.execute('SELECT COUNT(*) FROM montos').fetchone()[0]
        if count == 0 and self._json_path.exists():
            self._migrate_from_json(self._json_path)

    def _migrate_from_json(self, ruta_json: Path) -> None:
        try:
            raw = json.loads(ruta_json.read_text(encoding='utf-8'))
        except Exception:
            return
        rows = []
        now = datetime.now(timezone.utc).isoformat()
        for anio, meses in (raw or {}).items():
            if not isinstance(meses, dict):
                continue
            for mes, monto in meses.items():
                if monto is None:
                    continue
                rows.append((str(anio), f"{int(mes):02d}", float(monto), now))
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                'INSERT OR REPLACE INTO montos(anio, mes, monto, updated_at) VALUES (?, ?, ?, ?)',
                rows,
            )
            self._conn.commit()

    def cargar_desde_disco(self):
        """Compat: recarga no-op (SQLite es fuente)."""
        return None

    def guardar_en_disco(self):
        """Compat: no-op (SQLite persiste por operación)."""
        return None

    def obtener_monto(self, anio: str, mes: str) -> Optional[float]:
        mes = f"{int(mes):02d}"
        with self._lock:
            row = self._conn.execute(
                'SELECT monto FROM montos WHERE anio=? AND mes=?',
                (str(anio), mes),
            ).fetchone()
        return float(row[0]) if row else None

    def existe_monto(self, anio: str, mes: str) -> bool:
        return self.obtener_monto(anio, mes) is not None

    def registrar_monto(self, anio: str, mes: str, monto: float):
        mes = f"{int(mes):02d}"
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                'INSERT INTO montos(anio, mes, monto, updated_at) VALUES (?, ?, ?, ?) '
                'ON CONFLICT(anio, mes) DO UPDATE SET monto=excluded.monto, updated_at=excluded.updated_at',
                (str(anio), mes, float(monto), now),
            )
            self._conn.commit()

    def meses_sin_monto(self, anio: str, hasta_mes: str) -> list[str]:
        faltantes = []
        for m in range(1, int(hasta_mes) + 1):
            mes_str = f"{m:02d}"
            if not self.existe_monto(anio, mes_str):
                faltantes.append(mes_str)
        return faltantes

    @property
    def get_datos(self):
        """Lectura compatible: dict anio -> {mes: monto}."""
        with self._lock:
            rows = self._conn.execute('SELECT anio, mes, monto FROM montos ORDER BY anio, mes').fetchall()
        datos: dict[str, dict[str, float]] = {}
        for anio, mes, monto in rows:
            datos.setdefault(str(anio), {})[str(mes)] = float(monto)
        return datos

    def close(self) -> None:
        with self._lock:
            self._conn.close()
