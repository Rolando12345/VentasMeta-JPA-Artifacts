
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
SCRIPT_K6 = BASE / "experimento_o1.js"
RESULTADOS = BASE / "resultados_o1"

# CONFIGURACION
VARIANTES = ["T1"]
CONCURRENCIAS = [1, 10, 25]
REPETICIONES = 10

WARMUP = "60s"
MEASURE = "120s"
COOLDOWN = "60s"

PAUSA_ENTRE_PRUEBAS = 30

# Modo de validacion corta:
# EXP_SMOKE=1 python ejecutar_experimento.py
# En CMD de Windows:
# set EXP_SMOKE=1
# python ejecutar_experimento.py
MODO_PRUEBA = os.environ.get("EXP_SMOKE") == "1"

if MODO_PRUEBA:
    VARIANTES = ["T1"]
    CONCURRENCIAS = [1]
    REPETICIONES = 1
    WARMUP = "4s"
    MEASURE = "4s"
    COOLDOWN = "4s"
    PAUSA_ENTRE_PRUEBAS = 0
    RESULTADOS = BASE / "resultados_validacion_o1"

RESULTADOS.mkdir(parents=True, exist_ok=True)
CSV_RESUMEN = RESULTADOS / "resumen.csv"

COLUMNAS = [
    "prueba",
    "variante",
    "operacion",
    "dataset",
    "vus",
    "repeticion",
    "inicio",
    "fin",
    "estado",
    "codigo_salida",
    "solicitudes",
    "exitosas",
    "errores",
    "tasa_error",
    "throughput_req_s",
    "latencia_promedio_ms",
    "latencia_mediana_ms",
    "latencia_p90_ms",
    "latencia_p95_ms",
    "latencia_p99_ms",
    "latencia_min_ms",
    "latencia_max_ms",
    "archivo_json",
    "archivo_log",
]


def ahora():
    return datetime.now().isoformat(timespec="seconds")


def segundos(duracion):
    valor = duracion.strip().lower()

    if valor.endswith("ms"):
        return float(valor[:-2]) / 1000

    if valor.endswith("s"):
        return float(valor[:-1])

    if valor.endswith("m"):
        return float(valor[:-1]) * 60

    raise ValueError(
        f"Duracion no reconocida: {duracion}"
    )


def nombre_prueba(variante, vus, repeticion):
    prefijo = "SMOKE_" if MODO_PRUEBA else ""

    return (
        f"{prefijo}{variante}_O1_S1_"
        f"VU{vus}_R{repeticion:02d}"
    )


def preparar_csv():
    if CSV_RESUMEN.exists():
        with CSV_RESUMEN.open(
            "r", newline="", encoding="utf-8"
        ) as archivo:
            encabezado = next(
                csv.reader(archivo), []
            )

        if encabezado != COLUMNAS:
            raise RuntimeError(
                "El CSV existente tiene columnas "
                "incompatibles. No se sobrescribira."
            )

        return

    with CSV_RESUMEN.open(
        "w", newline="", encoding="utf-8"
    ) as archivo:
        writer = csv.DictWriter(
            archivo, fieldnames=COLUMNAS
        )
        writer.writeheader()


def registrar_csv(datos):
    with CSV_RESUMEN.open(
        "a", newline="", encoding="utf-8"
    ) as archivo:
        writer = csv.DictWriter(
            archivo,
            fieldnames=COLUMNAS,
            extrasaction="ignore",
        )
        writer.writerow(datos)


def extraer_metricas(ruta_json):
    with ruta_json.open(
        "r", encoding="utf-8"
    ) as archivo:
        contenido = json.load(archivo)

    metricas = contenido.get("metrics", {})

    requeridas = [
        "o1_duration_ms",
        "o1_errors",
        "o1_requests",
        "o1_success",
    ]

    for nombre in requeridas:
        if nombre not in metricas:
            raise ValueError(
                f"Falta la metrica: {nombre}"
            )

    duracion = metricas["o1_duration_ms"]

    solicitudes = int(
        metricas["o1_requests"]["count"]
    )

    exitosas = int(
        metricas["o1_success"]["count"]
    )

    tasa_error = float(
        metricas["o1_errors"]["value"]
    )

    if solicitudes <= 0:
        raise ValueError(
            "No se registraron solicitudes "
            "durante la medicion."
        )

    if exitosas > solicitudes:
        raise ValueError(
            "Las solicitudes exitosas superan "
            "el total de solicitudes."
        )

    errores = solicitudes - exitosas

    if abs(
        tasa_error - errores / solicitudes
    ) > 0.000001:
        raise ValueError(
            "Inconsistencia entre errores "
            "y tasa de error."
        )

    claves_latencia = [
        "avg", "med", "p(90)", "p(95)",
        "p(99)", "min", "max"
    ]

    for clave in claves_latencia:
        if clave not in duracion:
            raise ValueError(
                f"Falta estadistico: {clave}"
            )

    throughput = solicitudes / segundos(
        MEASURE
    )

    return {
        "solicitudes": solicitudes,
        "exitosas": exitosas,
        "errores": errores,
        "tasa_error": tasa_error,
        "throughput_req_s": round(
            throughput, 6
        ),
        "latencia_promedio_ms": duracion["avg"],
        "latencia_mediana_ms": duracion["med"],
        "latencia_p90_ms": duracion["p(90)"],
        "latencia_p95_ms": duracion["p(95)"],
        "latencia_p99_ms": duracion["p(99)"],
        "latencia_min_ms": duracion["min"],
        "latencia_max_ms": duracion["max"],
    }


