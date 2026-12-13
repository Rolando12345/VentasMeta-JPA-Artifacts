
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent

SCRIPT_K6 = BASE / "experimento_o1.js"
SCRIPT_MONITOR = BASE / "monitor_recursos.py"

PROYECTOS = {
    "T0": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T0',
    "T1": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T1',
    "T2": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T2',
}

# PROTOCOLO CONGELADO:
# T0, T1, T2 / O1, O2 / S1, S2, S3
# 1, 10, 25 VU / 10 repeticiones.
# Total oficial: 540 ejecuciones.
#
# ESTE ORQUESTADOR TODAVIA SOLO VALIDA T1/O1/S1.
# La campana oficial permanece bloqueada.

MODO_PRUEBA = os.environ.get("EXP_SMOKE") == "1"

VARIANTES = ["T1"]
CONCURRENCIAS = [1, 10, 25]
REPETICIONES = 10

WARMUP = "60s"
MEASURE = "120s"
COOLDOWN = "60s"
PAUSA_ENTRE_PRUEBAS = 30

RESULTADOS = BASE / "resultados_o1_monitor"

if MODO_PRUEBA:
    VARIANTES = ["T1"]
    CONCURRENCIAS = [1]
    REPETICIONES = 1

    WARMUP = "4s"
    MEASURE = "4s"
    COOLDOWN = "4s"

    PAUSA_ENTRE_PRUEBAS = 0

    RESULTADOS = (
        BASE / "resultados_validacion_o1_sincronizado"
    )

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
    "eventos_medicion",
    "primer_evento_medicion_utc",
    "ultimo_evento_medicion_utc",
    "inicio_ventana_medicion_utc",
    "fin_ventana_medicion_utc",
    "marcas_inicio_escenario",
    "muestras_cpu_ram",
    "cpu_promedio_percent",
    "cpu_max_percent",
    "ram_promedio_mb",
    "ram_max_mb",
    "archivo_json",
    "archivo_log",
    "archivo_eventos_k6",
    "archivo_recursos_csv",
    "archivo_monitor_log",
    "error_validacion",
]


def ahora():
    return datetime.now().astimezone().isoformat(
        timespec="seconds"
    )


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
    RESULTADOS.mkdir(
        parents=True,
        exist_ok=True
    )

    if CSV_RESUMEN.exists():
        with CSV_RESUMEN.open(
            "r",
            newline="",
            encoding="utf-8"
        ) as archivo:
            encabezado = next(
                csv.reader(archivo), []
            )

        if encabezado != COLUMNAS:
            raise RuntimeError(
                "CSV existente incompatible. "
                "No se sobrescribira."
            )

        return

    with CSV_RESUMEN.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as archivo:
        escritor = csv.DictWriter(
            archivo,
            fieldnames=COLUMNAS
        )
        escritor.writeheader()


def registrar_csv(datos):
    filas = []

    if CSV_RESUMEN.exists():
        with CSV_RESUMEN.open(
            "r",
            newline="",
            encoding="utf-8"
        ) as archivo:
            filas = [
                fila
                for fila in csv.DictReader(archivo)
                if fila["prueba"] != datos["prueba"]
            ]

    filas.append(datos)

    temporal = CSV_RESUMEN.with_suffix(
        ".csv.tmp"
    )

    with temporal.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as archivo:
        escritor = csv.DictWriter(
            archivo,
            fieldnames=COLUMNAS,
            extrasaction="ignore"
        )
        escritor.writeheader()
        escritor.writerows(filas)

    temporal.replace(CSV_RESUMEN)


def extraer_metricas(ruta_json):
    with ruta_json.open(
        "r",
        encoding="utf-8"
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
            "No existen solicitudes de medicion."
        )

    if exitosas > solicitudes:
        raise ValueError(
            "Exitosas supera solicitudes."
        )

    errores = solicitudes - exitosas

    if abs(
        tasa_error - errores / solicitudes
    ) > 0.000001:
        raise ValueError(
            "Tasa de error inconsistente."
        )

    for clave in [
        "avg",
        "med",
        "p(90)",
        "p(95)",
        "p(99)",
        "min",
        "max",
    ]:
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


