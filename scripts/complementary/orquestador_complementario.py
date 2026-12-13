
# -*- coding: utf-8 -*-

import os
import sys
import csv
import json
import time
import random
import socket
import shutil
import hashlib
import itertools
import subprocess
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

import bcrypt
import psutil

import orquestador_global as motor

BASE = Path(__file__).resolve().parent
SCRIPTS = BASE.parent / "scripts"

sys.path.insert(0, str(SCRIPTS))

import cargar_datos_escala as loader
import controlador_escalas as controlador

ROOT = BASE / "campana_complementaria"
PLAN = ROOT / "plan_experimental.json"
SEMILLA = 20261130
PUERTO = 18080
PAUSA = 30

TRATAMIENTOS = ["C0", "C1", "C2", "C3"]
OPERACIONES = ["O1", "O2"]
ESCALAS = ["S1", "S3"]
CONCURRENCIAS = [1, 25]
REPETICIONES = 5

JARS = {
    t: Path.home() / f"VentasMeta-JPA-{t}"
    / "target" / "CRUD-0.0.1-SNAPSHOT.jar"
    for t in TRATAMIENTOS
}

motor.WARMUP = "60s"
motor.MEASURE = "60s"
motor.COOLDOWN = "60s"

os.environ["EXP_BASE_URL"] = (
    f"http://127.0.0.1:{PUERTO}"
)


def ahora():
    return datetime.now(timezone.utc).isoformat()


def guardar_json(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)

    temporal = ruta.with_suffix(".tmp")

    temporal.write_text(
        json.dumps(datos, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    temporal.replace(ruta)


def sha256(ruta):
    h = hashlib.sha256()

    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1048576), b""):
            h.update(bloque)

    return h.hexdigest()


def evento(tipo, **datos):
    ROOT.mkdir(parents=True, exist_ok=True)

    registro = {
        "fecha_utc": ahora(),
        "evento": tipo,
        **datos,
    }

    with (ROOT / "cronologia.jsonl").open(
        "a", encoding="utf-8"
    ) as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")

    print(tipo, datos, flush=True)


def generar_plan():
    rng = random.Random(SEMILLA)
    plan = []

    orden_inicial = ESCALAS.copy()
    rng.shuffle(orden_inicial)

    bloque = 0

    for repeticion in range(1, REPETICIONES + 1):

        orden = (
            orden_inicial
            if repeticion % 2 == 1
            else list(reversed(orden_inicial))
        )

        for escala in orden:
            bloque += 1

            condiciones = list(
                itertools.product(
                    TRATAMIENTOS,
                    OPERACIONES,
                    CONCURRENCIAS,
                )
            )

            rng.shuffle(condiciones)

            for variante, operacion, vus in condiciones:

                nombre = motor.nombre_prueba(
                    variante,
                    operacion,
                    escala,
                    vus,
                    repeticion,
                )

                plan.append({
                    "orden": len(plan) + 1,
                    "bloque": bloque,
                    "variante": variante,
                    "operacion": operacion,
                    "escala": escala,
                    "vus": vus,
                    "repeticion": repeticion,
                    "nombre": nombre,
                })

    assert len(plan) == 160
    assert len({p["nombre"] for p in plan}) == 160

    return plan


def verificar_puerto():
    with socket.socket() as s:
        s.settimeout(2)

        if s.connect_ex(("127.0.0.1", PUERTO)) == 0:
            raise RuntimeError(
                f"Puerto {PUERTO} ocupado. "
                "Detener el servidor anterior."
            )


def verificar_procesos():
    rutas = [
        str(p.parent.parent).lower()
        for p in JARS.values()
    ]

    for proceso in psutil.process_iter(
        ["pid", "name", "cmdline"]
    ):
        try:
            nombre = (
                proceso.info["name"] or ""
            ).lower()

            comando = " ".join(
                proceso.info["cmdline"] or []
            ).lower()

            if nombre in ("java.exe", "java"):
                if any(ruta in comando for ruta in rutas):
                    raise RuntimeError(
                        "JVM complementaria activa: "
                        f"PID={proceso.pid}"
                    )

            if nombre in ("k6.exe", "k6"):
                raise RuntimeError(
                    f"k6 activo: PID={proceso.pid}"
                )

        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
        ):
            continue


