
import os
import re
import csv
import json
import time
import hashlib
import getpass
import subprocess

from pathlib import Path
from datetime import datetime


ROOT = Path.home() / "VentasMeta-JPA-Complementario"

SOURCE = (
    ROOT
    / "diagnostico_sql"
    / "20261201_145146"
)

MYSQL = Path(
    __import__("os").environ.get('VENTASMETA_MYSQL_BIN', 'mysql')
)

DATABASE = "ventasmeta_complementario"
USER = "ventasmeta_comp"

STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

OUT = ROOT / "diagnostico_explain" / STAMP

VARIANTES = ["C0", "C1", "C2", "C3"]
OPERACIONES = ["O1", "O2"]

PASSWORD = getpass.getpass(
    "Contrasena MySQL ventasmeta_comp: "
)

RESULTADOS = []
INCIDENCIAS = []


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


def sha256(path):

    h = hashlib.sha256()

    with path.open("rb") as f:

        for bloque in iter(
            lambda: f.read(1048576),
            b"",
        ):
            h.update(bloque)

    return h.hexdigest()


def mysql(sql):

    entorno = os.environ.copy()

    entorno["MYSQL_PWD"] = PASSWORD

    p = subprocess.run(
        [
            str(MYSQL),
            "--host=127.0.0.1",
            "--port=3306",
            f"--user={USER}",
            f"--database={DATABASE}",
            "--batch",
            "--raw",
            "--skip-column-names",
            "--default-character-set=utf8mb4",
        ],
        input=sql,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )

    if p.returncode != 0:

        raise RuntimeError(
            p.stderr.strip()
        )

    return p.stdout.strip()


def validar_entorno():

    if not SOURCE.exists():

        raise FileNotFoundError(SOURCE)

    if not MYSQL.exists():

        raise FileNotFoundError(MYSQL)

    puerto = subprocess.run(
        ["netstat", "-ano"],
        capture_output=True,
        text=True,
        errors="replace",
    )

    for linea in puerto.stdout.splitlines():

        partes = linea.split()

        if (
            len(partes) >= 5
            and partes[1].endswith(":18080")
            and partes[3] == "LISTENING"
        ):

            raise RuntimeError(
                "Puerto 18080 ocupado. Detener Spring Boot."
            )

    version = mysql("SELECT VERSION();")

    print("MySQL:", version)

    esperados = {
        "empresa": 20,
        "cliente": 10000,
        "usuario": 200,
        "rol": 3,
        "usuario_roles": 200,
        "inventario": 12000,
        "venta": 60000,
        "producto_vendido": 180000,
    }

    conteos = []

    for tabla, esperado in esperados.items():

        actual = int(
            mysql(
                f"SELECT COUNT(*) FROM `{tabla}`;"
            )
        )

        conteos.append({
            "tabla": tabla,
            "esperado": esperado,
            "actual": actual,
            "coincide": actual == esperado,
        })

        if actual != esperado:

            raise RuntimeError(
                f"Escala S3 incorrecta: {tabla} "
                f"{actual} != {esperado}"
            )

    guardar_csv(
        OUT / "validacion_escala_s3.csv",
        conteos,
    )

    guardar_json(
        OUT / "entorno.json",
        {
            "mysql_version": version,
            "database": DATABASE,
            "escala": "S3",
            "usuario_mysql": USER,
            "fecha": datetime.now().isoformat(),
            "spring_boot_activo": False,
            "campana_rendimiento": False,
        },
    )

    print("Escala S3 validada.")


def validar_select(sql):

    sql = sql.strip().rstrip(";").strip()

    if not re.match(
        r"^select\b",
        sql,
        flags=re.IGNORECASE,
    ):

        raise ValueError(
            "La sentencia no es SELECT"
        )

    if ";" in sql:

        raise ValueError(
            "Multiples sentencias no permitidas"
        )

    if "?" in sql:

        raise ValueError(
            "Consulta con parametros sin resolver"
        )

    if re.search(
        r"\b("
        r"into\s+outfile|"
        r"into\s+dumpfile|"
        r"for\s+update|"
        r"for\s+share|"
        r"lock\s+in\s+share\s+mode|"
        r"get_lock|"
        r"release_lock|"
        r"sleep|"
        r"benchmark"
        r")\b",
        sql,
        flags=re.IGNORECASE,
    ):

        raise ValueError(
            "SELECT no autorizado para diagnostico"
        )

    return sql


