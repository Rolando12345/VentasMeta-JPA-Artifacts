# -*- coding: utf-8 -*-

"""
VentasMeta JPA - Analisis estadistico complementario.

Fuente: 720 ejecuciones oficiales.
Unidad de analisis: ejecucion experimental.
No modifica los datos originales.
No ejecuta Spring Boot, MySQL ni k6.
"""

import csv
import json
import math
import hashlib
import itertools
import statistics as st

from pathlib import Path
from datetime import datetime

import numpy as np

from scipy.stats import (
    mannwhitneyu,
    spearmanr
)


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
        "analisis_estadistico_" +
        datetime.now().strftime("%Y%m%d_%H%M%S")
    )
)

TRATAMIENTOS = ("T0", "T1", "T2", "T3")
OPERACIONES = ("O1", "O2")
ESCALAS = ("S1", "S2", "S3")
CONCURRENCIAS = (1, 10, 25)

REPETICIONES = 10
SEMILLA = 20261128
BOOTSTRAP = 10000
ALFA = 0.05

RNG = np.random.default_rng(SEMILLA)

METRICAS = {
    "latencia_promedio_ms": "menor",
    "latencia_mediana_ms": "menor",
    "latencia_p90_ms": "menor",
    "latencia_p95_ms": "menor",
    "latencia_p99_ms": "menor",
    "throughput_req_s": "mayor",
    "cpu_promedio_percent": "menor",
    "cpu_max_percent": "menor",
    "ram_promedio_mb": "menor",
    "ram_max_mb": "menor",
    "cpu_segundos_por_solicitud_estimado": "menor"
}

PRINCIPAL = "latencia_p95_ms"