def verificar_entorno():
    for variable in (
        "VENTASMETA_COMP_DB_PASSWORD",
        "K6_PASSWORD",
    ):
        if not os.environ.get(variable):
            raise RuntimeError(
                f"Variable no configurada: {variable}"
            )

    for comando in ("java", "k6"):
        if not shutil.which(comando):
            raise RuntimeError(
                f"Ejecutable no encontrado: {comando}"
            )

    for variante, jar in JARS.items():
        if not jar.is_file():
            raise RuntimeError(
                f"JAR inexistente: {variante}"
            )

    if loader.DATABASE != "ventasmeta_complementario":
        raise RuntimeError(
            "Base de datos no autorizada"
        )

    if (
        controlador.DATABASE_PERMITIDA
        != "ventasmeta_complementario"
    ):
        raise RuntimeError(
            "Controlador de escalas incorrecto"
        )

    verificar_procesos()
    verificar_puerto()

    conn = loader.conectar()

    try:
        cursor = conn.cursor()

        cursor.execute(
            "SELECT DATABASE(), CURRENT_USER()"
        )

        base, usuario = cursor.fetchone()

        if base != "ventasmeta_complementario":
            raise RuntimeError("Base incorrecta")

        if usuario != "ventasmeta_comp@localhost":
            raise RuntimeError("Usuario incorrecto")

    finally:
        conn.close()


def preparar_escala(escala):
    verificar_procesos()
    verificar_puerto()

    password_hash = bcrypt.hashpw(
        os.environ["K6_PASSWORD"].encode("utf-8"),
        bcrypt.gensalt(rounds=10),
    ).decode("ascii")

    evento("CARGA_ESCALA_INICIO", escala=escala)

    controlador.cambiar_escala(
        escala,
        password_hash,
        autorizar_reemplazo=True,
    )

    evento("CARGA_ESCALA_COMPLETADA", escala=escala)


def iniciar_jvm(variante, carpeta):
    verificar_procesos()
    verificar_puerto()

    jar = JARS[variante]

    entorno = os.environ.copy()

    entorno.update({
        "SPRING_PROFILES_ACTIVE": "experiment",
        "SPRING_DATASOURCE_URL": (
            "jdbc:mysql://localhost:3306/"
            "ventasmeta_complementario"
            "?sslMode=DISABLED"
            "&allowPublicKeyRetrieval=true"
        ),
        "SPRING_DATASOURCE_USERNAME": "ventasmeta_comp",
        "SPRING_DATASOURCE_PASSWORD": (
            os.environ["VENTASMETA_COMP_DB_PASSWORD"]
        ),
        "SPRING_JPA_HIBERNATE_DDL_AUTO": "none",
    })

    comando = [
        __import__('os').environ.get('VENTASMETA_JAVA_BIN', 'java'),
        "-jar",
        str(jar),
        "--spring.profiles.active=experiment",
        f"--server.port={PUERTO}",
        "--server.address=127.0.0.1",
        "--spring.jpa.hibernate.ddl-auto=none",
        "--spring.jpa.properties.hibernate.generate_statistics=false",
    ]

    with (carpeta / "spring.log").open("wb") as log:

        proceso = subprocess.Popen(
            comando,
            cwd=str(jar.parent.parent),
            env=entorno,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

    return proceso


def esperar_jvm(proceso):
    limite = time.monotonic() + 180

    while time.monotonic() < limite:

        if proceso.poll() is not None:
            raise RuntimeError(
                f"JVM finalizada: {proceso.returncode}"
            )

        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{PUERTO}/login",
                timeout=3,
            ) as respuesta:

                if respuesta.status == 200:
                    pids = {c.pid for c in psutil.net_connections(kind='tcp') if c.status == psutil.CONN_LISTEN and c.laddr.port == PUERTO}
                    if pids != {proceso.pid}:
                        raise RuntimeError(f'PID JVM incorrecto: esperado {proceso.pid}, detectado {pids}')
                    return

        except (OSError, TimeoutError):
            pass

        time.sleep(2)

    raise RuntimeError(
        "Spring Boot no inicio en 180 segundos"
    )


def detener_jvm(proceso):
    if proceso is None:
        return

    if proceso.poll() is None:
        proceso.terminate()

        try:
            proceso.wait(timeout=15)

        except subprocess.TimeoutExpired:
            proceso.kill()
            proceso.wait(timeout=15)

    os.environ.pop("EXP_JAVA_PID", None)

    time.sleep(3)
    verificar_puerto()


def configurar_motor(carpeta):
    motor.RESULTADOS = carpeta
    motor.CSV_RESUMEN = carpeta / "resumen.csv"

    motor.preparar_csv()



