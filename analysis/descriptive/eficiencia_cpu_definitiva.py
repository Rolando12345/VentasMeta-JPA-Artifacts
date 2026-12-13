# -*- coding: utf-8 -*-

"""
VentasMeta JPA - Auditoria definitiva de eficiencia CPU.

OBS-22 y OBS-23.

Procesamiento retrospectivo de las 720 ejecuciones.
Integracion temporal de CPU del proceso Java.
Memoria RSS expresada en MiB.

No ejecuta Spring Boot, MySQL ni k6.
No modifica los archivos originales.
"""

import csv
import json
import math
import hashlib
import statistics as st

from pathlib import Path
from datetime import datetime
from collections import defaultdict


# ============================================================
# CONFIGURACION
# ============================================================

BASE = Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-Experiment'

ENTRADA = (
    BASE /
    "auditoria_cientifica_20261127_131356" /
    "dataset_maestro.csv"
)

SALIDA = (
    BASE /
    "auditoria_cientifica" /
    (
        "eficiencia_cpu_" +
        datetime.now().strftime("%Y%m%d_%H%M%S")
    )
)

DURACION_ESPERADA = 60.0
INTERVALO_NOMINAL = 0.5

# Umbrales de auditoria retrospectiva.
# No constituyen criterios originales de exclusion.

COBERTURA_MINIMA = 0.99
INTERVALO_ALERTA = 1.5

TOTAL_ESPERADO = 720


# ============================================================
# UTILIDADES
# ============================================================

def sha256_archivo(ruta):

    h = hashlib.sha256()

    with ruta.open("rb") as archivo:

        for bloque in iter(
            lambda: archivo.read(1024 * 1024),
            b""
        ):

            h.update(bloque)

    return h.hexdigest()


def guardar_csv(nombre, filas):

    if not filas:
        return

    columnas = list(
        dict.fromkeys(
            clave
            for fila in filas
            for clave in fila
        )
    )

    with (SALIDA / nombre).open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as archivo:

        escritor = csv.DictWriter(
            archivo,
            fieldnames=columnas
        )

        escritor.writeheader()
        escritor.writerows(filas)

    print("GENERADO:", nombre)


def guardar_json(nombre, datos):

    (SALIDA / nombre).write_text(
        json.dumps(
            datos,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
            default=str
        ),
        encoding="utf-8"
    )


def timestamp(valor):

    fecha = datetime.fromisoformat(
        str(valor).strip().replace(
            "Z", "+00:00"
        )
    )

    if fecha.tzinfo is None:

        raise ValueError(
            "Timestamp sin zona horaria"
        )

    return fecha.timestamp()


def numero(valor):

    x = float(valor)

    if not math.isfinite(x):

        raise ValueError(
            "Valor no finito"
        )

    return x


def cambio_percent(actual, referencia):

    if referencia == 0:
        return None

    return (
        100.0 *
        (actual - referencia) /
        referencia
    )


def identificador(fila):

    return (
        f"{fila['variante']}_"
        f"{fila['operacion']}_"
        f"{fila['dataset']}_"
        f"VU{int(fila['vus'])}_"
        f"R{int(fila['repeticion']):02d}"
    )


# ============================================================
# LOCALIZACION DE CSV ORIGINALES
# ============================================================

def localizar_recursos(fila):

    valor = fila.get(
        "archivo_recursos_csv", ""
    ).strip()

    if not valor:

        raise ValueError(
            "Ruta de recursos vacia"
        )

    ruta = Path(valor)

    candidatos = [
        ruta,
        BASE / ruta,
        ENTRADA.parent / ruta,
        BASE / "experiment" / ruta,
        BASE / "experiment" /
        "benchmarks" / ruta
    ]

    for candidato in candidatos:

        if candidato.is_file():

            return candidato.resolve()

    raise FileNotFoundError(valor)


# ============================================================
# LECTURA DE MUESTRAS
# ============================================================

