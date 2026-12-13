
import csv
import json
import math
import hashlib
import statistics
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from itertools import product

ROOT = Path.home() / "VentasMeta-JPA-Complementario"

DATASET = (
    ROOT / "experiment" / "benchmarks"
    / "campana_complementaria"
    / "dataset_complementario.csv"
)

SHA_ESPERADO = (
    "2180a4389ecc8615e84dfbe1e5a094246"
    "543928314ddb691b6f4c35d2b128822"
)

SALIDA = (
    ROOT / "analisis_temporal_complementario"
    / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
)

VENTANAS = {
    "Completa_60s": (0, 60000),
    "Primeros_30s": (0, 30000),
    "Ultimos_30s": (30000, 60000),
}

METRICAS = [
    "p95_ms",
    "throughput_req_s",
]

TOLERANCIA_P95_MS = 0.002


def sha256(path):

    h = hashlib.sha256()

    with path.open("rb") as f:

        for bloque in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            h.update(bloque)

    return h.hexdigest()


def exigir(condicion, mensaje):

    if not condicion:
        raise RuntimeError(mensaje)


def leer_csv(path):

    with path.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:

        return list(csv.DictReader(f))


def guardar_csv(nombre, filas):

    exigir(bool(filas), "Tabla vacia: " + nombre)

    campos = list(dict.fromkeys(
        k for f in filas for k in f
    ))

    with (SALIDA / nombre).open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:

        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas)


def guardar_json(nombre, datos):

    with (SALIDA / nombre).open(
        "w", encoding="utf-8"
    ) as f:

        json.dump(
            datos,
            f,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )


def epoch_ms(valor):

    dt = datetime.fromisoformat(
        valor.replace("Z", "+00:00")
    )

    exigir(
        dt.tzinfo is not None,
        "Timestamp sin zona horaria"
    )

    return dt.timestamp() * 1000


def percentil(valores, p):

    exigir(bool(valores), "Percentil sin datos")

    ordenados = sorted(valores)

    posicion = (len(ordenados) - 1) * p

    inferior = math.floor(posicion)
    superior = math.ceil(posicion)

    if inferior == superior:
        return ordenados[inferior]

    peso = posicion - inferior

    return (
        ordenados[inferior] * (1 - peso)
        + ordenados[superior] * peso
    )


def direccion(valor):

    if abs(valor) < 1e-10:
        return 0

    return 1 if valor > 0 else -1


def validar_dataset():

    exigir(DATASET.is_file(), "Dataset inexistente")

    hash_actual = sha256(DATASET)

    exigir(
        hash_actual == SHA_ESPERADO,
        "SHA256 del dataset no coincide: "
        + hash_actual
    )

    filas = leer_csv(DATASET)

    exigir(
        len(filas) == 160,
        "Cantidad incorrecta de ejecuciones"
    )

    ids = set()
    grupos = defaultdict(set)

    for f in filas:

        prueba = f["prueba"]

        exigir(
            prueba not in ids,
            "Ejecucion duplicada: " + prueba
        )

        ids.add(prueba)

        exigir(
            f["estado"] == "COMPLETADA",
            "Ejecucion no completada: " + prueba
        )

        exigir(
            int(f["codigo_salida"]) == 0,
            "Codigo de salida incorrecto"
        )

        exigir(
            int(f["errores"]) == 0,
            "Ejecucion con errores"
        )

        exigir(
            int(f["solicitudes"]) == int(f["exitosas"]),
            "Solicitudes no exitosas"
        )

        exigir(
            int(f["solicitudes"])
            == int(f["eventos_medicion"])
            == int(f["inicios_http_verificados"]),
            "Conteos oficiales inconsistentes"
        )

        clave = (
            f["variante"],
            f["operacion"],
            f["dataset"],
            int(f["vus"]),
        )

        repeticion = int(f["repeticion"])

        exigir(
            repeticion not in grupos[clave],
            "Repeticion duplicada"
        )

        grupos[clave].add(repeticion)

    esperados = set(product(
        ["C0", "C1", "C2", "C3"],
        ["O1", "O2"],
        ["S1", "S3"],
        [1, 25],
    ))

    exigir(
        set(grupos) == esperados,
        "Diseno factorial incompleto"
    )

    for clave, reps in grupos.items():

        exigir(
            reps == {1, 2, 3, 4, 5},
            "Repeticiones incompletas: " + str(clave)
        )

    total = sum(
        int(f["solicitudes"]) for f in filas
    )

    exigir(
        total == 484289,
        "Total de solicitudes incorrecto"
    )

    print("Dataset SHA256: VERIFICADO")
    print("Ejecuciones:", len(filas))
    print("Condiciones:", len(grupos))
    print("Solicitudes:", total)

    return filas