def analizar_eventos(ruta_eventos, vus):
    if not ruta_eventos.is_file():
        raise ValueError(
            "No existe JSON de eventos k6."
        )

    marcas = []
    tiempos_http = []

    with ruta_eventos.open(
        "r",
        encoding="utf-8"
    ) as archivo:
        for numero, linea in enumerate(
            archivo, start=1
        ):
            if not linea.strip():
                continue

            try:
                evento = json.loads(linea)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"JSON invalido en linea {numero}"
                ) from error

            if evento.get("type") != "Point":
                continue

            nombre = evento.get("metric")
            datos = evento.get("data") or {}
            etiquetas = datos.get("tags") or {}

            if nombre == "o1_measurement_start_epoch_ms":
                if etiquetas.get("phase") != "measurement":
                    raise ValueError(
                        "Marca sin fase measurement."
                    )

                valor = float(datos["value"])

                if not (
                    1500000000000 < valor < 4000000000000
                ):
                    raise ValueError(
                        "Epoch ms invalido."
                    )

                marcas.append(valor)

            elif (
                nombre == "o1_duration_ms"
                and etiquetas.get("phase") == "measurement"
            ):
                instante = datetime.fromisoformat(
                    datos["time"].replace(
                        "Z", "+00:00"
                    )
                )

                if instante.tzinfo is None:
                    raise ValueError(
                        "HTTP sin zona horaria."
                    )

                tiempos_http.append(
                    instante.astimezone(timezone.utc)
                )

    if len(marcas) != vus:
        raise ValueError(
            f"Marcas esperadas: {vus}; "
            f"encontradas: {len(marcas)}"
        )

    if max(marcas) - min(marcas) > 1:
        raise ValueError(
            "Las marcas de los VU no coinciden."
        )

    if not tiempos_http:
        raise ValueError(
            "No hay eventos HTTP de measurement."
        )

    inicio = datetime.fromtimestamp(
        marcas[0] / 1000,
        tz=timezone.utc
    )

    fin = inicio + timedelta(
        seconds=segundos(MEASURE)
    )

    tolerancia = timedelta(
        milliseconds=100
    )

    if (
        min(tiempos_http) < inicio - tolerancia
        or max(tiempos_http) > fin + tolerancia
    ):
        raise ValueError(
            "Eventos HTTP fuera de measurement."
        )

    return {
        "eventos_medicion": len(tiempos_http),
        "primer_evento_medicion_utc": (
            min(tiempos_http).isoformat()
        ),
        "ultimo_evento_medicion_utc": (
            max(tiempos_http).isoformat()
        ),
        "inicio_ventana_medicion_utc": (
            inicio.isoformat()
        ),
        "fin_ventana_medicion_utc": (
            fin.isoformat()
        ),
        "marcas_inicio_escenario": len(marcas),
    }


def validar_recursos(ruta_recursos):
    if not ruta_recursos.is_file():
        raise ValueError(
            "No existe CSV de CPU/RAM."
        )

    with ruta_recursos.open(
        "r",
        newline="",
        encoding="utf-8"
    ) as archivo:
        lector = csv.DictReader(archivo)

        requeridas = {
            "timestamp_utc",
            "timestamp_epoch",
            "pid",
            "cpu_percent",
            "ram_rss_mb",
        }

        if not requeridas.issubset(
            set(lector.fieldnames or [])
        ):
            raise ValueError(
                "Columnas CPU/RAM incompletas."
            )

        primera = next(lector, None)

        if primera is None:
            raise ValueError(
                "No existen muestras CPU/RAM."
            )

        float(primera["cpu_percent"])
        float(primera["ram_rss_mb"])


def resumir_recursos_ventana(
    ruta_recursos, eventos
):
    inicio = datetime.fromisoformat(
        eventos["inicio_ventana_medicion_utc"]
    )

    fin = datetime.fromisoformat(
        eventos["fin_ventana_medicion_utc"]
    )

    seleccionadas = []

    with ruta_recursos.open(
        "r",
        newline="",
        encoding="utf-8"
    ) as archivo:
        for fila in csv.DictReader(archivo):
            instante = datetime.fromisoformat(
                fila["timestamp_utc"].replace(
                    "Z", "+00:00"
                )
            )

            if instante.tzinfo is None:
                raise ValueError(
                    "Muestra CPU/RAM sin zona horaria."
                )

            instante = instante.astimezone(
                timezone.utc
            )

            if inicio <= instante < fin:
                cpu = float(
                    fila["cpu_percent"]
                )

                ram = float(
                    fila["ram_rss_mb"]
                )

                seleccionadas.append(
                    (cpu, ram)
                )

    minimo = max(
        2,
        int(
            segundos(MEASURE)
            / 0.5
            * 0.7
        )
    )

    if len(seleccionadas) < minimo:
        raise ValueError(
            "Muestras CPU/RAM insuficientes: "
            f"{len(seleccionadas)} < {minimo}"
        )

    cpu = [
        valor[0]
        for valor in seleccionadas
    ]

    ram = [
        valor[1]
        for valor in seleccionadas
    ]

    return {
        "muestras_cpu_ram": len(seleccionadas),
        "cpu_promedio_percent": round(
            sum(cpu) / len(cpu), 6
        ),
        "cpu_max_percent": round(
            max(cpu), 6
        ),
        "ram_promedio_mb": round(
            sum(ram) / len(ram), 6
        ),
        "ram_max_mb": round(
            max(ram), 6
        ),
    }