def leer_muestras(ruta):

    muestras = []

    with ruta.open(
        encoding="utf-8-sig",
        newline=""
    ) as archivo:

        lector = csv.DictReader(archivo)

        requeridas = {
            "timestamp_utc",
            "timestamp_epoch",
            "pid",
            "cpu_percent",
            "ram_rss_mb"
        }

        faltantes = (
            requeridas -
            set(lector.fieldnames or [])
        )

        if faltantes:

            raise ValueError(
                f"Columnas faltantes: {faltantes}"
            )

        for fila in lector:

            instante = timestamp(
                fila["timestamp_utc"]
            )

            epoch = numero(
                fila["timestamp_epoch"]
            )

            if abs(instante - epoch) > 0.001:

                raise ValueError(
                    "Inconsistencia timestamp UTC/epoch"
                )

            cpu = numero(
                fila["cpu_percent"]
            )

            ram = numero(
                fila["ram_rss_mb"]
            )

            if cpu < 0 or ram < 0:

                raise ValueError(
                    "CPU o RSS negativos"
                )

            muestras.append({
                "t": epoch,
                "pid": int(fila["pid"]),
                "cpu": cpu,
                "ram": ram
            })

    if len(muestras) < 2:

        raise ValueError(
            "Muestras insuficientes"
        )

    pids = {
        m["pid"]
        for m in muestras
    }

    if len(pids) != 1:

        raise ValueError(
            f"Multiples PID: {pids}"
        )

    for anterior, actual in zip(
        muestras[:-1],
        muestras[1:]
    ):

        if actual["t"] <= anterior["t"]:

            raise ValueError(
                "Timestamps no crecientes"
            )

    return muestras


# ============================================================
# INTEGRACION TEMPORAL
# ============================================================

def integrar_cpu(muestras, inicio, fin):

    duracion = fin - inicio

    if abs(
        duracion - DURACION_ESPERADA
    ) > 0.001:

        raise ValueError(
            f"Ventana inesperada: {duracion}"
        )

    cpu_segundos = 0.0
    tiempo_cubierto = 0.0

    intervalos = []
    intervalos_solapados = []

    for anterior, actual in zip(
        muestras[:-1],
        muestras[1:]
    ):

        t0 = anterior["t"]
        t1 = actual["t"]

        intervalo_real = t1 - t0

        # cpu_percent representa el intervalo
        # transcurrido desde la llamada anterior.

        izquierda = max(t0, inicio)
        derecha = min(t1, fin)

        solapamiento = max(
            0.0,
            derecha - izquierda
        )

        if solapamiento <= 0:
            continue

        cpu_segundos += (
            actual["cpu"] /
            100.0 *
            solapamiento
        )

        tiempo_cubierto += solapamiento

        intervalos.append(
            intervalo_real
        )

        intervalos_solapados.append(
            solapamiento
        )

    if tiempo_cubierto <= 0:

        raise ValueError(
            "Sin cobertura temporal"
        )

    cobertura = (
        tiempo_cubierto / duracion
    )

    if cobertura > 1.000001:

        raise ValueError(
            "Cobertura temporal superior al 100%"
        )

    return {
        "cpu_segundos_integrados": (
            cpu_segundos
        ),
        "tiempo_cubierto_s": (
            tiempo_cubierto
        ),
        "tiempo_no_cubierto_s": max(
            0.0,
            duracion - tiempo_cubierto
        ),
        "cobertura_percent": (
            100.0 * cobertura
        ),
        "cpu_promedio_ponderado_percent": (
            100.0 *
            cpu_segundos /
            tiempo_cubierto
        ),
        "intervalos_utilizados": (
            len(intervalos)
        ),
        "intervalo_medio_s": (
            st.mean(intervalos)
        ),
        "intervalo_mediano_s": (
            st.median(intervalos)
        ),
        "intervalo_minimo_s": (
            min(intervalos)
        ),
        "intervalo_maximo_s": (
            max(intervalos)
        ),
        "intervalos_mayores_1_5s": sum(
            x > INTERVALO_ALERTA
            for x in intervalos
        ),
        "cobertura_satisfactoria": (
            cobertura >= COBERTURA_MINIMA
        )
    }