def procesar_traza(fila):

    prueba = fila["prueba"]

    archivo = Path(fila["archivo_eventos_k6"])

    exigir(
        archivo.is_file(),
        "Traza inexistente: " + str(archivo)
    )

    operacion = fila["operacion"]
    prefijo = operacion.lower()

    metrica_inicio = (
        prefijo + "_request_start_epoch_ms"
    )

    metrica_duracion = prefijo + "_duration_ms"
    metrica_solicitudes = prefijo + "_requests"
    metrica_exitos = prefijo + "_success"
    metrica_errores = prefijo + "_errors"

    metrica_marca = (
        prefijo + "_measurement_start_epoch_ms"
    )

    metricas = {
        metrica_inicio,
        metrica_duracion,
        metrica_solicitudes,
        metrica_exitos,
        metrica_errores,
        metrica_marca,
    }

    inicio = epoch_ms(
        fila["inicio_ventana_medicion_utc"]
    )

    fin = epoch_ms(
        fila["fin_ventana_medicion_utc"]
    )

    exigir(
        abs((fin - inicio) - 60000) < 1,
        "Ventana oficial distinta de 60 segundos"
    )

    inicios = defaultdict(list)
    duraciones = defaultdict(list)

    marcas = []

    conteos = {
        metrica_solicitudes: 0.0,
        metrica_exitos: 0.0,
        metrica_errores: 0.0,
    }

    hash_traza = hashlib.sha256()

    estado_inicial = archivo.stat()

    with archivo.open("rb") as f:

        for numero_linea, linea in enumerate(f, 1):

            hash_traza.update(linea)

            if not linea.strip():
                continue

            try:

                evento = json.loads(linea)

            except Exception as exc:

                raise RuntimeError(
                    f"{prueba}: JSON invalido "
                    f"en linea {numero_linea}"
                ) from exc

            if evento.get("type") != "Point":
                continue

            metrica = evento.get("metric")

            if metrica not in metricas:
                continue

            datos = evento.get("data", {})
            tags = datos.get("tags", {})

            if metrica != metrica_marca:

                if tags.get("phase") != "measurement":
                    continue

            for campo, esperado in [
                ("operation", operacion),
                ("variant", fila["variante"]),
                ("repetition", fila["repeticion"]),
            ]:

                if campo in tags:

                    exigir(
                        str(tags[campo]) == str(esperado),
                        "Etiqueta incompatible: "
                        + campo + " | " + prueba
                    )

            valor = float(datos["value"])

            exigir(
                math.isfinite(valor),
                "Valor no finito"
            )

            if metrica == metrica_marca:

                marcas.append(valor)
                continue

            if metrica in conteos:

                conteos[metrica] += valor
                continue

            vu = tags.get("vu_id")

            exigir(
                vu is not None,
                "Evento sin identificador vu_id"
            )

            if metrica == metrica_inicio:

                inicios[str(vu)].append(valor)

            elif metrica == metrica_duracion:

                exigir(
                    valor >= 0,
                    "Duracion negativa"
                )

                duraciones[str(vu)].append((
                    epoch_ms(datos["time"]),
                    valor,
                ))

    estado_final = archivo.stat()

    exigir(
        estado_inicial.st_size == estado_final.st_size
        and estado_inicial.st_mtime_ns
        == estado_final.st_mtime_ns,
        "Traza modificada durante lectura"
    )

    exigir(
        len(marcas)
        == int(fila["marcas_inicio_escenario"]) == int(fila["vus"]),
        "Marca temporal inconsistente"
    )

    exigir(
        all(abs(marca - inicio) <= 1 for marca in marcas),
        "Inicio de medicion incompatible"
    )

    exigir(
        set(inicios) == set(duraciones),
        "Identificadores VU inconsistentes"
    )

    esperado = int(fila["solicitudes"])

    exigir(
        conteos[metrica_solicitudes] == esperado,
        "Conteo k6 de solicitudes incompatible"
    )

    exigir(
        conteos[metrica_exitos] == esperado,
        "Conteo k6 de exitos incompatible"
    )

    exigir(
        conteos[metrica_errores] == 0,
        "Errores detectados en la traza"
    )

    solicitudes = []

    for vu in sorted(inicios):

        a = inicios[vu]
        b = duraciones[vu]

        exigir(
            len(a) == len(b),
            "Inicios y duraciones incompatibles: "
            + prueba + " VU " + vu
        )

        exigir(
            all(x <= y for x, y in zip(a, a[1:])),
            "Inicios HTTP fuera de orden"
        )

        exigir(
            all(
                x[0] <= y[0]
                for x, y in zip(b, b[1:])
            ),
            "Finalizaciones HTTP fuera de orden"
        )

        for timestamp, (finalizacion, duracion) in zip(a, b):

            exigir(
                finalizacion >= timestamp - 2,
                "Finalizacion anterior al inicio"
            )

            relativo = timestamp - inicio

            exigir(
                0 <= relativo < 60000,
                "Inicio HTTP fuera de ventana: "
                + prueba + " | " + str(relativo)
            )

            solicitudes.append((
                relativo,
                duracion,
            ))

    exigir(
        len(solicitudes) == esperado,
        "Solicitudes reconstruidas incompatibles"
    )

    p95 = percentil(
        [x[1] for x in solicitudes], 0.95
    )

    p95_oficial = float(
        fila["latencia_p95_ms"]
    )

    diferencia = abs(p95 - p95_oficial)

    exigir(
        diferencia <= TOLERANCIA_P95_MS,
        "P95 reconstruido incompatible: "
        + prueba + " | " + str(diferencia)
    )

    throughput = esperado / 60

    exigir(
        abs(
            throughput
            - float(fila["throughput_req_s"])
        ) <= 0.00001,
        "Throughput oficial incompatible"
    )

    primer_inicio = inicio + min(
        x[0] for x in solicitudes
    )

    ultimo_inicio = inicio + max(
        x[0] for x in solicitudes
    )

    exigir(
        abs(
            primer_inicio
            - epoch_ms(fila["primer_inicio_http_utc"])
        ) <= 1,
        "Primer inicio HTTP incompatible"
    )

    exigir(
        abs(
            ultimo_inicio
            - epoch_ms(fila["ultimo_inicio_http_utc"])
        ) <= 1,
        "Ultimo inicio HTTP incompatible"
    )

    auditoria = {
        "prueba": prueba,
        "archivo": str(archivo),
        "bytes": estado_final.st_size,
        "sha256": hash_traza.hexdigest(),
        "solicitudes_oficiales": esperado,
        "solicitudes_reconstruidas": len(solicitudes),
        "p95_oficial_ms": p95_oficial,
        "p95_reconstruido_ms": p95,
        "diferencia_absoluta_p95_ms": diferencia,
        "primer_inicio_relativo_ms": min(
            x[0] for x in solicitudes
        ),
        "ultimo_inicio_relativo_ms": max(
            x[0] for x in solicitudes
        ),
        "integridad_reconstruccion": "VERIFICADA",
    }

    return solicitudes, auditoria


