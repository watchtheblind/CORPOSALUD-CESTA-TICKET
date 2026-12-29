# CORPOSALUD Cesta Ticket — FastAPI Modular Monolith v1

Sistema de automatización para procesar datos de nómina desde un **Libro de Carga** Excel y generar el reporte estandarizado de **Cesta Ticket** usando una plantilla Excel predefinida.

Milestone 1 expone el dominio mediante una **API FastAPI (v1)** headless, manteniendo como entrada alternativa la **aplicación de escritorio Tkinter** (`main.py`). La lógica de negocio vive en servicios Python reutilizables, sin dependencias de Tkinter.

## Arquitectura

El proyecto es un **modular monolith**: un único proceso FastAPI con slices de dominio separados, más un núcleo compartido y una cola síncrona para serializar el acceso al workbook.

```mermaid
flowchart LR
    Client[Cliente HTTP] --> App[app.py FastAPI]
    Desktop[main.py Desktop Tkinter] --> Services[modules/*/service.py]

    App --> Health[GET /health]
    App --> V1[api/v1.py /api/v1]
    V1 --> Auth[core/auth.py verify_token]
    V1 --> Metadata[core/metadata.py]
    V1 --> Template[core/template.py]
    V1 --> MontosRouter[modules/montos/router.py]
    V1 --> Jobs[core/jobs.py]
    V1 --> PipelineRouter[modules/pipeline/router.py]

    PipelineRouter --> Queue[core/queue.py SyncTaskQueue]
    Queue --> PipelineService[modules/pipeline/service.py]
    PipelineService --> Services

    Services --> Activos[modules/activos]
    Services --> Cmp[modules/cmp]
    Services --> CmpCustom[modules/cmp_custom]
    Services --> Retro[modules/retroactivos]
    Services --> Processors[processors_*.py + readers.py + writers.py]
    Services --> Models[models.py]

    MontosRouter --> Montos[montos.py GestorMontos]
    Montos --> SQLite[(SQLite WAL montos.db)]
    PipelineService --> Montos
    Template --> Files[(config/template.xlsx + backups)]
    Jobs --> JobFiles[(/tmp/cesta_jobs/&lt;job_id&gt;)]
```

### Slices del monolito modular

| Slice | Responsabilidad | Servicio / Router |
|---|---|---|
| `modules/activos` | Procesa filas activas hacia la hoja `ACTIVOS` y aplica descuento por días no laborados; genera reporte de no encontrados en el directorio de salida. | `activos/service.py`, `processors_activos.py`, `processor_descuento_dias.py` |
| `modules/cmp` | Procesa cuentas inactivas hacia la hoja `CMP` (cambio de modalidad de pago). | `cmp/service.py`, `processors_cmp.py` |
| `modules/cmp_custom` | Marca monto `0` y observaciones para cédulas indicadas; escribe `log_cmp_custom_<timestamp>.txt` en el directorio de salida. | `cmp_custom/service.py`, `processors_cmp_custom.py` |
| `modules/retroactivos` | Genera filas de `RETROACTIVOS` consultando montos históricos por mes. | `retroactivos/service.py`, `processors_retro.py` |
| `modules/montos` | Expone y persiste montos históricos por año/mes. | `modules/montos/router.py`, `montos.py` |
| `modules/pipeline` | Orquesta una pasada secuencial sobre un mismo workbook: `activos` → `descuento_dias` → `cmp` → `cmp_custom` → `retroactivos`. | `modules/pipeline/service.py`, `modules/pipeline/router.py` |

### Núcleo compartido

| Archivo | Responsabilidad |
|---|---|
| `app.py` | Entrypoint FastAPI, CORS, `/health`, `v1_router` y ciclo de vida del `SyncTaskQueue`. |
| `api/v1.py` | Router `/api/v1` protegido por `verify_token`; monta metadata, template, montos, jobs y pipeline. |
| `core/auth.py` | `VerifiedUser` y `verify_token` con `HTTPBearer(auto_error=False)` y comparación `hmac.compare_digest`. |
| `core/queue.py` | `SyncTaskQueue`: `queue.Queue` + un worker daemon + `concurrent.futures.Future`, orden FIFO. |
| `core/template.py` | Estado, descarga y reemplazo atómico de la plantilla Excel. |
| `core/jobs.py` | Directorios de jobs en `/tmp/cesta_jobs/<job_id>`, limpieza por TTL y descarga de artefactos. |
| `core/metadata.py` | `GET /health` público y metadata de dominio en `/api/v1/config/metadata`. |
| `models.py` | Dataclasses puras compartidas (`Empleado`, `EntradaCMPCustom`, `EntradaRetroactivo`). |
| `config/loader.py` | Carga y valida `config/campos.json`; resuelve rutas relativas contra la raíz del repo. |

