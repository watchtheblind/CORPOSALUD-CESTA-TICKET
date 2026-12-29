"""Shared test fixtures with strict tmp_path isolation."""

from pathlib import Path
from openpyxl import Workbook
import pytest


def build_synthetic_template(path: Path) -> Path:
    """Create a minimal valid template.xlsx with ACTIVOS, CMP, RETROACTIVOS sheets."""
    wb = Workbook()

    # ACTIVOS sheet
    ws_act = wb.active
    ws_act.title = "ACTIVOS"
    activos_headers = [
        "N°",
        "CEDULA",
        "APELLIDOS Y NOMBRES",
        "NACIONALIDAD (V/E)",
        "EDAD",
        "FECHA DE NACIMIENTO",
        "FECHA DE INGRESO",
        "AÑOS DE SERVICIO",
        "GENERO (M/F)",
        "CUENTA BANCARIA",
        "TIPO DE PERSONAL",
        "DENOMINACION DE CARGO",
        "HORARIO LABORAL",
        "CARGA HORARIA",
        "DEPENDENCIA",
        "ESTADO/REGION",
        "MONTO Bs. 40$",
        "OBSERVACIONES",
        "DESCUENTO POR FALTAS",
        "CANTIDAD DE DIGITO DE LA CUENTA",
        "ESPECIALIDAD",
    ]
    for col_idx, h in enumerate(activos_headers, start=1):
        ws_act.cell(row=8, column=col_idx, value=h)

    # CMP sheet
    ws_cmp = wb.create_sheet("CMP")
    cmp_headers = [
        "N°",
        "NACIONALIDAD (V/E)",
        "CEDULA",
        "APELLIDOS Y NOMBRES",
        "CUENTA BANCARIA",
        "TIPO DE PERSONAL",
        "FECHA DE INGRESO",
        "DENOMINACION DE CARGO",
        "CARGA HORARIA",
        "HORARIO LABORAL",
        "ESPECIALIDAD",
        "DEPENDENCIA",
        "ESTADO /REGION",
        "MOTIVO DEL CAMBIO DE MODALIDAD DE PAGO",
        "FECHA DESDE CUANDO ESTAN EN CAMBIO DE MODALIDAD DE PAGO",
        "CANTIDAD DE DIGITO DE LA CUENTA",
    ]
    for col_idx, h in enumerate(cmp_headers, start=1):
        ws_cmp.cell(row=8, column=col_idx, value=h)

    # RETROACTIVOS sheet
    ws_retro = wb.create_sheet("RETROACTIVOS")
    retro_headers = [
        "N°",
        "NACIONALIDAD (V/E)",
        "CEDULA",
        "APELLIDOS Y NOMBRES",
        "CUENTA BANCARIA",
        "TIPO DE PERSONAL",
        "FECHA DE INGRESO",
        "DENOMINACION DE CARGO",
        "CARGA HORARIA",
        "HORARIO LABORAL",
        "ESPECIALIDAD",
        "DEPENDENCIA",
        "ESTADO /REGION",
        "Ene 2026",
        "Feb 2026",
        "Mar 2026",
        "TOTAL GENERAL EN Bs A PAGAR EN TICKET",
        "MOTIVO DEL RETROACTIVO",
        "CANTIDAD DE DIGITO DE LA CUENTA",
    ]
    for col_idx, h in enumerate(retro_headers, start=1):
        ws_retro.cell(row=8, column=col_idx, value=h)

    wb.save(path)
    wb.close()
    return path


def build_synthetic_libro_carga(path: Path, include_inactive: bool = True) -> Path:
    """Create a minimal synthetic LIBRO CARGA .xlsx matching config/campos.json."""
    wb = Workbook()
    ws = wb.active
    ws.title = "CARGA"

    headers = [
        "CEDULA",
        "1ER NOMBRE",
        "2DO NOMBRE",
        "1ER APELLIDO",
        "2DO APELLIDO",
        "FECHA NAC.",
        "FECHA INGRESO",
        "SEXO",
        "CUENTA NOMINA",
        "TIPO EMPLEADO",
        "DESC. CARGO",
        "CARGA HORARIA",
        "NOMBRE CENTRO",
        "ESPECIALIDAD MÉD 1",
        "CUENTA ACTIVA",
        "FECHA INACTIVACIÓN",
        "101 SUELDO Y/O SALARIO",
        "117 DIF. DE SUELDO Y/O SALARIO",
        "179 DESC. DIA(S) NO LABORADO",
    ]
    ws.append(headers)

    # Row 2: Active employee with 0 days discount
    ws.append([
        "12345678",
        "JUAN",
        "CARLOS",
        "PEREZ",
        "GOMEZ",
        "1985-05-10",
        "2015-01-15",
        "M",
        "01020304050607080910",
        "FIJO",
        "MEDICO",
        "8",
        "HOSPITAL CENTRAL",
        "PEDIATRIA",
        "SI",
        None,
        500.0,
        0.0,
        0,
    ])

    # Row 3: Active employee with 15 days discount (for reporte/descuento_dias)
    ws.append([
        "87654321",
        "MARIA",
        "",
        "LOPEZ",
        "DIAZ",
        "1990-08-20",
        "2018-03-01",
        "F",
        "01020304050607080911",
        "CONTRATADO",
        "ENFERMERA",
        "6",
        "AMBULATORIO NORTE",
        "",
        "SI",
        None,
        400.0,
        0.0,
        15,
    ])

    if include_inactive:
        # Row 4: Inactive account employee (for CMP)
        ws.append([
            "11223344",
            "PEDRO",
            "",
            "RAMIREZ",
            "",
            "1980-01-01",
            "2010-06-01",
            "M",
            "01020304050607080912",
            "FIJO",
            "OBRERO",
            "8",
            "SEDE PRINCIPAL",
            "",
            "NO",
            "2026-01-10",
            300.0,
            0.0,
            0,
        ])

    wb.save(path)
    wb.close()
    return path


@pytest.fixture
def synthetic_template(tmp_path: Path) -> Path:
    return build_synthetic_template(tmp_path / "template.xlsx")


@pytest.fixture
def synthetic_libro(tmp_path: Path) -> Path:
    return build_synthetic_libro_carga(tmp_path / "libro_carga.xlsx")