def calcular_ventanas(fila, solicitudes):

    resultados = []

    for nombre, (a, b) in VENTANAS.items():

        valores = [
            duracion
            for inicio, duracion in solicitudes
            if a <= inicio < b
        ]

        exigir(
            bool(valores),
            "Ventana sin solicitudes: "
            + fila["prueba"] + " | " + nombre
        )

        segundos = (b - a) / 1000

        resultados.append({
            "prueba": fila["prueba"],
            "tratamiento": fila["variante"],
            "operacion": fila["operacion"],
            "escala": fila["dataset"],
            "vus": int(fila["vus"]),
            "repeticion": int(fila["repeticion"]),
            "bloque_experimental": fila[
                "bloque_experimental"
            ],
            "ventana": nombre,
            "duracion_s": segundos,
            "solicitudes": len(valores),
            "p50_ms": percentil(valores, 0.50),
            "p90_ms": percentil(valores, 0.90),
            "p95_ms": percentil(valores, 0.95),
            "p99_ms": percentil(valores, 0.99),
            "latencia_promedio_ms": statistics.mean(
                valores
            ),
            "throughput_req_s": len(valores) / segundos,
        })

    exigir(
        resultados[0]["solicitudes"]
        == resultados[1]["solicitudes"]
        + resultados[2]["solicitudes"],
        "Particion temporal inconsistente"
    )

    return resultados