def validar_recursos_intento(intento, prueba, pid):
    import math

    nombre = prueba["nombre"]

    datos = json.loads(
        (intento / f"{nombre}.estado.json")
        .read_text(encoding="utf-8")
    )

    if datos["estado"] != "COMPLETADA":
        raise RuntimeError("Estado experimental invalido")

    campos = (
        "cpu_promedio_percent",
        "cpu_max_percent",
        "ram_promedio_mb",
        "ram_max_mb",
    )

    for campo in campos:
        valor = float(datos[campo])

        if not math.isfinite(valor) or valor <= 0:
            raise RuntimeError(
                f"Metrica de recursos invalida: {campo}={valor}"
            )

    if datos["muestras_cpu_ram"] < 84:
        raise RuntimeError("Muestras de recursos insuficientes")

    if datos["cpu_max_percent"] < datos["cpu_promedio_percent"]:
        raise RuntimeError("Inconsistencia CPU")

    if datos["ram_max_mb"] < datos["ram_promedio_mb"]:
        raise RuntimeError("Inconsistencia RAM")

    if datos["solicitudes"] <= 0:
        raise RuntimeError("Sin solicitudes medidas")

    if datos["exitosas"] != datos["solicitudes"]:
        raise RuntimeError("Solicitudes inconsistentes")

    if datos["errores"] != 0:
        raise RuntimeError("Errores experimentales")

    with (intento / f"{nombre}.recursos.csv").open(
        encoding="utf-8-sig", newline=""
    ) as archivo:
        filas = list(csv.DictReader(archivo))

    if not filas:
        raise RuntimeError("CSV de recursos vacio")

    pids = {int(fila["pid"]) for fila in filas}

    if pids != {int(pid)}:
        raise RuntimeError(
            f"PID de recursos incorrecto: {pids}, esperado {pid}"
        )

    print(
        "RECURSOS_VALIDADOS",
        "PID:", pid,
        "CPU:", datos["cpu_promedio_percent"],
        "RSS:", datos["ram_promedio_mb"],
        flush=True,
    )


def intento_valido(intento, prueba):
    try:
        nombre = prueba["nombre"]

        metadata = json.loads(
            (intento / "metadata.json")
            .read_text(encoding="utf-8")
        )

        if metadata.get("estado") != "COMPLETADA":
            return False

        if metadata.get("recursos_validados") is not True:
            return False

        if metadata.get("cierre_validado") is not True:
            return False

        if not metadata.get("fin_utc"):
            return False

        for campo in (
            "nombre", "orden", "bloque", "variante",
            "operacion", "escala", "vus", "repeticion"
        ):
            if metadata.get(campo) != prueba[campo]:
                return False

        archivos = (
            f"{nombre}.estado.json",
            f"{nombre}.json",
            f"{nombre}.eventos_k6.json",
            f"{nombre}.recursos.csv",
            f"{nombre}.log",
            f"{nombre}.monitor.log",
            "resumen.csv",
            "spring.log",
        )

        for archivo in archivos:
            ruta = intento / archivo

            if not ruta.is_file() or ruta.stat().st_size == 0:
                return False

        validar_recursos_intento(
            intento, prueba, metadata["pid_java"]
        )

        return True

    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return False


def completada(prueba):
    carpeta = ROOT / "ejecuciones" / prueba["nombre"]

    return any(
        intento_valido(intento, prueba)
        for intento in sorted(carpeta.glob("intento_*"))
    )


