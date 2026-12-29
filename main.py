"""Desktop entrypoint (Tkinter). Delega ejecución a servicios del pipeline."""

import os
import warnings
from pathlib import Path

from openpyxl import load_workbook

from config import CONFIG
from core.jobs import create_job_dir
from models import EntradaCMPCustom, EntradaRetroactivo
from montos import GestorMontos
from processor_fechas import ProcesadorFechas
from readers import ExcelReader
from ui import DialogoUI
from ui_cmp import DialogoCMPCustom
from ui_launcher import LauncherUI
from ui_retroactivos import DialogoRetroactivos, DialogoMontosNuevos
from modules.activos.service import procesar_activos
from modules.cmp.service import procesar_cmp
from modules.cmp_custom.service import procesar_cmp_custom
from modules.retroactivos.service import procesar_retroactivos

warnings.filterwarnings('ignore', category=UserWarning)


def obtener_monto_cesta_ticket(ui, gestor):
    anio, mes_num = ProcesadorFechas.obtener_periodo_actual()
    mes_nombre = ProcesadorFechas.obtener_nombre_mes(mes_num)
    monto_actual = gestor.obtener_monto(anio, mes_num)
    if monto_actual is not None:
        monto_final = ui.verificar_monto_mes_actual(mes_nombre, anio, monto_actual)
    else:
        monto_final = ui.solicitar_monto_mes_nuevo(mes_nombre, anio)
    if monto_final is not None:
        gestor.registrar_monto(anio, mes_num, monto_final)
    return monto_final


def coordinar_retroactivos(ui, reader, wb_plantilla, gestor):
    anio_actual, _ = ProcesadorFechas.obtener_periodo_actual()
    dialogo = DialogoRetroactivos(ui.root, CONFIG.meses_abreviados, CONFIG.motivos_retroactivo, anio_actual)
    if dialogo.cancelado or not dialogo.resultado:
        return 0, []

    entradas = [EntradaRetroactivo(**e.__dict__) for e in dialogo.resultado]
    meses_necesarios = sorted({m for r in entradas for m in r.meses})
    faltantes = [m for m in meses_necesarios if not gestor.existe_monto(anio_actual, m)]
    if faltantes:
        dialogo_m = DialogoMontosNuevos(ui.root, faltantes, CONFIG.meses_abreviados, anio_actual)
        if dialogo_m.cancelado:
            return 0, []
        for m, val in dialogo_m.resultado.items():
            gestor.registrar_monto(anio_actual, m, val)

    res = procesar_retroactivos(reader, wb_plantilla, entradas, gestor, anio_actual)
    return res["procesados"], res["no_encontrados"]


def coordinar_cmp_custom(ui, wb_plantilla, output_dir: Path):
    dialogo = DialogoCMPCustom(ui.root)
    if dialogo.cancelado or not dialogo.resultado:
        return 0, [], None
    entradas = [EntradaCMPCustom(**e.__dict__) for e in dialogo.resultado]
    res = procesar_cmp_custom(wb_plantilla, entradas, output_dir=output_dir, usar_plantilla=True)
    no_en = [(e["cedula"], e["dependencia"]) for e in res.get("no_encontrados", [])]
    return res["procesados"], no_en, res.get("log_path")


