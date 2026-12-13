
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
# Controlador seguro de datasets experimentales
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import controlador_escalas


BASE = Path(__file__).resolve().parent

SCRIPTS_K6 = {"O1": BASE / "experimento_o1.js", "O2": BASE / "experimento_o2.js"}
SCRIPT_K6 = SCRIPTS_K6["O1"]
SCRIPT_MONITOR = BASE / "monitor_recursos.py"

PROYECTOS = {
    "T0": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T0',
    "T1": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T1',
    "T2": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T2',
    "T3": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T3',
}

# PROTOCOLO CONGELADO:
# T0, T1, T2, T3 / O1, O2 / S1, S2, S3
# 1, 10, 25 VU / 10 repeticiones.
# Total oficial: 720 ejecuciones.
#
# ESTE ORQUESTADOR TODAVIA SOLO VALIDA T1/O1/S1.
# La campana oficial permanece bloqueada.

MODO_PRUEBA = os.environ.get("EXP_SMOKE") == "1"
MODO_OFICIAL = os.environ.get("EXP_OFICIAL") == "1"

if MODO_PRUEBA and MODO_OFICIAL:
    raise RuntimeError("EXP_SMOKE y EXP_OFICIAL son incompatibles")

VARIANTES = ["T0", "T1", "T2", "T3"]
OPERACIONES = ["O1", "O2"]
ESCALAS = ["S1", "S2", "S3"]
CONCURRENCIAS = [1, 10, 25]
REPETICIONES = 10

WARMUP = "60s"
MEASURE = "60s"
COOLDOWN = "60s"
PAUSA_ENTRE_PRUEBAS = 30

RESULTADOS = BASE / "resultados_o1_monitor"

if MODO_OFICIAL:
    RESULTADOS = BASE / "resultados_oficial_720"

if MODO_PRUEBA:
    if os.environ.get("EXP_PILOTO_INTEGRAL") != "1":
        VARIANTES = ["T1"]
        CONCURRENCIAS = [1]
    REPETICIONES = 1

    WARMUP = "15s"
    MEASURE = "15s"
    COOLDOWN = "15s"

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


def nombre_prueba(variante, operacion, escala, vus, repeticion):
    prefijo = "SMOKE_" if MODO_PRUEBA else ""
    return f"{prefijo}{variante}_{operacion}_{escala}_VU{vus}_R{repeticion:02d}"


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