# ============================================================
# AUDITORIA POR EJECUCION
# ============================================================

def procesar_ejecucion(fila):

    nombre = identificador(fila)

    ruta = localizar_recursos(fila)

    hash_inicial = sha256_archivo(ruta)

    muestras = leer_muestras(ruta)

    inicio = timestamp(
        fila[
            "inicio_ventana_medicion_utc"
        ]
    )

    fin = timestamp(
        fila[
            "fin_ventana_medicion_utc"
        ]
    )

    seleccionadas = [
        m for m in muestras
        if inicio <= m["t"] < fin
    ]

    if not seleccionadas:

        raise ValueError(
            "No existen muestras en measurement"
        )

    cpu_media_original = numero(
        fila["cpu_promedio_percent"]
    )

    ram_media_original = numero(
        fila["ram_promedio_mb"]
    )

    cpu_max_original = numero(
        fila["cpu_max_percent"]
    )

    ram_max_original = numero(
        fila["ram_max_mb"]
    )

    cpu_recalculada = st.mean(
        m["cpu"]
        for m in seleccionadas
    )

    ram_recalculada = st.mean(
        m["ram"]
        for m in seleccionadas
    )

    cpu_max_recalculada = max(
        m["cpu"]
        for m in seleccionadas
    )

    ram_max_recalculada = max(
        m["ram"]
        for m in seleccionadas
    )

    conteo_original = int(
        fila["muestras_cpu_ram"]
    )

    resumen_original_reproducido = (
        conteo_original == len(seleccionadas)
        and abs(
            cpu_media_original -
            cpu_recalculada
        ) <= 0.000002
        and abs(
            ram_media_original -
            ram_recalculada
        ) <= 0.000002
        and abs(
            cpu_max_original -
            cpu_max_recalculada
        ) <= 0.000002
        and abs(
            ram_max_original -
            ram_max_recalculada
        ) <= 0.000002
    )

    integracion = integrar_cpu(
        muestras,
        inicio,
        fin
    )

    exitosas = int(
        fila["exitosas"]
    )

    if exitosas <= 0:

        raise ValueError(
            "Sin solicitudes exitosas"
        )

    estimacion_anterior = (
        cpu_media_original /
        100.0 *
        DURACION_ESPERADA *
        1000.0 /
        exitosas
    )

    # No extrapolar tiempo sin cobertura.
    # Solo se acepta como estimacion completa
    # cuando la ventana esta cubierta.

    cobertura_completa = (
        integracion[
            "tiempo_no_cubierto_s"
        ] <= 0.000001
    )

    cpu_ms_observados_por_solicitud = (
        1000.0 *
        integracion[
            "cpu_segundos_integrados"
        ] /
        exitosas
    )

    cpu_ms_por_solicitud = (
        cpu_ms_observados_por_solicitud
        if cobertura_completa
        else None
    )

    hash_final = sha256_archivo(ruta)

    if hash_inicial != hash_final:

        raise RuntimeError(
            "Archivo original modificado"
        )

    resultado = {
        "id_prueba": nombre,
        "tratamiento": fila["variante"],
        "operacion": fila["operacion"],
        "escala": fila["dataset"],
        "vus": int(fila["vus"]),
        "repeticion": int(
            fila["repeticion"]
        ),
        "pid": muestras[0]["pid"],
        "solicitudes_exitosas": exitosas,
        "archivo_recursos": str(ruta),
        "sha256_recursos": hash_final,
        "archivo_intacto": True,
        "muestras_totales": len(muestras),
        "muestras_measurement": (
            len(seleccionadas)
        ),
        "muestras_dataset_maestro": (
            conteo_original
        ),
        "resumen_original_reproducido": (
            resumen_original_reproducido
        ),
        "cpu_media_original_percent": (
            cpu_media_original
        ),
        "cpu_media_recalculada_percent": (
            cpu_recalculada
        ),
        "cpu_max_percent": (
            cpu_max_recalculada
        ),
        "rss_media_mib": (
            ram_recalculada
        ),
        "rss_max_mib": (
            ram_max_recalculada
        ),
        "cpu_ms_req_estimacion_anterior": (
            estimacion_anterior
        ),
        "cpu_ms_req_intervalo_observado": (
            cpu_ms_observados_por_solicitud
        ),
        "cpu_ms_req_integrado": (
            cpu_ms_por_solicitud
        ),
        "cobertura_completa": (
            cobertura_completa
        ),
        "diferencia_metodos_percent": (
            cambio_percent(
                cpu_ms_por_solicitud,
                estimacion_anterior
            )
            if cpu_ms_por_solicitud is not None
            else None
        )
    }

    resultado.update(integracion)

    return resultado