def prueba_completada(nombre, vus):
    ruta_estado = (
        RESULTADOS / f"{nombre}.estado.json"
    )

    if not ruta_estado.is_file():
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

        ruta_eventos = (
            RESULTADOS
            / f"{nombre}.eventos_k6.json"
        )

        ruta_recursos = (
            RESULTADOS
            / f"{nombre}.recursos.csv"
        )

        metricas = extraer_metricas(
            ruta_json
        )

        eventos = analizar_eventos(
            ruta_eventos, vus
        )

        validar_recursos(
            ruta_recursos
        )

        recursos = resumir_recursos_ventana(
            ruta_recursos, eventos
        )

        return (
            metricas["errores"] == 0
            and eventos["eventos_medicion"]
            == metricas["solicitudes"]
            and recursos["muestras_cpu_ram"] > 0
        )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ):
        return False


def comando_monitor(variante, ruta_recursos):
    comando = [
        sys.executable,
        str(SCRIPT_MONITOR),
        "--salida",
        str(ruta_recursos),
        "--intervalo",
        "0.5",
    ]

    pid = os.environ.get(
        "EXP_JAVA_PID", ""
    ).strip()

    if pid:
        comando.extend([
            "--pid",
            str(int(pid)),
        ])
    else:
        comando.extend([
            "--proyecto",
            str(PROYECTOS[variante]),
        ])

    return comando


def detener_monitor(monitor):
    if monitor is None:
        return

    if monitor.poll() is not None:
        return

    monitor.terminate()

    try:
        monitor.wait(timeout=5)
    except subprocess.TimeoutExpired:
        monitor.kill()
        monitor.wait()