def extraer_metricas(ruta_json, operacion):
    with ruta_json.open(
        "r",
        encoding="utf-8"
    ) as archivo:
        contenido = json.load(archivo)

    metricas = contenido.get("metrics", {})

    requeridas = [
        f"{operacion.lower()}_duration_ms",
        f"{operacion.lower()}_errors",
        f"{operacion.lower()}_requests",
        f"{operacion.lower()}_success",
    ]

    for nombre in requeridas:
        if nombre not in metricas:
            raise ValueError(
                f"Falta la metrica: {nombre}"
            )

    duracion = metricas[f"{operacion.lower()}_duration_ms"]

    solicitudes = int(
        metricas[f"{operacion.lower()}_requests"]["count"]
    )

    exitosas = int(
        metricas[f"{operacion.lower()}_success"]["count"]
    )

    tasa_error = float(
        metricas[f"{operacion.lower()}_errors"]["value"]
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


def analizar_eventos(ruta_eventos, vus, operacion):
    if not ruta_eventos.is_file():
        raise ValueError("No existe JSON de eventos k6.")

    marcas = []
    tiempos_http = []
    inicios_http = []

    metrica_inicio = (
        f"{operacion.lower()}_request_start_epoch_ms"
    )
    metrica_ventana = (
        f"{operacion.lower()}_measurement_start_epoch_ms"
    )

    with ruta_eventos.open("r", encoding="utf-8") as archivo:
        for numero, linea in enumerate(archivo, start=1):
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

            if nombre == metrica_ventana:
                if (
                    etiquetas.get("phase") != "measurement"
                    or etiquetas.get("operation") != operacion
                ):
                    raise ValueError(
                        "Marca de ventana con etiquetas invalidas."
                    )

                valor = float(datos["value"])

                if not 1500000000000 < valor < 4000000000000:
                    raise ValueError("Epoch ms invalido.")

                marcas.append(valor)

            elif (
                nombre == metrica_inicio
                and etiquetas.get("phase") == "measurement"
                and etiquetas.get("operation") == operacion
            ):
                valor = float(datos["value"])

                if not 1500000000000 < valor < 4000000000000:
                    raise ValueError("Inicio HTTP invalido.")

                inicios_http.append(
                    datetime.fromtimestamp(
                        valor / 1000,
                        tz=timezone.utc
                    )
                )

            elif (
                nombre == "http_req_duration"
                and etiquetas.get("phase") == "measurement"
                and etiquetas.get("operation") == operacion
            ):
                instante = datetime.fromisoformat(
                    datos["time"].replace("Z", "+00:00")
                )

                if instante.tzinfo is None:
                    raise ValueError(
                        "HTTP sin zona horaria."
                    )

                duracion_ms = float(datos["value"])

                if not 0 <= duracion_ms < 3600000:
                    raise ValueError(
                        "Duracion HTTP invalida."
                    )

                tiempos_http.append(
                    instante.astimezone(timezone.utc)
                )

    if len(marcas) != vus:
        raise ValueError(
            f"Marcas esperadas: {vus}; encontradas: {len(marcas)}"
        )

    if max(marcas) - min(marcas) > 1:
        raise ValueError(
            "Las marcas de los VU no coinciden."
        )

    if not tiempos_http:
        raise ValueError(
            "No hay eventos HTTP de measurement."
        )

    if len(inicios_http) != len(tiempos_http):
        raise ValueError(
            "Cantidad de inicios HTTP diferente de "
            "cantidad de eventos HTTP: "
            f"{len(inicios_http)} vs {len(tiempos_http)}"
        )

    inicio = datetime.fromtimestamp(
        marcas[0] / 1000,
        tz=timezone.utc
    )

    fin = inicio + timedelta(
        seconds=segundos(MEASURE)
    )

    tolerancia = timedelta(milliseconds=100)

    if (
        min(inicios_http) < inicio - tolerancia
        or max(inicios_http) >= fin + tolerancia
    ):
        desfase_inicial_ms = (
            min(inicios_http) - inicio
        ).total_seconds() * 1000

        desfase_final_ms = (
            max(inicios_http) - fin
        ).total_seconds() * 1000

        raise ValueError(
            "Inicio HTTP fuera de measurement. "
            f"Desfase inicial: {desfase_inicial_ms:.3f} ms; "
            f"desfase final: {desfase_final_ms:.3f} ms."
        )

    return {
        "eventos_medicion": len(tiempos_http),
        "inicios_http_verificados": len(inicios_http),
        "primer_inicio_http_utc": min(
            inicios_http
        ).isoformat(),
        "ultimo_inicio_http_utc": max(
            inicios_http
        ).isoformat(),
        "primer_evento_medicion_utc": min(
            tiempos_http
        ).isoformat(),
        "ultimo_evento_medicion_utc": max(
            tiempos_http
        ).isoformat(),
        "inicio_ventana_medicion_utc": inicio.isoformat(),
        "fin_ventana_medicion_utc": fin.isoformat(),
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


def prueba_completada(nombre, vus, operacion):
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

        metricas = extraer_metricas(ruta_json, operacion)

        eventos = analizar_eventos(ruta_eventos, vus, operacion)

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


def ejecutar_prueba(variante, operacion, escala, vus, repeticion):
    nombre = nombre_prueba(
        variante, operacion, escala, vus, repeticion
    )

    if prueba_completada(nombre, vus, operacion):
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
        "EXP_OPERATION": operacion,
        "EXP_SCALE": escala,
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
        str(SCRIPTS_K6[operacion]),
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

        # Esperar tres muestras antes de iniciar k6.
        limite_monitor = time.monotonic() + 15
        monitor_preparado = False

        while time.monotonic() < limite_monitor:
            if monitor.poll() is not None:
                raise RuntimeError(
                    "El monitor termino durante la preparacion."
                )

            if ruta_recursos.is_file():
                with ruta_recursos.open(
                    "r", encoding="utf-8", newline=""
                ) as archivo:
                    filas_monitor = sum(
                        1 for _ in csv.DictReader(archivo)
                    )

                if filas_monitor >= 3:
                    monitor_preparado = True
                    break

            time.sleep(0.2)

        if not monitor_preparado:
            raise RuntimeError(
                "MONITOR_NO_PREPARADO: menos de 3 muestras."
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

        metricas = extraer_metricas(ruta_json, operacion)

        if metricas["errores"] != 0:
            raise ValueError(
                "Se detectaron solicitudes fallidas."
            )

        eventos = analizar_eventos(ruta_eventos, vus, operacion)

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
        import traceback
        traceback.print_exc()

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
        "operacion": operacion,
        "dataset": escala,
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




RUTAS_TRATAMIENTOS = {
    "T0": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T0',
    "T1": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T1',
    "T2": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T2',
    "T3": Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-T3',
}




def iniciar_tratamiento_global(variante):
    import subprocess
    if variante not in RUTAS_TRATAMIENTOS:
        raise RuntimeError("Tratamiento no autorizado")
    proyecto = RUTAS_TRATAMIENTOS[variante]
    mvnw = proyecto / "mvnw.cmd"
    if not mvnw.is_file():
        raise RuntimeError(f"No existe Maven Wrapper en {proyecto}")
    carpeta_logs = BASE / "logs_tratamientos"
    carpeta_logs.mkdir(parents=True, exist_ok=True)
    archivo_log = carpeta_logs / f"spring_{variante}.log"
    salida = open(archivo_log, "ab")
    try:
        proceso = subprocess.Popen(
            ["cmd", "/c", str(mvnw), "spring-boot:run", "-Dspring-boot.run.profiles=experiment"],
            cwd=str(proyecto),
            stdout=salida,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    finally:
        salida.close()
    print("TRATAMIENTO_INICIADO:", variante)
    print("PID:", proceso.pid)
    print("LOG:", archivo_log)
    return proceso




def esperar_spring_global(proceso, timeout=180):
    import time
    import urllib.request
    import urllib.error
    limite = time.monotonic() + timeout
    url = "http://127.0.0.1:8080/login"
    while time.monotonic() < limite:
        if proceso.poll() is not None:
            raise RuntimeError(f"Spring Boot finalizo: codigo={proceso.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=3) as respuesta:
                if respuesta.status in (200, 302):
                    print("SPRING_HTTP_DISPONIBLE:", respuesta.status)
                    return True
        except urllib.error.HTTPError as error:
            if error.code in (200, 302):
                print("SPRING_HTTP_DISPONIBLE:", error.code)
                return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(2)
    raise TimeoutError("Spring Boot no respondio dentro del tiempo permitido")




def detener_tratamiento_global(proceso):
    import subprocess
    import time
    if proceso is None:
        return
    pid = proceso.pid
    resultado = subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    try:
        proceso.wait(timeout=15)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"No se pudo cerrar el proceso PID={pid}")
    if resultado.returncode != 0 and proceso.returncode is None:
        raise RuntimeError(f"Fallo al cerrar Spring Boot PID={pid}: {resultado.stderr}")
    time.sleep(3)
    print("TRATAMIENTO_DETENIDO_PID:", pid)






def verificar_puerto_8080_libre():
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conexion:
        conexion.settimeout(2)
        ocupado = conexion.connect_ex(("127.0.0.1", 8080)) == 0
    if ocupado:
        raise RuntimeError("PUERTO_8080_OCUPADO: detener servidor anterior antes de continuar")
    print("PUERTO_8080_LIBRE: True")


def ejecutar_con_tratamiento_global(variante, ejecutar_bloque):
    if variante not in RUTAS_TRATAMIENTOS:
        raise RuntimeError("Tratamiento no autorizado")
    verificar_puerto_8080_libre()
    proceso = None
    try:
        proceso = iniciar_tratamiento_global(variante)
        esperar_spring_global(proceso)
        print("TRATAMIENTO_LISTO:", variante)
        return ejecutar_bloque()
    finally:
        if proceso is not None:
            detener_tratamiento_global(proceso)


def preparar_escala_global(escala, password_hash, autorizar=False):
    if escala not in controlador_escalas.ESCALAS_PERMITIDAS:
        raise RuntimeError("Escala experimental no autorizada")
    if not autorizar:
        raise RuntimeError("Cambio de escala bloqueado hasta validar recuperacion S1")
    controlador_escalas.cambiar_escala(
        escala,
        password_hash,
        autorizar_reemplazo=True,
    )
    print("ESCALA_GLOBAL_PREPARADA:", escala)


def validar_25_vus_aislado():
    global RESULTADOS, CSV_RESUMEN, WARMUP, MEASURE, COOLDOWN
    if os.environ.get("EXP_VALIDAR_25_VUS") != "1":
        return False

    if not MODO_PRUEBA:
        raise RuntimeError("EXP_SMOKE debe estar activado")

    if not os.environ.get("K6_PASSWORD"):
        raise RuntimeError("K6_PASSWORD no configurada")

    carpeta_original = RESULTADOS
    csv_original = CSV_RESUMEN
    warmup_original = WARMUP
    measure_original = MEASURE
    cooldown_original = COOLDOWN

    try:
        RESULTADOS = BASE / "resultados_validacion_25_vus_o2"
        CSV_RESUMEN = RESULTADOS / "resumen.csv"
        RESULTADOS.mkdir(parents=True, exist_ok=True)

        WARMUP = "15s"
        MEASURE = "15s"
        COOLDOWN = "15s"

        preparar_csv()

        print("VALIDACION_AISLADA_25_VUS")
        print("Tratamiento: T1")
        print("Operacion: O2")
        print("Escala: S1")
        print("Concurrencia: 25 VUs")
        print("Fases: 15s / 15s / 15s")

        def ejecutar_bloque():
            if not ejecutar_prueba("T1", "O2", "S1", 25, 1):
                raise RuntimeError("VALIDACION_25_VUS_FALLIDA")

        ejecutar_con_tratamiento_global("T1", ejecutar_bloque)

        print("VALIDACION_25_VUS_FINALIZADA")
        return True

    finally:
        RESULTADOS = carpeta_original
        CSV_RESUMEN = csv_original
        WARMUP = warmup_original
        MEASURE = measure_original
        COOLDOWN = cooldown_original

def main():
    if validar_25_vus_aislado(): return
    # BLOQUEO DE SEGURIDAD:
    # Nunca iniciar campana oficial desde
    # este orquestador de preparacion.
    if not (MODO_PRUEBA or MODO_OFICIAL):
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

    import bcrypt
    password_hash = bcrypt.hashpw(os.environ["K6_PASSWORD"].encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    print("PASSWORD_HASH_EXPERIMENTAL: PREPARADO")

    global REPETICIONES
    if os.environ.get("EXP_PILOTO_INTEGRAL") == "1":
        REPETICIONES = 1
        print("PILOTO_INTEGRAL_72: ACTIVADO")

    # Limpieza automatica exclusiva del piloto integral.
    if MODO_PRUEBA and os.environ.get("EXP_PILOTO_INTEGRAL") == "1":
        if os.environ.get("EXP_LIMPIAR_PILOTO") != "1":
            raise RuntimeError(
                "Para reiniciar el piloto configure EXP_LIMPIAR_PILOTO=1"
            )

        carpeta_esperada = (
            BASE / "resultados_validacion_o1_sincronizado"
        ).resolve()

        if RESULTADOS.resolve() != carpeta_esperada:
            raise RuntimeError(
                "SEGURIDAD: carpeta de resultados inesperada"
            )

        if RESULTADOS.exists():
            if not RESULTADOS.is_dir() or RESULTADOS.is_symlink():
                raise RuntimeError(
                    "SEGURIDAD: destino de limpieza no es una carpeta normal"
                )

            shutil.rmtree(RESULTADOS)
            print("RESULTADOS_PILOTO_ANTERIORES_ELIMINADOS")
        else:
            print("CARPETA_PILOTO_SIN_RESULTADOS_ANTERIORES")

        print("LIMPIEZA_AUTOMATICA_PILOTO_COMPLETADA")
    if MODO_OFICIAL:
        if os.environ.get("EXP_CONFIRMAR_720") != "SI":
            raise RuntimeError("FALTA_CONFIRMACION_OFICIAL")

        if os.environ.get("EXP_PILOTO_INTEGRAL") == "1":
            raise RuntimeError("PILOTO_INCOMPATIBLE_CON_OFICIAL")

        if os.environ.get("EXP_PILOTO_S1") == "1":
            raise RuntimeError("OMISION_S1_NO_AUTORIZADA")

        if RESULTADOS.is_symlink():
            raise RuntimeError("CARPETA_OFICIAL_ES_ENLACE")

        if RESULTADOS.exists():
            if os.environ.get("EXP_REANUDAR_OFICIAL") != "SI":
                raise RuntimeError(
                    "CARPETA_OFICIAL_YA_EXISTE: ejecucion bloqueada"
                )

            if not RESULTADOS.is_dir():
                raise RuntimeError("DESTINO_OFICIAL_INVALIDO")

            raise RuntimeError(
                "REANUDACION_PENDIENTE_DE_VALIDACION_DE_BLOQUES"
            )

        if os.environ.get("EXP_REANUDAR_OFICIAL") == "SI":
            raise RuntimeError("NO_EXISTE_CAMPANA_PARA_REANUDAR")

        total_oficial = (
            len(VARIANTES) * len(OPERACIONES)
            * len(ESCALAS) * len(CONCURRENCIAS)
            * REPETICIONES
        )

        if total_oficial != 720:
            raise RuntimeError("TOTAL_OFICIAL_INCORRECTO")

        if (WARMUP, MEASURE, COOLDOWN) != ("60s", "60s", "60s"):
            raise RuntimeError("DURACIONES_OFICIALES_INCORRECTAS")

        if PAUSA_ENTRE_PRUEBAS != 30:
            raise RuntimeError("PAUSA_OFICIAL_INCORRECTA")

        print("CAMPANA_OFICIAL_720_AUTORIZADA")

    preparar_csv()

    total = (
        len(VARIANTES) * len(OPERACIONES)
        * len(ESCALAS) * len(CONCURRENCIAS)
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

    try:
        for escala in ESCALAS:
            if os.environ.get("EXP_PILOTO_S1") == "1" and escala == "S1":
                print("PILOTO_S1: se conservan los datos existentes")
            else:
                preparar_escala_global(escala, password_hash, autorizar=(MODO_OFICIAL or os.environ.get("EXP_PILOTO_INTEGRAL") == "1"))
            for variante in VARIANTES:
                def ejecutar_bloque():
                    for operacion in OPERACIONES:
                        for vus in CONCURRENCIAS:
                            for repeticion in range(1, REPETICIONES + 1):
                                correcto = ejecutar_prueba(variante, operacion, escala, vus, repeticion)
                                if not correcto:
                                    raise RuntimeError("EJECUCION DETENIDA: prueba fallida")
                                if PAUSA_ENTRE_PRUEBAS > 0:
                                    time.sleep(PAUSA_ENTRE_PRUEBAS)
                ejecutar_con_tratamiento_global(variante, ejecutar_bloque)
    finally:
        if MODO_OFICIAL or os.environ.get("EXP_PILOTO_INTEGRAL") == "1":
            from restaurar_s1 import restaurar_s1
            verificar_puerto_8080_libre()
            restaurar_s1(autorizar=True)

    print(
        "\nTODAS LAS VALIDACIONES "
        "PROGRAMADAS FINALIZARON."
    )


if __name__ == "__main__":
    main()
