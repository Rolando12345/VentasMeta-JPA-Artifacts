
import os
import sys
import re
import csv
import json
import time
import hashlib
import getpass
import subprocess
import urllib.request
import urllib.parse
import urllib.error
import http.cookiejar

from pathlib import Path
from datetime import datetime

import orquestador_complementario as motor


ROOT = Path.home() / "VentasMeta-JPA-Complementario"

JARS = ROOT / "jars_sql_diagnostics"

JAVA = Path(
    __import__("os").environ.get('VENTASMETA_JAVA_BIN', 'java')
)

MYSQL = Path(
    __import__("os").environ.get('VENTASMETA_MYSQL_BIN', 'mysql')
)

PUERTO = 18080
BASE_URL = f"http://127.0.0.1:{PUERTO}"

DATABASE = "ventasmeta_complementario"
DB_USER = "ventasmeta_comp"

VARIANTES = ["C0", "C1", "C2", "C3"]
ESCALAS = ["S1", "S3"]

OPERACIONES = {
    "O1": {
        "email": "usuario1.empresa1@example.com",
        "ruta": "/inventario",
    },
    "O2": {
        "email": "usuario2.empresa1@example.com",
        "ruta": "/ventas/filtrarventas",
    },
}

STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

OUT = ROOT / "diagnostico_sql" / STAMP

OUT.mkdir(parents=True, exist_ok=False)

RESULTADOS = []
INCIDENCIAS = []
PROCESO = None

DB_PASSWORD = getpass.getpass(
    "Contrasena MySQL ventasmeta_comp: "
)

ROOT_PASSWORD = getpass.getpass(
    "Contrasena MySQL root: "
)

K6_PASSWORD = getpass.getpass(
    "Contrasena usuario experimental: "
)

os.environ["VENTASMETA_COMP_DB_PASSWORD"] = DB_PASSWORD
os.environ["K6_PASSWORD"] = K6_PASSWORD


def sha256(path):

    h = hashlib.sha256()

    with path.open("rb") as f:
        for bloque in iter(lambda: f.read(1048576), b""):
            h.update(bloque)

    return h.hexdigest()


def guardar_json(path, contenido):

    path.write_text(
        json.dumps(
            contenido,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )


def guardar_csv(path, filas):

    if not filas:
        return

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=list(filas[0].keys()),
        )

        writer.writeheader()
        writer.writerows(filas)


def mysql(sql, usuario="root"):

    entorno = os.environ.copy()

    entorno["MYSQL_PWD"] = (
        ROOT_PASSWORD
        if usuario == "root"
        else DB_PASSWORD
    )

    p = subprocess.run(
        [
            str(MYSQL),
            "--host=127.0.0.1",
            "--port=3306",
            f"--user={usuario}",
            "--batch",
            "--skip-column-names",
            "--default-character-set=utf8mb4",
            "-e",
            sql,
        ],
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )

    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip())

    return p.stdout.splitlines()


def comprobar_entorno():

    motor.verificar_procesos()
    motor.verificar_puerto()

    for archivo in [JAVA, MYSQL]:
        if not archivo.exists():
            raise FileNotFoundError(archivo)

    manifiesto = []

    for variante in VARIANTES:

        jar = JARS / f"{variante}_diagnostics.jar"

        if not jar.exists():
            raise FileNotFoundError(jar)

        manifiesto.append({
            "variante": variante,
            "archivo": jar.name,
            "bytes": jar.stat().st_size,
            "sha256": sha256(jar),
        })

    guardar_csv(
        OUT / "manifiesto_jars.csv",
        manifiesto,
    )

    mysql(
        f"SELECT COUNT(*) FROM {DATABASE}.usuario;",
        DB_USER,
    )

    estado = mysql(
        "SELECT ENABLED "
        "FROM performance_schema.setup_consumers "
        "WHERE NAME='events_statements_history_long';"
    )

    if estado != ["YES"]:
        raise RuntimeError(
            "Performance Schema history_long no habilitado"
        )

    print("Entorno validado correctamente.")