def prueba_completada(nombre):
    ruta_estado = (
        RESULTADOS / f"{nombre}.estado.json"
    )

    if not ruta_estado.exists():
        return False

    try:
        datos = json.loads(
            ruta_estado.read_text(
                encoding="utf-8"
            )
        )

        if datos.get("estado") != "COMPLETADA":
            return False

        ruta_json = (
            RESULTADOS / f"{nombre}.json"
        )

        if not ruta_json.exists():
            return False

        extraer_metricas(ruta_json)

        return True

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ):
        return False


def ejecutar_prueba(variante, vus, repeticion):
    nombre = nombre_prueba(
        variante, vus, repeticion
    )

    if prueba_completada(nombre):
        print(f"[OMITIDA] {nombre}")
        return True

    ruta_json = RESULTADOS / f"{nombre}.json"
    ruta_log = RESULTADOS / f"{nombre}.log"
    ruta_estado = (
        RESULTADOS / f"{nombre}.estado.json"
    )

    # Evitar aceptar resultados antiguos
    if ruta_json.exists():
        ruta_json.unlink()

    entorno = os.environ.copy()

    entorno.update({
        "EXP_VARIANT": variante,
        "EXP_VUS": str(vus),
        "EXP_REPETITION": str(repeticion),
        "EXP_WARMUP": WARMUP,
        "EXP_MEASURE": MEASURE,
        "EXP_COOLDOWN": COOLDOWN,
    })

    comando = [
        "k6",
        "run",
        "--summary-export",
        str(ruta_json),
        str(SCRIPT_K6),
    ]

    inicio = ahora()

    print(
        f"\n[INICIO] {nombre}",
        flush=True
    )

    codigo = -1
    error_validacion = None
    metricas = {}

    try:
        with ruta_log.open(
            "w", encoding="utf-8"
        ) as log:
            proceso = subprocess.run(
                comando,
                env=entorno,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )

        codigo = proceso.returncode

        if codigo == 0:
            if not ruta_json.exists():
                raise ValueError(
                    "k6 termino sin generar JSON."
                )

            metricas = extraer_metricas(
                ruta_json
            )

            if metricas["errores"] != 0:
                raise ValueError(
                    "Se detectaron solicitudes "
                    "O1 fallidas."
                )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
    ) as error:
        error_validacion = str(error)

        with ruta_log.open(
            "a", encoding="utf-8"
        ) as log:
            log.write(
                "\nERROR ORQUESTADOR: "
                + error_validacion
                + "\n"
            )

    fin = ahora()

    estado = (
        "COMPLETADA"
        if codigo == 0
        and error_validacion is None
        and metricas
        else "FALLIDA"
    )

    datos = {
        "prueba": nombre,
        "variante": variante,
        "operacion": "O1",
        "dataset": "S1",
        "vus": vus,
        "repeticion": repeticion,
        "inicio": inicio,
        "fin": fin,
        "estado": estado,
        "codigo_salida": codigo,
        "archivo_json": str(ruta_json),
        "archivo_log": str(ruta_log),
    }

    datos.update(metricas)

    ruta_estado.write_text(
        json.dumps(
            datos,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    registrar_csv(datos)

    print(
        f"[{estado}] {nombre}",
        flush=True
    )

    if metricas:
        print(
            "Throughput:",
            metricas["throughput_req_s"],
            "req/s",
        )
        print(
            "P95:",
            round(
                metricas["latencia_p95_ms"],
                3
            ),
            "ms",
        )

    print("Log:", ruta_log)

    return estado == "COMPLETADA"


def main():
    if not SCRIPT_K6.is_file():
        sys.exit(
            f"ERROR: No existe {SCRIPT_K6}"
        )

    if not shutil.which("k6"):
        sys.exit(
            "ERROR: k6 no esta disponible "
            "en PATH."
        )

    if not os.environ.get("K6_PASSWORD"):
        sys.exit(
            "ERROR: K6_PASSWORD no configurada."
        )

    preparar_csv()

    total = (
        len(VARIANTES)
        * len(CONCURRENCIAS)
        * REPETICIONES
    )

    print("=" * 60)
    print("EXPERIMENTO JPA - O1 - S1")
    print(
        "MODO:",
        "VALIDACION" if MODO_PRUEBA
        else "EXPERIMENTAL",
    )
    print("Pruebas:", total)
    print("Variantes:", VARIANTES)
    print("Concurrencias:", CONCURRENCIAS)
    print("Repeticiones:", REPETICIONES)
    print(
        "Fases:",
        WARMUP, MEASURE, COOLDOWN
    )
    print("=" * 60)

    for variante in VARIANTES:
        for vus in CONCURRENCIAS:
            for repeticion in range(
                1, REPETICIONES + 1
            ):
                correcto = ejecutar_prueba(
                    variante,
                    vus,
                    repeticion,
                )

                if not correcto:
                    print(
                        "\nEJECUCION DETENIDA."
                    )
                    print(
                        "Revise el log y corrija "
                        "el problema antes de reanudar."
                    )
                    sys.exit(1)

                if PAUSA_ENTRE_PRUEBAS > 0:
                    time.sleep(
                        PAUSA_ENTRE_PRUEBAS
                    )

    print(
        "\nTODAS LAS PRUEBAS "
        "PROGRAMADAS FINALIZARON."
    )


if __name__ == "__main__":
    main()