def calcular_cambios_individuales(ventanas):

    grupos = defaultdict(dict)

    for f in ventanas:

        grupos[f["prueba"]][f["ventana"]] = f

    resultados = []

    for prueba, g in sorted(grupos.items()):

        exigir(
            set(g) == set(VENTANAS),
            "Ventanas incompletas"
        )

        completa = g["Completa_60s"]
        primera = g["Primeros_30s"]
        ultima = g["Ultimos_30s"]

        for metrica in METRICAS:

            a = primera[metrica]
            b = ultima[metrica]
            c = completa[metrica]

            exigir(
                a > 0 and c > 0,
                "Denominador invalido"
            )

            resultados.append({
                "prueba": prueba,
                "tratamiento": completa["tratamiento"],
                "operacion": completa["operacion"],
                "escala": completa["escala"],
                "vus": completa["vus"],
                "repeticion": completa["repeticion"],
                "metrica": metrica,
                "valor_60s": c,
                "valor_primeros_30s": a,
                "valor_ultimos_30s": b,
                "cambio_ultimos_vs_primeros_pct": (
                    100 * (b - a) / a
                ),
                "cambio_ultimos_vs_60s_pct": (
                    100 * (b - c) / c
                ),
            })

    return resultados


def calcular_medias(ventanas):

    grupos = defaultdict(list)

    for f in ventanas:

        clave = (
            f["tratamiento"],
            f["operacion"],
            f["escala"],
            f["vus"],
            f["ventana"],
        )

        grupos[clave].append(f)

    resultados = []

    for clave, g in sorted(grupos.items()):

        exigir(
            len(g) == 5,
            "Condicion sin cinco repeticiones"
        )

        exigir(
            {f["repeticion"] for f in g}
            == {1, 2, 3, 4, 5},
            "Repeticiones incompatibles"
        )

        t, o, e, v, ventana = clave

        for metrica in METRICAS:

            valores = [f[metrica] for f in g]

            media = statistics.mean(valores)
            sd = statistics.stdev(valores)

            resultados.append({
                "tratamiento": t,
                "operacion": o,
                "escala": e,
                "vus": v,
                "ventana": ventana,
                "metrica": metrica,
                "repeticiones": len(valores),
                "media": media,
                "mediana": statistics.median(valores),
                "desviacion_estandar": sd,
                "cv_pct": 100 * sd / media,
                "minimo": min(valores),
                "maximo": max(valores),
            })

    return resultados


