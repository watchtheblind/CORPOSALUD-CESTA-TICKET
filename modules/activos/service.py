"""Servicio Activos (sin UI/Tkinter)."""

from datetime import datetime
from pathlib import Path

from config import CONFIG
from processor_descuento_dias import ProcesadorDescuentoDias
from processor_fechas import ProcesadorFechas
from processors_activos import ProcesadorEmpleado


def _ejecutar_pipeline(reader, ws, campos_cfg, ClaseProcesador, filtro_fn, **kwargs):
    from readers import PlantillaReader
    from writers import PlantillaWriter

    iterable = kwargs.pop('iterable', range(reader.fila_inicio_datos, reader.total_filas + 1))
    plantilla = PlantillaReader(ws, campos_cfg)
    writer = PlantillaWriter(ws, plantilla.indices)
    procesador = ClaseProcesador(reader=reader, idx_plantilla=plantilla.indices, **kwargs)

    procesados = 0
    no_encontrados = []
    for item in iterable:
        if isinstance(item, int):
            fila_datos = reader.leer_fila(item, 150)
        elif ClaseProcesador.__name__ == 'ProcesadorCMPCustom':
            fila_datos = procesador.buscar_fila(item.cedula, item.dependencia, 150)
        else:
            fila_datos = procesador.buscar_fila_por_cedula(item.cedula, 150)

        if fila_datos is None:
            if not isinstance(item, int):
                if ClaseProcesador.__name__ == 'ProcesadorCMPCustom':
                    no_encontrados.append((item.cedula, item.dependencia))
                else:
                    no_encontrados.append(item.cedula)
            continue

        if not reader.fila_tiene_cedula(fila_datos) or (filtro_fn and not filtro_fn(fila_datos, reader)):
            continue

        fila_destino = plantilla.fila_inicio_datos + procesados
        if ClaseProcesador.__name__ == 'ProcesadorRetroactivo':
            emp = procesador.procesar(fila_datos, item, procesados + 1, fila_destino, kwargs.get('anio'))
            writer.escribir_empleado(emp, fila_destino)
            writer.escribir_retroactivos(emp, fila_destino, CONFIG.meses_abreviados, kwargs.get('anio'))
        elif ClaseProcesador.__name__ == 'ProcesadorCMPCustom':
            emp = procesador.procesar(fila_datos, item, procesados + 1, fila_destino)
            writer.escribir_empleado(emp, fila_destino)
        else:
            emp = procesador.procesar(fila_datos, procesados + 1, fila_destino)
            writer.escribir_empleado(emp, fila_destino)
        procesados += 1

    if ClaseProcesador.__name__ in ('ProcesadorRetroactivo', 'ProcesadorCMPCustom'):
        return (procesados, no_encontrados)
    return procesados


def procesar_activos(reader, wb_plantilla, monto: float, fecha_corte: str | None = None, output_dir: str | Path | None = None):
    """Procesa hoja ACTIVOS y aplica descuento por días. Reporte siempre en output_dir."""
    fecha_corte = fecha_corte or ProcesadorFechas.calcular_fecha_corte()
    out = Path(output_dir) if output_dir else Path.cwd()
    out.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    ruta_reporte = out / f"reporte_{ts}.txt"

    def filtro(fila, rdr):
        return rdr.cuenta_esta_activa(fila, CONFIG.columna_cuenta_activa) and rdr.fila_esta_activa(fila)

    ws = wb_plantilla[CONFIG.nombres_hojas['activos']]
    procesados = _ejecutar_pipeline(reader, ws, CONFIG.campos, ProcesadorEmpleado, filtro,
                                    monto_base=monto, fecha_corte=fecha_corte)

    desc = ProcesadorDescuentoDias(CONFIG)
    info_desc = desc.aplicar(wb_plantilla, reader, ruta_reporte=str(ruta_reporte))
    # si no hubo no_encontrados, ProcesadorDescuentoDias no escribe archivo; limpia ruta vacía
    if not info_desc.get('ruta_reporte'):
        ruta_reporte = None
    else:
        ruta_reporte = Path(info_desc['ruta_reporte'])
    return {
        "procesados": procesados,
        "descuento_dias": info_desc,
        "reporte_path": str(ruta_reporte) if ruta_reporte else None,
    }