### Secuencia de `POST /api/v1/process`

```mermaid
sequenceDiagram
    participant C as Cliente
    participant API as FastAPI /api/v1/process
    participant Q as SyncTaskQueue
    participant PS as PipelineService
    participant M as Slices de dominio
    participant J as JobStore (/tmp/cesta_jobs)
    participant T as Plantilla Excel

    C->>API: multipart file (UploadFile) + payload (JSON string)
    API->>API: verify_token + validación PipelinePayload (422 si inválido)
    API->>Q: submit(run_pipeline)
    Q->>PS: ejecuta FIFO en un único worker
    PS->>T: load_workbook(TEMPLATE_PATH o CONFIG.plantilla_path)
    PS->>J: crea job dir y archivos temporales de salida
    PS->>M: activos → descuento_dias → cmp → cmp_custom → retroactivos
    M-->>PS: conteos, warnings y artefactos .txt
    PS->>J: guarda workbook resultado (.xlsx)
    PS-->>Q: ProcessSummaryResponse
    Q-->>API: Future.result()
    API-->>C: 200 ProcessSummaryResponse
```

## API v1

Todos los endpoints bajo `/api/v1` requieren autenticación Bearer, salvo `GET /health`.

| Método | Ruta | Auth | Descripción |
|---|---|---|---|
| `GET` | `/health` | No | Liveness simple: `{"status": "ok"}`. |
| `GET` | `/api/v1/config/metadata` | Sí | Metadata de dominio: meses abreviados, motivos CMP/retroactivos, periodo actual (`anio`, `mes`), hojas y conteos de campos. |
| `GET` | `/api/v1/montos` | Sí | Devuelve todos los montos: `{"datos": {"2026": {"01": 19057.0}}}`. |
| `PUT` | `/api/v1/montos` | Sí | Registra/actualiza un monto. Body: `{"anio": "2026", "mes": "03", "monto": 17450}`. |
| `GET` | `/api/v1/template/status` | Sí | Estado de la plantilla: `exists`, `openpyxl_readable`, `valid`, hojas presentes/faltantes, `size_bytes`, `mtime`, `sha256`. |
| `PUT` | `/api/v1/template` | Sí | Reemplaza la plantilla vía multipart `file`. Valida `.xlsx` y hojas `ACTIVOS`, `CMP`, `RETROACTIVOS`; crea backup y hace swap atómico dentro de `SyncTaskQueue`. |
| `GET` | `/api/v1/template/download` | Sí | Descarga la plantilla activa. |
| `POST` | `/api/v1/process` | Sí | Ejecuta el pipeline. Multipart: `file` (Libro de Carga `.xlsx`) y `payload` (string JSON con `options`, `monto`/`monto_mes_actual`, `anio`, entradas). Devuelve `ProcessSummaryResponse`. |
| `GET` | `/api/v1/jobs/{job_id}/download` | Sí | Descarga el artefacto principal del job (workbook `.xlsx`). |
| `GET` | `/api/v1/jobs/{job_id}/artifacts/{artifact_name}` | Sí | Descarga un artefacto específico del job (por ejemplo `log_cmp_custom_*.txt` o `reporte_*.txt`). |

Ejemplo de `payload` para `POST /api/v1/process`:

```json
{
  "options": {
    "activos": true,
    "cmp": false,
    "cmp_custom": true,
    "retroactivos": false
  },
  "monto": 2500.0,
  "anio": "2026",
  "entradas_cmp_custom": [
    {"cedula": "12345678", "dependencia": "HOSPITAL CENTRAL", "observaciones": "PERMISO"}
  ],
  "entradas_retroactivos": [
    {"cedula": "12345678", "motivo": "DEUDA PENDIENTE POR REACTIVACIÓN", "meses": ["01"]}
  ]
}
```