def iniciar_jvm(variante, carpeta):

    global PROCESO

    motor.verificar_procesos()
    motor.verificar_puerto()

    jar = JARS / f"{variante}_diagnostics.jar"

    entorno = os.environ.copy()

    entorno.update({
        "SPRING_PROFILES_ACTIVE":
            "experiment,sql-diagnostics",

        "SPRING_DATASOURCE_URL":
            f"jdbc:mysql://localhost:3306/{DATABASE}"
            "?sslMode=DISABLED"
            "&allowPublicKeyRetrieval=true",

        "SPRING_DATASOURCE_USERNAME": DB_USER,

        "SPRING_DATASOURCE_PASSWORD": DB_PASSWORD,

        "SPRING_JPA_HIBERNATE_DDL_AUTO": "none",
    })

    comando = [
        str(JAVA),
        "-jar",
        str(jar),
        "--spring.profiles.active=experiment,sql-diagnostics",
        f"--server.port={PUERTO}",
        "--server.address=127.0.0.1",
        "--spring.jpa.hibernate.ddl-auto=none",
        "--spring.jpa.properties.hibernate.generate_statistics=false",
    ]

    with (carpeta / "spring.log").open("wb") as log:

        PROCESO = subprocess.Popen(
            comando,
            cwd=str(ROOT),
            env=entorno,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

    limite = time.monotonic() + 180

    while time.monotonic() < limite:

        if PROCESO.poll() is not None:
            raise RuntimeError(
                "JVM finalizo durante el arranque"
            )

        try:

            with urllib.request.urlopen(
                BASE_URL + "/login",
                timeout=5,
            ) as respuesta:

                if respuesta.status == 200:
                    return

        except (OSError, urllib.error.URLError):
            pass

        time.sleep(2)

    raise RuntimeError("Tiempo de arranque agotado")


def detener_jvm():

    global PROCESO

    if PROCESO is None:
        return

    if PROCESO.poll() is None:

        PROCESO.terminate()

        try:
            PROCESO.wait(timeout=30)
        except subprocess.TimeoutExpired:
            PROCESO.kill()
            PROCESO.wait(timeout=15)

    PROCESO = None

    time.sleep(2)


class SinRedireccion(
    urllib.request.HTTPRedirectHandler
):

    def redirect_request(
        self,
        req,
        fp,
        code,
        msg,
        headers,
        newurl,
    ):
        return None


def solicitud(cliente, ruta, datos=None):

    body = None

    if datos is not None:
        body = urllib.parse.urlencode(
            datos
        ).encode("utf-8")

    req = urllib.request.Request(
        BASE_URL + ruta,
        data=body,
        headers={
            "User-Agent": "VentasMeta-SQL-Diagnostics",
        },
    )

    try:

        with cliente.open(
            req,
            timeout=120,
        ) as r:

            return (
                r.status,
                dict(r.headers),
                r.read().decode(
                    "utf-8",
                    errors="replace",
                ),
            )

    except urllib.error.HTTPError as e:

        return (
            e.code,
            dict(e.headers),
            e.read().decode(
                "utf-8",
                errors="replace",
            ),
        )


def autenticar(operacion):

    cookies = http.cookiejar.CookieJar()

    cliente = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cookies),
        SinRedireccion(),
    )

    status, headers, html = solicitud(
        cliente,
        "/login",
    )

    if status != 200:
        raise RuntimeError("Login GET incorrecto")

    csrf = re.search(
        r'name="_csrf"\s+value="([^"]+)"',
        html,
    )

    if not csrf:
        raise RuntimeError("Token CSRF no encontrado")

    status, headers, html = solicitud(
        cliente,
        "/procesar-login",
        {
            "email": OPERACIONES[operacion]["email"],
            "password": K6_PASSWORD,
            "_csrf": csrf.group(1),
        },
    )

    location = next(
        (
            v for k, v in headers.items()
            if k.lower() == "location"
        ),
        "",
    )

    if (
        status not in (302, 303)
        or not location
        or "/login" in location.lower()
        or "error" in location.lower()
    ):
        raise RuntimeError(
            f"Autenticacion fallida: HTTP {status}"
        )

    return cliente


def conexiones_aplicacion():

    filas = mysql(
        "SELECT THREAD_ID "
        "FROM performance_schema.threads "
        f"WHERE PROCESSLIST_USER='{DB_USER}' "
        f"AND PROCESSLIST_DB='{DATABASE}' "
        "AND INSTRUMENTED='YES' "
        "AND HISTORY='YES';"
    )

    return {int(x) for x in filas}