def calcular_contrastes(medias):

    mapa = {
        (
            f["tratamiento"],
            f["operacion"],
            f["escala"],
            f["vus"],
            f["ventana"],
            f["metrica"],
        ): f["media"]
        for f in medias
    }

    resultados = []

    for t, o, e, v, ventana, metrica in product(
        ["C1", "C2", "C3"],
        ["O1", "O2"],
        ["S1", "S3"],
        [1, 25],
        VENTANAS,
        METRICAS,
    ):

        referencia = mapa[
            ("C0", o, e, v, ventana, metrica)
        ]

        tratamiento = mapa[
            (t, o, e, v, ventana, metrica)
        ]

        exigir(
            referencia > 0,
            "Referencia invalida"
        )

        if metrica == "p95_ms":

            mejora = (
                100 * (referencia - tratamiento)
                / referencia
            )

        else:

            mejora = (
                100 * (tratamiento - referencia)
                / referencia
            )

        resultados.append({
            "tratamiento": t,
            "operacion": o,
            "escala": e,
            "vus": v,
            "ventana": ventana,
            "metrica": metrica,
            "media_referencia": referencia,
            "media_tratamiento": tratamiento,
            "mejora_pct": mejora,
        })

    return resultados


def clasificar(efecto, umbral):

    if efecto >= umbral:
        return "FAVORABLE"

    if efecto <= -umbral:
        return "DESFAVORABLE"

    return "CAMBIO_REDUCIDO"


def calcular_sensibilidad(contrastes):

    grupos = defaultdict(dict)

    for f in contrastes:

        clave = (
            f["tratamiento"],
            f["operacion"],
            f["escala"],
            f["vus"],
            f["metrica"],
        )

        grupos[clave][f["ventana"]] = f["mejora_pct"]

    resultados = []

    for clave, g in sorted(grupos.items()):

        exigir(
            set(g) == set(VENTANAS),
            "Contraste temporal incompleto"
        )

        t, o, e, v, metrica = clave

        completa = g["Completa_60s"]
        primera = g["Primeros_30s"]
        ultima = g["Ultimos_30s"]

        resultado = {
            "tratamiento": t,
            "operacion": o,
            "escala": e,
            "vus": v,
            "metrica": metrica,
            "mejora_60s_pct": completa,
            "mejora_primeros_30s_pct": primera,
            "mejora_ultimos_30s_pct": ultima,
            "diferencia_ultimos_vs_60s_pp": (
                ultima - completa
            ),
            "diferencia_primeros_vs_60s_pp": (
                primera - completa
            ),
            "direccion_coincidente_ultimos_vs_60s": (
                direccion(ultima) == direccion(completa)
            ),
            "direccion_coincidente_primeros_vs_60s": (
                direccion(primera) == direccion(completa)
            ),
        }

        for umbral in [5, 10, 20]:

            a = clasificar(completa, umbral)
            b = clasificar(ultima, umbral)

            resultado[f"clasificacion_60s_{umbral}"] = a
            resultado[f"clasificacion_30s_{umbral}"] = b

            resultado[
                f"clasificacion_coincidente_{umbral}"
            ] = a == b

        resultados.append(resultado)

    return resultados