def ejecutar_prueba(variante, vus, repeticion):
    nombre = nombre_prueba(
        variante, vus, repeticion
    )

    if prueba_completada(nombre, vus):
        print(
            f"[OMITIDA] {nombre}",
            flush=True
        )
        return True

    ruta_json = (
        RESULTADOS / f"{nombre}.json"
    )

    ruta_log = (
        RESULTADOS / f"{nombre}.log"
    )

    ruta_eventos = (
        RESULTADOS
        / f"{nombre}.eventos_k6.json"
    )

    ruta_recursos = (
        RESULTADOS
        / f"{nombre}.recursos.csv"
    )

    ruta_monitor_log = (
        RESULTADOS
        / f"{nombre}.monitor.log"
    )

    ruta_estado = (
        RESULTADOS
        / f"{nombre}.estado.json"
    )

    for ruta in (
        ruta_json,
        ruta_eventos,
        ruta_recursos,
    ):
        if ruta.exists():
            ruta.unlink()

    entorno = os.environ.copy()

    entorno.update({
        "EXP_VARIANT": variante,
        "EXP_VUS": str(vus),
        "EXP_REPETITION": str(repeticion),
        "EXP_WARMUP": WARMUP,
        "EXP_MEASURE": MEASURE,
        "EXP_COOLDOWN": COOLDOWN,
    })

    comando_k6 = [
        "k6",
        "run",
        "--out",
        f"json={ruta_eventos}",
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
    eventos = {}
    recursos = {}

    monitor = None

    try:
        monitor_cmd = comando_monitor(
            variante, ruta_recursos
        )

        with ruta_monitor_log.open(
            "w",
            encoding="utf-8"
        ) as monitor_log:
            monitor = subprocess.Popen(
                monitor_cmd,
                stdout=monitor_log,
                stderr=subprocess.STDOUT,
            )

        time.sleep(1)

        if monitor.poll() is not None:
            raise RuntimeError(
                "El monitor no inicio."
            )

        with ruta_log.open(
            "w",
            encoding="utf-8"
        ) as log:
            proceso = subprocess.run(
                comando_k6,
                env=entorno,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )

        codigo = proceso.returncode

        if monitor.poll() is not None:
            raise RuntimeError(
                "El monitor termino antes de k6."
            )

        if codigo != 0:
            raise RuntimeError(
                f"k6 termino con codigo {codigo}"
            )

        # Detener el monitor para asegurar que
        # todas las muestras queden escritas.
        detener_monitor(monitor)
        monitor = None

        if not ruta_json.is_file():
            raise ValueError(
                "k6 no genero resumen JSON."
            )

        metricas = extraer_metricas(
            ruta_json
        )

        if metricas["errores"] != 0:
            raise ValueError(
                "Se detectaron solicitudes fallidas."
            )

        eventos = analizar_eventos(
            ruta_eventos, vus
        )

        if (
            eventos["eventos_medicion"]
            != metricas["solicitudes"]
        ):
            raise ValueError(
                "Eventos HTTP y solicitudes "
                "no coinciden."
            )

        validar_recursos(
            ruta_recursos
        )

        recursos = resumir_recursos_ventana(
            ruta_recursos, eventos
        )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
    ) as error:
        error_validacion = str(error)

        with ruta_log.open(
            "a",
            encoding="utf-8"
        ) as log:
            log.write(
                "\nERROR ORQUESTADOR: "
                + error_validacion
                + "\n"
            )

    finally:
        detener_monitor(monitor)

    fin = ahora()

    estado = (
        "COMPLETADA"
        if (
            codigo == 0
            and error_validacion is None
            and bool(metricas)
            and bool(eventos)
            and bool(recursos)
        )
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
        "archivo_eventos_k6": str(ruta_eventos),
        "archivo_recursos_csv": str(ruta_recursos),
        "archivo_monitor_log": str(ruta_monitor_log),
        "error_validacion": (
            error_validacion or ""
        ),
    }

    datos.update(metricas)
    datos.update(eventos)
    datos.update(recursos)

    ruta_estado.write_text(
        json.dumps(
            datos,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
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
            "req/s"
        )

        print(
            "P95:",
            round(
                metricas["latencia_p95_ms"], 3
            ),
            "ms"
        )

    if eventos:
        print(
            "Eventos de medicion:",
            eventos["eventos_medicion"]
        )

        print(
            "Inicio measurement:",
            eventos["inicio_ventana_medicion_utc"]
        )

        print(
            "Fin measurement:",
            eventos["fin_ventana_medicion_utc"]
        )

    if recursos:
        print(
            "Muestras CPU/RAM:",
            recursos["muestras_cpu_ram"]
        )

        print(
            "CPU promedio:",
            recursos["cpu_promedio_percent"],
            "%"
        )

        print(
            "CPU maximo:",
            recursos["cpu_max_percent"],
            "%"
        )

        print(
            "RAM promedio:",
            recursos["ram_promedio_mb"],
            "MB"
        )

        print(
            "RAM maxima:",
            recursos["ram_max_mb"],
            "MB"
        )

    if error_validacion:
        print(
            "ERROR:",
            error_validacion
        )

    print(
        "Resumen CSV:",
        CSV_RESUMEN
    )

    return estado == "COMPLETADA"


def main():
    # BLOQUEO DE SEGURIDAD:
    # Nunca iniciar campana oficial desde
    # este orquestador de preparacion.
    if not MODO_PRUEBA:
        sys.exit(
            "MODO PREPARACION: ejecucion bloqueada. "
            'Para validar use: set "EXP_SMOKE=1". '
            "Campana oficial no habilitada."
        )

    if not SCRIPT_K6.is_file():
        sys.exit(
            f"No existe: {SCRIPT_K6}"
        )

    if not SCRIPT_MONITOR.is_file():
        sys.exit(
            f"No existe: {SCRIPT_MONITOR}"
        )

    if not shutil.which("k6"):
        sys.exit(
            "k6 no disponible en PATH."
        )

    if not os.environ.get("K6_PASSWORD"):
        sys.exit(
            "K6_PASSWORD no configurada."
        )

    preparar_csv()

    total = (
        len(VARIANTES)
        * len(CONCURRENCIAS)
        * REPETICIONES
    )

    print("=" * 60)
    print("EXPERIMENTO JPA - O1 - S1")
    print("MODO: VALIDACION")
    print("Pruebas:", total)
    print("Variantes:", VARIANTES)
    print("Concurrencias:", CONCURRENCIAS)
    print("Repeticiones:", REPETICIONES)

    print(
        "Fases:",
        WARMUP,
        MEASURE,
        COOLDOWN
    )

    print(
        "Monitor CPU/RAM: ACTIVADO"
    )

    print(
        "Sincronizacion k6: ACTIVADA"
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
                    repeticion
                )

                if not correcto:
                    print(
                        "\nEJECUCION DETENIDA."
                    )
                    sys.exit(1)

                if PAUSA_ENTRE_PRUEBAS > 0:
                    time.sleep(
                        PAUSA_ENTRE_PRUEBAS
                    )

    print(
        "\nTODAS LAS VALIDACIONES "
        "PROGRAMADAS FINALIZARON."
    )


if __name__ == "__main__":
    main()