def eventos_sql(threads):

    if not threads:
        return []

    ids = ",".join(
        str(x) for x in sorted(threads)
    )

    sql = (
        "SELECT "
        "THREAD_ID,EVENT_ID,EVENT_NAME,"
        "COALESCE(HEX(SQL_TEXT),''),"
        "COALESCE(HEX(DIGEST_TEXT),''),"
        "ROWS_EXAMINED,ROWS_SENT,"
        "ROWS_AFFECTED,NO_INDEX_USED,"
        "NO_GOOD_INDEX_USED,SELECT_SCAN,"
        "SELECT_FULL_JOIN,MYSQL_ERRNO,ERRORS "
        "FROM performance_schema.events_statements_history_long "
        f"WHERE THREAD_ID IN ({ids}) "
        f"AND CURRENT_SCHEMA='{DATABASE}' "
        "ORDER BY THREAD_ID,EVENT_ID;"
    )

    filas = []

    for linea in mysql(sql):

        p = linea.split("\t")

        if len(p) != 14:
            raise RuntimeError(
                "Formato inesperado de Performance Schema"
            )

        filas.append({
            "thread_id": int(p[0]),
            "event_id": int(p[1]),
            "event_name": p[2],

            "sql_text": bytes.fromhex(
                p[3]
            ).decode("utf-8", errors="replace"),

            "digest_text": bytes.fromhex(
                p[4]
            ).decode("utf-8", errors="replace"),

            "rows_examined": int(p[5]),
            "rows_sent": int(p[6]),
            "rows_affected": int(p[7]),
            "no_index_used": int(p[8]),
            "no_good_index_used": int(p[9]),
            "select_scan": int(p[10]),
            "select_full_join": int(p[11]),
            "mysql_errno": int(p[12]),
            "errors": int(p[13]),
        })

    return filas


def clave_evento(evento):

    return (
        evento["thread_id"],
        evento["event_id"],
    )


def diagnosticar(
    escala,
    variante,
    operacion,
    carpeta,
):

    cliente = autenticar(operacion)

    ruta = OPERACIONES[operacion]["ruta"]

    time.sleep(1)

    threads_antes = conexiones_aplicacion()

    if not threads_antes:
        raise RuntimeError(
            "No se detectaron conexiones JDBC instrumentadas"
        )

    anteriores = eventos_sql(threads_antes)

    claves_antes = {
        clave_evento(e) for e in anteriores
    }

    log_path = carpeta / "spring.log"

    offset = log_path.stat().st_size

    status, headers, html = solicitud(
        cliente,
        ruta,
    )

    threads_despues = conexiones_aplicacion()

    posteriores = eventos_sql(
        threads_antes | threads_despues
    )

    nuevos = [
        e for e in posteriores
        if clave_evento(e) not in claves_antes
    ]

    selects = [
        e for e in nuevos
        if e["event_name"] == "statement/sql/select"
    ]

    with log_path.open("rb") as f:

        f.seek(offset)

        fragmento = f.read().decode(
            "utf-8",
            errors="replace",
        )

    (carpeta / "operacion_sql.log").write_text(
        fragmento,
        encoding="utf-8",
    )

    guardar_json(
        carpeta / "eventos_antes.json",
        anteriores,
    )

    guardar_json(
        carpeta / "eventos_despues.json",
        posteriores,
    )

    guardar_json(
        carpeta / "eventos_operacion.json",
        nuevos,
    )

    guardar_csv(
        carpeta / "sentencias_select.csv",
        selects,
    )

    header_count = next(
        (
            v for k, v in headers.items()
            if k.lower() == "x-experiment-sql-count"
        ),
        None,
    )

    if status != 200:
        raise RuntimeError(
            f"Operacion devolvio HTTP {status}"
        )

    if header_count is None:
        raise RuntimeError(
            "Cabecera SQL Count ausente"
        )

    if not selects:
        raise RuntimeError(
            "No se capturaron sentencias SELECT"
        )

    if any(
        e["errors"] or e["mysql_errno"]
        for e in nuevos
    ):
        raise RuntimeError(
            "Se detectaron errores SQL"
        )

    claves_despues = {
        clave_evento(e) for e in posteriores
    }

    if not claves_antes.issubset(claves_despues):
        raise RuntimeError(
            "Historial SQL desplazado durante la captura"
        )

    resultado = {
        "escala": escala,
        "variante": variante,
        "operacion": operacion,
        "ruta": ruta,
        "http_status": status,
        "hibernate_sql_count": int(header_count),
        "mysql_select_count": len(selects),
        "mysql_events_count": len(nuevos),

        "rows_examined": sum(
            e["rows_examined"] for e in selects
        ),

        "rows_sent": sum(
            e["rows_sent"] for e in selects
        ),

        "no_index_used": sum(
            e["no_index_used"] for e in selects
        ),

        "no_good_index_used": sum(
            e["no_good_index_used"] for e in selects
        ),

        "select_scan": sum(
            e["select_scan"] for e in selects
        ),

        "select_full_join": sum(
            e["select_full_join"] for e in selects
        ),

        "threads_antes": len(threads_antes),
        "threads_despues": len(threads_despues),

        "threads_estables":
            threads_antes == threads_despues,

        "html_bytes": len(
            html.encode("utf-8")
        ),

        "estado": "OK",
    }

    guardar_json(
        carpeta / "resultado.json",
        resultado,
    )

    return resultado