def resumir_individuales(cambios):

    resultados = []

    for operacion, metrica in product(
        ["TODAS", "O1", "O2"],
        METRICAS,
    ):

        g = [
            f for f in cambios
            if f["metrica"] == metrica
            and (
                operacion == "TODAS"
                or f["operacion"] == operacion
            )
        ]

        valores = [
            f["cambio_ultimos_vs_primeros_pct"]
            for f in g
        ]

        resultados.append({
            "operacion": operacion,
            "metrica": metrica,
            "ejecuciones": len(g),
            "mediana_cambio_pct": statistics.median(
                valores
            ),
            "media_cambio_pct": statistics.mean(
                valores
            ),
            "reducciones": sum(x < 0 for x in valores),
            "incrementos": sum(x > 0 for x in valores),
            "sin_cambio": sum(x == 0 for x in valores),
            "cambio_absoluto_mayor_5_pct": sum(
                abs(x) > 5 for x in valores
            ),
            "cambio_absoluto_mayor_10_pct": sum(
                abs(x) > 10 for x in valores
            ),
            "cambio_absoluto_mayor_20_pct": sum(
                abs(x) > 20 for x in valores
            ),
        })

    return resultados


def resumir_sensibilidad(sensibilidad):

    resultados = []

    for operacion, metrica in product(
        ["TODAS", "O1", "O2"],
        METRICAS,
    ):

        g = [
            f for f in sensibilidad
            if f["metrica"] == metrica
            and (
                operacion == "TODAS"
                or f["operacion"] == operacion
            )
        ]

        diferencias = [
            abs(f["diferencia_ultimos_vs_60s_pp"])
            for f in g
        ]

        resultado = {
            "operacion": operacion,
            "metrica": metrica,
            "contrastes": len(g),
            "direccion_coincidente": sum(
                f["direccion_coincidente_ultimos_vs_60s"]
                for f in g
            ),
            "direccion_diferente": sum(
                not f["direccion_coincidente_ultimos_vs_60s"]
                for f in g
            ),
            "mediana_diferencia_absoluta_pp": (
                statistics.median(diferencias)
            ),
            "maxima_diferencia_absoluta_pp": max(
                diferencias
            ),
        }

        for umbral in [5, 10, 20]:

            resultado[
                f"cambios_clasificacion_{umbral}"
            ] = sum(
                not f[
                    f"clasificacion_coincidente_{umbral}"
                ]
                for f in g
            )

        resultados.append(resultado)

    return resultados


def resumir_tratamientos(sensibilidad):

    resultados = []

    for t, o, metrica in product(
        ["C1", "C2", "C3"],
        ["O1", "O2"],
        METRICAS,
    ):

        g = [
            f for f in sensibilidad
            if f["tratamiento"] == t
            and f["operacion"] == o
            and f["metrica"] == metrica
        ]

        exigir(
            len(g) == 4,
            "Condiciones incompletas"
        )

        completa = statistics.mean(
            f["mejora_60s_pct"] for f in g
        )

        primera = statistics.mean(
            f["mejora_primeros_30s_pct"] for f in g
        )

        ultima = statistics.mean(
            f["mejora_ultimos_30s_pct"] for f in g
        )

        resultados.append({
            "tratamiento": t,
            "operacion": o,
            "metrica": metrica,
            "condiciones": len(g),
            "mejora_media_60s_pct": completa,
            "mejora_media_primeros_30s_pct": primera,
            "mejora_media_ultimos_30s_pct": ultima,
            "diferencia_ultimos_vs_60s_pp": (
                ultima - completa
            ),
        })

    return resultados