def finalizar_proceso(reader, wb_plantilla, ui, n_activos, n_cmp, n_cmp_custom, n_retro, no_encontrados, info_desc_dias=None, no_en_cmp=None, ruta_log_cmp=None):
    if reader is not None:
        reader.cerrar()

    anio, mes_num = ProcesadorFechas.obtener_periodo_actual()
    mes_nombre = ProcesadorFechas.obtener_nombre_mes(mes_num)
    nombre_sugerido = f'ARAGUA PEDIDO DE TICKET {anio} {mes_nombre}.xlsx'
    nombre_salida = ui.solicitar_guardar_archivo(nombre_sugerido)
    if not nombre_salida:
        ui.mostrar_error("Guardado cancelado.")
        return

    try:
        wb_plantilla.save(nombre_salida)
        resumen = (f"📊 RESUMEN\nActivos: {n_activos}\nCMP: {n_cmp}\nCMP Custom: {n_cmp_custom}\nRetro: {n_retro}")
        if no_en_cmp:
            resumen += f"\nCMP Custom con error: {len(no_en_cmp)}"
            errores_fmt = [f"{c}@{d}" for c, d in no_en_cmp]
            resumen += f"\n❌ {', '.join(errores_fmt)}"
        if ruta_log_cmp:
            resumen += f"\n📄 Log CMP Custom: {ruta_log_cmp}"
        if info_desc_dias:
            resumen += (f"\nDesc. días: {info_desc_dias['procesados']} aplicados, "
                        f"{info_desc_dias['no_encontrados']} sin coincidencia "
                        f"(de {info_desc_dias['total_consolidado']})")
            if info_desc_dias.get('ruta_reporte'):
                resumen += f"\n📄 Reporte de cédulas no halladas: {info_desc_dias['ruta_reporte']}"
        if no_encontrados:
            resumen += f"\n\n⚠️ No encontrados: {', '.join(no_encontrados)}"
        ui.mostrar_exito_detallado(resumen)
        os.startfile(nombre_salida)
    except Exception as e:
        ui.mostrar_error(f"Error al guardar: {e}")


def main():
    print("Iniciando aplicación... seleccione los procesadores en la ventana.")
    ui = DialogoUI()
    try:
        launcher = LauncherUI(ui.root)
        if launcher.cancelado or not launcher.resultado:
            print("Proceso cancelado.")
            return
        flags = launcher.resultado

        gestor = GestorMontos(CONFIG.ruta_montos_retroactivos)
        ruta = ui.solicitar_archivo()
        if not ruta:
            return

        solo_cmp = flags['cmp_custom'] and not (flags['activos'] or flags['cmp'] or flags['retro'])
        reader = None
        monto = None
        wb_plantilla = load_workbook(CONFIG.plantilla_path)
        fecha_corte = ProcesadorFechas.calcular_fecha_corte()
        output_dir = Path.cwd()

        if not solo_cmp:
            monto = obtener_monto_cesta_ticket(ui, gestor)
            if not monto:
                return
            reader = ExcelReader(ruta)

        info_desc_dias = None
        n_activos = 0
        if flags['activos']:
            res = procesar_activos(reader, wb_plantilla, monto=float(monto), fecha_corte=fecha_corte, output_dir=output_dir)
            n_activos = res['procesados']
            info_desc_dias = res.get('descuento_dias')

        n_cmp = procesar_cmp(reader, wb_plantilla)['procesados'] if flags['cmp'] else 0

        if flags['cmp_custom']:
            if solo_cmp:
                # caso especial desktop: aplica sobre archivo procesado seleccionado
                wb_target = load_workbook(ruta)
                n_cmp_custom, no_en_cmp, ruta_log_cmp = coordinar_cmp_custom(ui, wb_target, output_dir)
                # guardar directo el archivo objetivo
                if n_cmp_custom or ruta_log_cmp:
                    nombre_salida = ui.solicitar_guardar_archivo(Path(ruta).name)
                    if nombre_salida:
                        wb_target.save(nombre_salida)
                        resumen = f"📊 RESUMEN\nCMP Custom: {n_cmp_custom}"
                        if no_en_cmp:
                            resumen += f"\nCMP Custom con error: {len(no_en_cmp)}"
                        if ruta_log_cmp:
                            resumen += f"\n📄 Log CMP Custom: {ruta_log_cmp}"
                        ui.mostrar_exito_detallado(resumen)
                        os.startfile(nombre_salida)
                wb_target.close()
                return
            else:
                n_cmp_custom, no_en_cmp, ruta_log_cmp = coordinar_cmp_custom(ui, wb_plantilla, output_dir)
        else:
            n_cmp_custom, no_en_cmp, ruta_log_cmp = 0, [], None

        n_retro, no_en_retro = coordinar_retroactivos(ui, reader, wb_plantilla, gestor) if flags['retro'] else (0, [])

        finalizar_proceso(reader, wb_plantilla, ui, n_activos, n_cmp, n_cmp_custom, n_retro, no_en_retro, info_desc_dias, no_en_cmp, ruta_log_cmp)
    except Exception as e:
        ui.mostrar_error(f"Error crítico: {e}")
    finally:
        ui.cerrar()


if __name__ == '__main__':
    main()