ADVERTENCIAS = [
    "Analisis complementario posterior a la campana.",
    "La unidad estadistica es la ejecucion.",
    "Los intervalos bootstrap son exploratorios.",
    "La independencia temporal no esta garantizada.",
    "T0/T1 y T2/T3 presentan diferencias de instrumentacion.",
    "Las comparaciones no identifican efectos causales puros.",
    "CPU por solicitud es una estimacion condicionada "
    "a la semantica y ventana del monitor.",
    "La unidad fisica de RAM requiere verificar el monitor.",
    "Los analisis secundarios no son confirmatorios."
]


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

    ruta = SALIDA / nombre

    columnas = list(
        dict.fromkeys(
            clave
            for fila in filas
            for clave in fila
        )
    )

    with ruta.open(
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

    print("GENERADO:", nombre, flush=True)


def guardar_json(nombre, datos):

    (SALIDA / nombre).write_text(
        json.dumps(
            datos,
            indent=2,
            ensure_ascii=False,
            default=str,
            allow_nan=False
        ),
        encoding="utf-8"
    )


def numero(valor):

    resultado = float(valor)

    if not math.isfinite(resultado):

        raise ValueError(
            "Valor numerico no finito"
        )

    return resultado


def division(a, b):

    if b == 0:
        return None

    return float(a / b)


def cambio_porcentual(actual, referencia):

    if referencia == 0:
        return None

    return float(
        100 * (actual - referencia) / referencia
    )


def intervalo_bootstrap(x):

    x = np.asarray(x, dtype=float)

    indices = RNG.integers(
        0,
        len(x),
        size=(BOOTSTRAP, len(x))
    )

    estimaciones = x[indices].mean(axis=1)

    limites = np.percentile(
        estimaciones,
        [2.5, 97.5]
    )

    return (
        float(limites[0]),
        float(limites[1])
    )


def correlacion(x, y):

    if len(x) < 3:
        return None, None

    if len(set(x)) < 2:
        return None, None

    if len(set(y)) < 2:
        return None, None

    resultado = spearmanr(x, y)

    return (
        float(resultado.statistic),
        float(resultado.pvalue)
    )


# ============================================================
# CARGA E INTEGRIDAD
# ============================================================

def cargar_datos():

    with ENTRADA.open(
        encoding="utf-8-sig",
        newline=""
    ) as archivo:

        lector = csv.DictReader(archivo)

        columnas = lector.fieldnames

        print(
            "COLUMNAS ORIGINALES:",
            len(columnas)
        )

        datos = list(lector)

    if len(datos) != 720:

        raise RuntimeError(
            f"Se esperaban 720 filas: {len(datos)}"
        )

    requeridas = {
        "variante",
        "operacion",
        "dataset",
        "vus",
        "repeticion",
        "inicio",
        "fin",
        "estado",
        "solicitudes",
        "exitosas",
        "errores"
    }

    requeridas.update(
        m for m in METRICAS
        if m !=
        "cpu_segundos_por_solicitud_estimado"
    )

    faltantes = requeridas - set(columnas)

    if faltantes:

        raise RuntimeError(
            f"Columnas faltantes: {faltantes}"
        )

    claves = set()

    for fila in datos:

        fila["vus"] = int(fila["vus"])

        fila["repeticion"] = int(
            fila["repeticion"]
        )

        clave = (
            fila["variante"],
            fila["operacion"],
            fila["dataset"],
            fila["vus"],
            fila["repeticion"]
        )

        if clave in claves:

            raise RuntimeError(
                f"Ejecucion duplicada: {clave}"
            )

        claves.add(clave)

        if fila["estado"] != "COMPLETADA":

            raise RuntimeError(
                f"Ejecucion no completada: {clave}"
            )

        for metrica in METRICAS:

            if metrica.startswith(
                "cpu_segundos_por"
            ):
                continue

            fila[metrica] = numero(
                fila[metrica]
            )

            if fila[metrica] < 0:

                raise RuntimeError(
                    f"Metrica negativa: {clave}"
                )

        for campo in (
            "solicitudes",
            "exitosas",
            "errores"
        ):

            fila[campo] = int(fila[campo])

        if fila["solicitudes"] != (
            fila["exitosas"] + fila["errores"]
        ):

            raise RuntimeError(
                f"Conteo inconsistente: {clave}"
            )

        if fila["exitosas"] <= 0:

            raise RuntimeError(
                f"Sin solicitudes exitosas: {clave}"
            )

        inicio = datetime.fromisoformat(
            fila["inicio"]
        )

        fin = datetime.fromisoformat(
            fila["fin"]
        )

        fila["_inicio"] = inicio

        fila["_duracion"] = (
            fin - inicio
        ).total_seconds()

        if fila["_duracion"] <= 0:

            raise RuntimeError(
                f"Duracion invalida: {clave}"
            )

        # Estimacion condicional:
        # CPU promedio expresada como porcentaje
        # de un nucleo durante 60 segundos.

        fila[
            "cpu_segundos_por_solicitud_estimado"
        ] = (
            fila["cpu_promedio_percent"]
            / 100
            * 60
            / fila["exitosas"]
        )

    esperadas = set(
        itertools.product(
            TRATAMIENTOS,
            OPERACIONES,
            ESCALAS,
            CONCURRENCIAS,
            range(1, REPETICIONES + 1)
        )
    )

    if claves != esperadas:

        raise RuntimeError(
            "Diseno experimental incompleto"
        )

    datos.sort(
        key=lambda x: x["_inicio"]
    )

    for indice, fila in enumerate(
        datos,
        start=1
    ):

        fila["_orden_global"] = indice

    print("INTEGRIDAD VALIDADA")
    print("EJECUCIONES:", len(datos))
    print("CONDICIONES:", 72)
    print("REPETICIONES POR CONDICION:", 10)

    return datos


def agrupar(datos):

    grupos = {}

    for fila in datos:

        clave = (
            fila["variante"],
            fila["operacion"],
            fila["dataset"],
            fila["vus"]
        )

        grupos.setdefault(
            clave, []
        ).append(fila)

    if len(grupos) != 72:

        raise RuntimeError(
            "Cantidad incorrecta de condiciones"
        )

    for clave, filas in grupos.items():

        if len(filas) != REPETICIONES:

            raise RuntimeError(
                f"Repeticiones incorrectas: {clave}"
            )

    return grupos


def valores(grupos, clave, metrica):

    return np.asarray(
        [
            fila[metrica]
            for fila in grupos[clave]
        ],
        dtype=float
    )


# ============================================================
# ESTADISTICA DESCRIPTIVA
# ============================================================

def descriptivos(grupos):

    resultados = []

    for clave in sorted(grupos):

        tratamiento, operacion, escala, vus = clave

        for metrica in METRICAS:

            x = valores(
                grupos,
                clave,
                metrica
            )

            media = float(x.mean())

            desviacion = float(
                x.std(ddof=1)
            )

            q1, q3 = np.percentile(
                x,
                [25, 75]
            )

            inferior, superior = (
                intervalo_bootstrap(x)
            )

            resultados.append({
                "tratamiento": tratamiento,
                "operacion": operacion,
                "escala": escala,
                "vus": vus,
                "metrica": metrica,
                "n": len(x),
                "media": media,
                "mediana": float(np.median(x)),
                "desviacion_estandar": desviacion,
                "minimo": float(x.min()),
                "maximo": float(x.max()),
                "q1": float(q1),
                "q3": float(q3),
                "iqr": float(q3 - q1),
                "cv_percent": division(
                    100 * desviacion,
                    abs(media)
                ),
                "error_estandar_nominal": (
                    desviacion / math.sqrt(len(x))
                ),
                "ic95_bootstrap_media_inferior": (
                    inferior
                ),
                "ic95_bootstrap_media_superior": (
                    superior
                )
            })

    guardar_csv(
        "01_estadistica_descriptiva.csv",
        resultados
    )

    return resultados


# ============================================================
# TAMANO DEL EFECTO
# ============================================================

def delta_cliff(x, y):

    diferencias = (
        x[:, None] - y[None, :]
    )

    return float(
        np.sign(diferencias).mean()
    )


def magnitud_cliff(delta):

    valor = abs(delta)

    if valor < 0.147:
        return "despreciable"

    if valor < 0.33:
        return "pequeno"

    if valor < 0.474:
        return "mediano"

    return "grande"


def bootstrap_comparacion(x, y):

    ix = RNG.integers(
        0,
        len(x),
        size=(BOOTSTRAP, len(x))
    )

    iy = RNG.integers(
        0,
        len(y),
        size=(BOOTSTRAP, len(y))
    )

    mx = x[ix].mean(axis=1)
    my = y[iy].mean(axis=1)

    diferencias = mx - my

    ic_diferencia = np.percentile(
        diferencias,
        [2.5, 97.5]
    )

    if np.any(my == 0):

        ic_cambio = (None, None)

    else:

        cambios = (
            100 * (mx - my) / my
        )

        limites = np.percentile(
            cambios,
            [2.5, 97.5]
        )

        ic_cambio = (
            float(limites[0]),
            float(limites[1])
        )

    return (
        float(ic_diferencia[0]),
        float(ic_diferencia[1]),
        ic_cambio[0],
        ic_cambio[1]
    )


def corregir_holm(filas):

    orden = sorted(
        range(len(filas)),
        key=lambda i: filas[i]["p_original"]
    )

    cantidad = len(orden)
    acumulado = 0.0

    for posicion, indice in enumerate(orden):

        ajustado = min(
            1.0,
            (
                cantidad - posicion
            ) * filas[indice]["p_original"]
        )

        acumulado = max(
            acumulado,
            ajustado
        )

        filas[indice]["p_holm"] = acumulado

        filas[indice][
            "p_holm_menor_005_nominal"
        ] = acumulado < ALFA


def comparar(grupos):

    resultados = []

    condiciones = itertools.product(
        OPERACIONES,
        ESCALAS,
        CONCURRENCIAS
    )

    for operacion, escala, vus in condiciones:

        for tratamiento in ("T1", "T2", "T3"):

            for metrica, direccion in METRICAS.items():

                x = valores(
                    grupos,
                    (
                        tratamiento,
                        operacion,
                        escala,
                        vus
                    ),
                    metrica
                )

                y = valores(
                    grupos,
                    (
                        "T0",
                        operacion,
                        escala,
                        vus
                    ),
                    metrica
                )

                media_x = float(x.mean())
                media_y = float(y.mean())

                cambio = cambio_porcentual(
                    media_x,
                    media_y
                )

                mejora = (
                    None if cambio is None
                    else (
                        -cambio
                        if direccion == "menor"
                        else cambio
                    )
                )

                delta = delta_cliff(x, y)

                prueba = mannwhitneyu(
                    x,
                    y,
                    alternative="two-sided",
                    method="asymptotic"
                )

                (
                    ic_dif_inf,
                    ic_dif_sup,
                    ic_cambio_inf,
                    ic_cambio_sup
                ) = bootstrap_comparacion(x, y)

                resultados.append({
                    "tratamiento": tratamiento,
                    "referencia": "T0",
                    "operacion": operacion,
                    "escala": escala,
                    "vus": vus,
                    "metrica": metrica,
                    "direccion_favorable": direccion,
                    "n_tratamiento": len(x),
                    "n_referencia": len(y),
                    "media_tratamiento": media_x,
                    "media_T0": media_y,
                    "diferencia_absoluta": (
                        media_x - media_y
                    ),
                    "cambio_percent": cambio,
                    "mejora_percent": mejora,
                    "delta_cliff": delta,
                    "magnitud_cliff": (
                        magnitud_cliff(delta)
                    ),
                    "ic95_diferencia_inferior": (
                        ic_dif_inf
                    ),
                    "ic95_diferencia_superior": (
                        ic_dif_sup
                    ),
                    "ic95_cambio_inferior": (
                        ic_cambio_inf
                    ),
                    "ic95_cambio_superior": (
                        ic_cambio_sup
                    ),
                    "U_mann_whitney": float(
                        prueba.statistic
                    ),
                    "p_original": float(
                        prueba.pvalue
                    ),
                    "instrumentacion": (
                        "misma_clase_reportada"
                        if tratamiento == "T1"
                        else "diferente_clase_reportada"
                    ),
                    "interpretacion": (
                        "exploratoria_no_causal"
                    )
                })

    # Familia principal: 54 contrastes P95.
    # Familia secundaria: todos los demas contrastes.

    principal = [
        r for r in resultados
        if r["metrica"] == PRINCIPAL
    ]

    secundarios = [
        r for r in resultados
        if r["metrica"] != PRINCIPAL
    ]

    corregir_holm(principal)
    corregir_holm(secundarios)

    for fila in resultados:

        fila["familia_holm"] = (
            "principal_P95"
            if fila["metrica"] == PRINCIPAL
            else "secundarias"
        )

    guardar_csv(
        "02_comparaciones_T0.csv",
        resultados
    )

    guardar_csv(
        "03_comparaciones_P95.csv",
        principal
    )

    return resultados


# ============================================================
# ESTABILIDAD Y REPETICIONES
# ============================================================

def estabilidad(grupos):

    resultados = []

    for clave in sorted(grupos):

        tratamiento, operacion, escala, vus = clave

        filas = sorted(
            grupos[clave],
            key=lambda x: x["_inicio"]
        )

        for metrica in (
            PRINCIPAL,
            "throughput_req_s",
            "cpu_promedio_percent",
            "ram_promedio_mb"
        ):

            x = [
                fila[metrica]
                for fila in filas
            ]

            rho, p = correlacion(
                list(range(1, len(x) + 1)),
                x
            )

            if (
                len(set(x[:-1])) > 1
                and len(set(x[1:])) > 1
            ):

                lag1 = float(
                    np.corrcoef(
                        x[:-1],
                        x[1:]
                    )[0, 1]
                )

            else:

                lag1 = None

            primera_mitad = st.mean(x[:5])
            segunda_mitad = st.mean(x[5:])

            resultados.append({
                "tratamiento": tratamiento,
                "operacion": operacion,
                "escala": escala,
                "vus": vus,
                "metrica": metrica,
                "n": len(x),
                "cv_percent": division(
                    100 * st.stdev(x),
                    abs(st.mean(x))
                ),
                "spearman_orden": rho,
                "p_spearman_nominal": p,
                "autocorrelacion_lag1": lag1,
                "media_primeras_5": primera_mitad,
                "media_ultimas_5": segunda_mitad,
                "cambio_mitades_percent": (
                    cambio_porcentual(
                        segunda_mitad,
                        primera_mitad
                    )
                )
            })

    guardar_csv(
        "04_estabilidad_temporal.csv",
        resultados
    )


def convergencia(grupos):

    resultados = []

    for clave in sorted(grupos):

        tratamiento, operacion, escala, vus = clave

        filas = sorted(
            grupos[clave],
            key=lambda x: x["_inicio"]
        )

        x = np.asarray(
            [f[PRINCIPAL] for f in filas]
        )

        media_final = float(x.mean())

        for n in range(3, 11):

            parcial = x[:n]

            resultados.append({
                "tratamiento": tratamiento,
                "operacion": operacion,
                "escala": escala,
                "vus": vus,
                "repeticiones_acumuladas": n,
                "media_P95": float(
                    parcial.mean()
                ),
                "media_P95_10": media_final,
                "diferencia_percent": (
                    cambio_porcentual(
                        parcial.mean(),
                        media_final
                    )
                ),
                "cv_percent": division(
                    100 * parcial.std(ddof=1),
                    abs(parcial.mean())
                )
            })

    guardar_csv(
        "05_convergencia_repeticiones.csv",
        resultados
    )


# ============================================================
# INTERACCIONES DESCRIPTIVAS
# ============================================================

def interacciones(comparaciones):

    principal = [
        r for r in comparaciones
        if r["metrica"] == PRINCIPAL
    ]

    mapa = {
        (
            r["tratamiento"],
            r["operacion"],
            r["escala"],
            r["vus"]
        ): r["mejora_percent"]
        for r in principal
    }

    resultados = []

    for tratamiento in ("T1", "T2", "T3"):

        for escala, vus in itertools.product(
            ESCALAS,
            CONCURRENCIAS
        ):

            o1 = mapa[
                tratamiento, "O1", escala, vus
            ]

            o2 = mapa[
                tratamiento, "O2", escala, vus
            ]

            resultados.append({
                "tratamiento": tratamiento,
                "dimension": "operacion",
                "escala": escala,
                "vus": vus,
                "nivel_A": "O1",
                "nivel_B": "O2",
                "mejora_A_percent": o1,
                "mejora_B_percent": o2,
                "diferencia_puntos_porcentuales": (
                    o2 - o1
                )
            })

        for operacion, vus in itertools.product(
            OPERACIONES,
            CONCURRENCIAS
        ):

            s1 = mapa[
                tratamiento, operacion, "S1", vus
            ]

            s3 = mapa[
                tratamiento, operacion, "S3", vus
            ]

            resultados.append({
                "tratamiento": tratamiento,
                "dimension": "escala",
                "operacion": operacion,
                "vus": vus,
                "nivel_A": "S1",
                "nivel_B": "S3",
                "mejora_A_percent": s1,
                "mejora_B_percent": s3,
                "diferencia_puntos_porcentuales": (
                    s3 - s1
                )
            })

        for operacion, escala in itertools.product(
            OPERACIONES,
            ESCALAS
        ):

            vu1 = mapa[
                tratamiento, operacion, escala, 1
            ]

            vu25 = mapa[
                tratamiento, operacion, escala, 25
            ]

            resultados.append({
                "tratamiento": tratamiento,
                "dimension": "concurrencia",
                "operacion": operacion,
                "escala": escala,
                "nivel_A": 1,
                "nivel_B": 25,
                "mejora_A_percent": vu1,
                "mejora_B_percent": vu25,
                "diferencia_puntos_porcentuales": (
                    vu25 - vu1
                )
            })

    guardar_csv(
        "06_interacciones_descriptivas.csv",
        resultados
    )


# ============================================================
# ESCALABILIDAD
# ============================================================

def escalabilidad(grupos):

    resultados = []

    for tratamiento, operacion, escala in (
        itertools.product(
            TRATAMIENTOS,
            OPERACIONES,
            ESCALAS
        )
    ):

        base = (
            tratamiento,
            operacion,
            escala,
            1
        )

        throughput_base = float(
            valores(
                grupos,
                base,
                "throughput_req_s"
            ).mean()
        )

        p95_base = float(
            valores(
                grupos,
                base,
                PRINCIPAL
            ).mean()
        )

        for vus in CONCURRENCIAS:

            clave = (
                tratamiento,
                operacion,
                escala,
                vus
            )

            throughput = float(
                valores(
                    grupos,
                    clave,
                    "throughput_req_s"
                ).mean()
            )

            p95 = float(
                valores(
                    grupos,
                    clave,
                    PRINCIPAL
                ).mean()
            )

            speedup = division(
                throughput,
                throughput_base
            )

            resultados.append({
                "tratamiento": tratamiento,
                "operacion": operacion,
                "escala": escala,
                "vus": vus,
                "throughput_medio": throughput,
                "throughput_VU1": throughput_base,
                "speedup_throughput": speedup,
                "eficiencia_relativa_percent": (
                    None if speedup is None
                    else 100 * speedup / vus
                ),
                "P95_medio": p95,
                "P95_VU1": p95_base,
                "incremento_P95_percent": (
                    cambio_porcentual(
                        p95,
                        p95_base
                    )
                )
            })

    guardar_csv(
        "07_escalabilidad.csv",
        resultados
    )


# ============================================================
# RESULTADOS FAVORABLES Y NEGATIVOS
# ============================================================

def resultados_negativos(comparaciones):

    negativos = [
        r for r in comparaciones
        if (
            r["mejora_percent"] is not None
            and r["mejora_percent"] < 0
        )
    ]

    guardar_csv(
        "08_resultados_negativos.csv",
        negativos
    )

    resumen = []

    for tratamiento in ("T1", "T2", "T3"):

        for operacion in OPERACIONES:

            for metrica in METRICAS:

                filas = [
                    r for r in comparaciones
                    if (
                        r["tratamiento"] == tratamiento
                        and r["operacion"] == operacion
                        and r["metrica"] == metrica
                    )
                ]

                cambios = [
                    r["mejora_percent"]
                    for r in filas
                    if r["mejora_percent"] is not None
                ]

                resumen.append({
                    "tratamiento": tratamiento,
                    "operacion": operacion,
                    "metrica": metrica,
                    "condiciones": len(cambios),
                    "favorables": sum(
                        x > 0 for x in cambios
                    ),
                    "desfavorables": sum(
                        x < 0 for x in cambios
                    ),
                    "sin_cambio": sum(
                        x == 0 for x in cambios
                    ),
                    "mejora_media_no_ponderada": (
                        st.mean(cambios)
                        if cambios else None
                    ),
                    "mejora_mediana": (
                        st.median(cambios)
                        if cambios else None
                    ),
                    "mejora_minima": (
                        min(cambios)
                        if cambios else None
                    ),
                    "mejora_maxima": (
                        max(cambios)
                        if cambios else None
                    )
                })

    guardar_csv(
        "09_balance_resultados.csv",
        resumen
    )


# ============================================================
# CLASIFICACION DESCRIPTIVA
# ============================================================

def ranking(grupos):

    resultados = []

    for operacion, escala, vus in (
        itertools.product(
            OPERACIONES,
            ESCALAS,
            CONCURRENCIAS
        )
    ):

        for metrica, direccion in METRICAS.items():

            medias = []

            for tratamiento in TRATAMIENTOS:

                clave = (
                    tratamiento,
                    operacion,
                    escala,
                    vus
                )

                media = float(
                    valores(
                        grupos,
                        clave,
                        metrica
                    ).mean()
                )

                medias.append(
                    (tratamiento, media)
                )

            medias.sort(
                key=lambda x: x[1],
                reverse=direccion == "mayor"
            )

            anterior = None
            posicion = 0

            for indice, (tratamiento, media) in (
                enumerate(medias, start=1)
            ):

                if anterior is None or media != anterior:

                    posicion = indice

                resultados.append({
                    "operacion": operacion,
                    "escala": escala,
                    "vus": vus,
                    "metrica": metrica,
                    "posicion_descriptiva": posicion,
                    "tratamiento": tratamiento,
                    "media": media
                })

                anterior = media

    guardar_csv(
        "10_ranking_descriptivo.csv",
        resultados
    )


# ============================================================
# CPU Y MEMORIA
# ============================================================

def recursos(grupos):

    resultados = []

    for clave in sorted(grupos):

        tratamiento, operacion, escala, vus = clave

        filas = grupos[clave]

        solicitudes = sum(
            f["exitosas"] for f in filas
        )

        cpu_estimado = sum(
            f["cpu_promedio_percent"] / 100 * 60
            for f in filas
        )

        resultados.append({
            "tratamiento": tratamiento,
            "operacion": operacion,
            "escala": escala,
            "vus": vus,
            "solicitudes_exitosas": solicitudes,
            "cpu_promedio_percent": st.mean(
                f["cpu_promedio_percent"]
                for f in filas
            ),
            "cpu_maximo_observado_percent": max(
                f["cpu_max_percent"]
                for f in filas
            ),
            "ram_promedio_unidad_original": st.mean(
                f["ram_promedio_mb"]
                for f in filas
            ),
            "ram_maxima_unidad_original": max(
                f["ram_max_mb"]
                for f in filas
            ),
            "cpu_segundos_estimados": cpu_estimado,
            "cpu_ms_por_solicitud_estimado": (
                1000 * cpu_estimado / solicitudes
            ),
            "estado_cpu_por_solicitud": (
                "pendiente_validacion_monitor"
            )
        })

    guardar_csv(
        "11_recursos_computacionales.csv",
        resultados
    )


# ============================================================
# CRONOLOGIA Y REANUDACIONES
# ============================================================

def cronologia(datos):

    resultados = []

    anterior = None

    for fila in datos:

        intervalo = None

        if anterior is not None:

            fin_anterior = datetime.fromisoformat(
                anterior["fin"]
            )

            intervalo = (
                fila["_inicio"] - fin_anterior
            ).total_seconds()

        resultados.append({
            "orden_global": fila["_orden_global"],
            "tratamiento": fila["variante"],
            "operacion": fila["operacion"],
            "escala": fila["dataset"],
            "vus": fila["vus"],
            "repeticion": fila["repeticion"],
            "inicio": fila["inicio"],
            "fin": fila["fin"],
            "duracion_segundos": fila["_duracion"],
            "intervalo_desde_fin_anterior_s": intervalo,
            "P95_ms": fila[PRINCIPAL],
            "throughput_req_s": fila["throughput_req_s"],
            "cpu_promedio_percent": (
                fila["cpu_promedio_percent"]
            ),
            "ram_promedio_mb": (
                fila["ram_promedio_mb"]
            )
        })

        anterior = fila

    guardar_csv(
        "12_cronologia_experimental.csv",
        resultados
    )

    pausas = sorted(
        [
            r for r in resultados
            if r["intervalo_desde_fin_anterior_s"]
            is not None
        ],
        key=lambda r: (
            r["intervalo_desde_fin_anterior_s"]
        ),
        reverse=True
    )

    guardar_csv(
        "13_mayores_intervalos_temporales.csv",
        pausas[:30]
    )


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================

def main():

    print("=" * 65)
    print("VENTASMETA JPA")
    print("ANALISIS ESTADISTICO INTEGRAL")
    print("=" * 65)

    if not ENTRADA.is_file():

        raise FileNotFoundError(ENTRADA)

    hash_inicial = sha256_archivo(
        ENTRADA
    )

    SALIDA.mkdir(
        parents=True,
        exist_ok=False
    )

    datos = cargar_datos()

    grupos = agrupar(datos)

    print("\n[1/10] ESTADISTICA DESCRIPTIVA")
    descriptivos(grupos)

    print("\n[2/10] COMPARACIONES Y EFECTOS")
    comparaciones = comparar(grupos)

    print("\n[3/10] ESTABILIDAD TEMPORAL")
    estabilidad(grupos)

    print("\n[4/10] CONVERGENCIA")
    convergencia(grupos)

    print("\n[5/10] INTERACCIONES")
    interacciones(comparaciones)

    print("\n[6/10] ESCALABILIDAD")
    escalabilidad(grupos)

    print("\n[7/10] RESULTADOS NEGATIVOS")
    resultados_negativos(comparaciones)

    print("\n[8/10] RANKING DESCRIPTIVO")
    ranking(grupos)

    print("\n[9/10] RECURSOS COMPUTACIONALES")
    recursos(grupos)

    print("\n[10/10] CRONOLOGIA")
    cronologia(datos)

    hash_final = sha256_archivo(
        ENTRADA
    )

    if hash_inicial != hash_final:

        raise RuntimeError(
            "El archivo fuente fue modificado"
        )

    principales = [
        r for r in comparaciones
        if r["metrica"] == PRINCIPAL
    ]

    resumen = {
        "fuente": str(ENTRADA),
        "sha256_fuente": hash_final,
        "fuente_intacta": True,
        "ejecuciones": len(datos),
        "condiciones": len(grupos),
        "repeticiones_por_condicion": REPETICIONES,
        "solicitudes_totales": sum(
            f["solicitudes"] for f in datos
        ),
        "solicitudes_exitosas": sum(
            f["exitosas"] for f in datos
        ),
        "solicitudes_con_error": sum(
            f["errores"] for f in datos
        ),
        "metrica_principal": PRINCIPAL,
        "metricas_analizadas": len(METRICAS),
        "comparaciones_totales": len(comparaciones),
        "comparaciones_P95": len(principales),
        "P95_favorables": sum(
            r["mejora_percent"] > 0
            for r in principales
        ),
        "P95_desfavorables": sum(
            r["mejora_percent"] < 0
            for r in principales
        ),
        "P95_sin_cambio": sum(
            r["mejora_percent"] == 0
            for r in principales
        ),
        "P95_p_holm_menor_005_nominal": sum(
            r["p_holm_menor_005_nominal"]
            for r in principales
        ),
        "bootstrap_replicaciones": BOOTSTRAP,
        "semilla": SEMILLA,
        "pruebas_rendimiento_repetidas": 0,
        "advertencias": ADVERTENCIAS
    }

    guardar_json(
        "14_resumen_estadistico.json",
        resumen
    )

    print("\n" + "=" * 65)
    print("ANALISIS ESTADISTICO FINALIZADO")
    print("=" * 65)

    print(
        json.dumps(
            resumen,
            indent=2,
            ensure_ascii=False
        )
    )

    print("\nCASOS S3 - 25 VUS - P95")

    for fila in principales:

        if (
            fila["escala"] == "S3"
            and fila["vus"] == 25
        ):

            print(
                fila["operacion"],
                fila["tratamiento"],
                "T0:",
                round(fila["media_T0"], 3),
                "Tratamiento:",
                round(
                    fila["media_tratamiento"],
                    3
                ),
                "Mejora %:",
                round(
                    fila["mejora_percent"],
                    3
                ),
                "Cliff:",
                round(
                    fila["delta_cliff"],
                    3
                ),
                "p Holm:",
                round(
                    fila["p_holm"],
                    6
                )
            )

    print("\nARCHIVO ORIGINAL INTACTO")
    print("RESULTADOS:", SALIDA)
    print("NO SE REPITIERON EXPERIMENTOS")


if __name__ == "__main__":
    main()