def recuperar_consultas():

    consultas = {}

    for variante in VARIANTES:

        for operacion in OPERACIONES:

            escenario = (
                f"S3_{variante}_{operacion}"
            )

            archivo = (
                SOURCE
                / escenario
                / "sentencias_select.csv"
            )

            if not archivo.exists():

                raise FileNotFoundError(archivo)

            with archivo.open(
                encoding="utf-8-sig",
                newline="",
            ) as f:

                filas = list(
                    csv.DictReader(f)
                )

            for fila in filas:

                sql = validar_select(
                    fila["sql_text"]
                )

                clave = hashlib.sha256(
                    sql.encode("utf-8")
                ).hexdigest()

                if clave not in consultas:

                    consultas[clave] = {
                        "sql": sql,
                        "digest_text":
                            fila["digest_text"],
                        "origenes": [],
                    }

                consultas[clave]["origenes"].append({
                    "escenario": escenario,
                    "thread_id": fila["thread_id"],
                    "event_id": fila["event_id"],
                    "rows_examined":
                        int(fila["rows_examined"]),
                    "rows_sent":
                        int(fila["rows_sent"]),
                    "archivo_sha256":
                        sha256(archivo),
                })

    lista = []

    for i, (clave, consulta) in enumerate(
        consultas.items(),
        start=1,
    ):

        lista.append({
            "id": f"Q{i:02d}",
            "sha256_sql": clave,
            **consulta,
        })

    guardar_json(
        OUT / "catalogo_consultas.json",
        lista,
    )

    print(
        "Consultas SQL distintas:",
        len(lista),
    )

    return lista


def extraer_accesos(objeto):

    accesos = []

    if isinstance(objeto, dict):

        if "table_name" in objeto:

            accesos.append({
                "table_name":
                    objeto.get("table_name"),
                "access_type":
                    objeto.get("access_type"),
                "possible_keys":
                    objeto.get("possible_keys"),
                "key":
                    objeto.get("key"),
                "used_key_parts":
                    objeto.get("used_key_parts"),
                "rows_examined_per_scan":
                    objeto.get(
                        "rows_examined_per_scan"
                    ),
                "rows_produced_per_join":
                    objeto.get(
                        "rows_produced_per_join"
                    ),
                "filtered":
                    objeto.get("filtered"),
                "using_index":
                    objeto.get("using_index"),
                "attached_condition":
                    objeto.get("attached_condition"),
            })

        for valor in objeto.values():

            accesos.extend(
                extraer_accesos(valor)
            )

    elif isinstance(objeto, list):

        for valor in objeto:

            accesos.extend(
                extraer_accesos(valor)
            )

    return accesos


def ejecutar_plan(consulta):

    identificador = consulta["id"]

    sql = consulta["sql"]

    carpeta = OUT / identificador

    carpeta.mkdir(exist_ok=False)

    (carpeta / "consulta.sql").write_text(
        sql + ";\n",
        encoding="utf-8",
    )

    guardar_json(
        carpeta / "origenes.json",
        consulta["origenes"],
    )

    inicio = time.monotonic()

    plan_json = mysql(
        "START TRANSACTION READ ONLY;\n"
        "EXPLAIN FORMAT=JSON "
        + sql
        + ";\nROLLBACK;"
    )

    plan_objeto = json.loads(plan_json)

    guardar_json(
        carpeta / "explain.json",
        plan_objeto,
    )

    plan_tree = mysql(
        "START TRANSACTION READ ONLY;\n"
        "EXPLAIN FORMAT=TREE "
        + sql
        + ";\nROLLBACK;"
    )

    (carpeta / "explain_tree.txt").write_text(
        plan_tree,
        encoding="utf-8",
    )

    plan_analyze = mysql(
        "SET SESSION MAX_EXECUTION_TIME=60000;\n"
        "START TRANSACTION READ ONLY;\n"
        "EXPLAIN ANALYZE "
        + sql
        + ";\nROLLBACK;"
    )

    (carpeta / "explain_analyze.txt").write_text(
        plan_analyze,
        encoding="utf-8",
    )

    if not re.search(
        r"actual time=|never executed",
        plan_analyze,
        flags=re.IGNORECASE,
    ):

        raise RuntimeError(
            "EXPLAIN ANALYZE sin operadores reales"
        )

    accesos = extraer_accesos(
        plan_objeto
    )

    guardar_json(
        carpeta / "accesos_tablas.json",
        accesos,
    )

    operadores = []

    for linea in plan_analyze.splitlines():

        match = re.search(
            r"actual time="
            r"([0-9.eE+-]+)"
            r"\.\."
            r"([0-9.eE+-]+)"
            r"\s+rows=([0-9.eE+-]+)"
            r"\s+loops=([0-9.eE+-]+)",
            linea,
        )

        if match:

            operadores.append({
                "operador": linea.strip(),
                "actual_first_ms":
                    float(match.group(1)),
                "actual_last_ms":
                    float(match.group(2)),
                "actual_rows_per_loop":
                    float(match.group(3)),
                "loops":
                    float(match.group(4)),
            })

    guardar_csv(
        carpeta / "operadores_reales.csv",
        operadores,
    )

    indices = sorted({
        str(a["key"])
        for a in accesos
        if a.get("key")
    })

    escenarios = sorted({
        x["escenario"]
        for x in consulta["origenes"]
    })

    resultado = {
        "consulta": identificador,
        "sha256_sql": consulta["sha256_sql"],
        "escenarios": "|".join(escenarios),
        "apariciones": len(
            consulta["origenes"]
        ),
        "accesos_tablas": len(accesos),
        "indices": "|".join(indices),
        "operadores_reales": len(operadores),
        "duracion_diagnostico_s": round(
            time.monotonic() - inicio,
            6,
        ),
        "estado": "OK",
    }

    guardar_json(
        carpeta / "resultado.json",
        resultado,
    )

    return resultado