- Si `activos` está activo y no se envía `monto` ni `monto_mes_actual`, se intenta leer el monto del periodo actual desde SQLite (`GestorMontos`). Si no existe, responde `422`.
- Si `retroactivos` está activo y falta algún monto histórico para los meses solicitados, responde `422`.

## Autenticación

La API usa un **Bearer token estático** configurado en `API_AUTH_TOKEN`.

- Cada request a `/api/v1/*` debe enviar `Authorization: Bearer <token>`.
- La comparación se hace con `hmac.compare_digest`.
- Si `API_AUTH_TOKEN` no está configurado, las rutas protegidas responden `401`.
- Escape hatch para entornos locales/pruebas: `API_AUTH_DISABLED=true` (acepta `1`, `true`, `yes`, `on`) permite pasar sin token.
- La dependencia es reemplazable en tests mediante `app.dependency_overrides`:

```python
from app import app
from core.auth import VerifiedUser, verify_token

app.dependency_overrides[verify_token] = lambda: VerifiedUser(
    subject="test-user", auth_disabled=False
)
```

## Variables de entorno

| Variable | Uso |
|---|---|
| `TEMPLATE_PATH` | Override de la ruta de la plantilla Excel. Si no se define, se usa `config/template.xlsx` resuelto desde la raíz del repo. Se usa tanto en los endpoints de plantilla como en el pipeline. |
| `API_AUTH_TOKEN` | Token esperado para `Authorization: Bearer <token>`. |
| `API_AUTH_DISABLED` | Si es `true`/`1`/`yes`/`on`, desactiva la validación Bearer (solo para desarrollo/pruebas). |

Variables opcionales adicionales: `CORS_ALLOW_ORIGINS` (lista separada por comas; por defecto orígenes locales explícitos), `CESTA_JOBS_DIR` (por defecto `/tmp/cesta_jobs`), `CESTA_JOB_TTL_SECONDS` (por defecto `3600`).

## Instalación y ejecución

Requisitos: Python 3.10+ (probado en Python 3.12) y dependencias de `requirements.txt`.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app --reload
```

La API queda en `http://127.0.0.1:8000`; la documentación OpenAPI en `/docs` y `/openapi.json`.

Pruebas:

```bash
python -m pytest -v
```

## Almacenamiento de montos

`montos.py` implementa `GestorMontos` sobre **SQLite en modo WAL**:

```sql
CREATE TABLE montos (
    anio TEXT NOT NULL,
    mes TEXT NOT NULL,
    monto REAL NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (anio, mes)
);
```

- Normaliza `mes` a dos dígitos (`"3"` → `"03"`).
- Usa `threading.Lock` para proteger la conexión compartida.
- Si la base está vacía al inicializar y existe `config/montos_retroactivos.json`, migra automáticamente los montos del JSON a SQLite una sola vez. Actualizaciones posteriores en SQLite no se sobrescriben con el JSON.
- Mantiene la API histórica compatible: `obtener_monto`, `existe_monto`, `registrar_monto`, `meses_sin_monto`, `get_datos`.

## Plantilla y archivos generados

- La plantilla se resuelve con `TEMPLATE_PATH` o `config/campos.json` → `valores_default.plantilla_path` (`config/template.xlsx`). Las rutas relativas se resuelven contra la raíz del repositorio.
- `PUT /api/v1/template` valida el archivo en un temporal antes de reemplazar, hace backup en `config/backups/template_<timestamp>.xlsx` (junto al directorio de la plantilla) y realiza un swap atómico dentro de `SyncTaskQueue`.
- Los jobs se guardan en `/tmp/cesta_jobs/<job_id>/`; los artefactos `.xlsx` y `.txt` (reportes/logs) se escriben allí, nunca en el CWD. La limpieza por TTL es oportunista.

## Entrada de escritorio (Tkinter)

`main.py` conserva los diálogos Tkinter (`ui.py`, `ui_launcher.py`, `ui_cmp.py`, `ui_retroactivos.py`) para selección de procesadores, carga de archivos, montos, CMP Custom y retroactivos. La ejecución de negocio se delega a `modules/activos`, `modules/cmp`, `modules/cmp_custom` y `modules/retroactivos` (`service.py`), igual que la API. La UI de escritorio requiere un entorno gráfico con Tkinter y un display disponible.