def ejecutar(prueba):
    carpeta = ROOT / "ejecuciones" / prueba["nombre"]
    carpeta.mkdir(parents=True, exist_ok=True)

    numero = 1

    while (carpeta / f"intento_{numero:03d}").exists():
        numero += 1

    intento = carpeta / f"intento_{numero:03d}"
    intento.mkdir()

    metadata = {
        **prueba,
        "intento": numero,
        "inicio_utc": ahora(),
        "estado": "INICIADA",
    }

    guardar_json(intento / "metadata.json", metadata)

    proceso = None

    try:
        evento(
            "EJECUCION_INICIO",
            prueba=prueba["nombre"],
            orden=prueba["orden"],
            intento=numero,
        )

        proceso = iniciar_jvm(
            prueba["variante"],
            intento,
        )

        metadata["pid_java"] = proceso.pid
        guardar_json(intento / "metadata.json", metadata)

        esperar_jvm(proceso)

        os.environ["EXP_JAVA_PID"] = str(proceso.pid)

        configurar_motor(intento)

        resultado = motor.ejecutar_prueba(
            prueba["variante"],
            prueba["operacion"],
            prueba["escala"],
            prueba["vus"],
            prueba["repeticion"],
        )

        if not resultado:
            raise RuntimeError(
                "Validacion experimental fallida"
            )

        validar_recursos_intento(
            intento, prueba, proceso.pid
        )

        metadata["recursos_validados"] = True
        metadata["estado"] = "COMPLETADA"

    except BaseException as error:
        metadata["estado"] = "FALLIDA_O_INTERRUMPIDA"
        metadata["error"] = str(error)
        raise

    finally:
        try:
            detener_jvm(proceso)
            metadata["cierre_validado"] = True

        except BaseException as error:
            metadata['estado'] = 'FALLIDA_O_INTERRUMPIDA'
            metadata['error_cierre'] = str(error)
            raise

        finally:
            metadata["fin_utc"] = ahora()

            guardar_json(
                intento / "metadata.json",
                metadata,
            )

            evento(
                "EJECUCION_FIN",
                prueba=prueba["nombre"],
                estado=metadata["estado"],
            )


def consolidar(plan):
    registros = []

    for prueba in plan:

        carpeta = (
            ROOT / "ejecuciones" / prueba["nombre"]
        )

        for intento in sorted(carpeta.glob("intento_*")):

            if not intento_valido(intento, prueba):
                continue

            ruta = (
                intento
                / f'{prueba["nombre"]}.estado.json'
            )

            datos = json.loads(
                ruta.read_text(encoding="utf-8")
            )

            datos.update({
                "orden_experimental": prueba["orden"],
                "bloque_experimental": prueba["bloque"],
                "intento": intento.name,
            })

            registros.append(datos)
            break

    if registros:
        campos = list(dict.fromkeys(
            clave
            for registro in registros
            for clave in registro
        ))

        ruta = ROOT / "dataset_complementario.csv"
        temporal = ruta.with_suffix(".tmp")

        with temporal.open(
            "w", encoding="utf-8", newline=""
        ) as f:

            escritor = csv.DictWriter(
                f,
                fieldnames=campos,
            )

            escritor.writeheader()
            escritor.writerows(registros)

        temporal.replace(ruta)

    guardar_json(
        ROOT / "progreso.json",
        {
            "actualizado_utc": ahora(),
            "planificadas": 160,
            "completadas": len(registros),
            "pendientes": 160 - len(registros),
        },
    )

    print(
        f"PROGRESO: {len(registros)}/160",
        flush=True,
    )

    return len(registros)


def main():
    verificar_entorno()

    ROOT.mkdir(parents=True, exist_ok=True)

    plan = generar_plan()

    manifiesto = {
        "semilla_orden": SEMILLA,
        "semilla_datos": 20261112,
        "warmup": 60,
        "measurement": 60,
        "cooldown": 60,
        "pausa": PAUSA,
        "jars_sha256": {
            t: sha256(jar)
            for t, jar in JARS.items()
        },
        "plan": plan,
    }

    if PLAN.exists():
        anterior = json.loads(
            PLAN.read_text(encoding="utf-8")
        )

        if anterior != manifiesto:
            raise RuntimeError(
                "Plan o ejecutables modificados"
            )

    else:
        guardar_json(PLAN, manifiesto)

    if "--plan" in sys.argv:
        print("PLAN_GENERADO_Y_VALIDADO")
        print("CONDICIONES: 32")
        print("EJECUCIONES: 160")
        print("BLOQUES: 10")
        print("ARCHIVO:", PLAN)
        return

    if "--ejecutar" not in sys.argv:
        raise SystemExit(
            "Utilizar --plan o --ejecutar"
        )

    bloque_actual = None

    evento("CAMPANA_INICIO_O_REANUDACION")

    try:
        for prueba in plan:

            if completada(prueba):
                continue

            if bloque_actual != prueba["bloque"]:

                preparar_escala(prueba["escala"])

                bloque_actual = prueba["bloque"]

            ejecutar(prueba)
            consolidar(plan)

            time.sleep(PAUSA)

    finally:
        total = consolidar(plan)

        evento(
            "CAMPANA_ESTADO",
            completadas=total,
            pendientes=160 - total,
        )

    if total == 160:
        print("CAMPANA_COMPLEMENTARIA_COMPLETADA")


if __name__ == "__main__":
    main()
