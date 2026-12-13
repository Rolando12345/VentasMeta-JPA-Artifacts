
import argparse
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil


def identificar_java(ruta_proyecto):
    ruta = str(Path(ruta_proyecto).resolve()).lower()
    candidatos = []

    for proceso in psutil.process_iter(
        ["pid", "name", "cmdline", "cwd", "ppid"]
    ):
        try:
            nombre = (proceso.info["name"] or "").lower()

            if "java" not in nombre:
                continue

            comando = " ".join(
                proceso.info["cmdline"] or []
            ).lower()

            directorio = (
                proceso.info["cwd"] or ""
            ).lower()

            # Excluir el proceso Maven.
            if (
                "org.codehaus.plexus.classworlds.launcher"
                in comando
                or "maven.home" in comando
            ):
                continue

            # Identificar Spring Boot.
            es_aplicacion = (
                "com.registro2.crud.crudapplication"
                in comando
            )

            if not es_aplicacion:
                continue

            coincide_directorio = (
                directorio == ruta
                or directorio.startswith(ruta + "\\")
            )

            coincide_comando = ruta in comando

            if coincide_directorio or coincide_comando:
                candidatos.append(proceso)

        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ):
            continue

    if len(candidatos) != 1:
        raise RuntimeError(
            f"Se encontraron {len(candidatos)} "
            f"procesos Spring Boot asociados "
            f"al proyecto: {ruta_proyecto}. "
            f"PIDs: {[p.pid for p in candidatos]}. "
            "Es necesario identificar un "
            "unico servidor."
        )

    return candidatos[0]


def convertir_timestamp(valor):
    """
    Convierte timestamps ISO 8601 a UTC.

    Acepta, por ejemplo:
    2026-11-18T06:20:54.5325975-05:00
    2026-11-18T11:20:54.532597+00:00

    No acepta timestamps sin zona horaria.
    """
    if isinstance(valor, datetime):
        instante = valor
    else:
        instante = datetime.fromisoformat(
            str(valor).strip().replace("Z", "+00:00")
        )

    if instante.tzinfo is None:
        raise ValueError(
            "Timestamp sin zona horaria: "
            f"{valor}"
        )

    return instante.astimezone(timezone.utc)


def monitorear(pid, salida, intervalo):
    proceso = psutil.Process(pid)

    inicio_proceso = proceso.create_time()

    destino = Path(salida)
    destino.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    proceso.cpu_percent(interval=None)

    with destino.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as archivo:

        escritor = csv.writer(archivo)

        escritor.writerow([
            "timestamp_utc",
            "timestamp_epoch",
            "pid",
            "cpu_percent",
            "ram_rss_mb",
        ])

        archivo.flush()

        print(
            f"MONITOR_INICIADO PID={pid}",
            flush=True
        )

        try:
            while True:
                time.sleep(intervalo)

                if not proceso.is_running():
                    raise RuntimeError(
                        "El proceso Java termino."
                    )

                if (
                    proceso.status()
                    == psutil.STATUS_ZOMBIE
                ):
                    raise RuntimeError(
                        "El proceso Java es zombie."
                    )

                if (
                    proceso.create_time()
                    != inicio_proceso
                ):
                    raise RuntimeError(
                        "El PID fue reutilizado "
                        "por otro proceso."
                    )

                cpu = proceso.cpu_percent(
                    interval=None
                )

                ram = (
                    proceso.memory_info().rss
                    / (1024 ** 2)
                )

                instante = time.time()

                escritor.writerow([
                    datetime.fromtimestamp(
                        instante,
                        timezone.utc
                    ).isoformat(),
                    instante,
                    pid,
                    round(cpu, 4),
                    round(ram, 4),
                ])

                archivo.flush()

        except KeyboardInterrupt:
            print(
                "MONITOR_DETENIDO",
                flush=True
            )

        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ) as error:
            raise RuntimeError(
                "No fue posible continuar "
                f"monitoreando PID {pid}: {error}"
            ) from error


