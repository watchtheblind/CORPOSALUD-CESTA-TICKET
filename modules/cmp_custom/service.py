"""Servicio CMP Custom (sin UI)."""

from datetime import datetime
from pathlib import Path

from config import CONFIG
from models import EntradaCMPCustom


def _hoja_con_cedula(wb):
    from readers import limpiar_texto
    for ws in wb.worksheets:
        for r in range(1, min(20, ws.max_row) + 1):
            for c in range(1, min(60, ws.max_column) + 1):
                if limpiar_texto(ws.cell(r, c).value) == 'CEDULA':
                    return ws
    return None


def _hoja_activos(wb):
    from readers import limpiar_texto

    con_cedula = []
    for ws in wb.worksheets:
        for r in range(1, min(20, ws.max_row) + 1):
            fila = [limpiar_texto(ws.cell(r, c).value) for c in range(1, ws.max_column + 1)]
            if 'CEDULA' in fila:
                con_cedula.append(ws)
                break

    for ws in con_cedula:
        for r in range(1, min(20, ws.max_row) + 1):
            fila = [limpiar_texto(ws.cell(r, c).value) for c in range(1, ws.max_column + 1)]
            if 'CEDULA' in fila and any(v and 'MONTO' in v for v in fila) and any(v and 'OBSERVACIONES' in v for v in fila):
                return ws

    nombre = CONFIG.nombres_hojas.get('activos')
    if nombre in wb.sheetnames:
        return wb[nombre]
    return con_cedula[0] if con_cedula else None


def _hoja_cmp(wb):
    from readers import limpiar_texto
    for ws in wb.worksheets:
        if 'CMP' in limpiar_texto(ws.title):
            return ws
    return None


def _localizar_cedula(ws):
    from readers import limpiar_texto
    for r in range(1, min(20, ws.max_row) + 1):
        for c in range(1, min(60, ws.max_column) + 1):
            if limpiar_texto(ws.cell(r, c).value) == 'CEDULA':
                return c, r + 1
    raise ValueError("No se encontró la columna CEDULA.")


def _indice_nombre(ws, fila_cabecera, nombre):
    from readers import limpiar_texto
    objetivo = limpiar_texto(nombre)
    for c in range(1, ws.max_column + 1):
        valor = limpiar_texto(ws.cell(fila_cabecera, c).value)
        if valor and (valor == objetivo or objetivo in valor):
            return c
    return None


def _escribir_log_cmp_custom(entradas, n_procesados, no_encontrados, n_procesados_cmp, output_dir: Path):
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    ruta = output_dir / f"log_cmp_custom_{ts}.txt"
    no_encontradas_set = set(no_encontrados) if no_encontrados else set()
    claves_no = {(e.cedula, e.dependencia) for e in entradas if (e.cedula, e.dependencia) in no_encontradas_set}

    lineas = [
        "LOG CMP CUSTOM",
        "=" * 40,
        f"Total ingresadas: {len(entradas)}",
        f"Procesadas en ACTIVOS: {n_procesados}",
    ]
    if n_procesados_cmp:
        lineas.append(f"Procesadas en CMP: {n_procesados_cmp}")
    lineas.extend([
        f"Con error (no encontradas): {len(claves_no)}",
        "",
        "--- CÉDULAS PROCESADAS ---",
    ])
    for e in entradas:
        if (e.cedula, e.dependencia) not in claves_no:
            lineas.append(f"  {e.cedula} | {e.dependencia} | {e.observaciones}")
    lineas.extend(["", "--- CÉDULAS CON ERROR (no encontradas en ACTIVOS ni en CMP) ---"])
    for e in entradas:
        if (e.cedula, e.dependencia) in claves_no:
            lineas.append(f"  {e.cedula} | {e.dependencia}")
    ruta.write_text("\n".join(lineas), encoding='utf-8')
    return ruta


def procesar_cmp_custom(wb_plantilla, entradas: list[EntradaCMPCustom], output_dir: str | Path, usar_plantilla: bool = True):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    if not entradas:
        return {"procesados": 0, "no_encontrados": [], "log_path": None}

    wb = wb_plantilla
    ws = _hoja_activos(wb)
    if ws is None:
        raise ValueError("No se encontró hoja ACTIVOS válida en plantilla.")

    ws_cmp = _hoja_cmp(wb)
    indice_cmp = {}
    col_cmp_obs = None
    if ws_cmp is not None:
        col_cmp_cedula, fila_cmp_datos = _localizar_cedula(ws_cmp)
        col_cmp_obs = 14  # N
        for r in range(fila_cmp_datos, ws_cmp.max_row + 1):
            ced = ws_cmp.cell(r, col_cmp_cedula).value
            if ced is None or str(ced).strip() == '':
                continue
            indice_cmp.setdefault(str(ced).strip(), r)

    col_cedula, fila_datos = _localizar_cedula(ws)
    fila_cabecera = fila_datos - 1
    col_monto = _indice_nombre(ws, fila_cabecera, 'MONTO')
    col_obs = _indice_nombre(ws, fila_cabecera, 'OBSERVACIONES')
    if col_monto is None or col_obs is None:
        for r in range(1, min(20, ws.max_row) + 1):
            m = _indice_nombre(ws, r, 'MONTO')
            o = _indice_nombre(ws, r, 'OBSERVACIONES')
            if m is not None and o is not None:
                fila_cabecera, col_monto, col_obs = r, m, o
                fila_datos = r + 1
                break
    col_dep = _indice_nombre(ws, fila_cabecera, 'DEPENDENCIA')
    if col_monto is None or col_obs is None:
        raise ValueError("No se encontraron columnas MONTO y OBSERVACIONES en hoja ACTIVOS.")

    indice = {}
    for r in range(fila_datos, ws.max_row + 1):
        ced = ws.cell(r, col_cedula).value
        if ced is None or str(ced).strip() == '':
            break
        dep = ws.cell(r, col_dep).value if col_dep else None
        indice[(str(ced).strip(), str(dep or '').strip().upper())] = r

    procesados = 0
    procesados_cmp = 0
    no_encontrados = []
    for e in entradas:
        clave = (e.cedula.strip(), e.dependencia.strip().upper())
        r = indice.get(clave)
        if r is not None:
            ws.cell(r, col_monto, 0)
            if e.observaciones:
                ws.cell(r, col_obs, e.observaciones)
            procesados += 1
            continue
        r_cmp = indice_cmp.get(e.cedula.strip())
        if r_cmp is not None and ws_cmp is not None and col_cmp_obs:
            if e.observaciones:
                ws_cmp.cell(r_cmp, col_cmp_obs, e.observaciones)
            procesados_cmp += 1
            continue
        no_encontrados.append((e.cedula, e.dependencia))

    ruta_log = _escribir_log_cmp_custom(entradas, procesados, no_encontrados, procesados_cmp, out)
    return {
        "procesados": procesados + procesados_cmp,
        "no_encontrados": [{"cedula": c, "dependencia": d} for c, d in no_encontrados],
        "log_path": str(ruta_log),
    }