# ============================================================
# AGREGACION POR CONDICION
# ============================================================

def agrupar_condiciones(resultados):

    grupos = defaultdict(list)

    for fila in resultados:

        clave = (
            fila["tratamiento"],
            fila["operacion"],
            fila["escala"],
            fila["vus"]
        )

        grupos[clave].append(fila)

    resumen = []

    for clave, filas in sorted(
        grupos.items()
    ):

        tratamiento, operacion, escala, vus = (
            clave
        )

        validas = [
            f for f in filas
            if (
                f["cobertura_completa"]
                and f[
                    "resumen_original_reproducido"
                ]
            )
        ]

        # No comparar condiciones incompletas
        # como si tuvieran diez repeticiones.

        completa = (
            len(filas) == 10
            and len(validas) == 10
        )

        x = [
            f["cpu_ms_req_integrado"]
            for f in validas
        ]

        solicitudes = sum(
            f["solicitudes_exitosas"]
            for f in validas
        )

        cpu_total = sum(
            f["cpu_segundos_integrados"]
            for f in validas
        )

        resumen.append({
            "tratamiento": tratamiento,
            "operacion": operacion,
            "escala": escala,
            "vus": vus,
            "ejecuciones": len(filas),
            "ejecuciones_validas": (
                len(validas)
            ),
            "condicion_completa": completa,
            "solicitudes_exitosas": (
                solicitudes
            ),
            "cpu_segundos_integrados": (
                cpu_total
            ),
            "cpu_ms_req_media": (
                st.mean(x)
                if completa else None
            ),
            "cpu_ms_req_mediana": (
                st.median(x)
                if completa else None
            ),
            "cpu_ms_req_desviacion": (
                st.stdev(x)
                if completa else None
            ),
            "cpu_ms_req_ponderado": (
                1000.0 *
                cpu_total /
                solicitudes
                if completa and solicitudes > 0
                else None
            ),
            "cpu_promedio_ponderado_percent": (
                st.mean(
                    f[
                        "cpu_promedio_ponderado_percent"
                    ]
                    for f in validas
                )
                if completa else None
            ),
            "rss_media_mib": (
                st.mean(
                    f["rss_media_mib"]
                    for f in validas
                )
                if completa else None
            ),
            "rss_max_mib": (
                max(
                    f["rss_max_mib"]
                    for f in validas
                )
                if completa else None
            )
        })

    return resumen


# ============================================================
# COMPARACIONES RESPECTO A T0
# ============================================================

def comparar_tratamientos(condiciones):

    mapa = {
        (
            f["tratamiento"],
            f["operacion"],
            f["escala"],
            f["vus"]
        ): f
        for f in condiciones
    }

    comparaciones = []

    for fila in condiciones:

        tratamiento = fila["tratamiento"]

        if tratamiento == "T0":
            continue

        clave = (
            "T0",
            fila["operacion"],
            fila["escala"],
            fila["vus"]
        )

        referencia = mapa.get(clave)

        if referencia is None:
            continue

        if not (
            fila["condicion_completa"]
            and referencia[
                "condicion_completa"
            ]
        ):
            continue

        actual = fila[
            "cpu_ms_req_ponderado"
        ]

        base = referencia[
            "cpu_ms_req_ponderado"
        ]

        cambio = cambio_percent(
            actual,
            base
        )

        comparaciones.append({
            "tratamiento": tratamiento,
            "referencia": "T0",
            "operacion": fila["operacion"],
            "escala": fila["escala"],
            "vus": fila["vus"],
            "cpu_ms_req_T0": base,
            "cpu_ms_req_tratamiento": actual,
            "diferencia_absoluta": (
                actual - base
            ),
            "cambio_percent": cambio,
            "reduccion_cpu_percent": (
                -cambio
                if cambio is not None
                else None
            ),
            "interpretacion": (
                "descriptiva_no_causal"
            )
        })

    return comparaciones


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================