def resumir(
    archivo_csv,
    inicio=None,
    fin=None
):
    """
    Resume CPU/RAM.

    Si se indican inicio y fin, selecciona
    solo muestras dentro de [inicio, fin].

    Las marcas de inicio y fin deben proceder
    de limites de fase previamente validados.
    """

    if (inicio is None) != (fin is None):
        raise ValueError(
            "Debe indicar ambos limites: "
            "inicio y fin."
        )

    inicio_utc = (
        convertir_timestamp(inicio)
        if inicio is not None
        else None
    )

    fin_utc = (
        convertir_timestamp(fin)
        if fin is not None
        else None
    )

    if (
        inicio_utc is not None
        and fin_utc <= inicio_utc
    ):
        raise ValueError(
            "El fin debe ser posterior al inicio."
        )

    filas = []

    with open(
        archivo_csv,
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

        for fila in lector:
            instante = convertir_timestamp(
                fila["timestamp_utc"]
            )

            if inicio_utc is not None:
                if not (
                    inicio_utc <= instante <= fin_utc
                ):
                    continue

            filas.append(fila)

    if not filas:
        raise RuntimeError(
            "No existen muestras CPU/RAM "
            "dentro del intervalo solicitado."
        )

    cpu = [
        float(f["cpu_percent"])
        for f in filas
    ]

    ram = [
        float(f["ram_rss_mb"])
        for f in filas
    ]

    if any(
        not (
            float("-inf") < valor < float("inf")
        )
        for valor in cpu + ram
    ):
        raise ValueError(
            "Se encontraron valores no finitos."
        )

    resultado = {
        "muestras": len(filas),
        "cpu_promedio_percent": round(
            sum(cpu) / len(cpu), 6
        ),
        "cpu_max_percent": max(cpu),
        "ram_promedio_mb": round(
            sum(ram) / len(ram), 6
        ),
        "ram_max_mb": max(ram),
    }

    if inicio_utc is not None:
        resultado.update({
            "inicio_intervalo_utc": (
                inicio_utc.isoformat()
            ),
            "fin_intervalo_utc": (
                fin_utc.isoformat()
            ),
            "primera_muestra_utc": (
                convertir_timestamp(
                    filas[0]["timestamp_utc"]
                ).isoformat()
            ),
            "ultima_muestra_utc": (
                convertir_timestamp(
                    filas[-1]["timestamp_utc"]
                ).isoformat()
            ),
        })

    return resultado


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Monitor CPU/RAM del servidor Java "
            "para el experimento JPA."
        )
    )

    parser.add_argument(
        "--pid",
        type=int
    )

    parser.add_argument(
        "--proyecto"
    )

    parser.add_argument(
        "--salida"
    )

    parser.add_argument(
        "--intervalo",
        type=float,
        default=0.5
    )

    parser.add_argument(
        "--resumen"
    )

    parser.add_argument(
        "--inicio"
    )

    parser.add_argument(
        "--fin"
    )

    args = parser.parse_args()

    if args.resumen:
        resultado = resumir(
            args.resumen,
            inicio=args.inicio,
            fin=args.fin
        )

        print(
            json.dumps(
                resultado,
                indent=2,
                ensure_ascii=False
            )
        )
        return

    if args.inicio or args.fin:
        parser.error(
            "--inicio y --fin requieren --resumen."
        )

    if not args.salida:
        parser.error(
            "Debe indicar --salida."
        )

    if args.intervalo <= 0:
        parser.error(
            "--intervalo debe ser positivo."
        )

    if args.pid is not None:
        if args.pid <= 0:
            parser.error(
                "--pid debe ser positivo."
            )

        pid = args.pid

    elif args.proyecto:
        proceso = identificar_java(
            args.proyecto
        )

        pid = proceso.pid

    else:
        parser.error(
            "Debe indicar --pid "
            "o --proyecto."
        )

    monitorear(
        pid,
        args.salida,
        args.intervalo
    )


if __name__ == "__main__":
    main()