def main():

    print("=" * 70)
    print("SENSIBILIDAD TEMPORAL COMPLEMENTARIA")
    print("=" * 70)

    filas = validar_dataset()

    SALIDA.mkdir(
        parents=True,
        exist_ok=False,
    )

    ventanas = []
    auditoria = []
    incidencias = []

    for i, fila in enumerate(filas, 1):

        try:

            solicitudes, registro = procesar_traza(
                fila
            )

            registros = calcular_ventanas(
                fila,
                solicitudes,
            )

            ventanas.extend(registros)
            auditoria.append(registro)

            print(
                f"[{i:03d}/160]",
                fila["prueba"],
                "| solicitudes:", len(solicitudes),
                "| P95 verificado",
                flush=True,
            )

        except Exception as exc:

            incidencias.append({
                "prueba": fila["prueba"],
                "error": str(exc),
            })

            print(
                "INCIDENCIA:",
                fila["prueba"],
                str(exc),
                flush=True,
            )

    guardar_json(
        "incidencias.json",
        incidencias,
    )

    if auditoria:

        guardar_csv(
            "auditoria_trazas.csv",
            auditoria,
        )

    if ventanas:

        guardar_csv(
            "ventanas_temporales.csv",
            ventanas,
        )

    exigir(
        not incidencias,
        "Analisis incompleto. Incidencias: "
        + str(len(incidencias))
        + " | Evidencias: " + str(SALIDA)
    )

    exigir(
        len(auditoria) == 160,
        "Auditoria incompleta"
    )

    exigir(
        len(ventanas) == 480,
        "Cantidad incorrecta de ventanas"
    )

    total = sum(
        f["solicitudes"]
        for f in ventanas
        if f["ventana"] == "Completa_60s"
    )

    exigir(
        total == 484289,
        "Total reconstruido incompatible"
    )

    cambios = calcular_cambios_individuales(
        ventanas
    )

    medias = calcular_medias(ventanas)

    contrastes = calcular_contrastes(medias)

    sensibilidad = calcular_sensibilidad(
        contrastes
    )

    resumen_individual = resumir_individuales(
        cambios
    )

    resumen_sensibilidad = resumir_sensibilidad(
        sensibilidad
    )

    resumen_tratamientos = resumir_tratamientos(
        sensibilidad
    )

    exigir(len(cambios) == 320, "Conteo cambios")
    exigir(len(medias) == 192, "Conteo medias")
    exigir(len(contrastes) == 144, "Conteo contrastes")
    exigir(len(sensibilidad) == 48, "Conteo sensibilidad")

    exigir(
        len(resumen_individual) == 6,
        "Conteo resumen individual"
    )

    exigir(
        len(resumen_sensibilidad) == 6,
        "Conteo resumen sensibilidad"
    )

    exigir(
        len(resumen_tratamientos) == 12,
        "Conteo resumen tratamientos"
    )

    tablas = {
        "cambios_individuales.csv": cambios,
        "medias_condiciones.csv": medias,
        "contrastes_temporales.csv": contrastes,
        "sensibilidad_contrastes.csv": sensibilidad,
        "resumen_individual.csv": resumen_individual,
        "resumen_sensibilidad.csv": resumen_sensibilidad,
        "resumen_tratamientos.csv": resumen_tratamientos,
    }

    for nombre, registros in tablas.items():

        guardar_csv(nombre, registros)

    exigir(
        sha256(DATASET) == SHA_ESPERADO,
        "Dataset modificado durante el analisis"
    )

    resumen = {
        "fecha_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "dataset": str(DATASET),
        "dataset_sha256": SHA_ESPERADO,
        "script_sha256": sha256(Path(__file__)),
        "ejecuciones": len(auditoria),
        "condiciones": 32,
        "solicitudes": total,
        "ventanas": len(ventanas),
        "incidencias": len(incidencias),
        "maxima_diferencia_p95_ms": max(
            f["diferencia_absoluta_p95_ms"]
            for f in auditoria
        ),
        "resumen_individual": resumen_individual,
        "resumen_sensibilidad": resumen_sensibilidad,
        "resumen_tratamientos": resumen_tratamientos,
        "nuevos_experimentos": 0,
        "dataset_original_intacto": True,
        "limitaciones": [
            "Analisis retrospectivo de sensibilidad.",
            "Ventanas definidas por inicio HTTP.",
            "Emparejamiento por orden dentro de cada VU.",
            "No se promedian percentiles de subventanas.",
            "P95 calculado mediante interpolacion lineal.",
            "Throughput por solicitudes iniciadas "
            "en cada ventana y verificadas como exitosas.",
            "La ventana de 30 segundos no sustituye "
            "la medicion oficial de 60 segundos.",
            "Los contrastes utilizan medias de metricas "
            "calculadas por ejecucion.",
            "No se agrupan solicitudes como "
            "observaciones experimentales independientes.",
            "Los umbrales son retrospectivos.",
            "No se demuestra estacionariedad temporal.",
            "No se realizan pruebas causales.",
            "No se segmentan CPU ni RSS.",
            "Los hashes de trazas se calculan durante "
            "este analisis; no se contrastan aqui "
            "con un manifiesto historico independiente.",
        ],
    }

    guardar_json(
        "resumen_temporal_complementario.json",
        resumen,
    )

    inventario = []

    for archivo in sorted(SALIDA.iterdir()):

        if archivo.is_file():

            inventario.append({
                "archivo": archivo.name,
                "bytes": archivo.stat().st_size,
                "sha256": sha256(archivo),
            })

    guardar_csv(
        "inventario_evidencias.csv",
        inventario,
    )

    print()
    print("=" * 70)
    print("CAMBIOS TEMPORALES INDIVIDUALES")
    print("=" * 70)

    for f in resumen_individual:

        print(
            f["operacion"],
            f["metrica"],
            "| n:", f["ejecuciones"],
            "| mediana pct:",
            round(f["mediana_cambio_pct"], 6),
            "| cambios absolutos >20%:",
            f["cambio_absoluto_mayor_20_pct"],
        )

    print()
    print("=" * 70)
    print("SENSIBILIDAD DE CONTRASTES")
    print("=" * 70)

    for f in resumen_sensibilidad:

        print(
            f["operacion"],
            f["metrica"],
            "| coincidencia:",
            f'{f["direccion_coincidente"]}/{f["contrastes"]}',
            "| maxima diferencia pp:",
            round(
                f["maxima_diferencia_absoluta_pp"],
                6,
            ),
            "| cambios umbral 5%:",
            f["cambios_clasificacion_5"],
            "| cambios umbral 10%:",
            f["cambios_clasificacion_10"],
            "| cambios umbral 20%:",
            f["cambios_clasificacion_20"],
        )

    print()
    print("=" * 70)
    print("CAMBIOS DE DIRECCION")
    print("=" * 70)

    for f in sensibilidad:

        if not f[
            "direccion_coincidente_ultimos_vs_60s"
        ]:

            print(
                f["tratamiento"],
                f["operacion"],
                f["escala"],
                "VU" + str(f["vus"]),
                f["metrica"],
                "| 60s:",
                round(f["mejora_60s_pct"], 6),
                "| ultimos 30s:",
                round(f["mejora_ultimos_30s_pct"], 6),
            )

    print()
    print("=" * 70)
    print("MEJORAS PROMEDIO POR TRATAMIENTO")
    print("=" * 70)

    for f in resumen_tratamientos:

        print(
            f["tratamiento"],
            f["operacion"],
            f["metrica"],
            "| 60s:",
            round(f["mejora_media_60s_pct"], 6),
            "| primeros 30s:",
            round(f["mejora_media_primeros_30s_pct"], 6),
            "| ultimos 30s:",
            round(f["mejora_media_ultimos_30s_pct"], 6),
        )

    print()
    print("=" * 70)
    print("ANALISIS FINALIZADO CORRECTAMENTE")
    print("=" * 70)

    print("Ejecuciones:", len(auditoria))
    print("Solicitudes:", total)
    print("Ventanas:", len(ventanas))
    print("Incidencias:", len(incidencias))
    print("Contrastes:", len(contrastes))
    print("Sensibilidad:", len(sensibilidad))

    print(
        "Maxima diferencia P95 oficial ms:",
        resumen["maxima_diferencia_p95_ms"],
    )

    print("Dataset original intacto: SI")
    print("Nuevos experimentos: 0")
    print("Archivos generados:", len(inventario) + 1)
    print("Evidencias:", SALIDA)


if __name__ == "__main__":
    main()