def main():

    print("=" * 65)
    print("VENTASMETA JPA")
    print("EFICIENCIA COMPUTACIONAL")
    print("INTEGRACION TEMPORAL DE CPU")
    print("=" * 65)

    if not ENTRADA.is_file():

        raise FileNotFoundError(
            ENTRADA
        )

    hash_maestro_inicial = (
        sha256_archivo(ENTRADA)
    )

    with ENTRADA.open(
        encoding="utf-8-sig",
        newline=""
    ) as archivo:

        datos = list(
            csv.DictReader(archivo)
        )

    if len(datos) != TOTAL_ESPERADO:

        raise RuntimeError(
            f"Filas inesperadas: {len(datos)}"
        )

    ids = [
        identificador(f)
        for f in datos
    ]

    if len(set(ids)) != TOTAL_ESPERADO:

        raise RuntimeError(
            "Identificadores duplicados"
        )

    SALIDA.mkdir(
        parents=True,
        exist_ok=False
    )

    resultados = []
    errores = []
    incidencias = []

    for indice, fila in enumerate(
        datos,
        start=1
    ):

        nombre = identificador(fila)

        try:

            resultado = procesar_ejecucion(
                fila
            )

            resultados.append(resultado)

            motivos = []

            if not resultado[
                "resumen_original_reproducido"
            ]:

                motivos.append(
                    "RESUMEN_NO_REPRODUCIDO"
                )

            if not resultado[
                "cobertura_completa"
            ]:

                motivos.append(
                    "COBERTURA_INCOMPLETA"
                )

            if resultado[
                "intervalos_mayores_1_5s"
            ] > 0:

                motivos.append(
                    "INTERVALO_MAYOR_1_5S"
                )

            if motivos:

                incidencias.append({
                    "id_prueba": nombre,
                    "motivos": ";".join(
                        motivos
                    ),
                    "cobertura_percent": (
                        resultado[
                            "cobertura_percent"
                        ]
                    ),
                    "intervalo_maximo_s": (
                        resultado[
                            "intervalo_maximo_s"
                        ]
                    )
                })

        except Exception as error:

            errores.append({
                "id_prueba": nombre,
                "error": str(error)
            })

            print(
                "[ERROR]",
                nombre,
                str(error),
                flush=True
            )

        if (
            indice % 60 == 0
            or indice == TOTAL_ESPERADO
        ):

            print(
                f"PROGRESO: {indice}/720",
                "PROCESADAS:", len(resultados),
                "ERRORES:", len(errores),
                flush=True
            )

    condiciones = agrupar_condiciones(
        resultados
    )

    comparaciones = comparar_tratamientos(
        condiciones
    )

    guardar_csv(
        "01_cpu_por_ejecucion.csv",
        resultados
    )

    guardar_csv(
        "02_cpu_por_condicion.csv",
        condiciones
    )

    guardar_csv(
        "03_comparaciones_cpu_T0.csv",
        comparaciones
    )

    guardar_csv(
        "04_incidencias_cpu.csv",
        incidencias
    )

    guardar_csv(
        "05_errores_cpu.csv",
        errores
    )

    hash_maestro_final = (
        sha256_archivo(ENTRADA)
    )

    if (
        hash_maestro_inicial
        != hash_maestro_final
    ):

        raise RuntimeError(
            "Dataset maestro modificado"
        )

    diferencias = [
        abs(
            f["diferencia_metodos_percent"]
        )
        for f in resultados
        if f[
            "diferencia_metodos_percent"
        ] is not None
    ]

    resumen = {
        "ejecuciones_esperadas": 720,
        "ejecuciones_procesadas": (
            len(resultados)
        ),
        "errores_procesamiento": (
            len(errores)
        ),
        "resumenes_originales_reproducidos": sum(
            f["resumen_original_reproducido"]
            for f in resultados
        ),
        "cobertura_completa": sum(
            f["cobertura_completa"]
            for f in resultados
        ),
        "cobertura_al_menos_99_percent": sum(
            f["cobertura_satisfactoria"]
            for f in resultados
        ),
        "ejecuciones_con_incidencias": (
            len(incidencias)
        ),
        "condiciones_generadas": (
            len(condiciones)
        ),
        "condiciones_completas": sum(
            f["condicion_completa"]
            for f in condiciones
        ),
        "comparaciones_T0": (
            len(comparaciones)
        ),
        "diferencia_absoluta_media_metodos_percent": (
            st.mean(diferencias)
            if diferencias else None
        ),
        "diferencia_absoluta_mediana_metodos_percent": (
            st.median(diferencias)
            if diferencias else None
        ),
        "diferencia_absoluta_maxima_metodos_percent": (
            max(diferencias)
            if diferencias else None
        ),
        "cobertura_minima_percent": (
            min(
                f["cobertura_percent"]
                for f in resultados
            )
            if resultados else None
        ),
        "intervalo_mediano_entre_ejecuciones_s": (
            st.median(
                f["intervalo_mediano_s"]
                for f in resultados
            )
            if resultados else None
        ),
        "intervalo_maximo_observado_s": (
            max(
                f["intervalo_maximo_s"]
                for f in resultados
            )
            if resultados else None
        ),
        "unidad_cpu": (
            "ms CPU JVM por solicitud exitosa"
        ),
        "unidad_memoria": "MiB RSS",
        "dataset_maestro_intacto": True,
        "sha256_dataset_maestro": (
            hash_maestro_final
        ),
        "pruebas_rendimiento_repetidas": 0,
        "advertencias": [
            "CPU integrada estimada mediante "
            "porcentajes e intervalos observados.",
            "Se aproxima el uso de CPU uniforme "
            "dentro de cada intervalo de muestreo.",
            "Los timestamps se registran despues "
            "de consultar CPU y memoria.",
            "No se extrapolan intervalos "
            "sin cobertura.",
            "No incluye CPU de MySQL ni k6.",
            "No representa el costo individual "
            "exacto de una solicitud.",
            "Comparaciones descriptivas "
            "no causales."
        ]
    }

    guardar_json(
        "06_resumen_eficiencia_cpu.json",
        resumen
    )

    print("\n" + "=" * 65)
    print("AUDITORIA CPU FINALIZADA")
    print("=" * 65)

    print(
        json.dumps(
            resumen,
            indent=2,
            ensure_ascii=False
        )
    )

    print("\nCASOS S3 - 25 VUS")

    for fila in condiciones:

        if (
            fila["escala"] == "S3"
            and fila["vus"] == 25
        ):

            valor = fila[
                "cpu_ms_req_ponderado"
            ]

            print(
                fila["operacion"],
                fila["tratamiento"],
                "CPU ms/req:",
                (
                    round(valor, 6)
                    if valor is not None
                    else "NO DISPONIBLE"
                ),
                "RSS MiB:",
                fila["rss_media_mib"]
            )

    print("\nCOMPARACIONES S3 - 25 VUS")

    for fila in comparaciones:

        if (
            fila["escala"] == "S3"
            and fila["vus"] == 25
        ):

            valor = fila[
                "reduccion_cpu_percent"
            ]

            print(
                fila["operacion"],
                fila["tratamiento"],
                "Reduccion CPU %:",
                (
                    round(valor, 6)
                    if valor is not None
                    else "NO DISPONIBLE"
                )
            )

    print("\nRESULTADOS:", SALIDA)
    print("DATASET MAESTRO INTACTO")
    print("NO SE REPITIERON EXPERIMENTOS")


if __name__ == "__main__":
    main()