def capturar_indices():

    sql = (
        "SELECT TABLE_NAME,INDEX_NAME,"
        "NON_UNIQUE,SEQ_IN_INDEX,"
        "COLUMN_NAME,CARDINALITY,INDEX_TYPE "
        "FROM information_schema.STATISTICS "
        f"WHERE TABLE_SCHEMA='{DATABASE}' "
        "ORDER BY TABLE_NAME,INDEX_NAME,"
        "SEQ_IN_INDEX;"
    )

    filas = []

    for linea in mysql(sql).splitlines():

        p = linea.split("\t")

        filas.append({
            "tabla": p[0],
            "indice": p[1],
            "non_unique": p[2],
            "seq_in_index": p[3],
            "columna": p[4],
            "cardinalidad_estimada": p[5],
            "tipo": p[6],
        })

    guardar_csv(
        OUT / "indices_mysql.csv",
        filas,
    )


def finalizar(total):

    guardar_csv(
        OUT / "resultados_explain.csv",
        RESULTADOS,
    )

    guardar_json(
        OUT / "incidencias.json",
        INCIDENCIAS,
    )

    guardar_json(
        OUT / "resumen_explain.json",
        {
            "escala": "S3",
            "consultas_identificadas": total,
            "consultas_completadas":
                len(RESULTADOS),
            "incidencias": len(INCIDENCIAS),
            "incluido_en_880_ejecuciones": False,
            "fecha_final":
                datetime.now().isoformat(),
        },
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
    print("DIAGNOSTICO EXPLAIN FINALIZADO")
    print("Consultas:", len(RESULTADOS), "/", total)
    print("Incidencias:", len(INCIDENCIAS))
    print("Evidencias:", OUT)
    print("=" * 65)


def main():

    OUT.mkdir(
        parents=True,
        exist_ok=False,
    )

    total = 0

    try:

        validar_entorno()

        capturar_indices()

        consultas = recuperar_consultas()

        total = len(consultas)

        for numero, consulta in enumerate(
            consultas,
            start=1,
        ):

            print(
                f"\n[{numero}/{total}] "
                f"{consulta['id']}",
                flush=True,
            )

            try:

                resultado = ejecutar_plan(
                    consulta
                )

                RESULTADOS.append(resultado)

                print(
                    "OK | Indices:",
                    resultado["indices"] or "Sin indice",
                    "| Operadores:",
                    resultado["operadores_reales"],
                    flush=True,
                )

            except Exception as e:

                INCIDENCIAS.append({
                    "consulta": consulta["id"],
                    "error": str(e),
                })

                print(
                    "ERROR:",
                    str(e),
                    flush=True,
                )

    except KeyboardInterrupt:

        INCIDENCIAS.append({
            "consulta": "GENERAL",
            "error": "Interrumpido por el operador",
        })

    except Exception as e:

        INCIDENCIAS.append({
            "consulta": "GENERAL",
            "error": str(e),
        })

        print("ERROR GENERAL:", str(e))

    finally:

        finalizar(total)

    return 1 if INCIDENCIAS else 0


if __name__ == "__main__":

    raise SystemExit(main())