def ejecutar():

    comprobar_entorno()

    total = (
        len(ESCALAS)
        * len(VARIANTES)
        * len(OPERACIONES)
    )

    numero = 0

    for escala in ESCALAS:

        print("\nPreparando escala:", escala)

        motor.preparar_escala(escala)

        for variante in VARIANTES:

            for operacion in OPERACIONES:

                numero += 1

                nombre = (
                    f"{escala}_{variante}_{operacion}"
                )

                carpeta = OUT / nombre

                carpeta.mkdir(exist_ok=False)

                print(
                    f"\n[{numero}/{total}] {nombre}",
                    flush=True,
                )

                try:

                    iniciar_jvm(variante, carpeta)

                    resultado = diagnosticar(
                        escala,
                        variante,
                        operacion,
                        carpeta,
                    )

                    RESULTADOS.append(resultado)

                    print(
                        "OK | Hibernate:",
                        resultado["hibernate_sql_count"],
                        "| MySQL SELECT:",
                        resultado["mysql_select_count"],
                        "| Filas examinadas:",
                        resultado["rows_examined"],
                        "| Filas devueltas:",
                        resultado["rows_sent"],
                        flush=True,
                    )

                except Exception as e:

                    incidencia = {
                        "escenario": nombre,
                        "error": str(e),
                    }

                    INCIDENCIAS.append(incidencia)

                    guardar_json(
                        carpeta / "incidencia.json",
                        incidencia,
                    )

                    print(
                        "ERROR:",
                        str(e),
                        flush=True,
                    )

                    raise

                finally:

                    detener_jvm()

                    guardar_csv(
                        OUT / "resultados_sql.csv",
                        RESULTADOS,
                    )

                    guardar_json(
                        OUT / "incidencias.json",
                        INCIDENCIAS,
                    )


def finalizar():

    detener_jvm()

    try:

        mysql(
            "UPDATE performance_schema.setup_consumers "
            "SET ENABLED='NO' "
            "WHERE NAME='events_statements_history_long';"
        )

        estado = mysql(
            "SELECT ENABLED "
            "FROM performance_schema.setup_consumers "
            "WHERE NAME='events_statements_history_long';"
        )

        restaurado = estado == ["NO"]

    except Exception as e:

        restaurado = False

        INCIDENCIAS.append({
            "escenario": "RESTAURACION",
            "error": str(e),
        })

    guardar_json(
        OUT / "incidencias.json",
        INCIDENCIAS,
    )

    resumen = {
        "escenarios_planificados": 16,
        "escenarios_completados": len(RESULTADOS),
        "incidencias": len(INCIDENCIAS),
        "performance_schema_restaurado": restaurado,
        "campana": "diagnostico_independiente",
        "incluido_en_880_ejecuciones": False,
        "fecha_final": datetime.now().isoformat(),
    }

    guardar_json(
        OUT / "resumen_diagnostico.json",
        resumen,
    )

    inventario = []

    for archivo in sorted(OUT.rglob("*")):

        if archivo.is_file():

            inventario.append({
                "archivo": str(
                    archivo.relative_to(OUT)
                ),
                "bytes": archivo.stat().st_size,
                "sha256": sha256(archivo),
            })

    guardar_csv(
        OUT / "inventario_evidencias.csv",
        inventario,
    )

    print("\n" + "=" * 65)
    print("DIAGNOSTICO SQL FINALIZADO")
    print("Escenarios:", len(RESULTADOS), "/ 16")
    print("Incidencias:", len(INCIDENCIAS))
    print("Performance Schema restaurado:", restaurado)
    print("Evidencias:", OUT)
    print("=" * 65)


if __name__ == "__main__":

    codigo = 0

    try:

        ejecutar()

    except KeyboardInterrupt:

        codigo = 1

        INCIDENCIAS.append({
            "escenario": "INTERRUPCION",
            "error": "Interrumpido por el operador",
        })

    except Exception as e:

        codigo = 1

        print("\nERROR GENERAL:", str(e))

        if not INCIDENCIAS:

            INCIDENCIAS.append({
                "escenario": "GENERAL",
                "error": str(e),
            })

    finally:

        finalizar()

    sys.exit(codigo)
