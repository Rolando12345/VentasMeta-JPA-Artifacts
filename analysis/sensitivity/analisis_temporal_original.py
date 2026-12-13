
import csv
import json
import math
import hashlib
import statistics
from pathlib import Path
from datetime import datetime
from collections import defaultdict

BASE = Path.home() / "VentasMeta-JPA-Experiment"

TRAZAS = (
    BASE / "experiment" / "benchmarks"
    / "resultados_oficial_720"
)

AUDITORIA = BASE / "auditoria_cientifica_20261127_131356"
DATASET = AUDITORIA / "dataset_maestro.csv"

SALIDA = BASE / "analisis_temporal_original"
SALIDA.mkdir(exist_ok=True)

HASH_ESPERADO = (
    "094b63797dcc50aca34d9a468f4f1aa0c"
    "86de3b8ec6792d1db167188f859056e"
)


def sha256(ruta):
    h = hashlib.sha256()

    with ruta.open("rb") as f:
        for bloque in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            h.update(bloque)

    return h.hexdigest()


def epoch_ms(valor):
    return datetime.fromisoformat(
        valor.replace("Z", "+00:00")
    ).timestamp() * 1000


def percentil(valores, p):
    if not valores:
        return None

    datos = sorted(valores)
    posicion = (len(datos) - 1) * p
    inferior = math.floor(posicion)
    superior = math.ceil(posicion)

    if inferior == superior:
        return datos[inferior]

    return (
        datos[inferior]
        + (datos[superior] - datos[inferior])
        * (posicion - inferior)
    )


def cv(valores):
    media = statistics.mean(valores)

    if media == 0:
        return None

    return statistics.stdev(valores) / media * 100


def cambio(inicial, final):
    if inicial == 0:
        return None

    return (final / inicial - 1) * 100


def guardar_csv(ruta, filas):
    if not filas:
        return

    campos = list(dict.fromkeys(
        k for fila in filas for k in fila
    ))

    with ruta.open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:

        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas)


assert sha256(DATASET) == HASH_ESPERADO, (
    "El dataset maestro no coincide con la auditoria"
)

with DATASET.open(
    encoding="utf-8-sig", newline=""
) as f:
    plan = list(csv.DictReader(f))

assert len(plan) == 720
assert len({x["prueba"] for x in plan}) == 720

archivos = {
    p.name.replace(".eventos_k6.json", ""): p
    for p in TRAZAS.glob("*.eventos_k6.json")
}

assert len(archivos) == 720
assert set(archivos) == {x["prueba"] for x in plan}

segmentos = []
ejecuciones = []
incidencias = []
inventario = []

print("DATASET_ORIGINAL_VERIFICADO")
print("TRAZAS_OFICIALES:", len(archivos))


def analizar(fila):

    nombre = fila["prueba"]
    operacion = fila["operacion"]
    prefijo = operacion.lower()

    inicio = epoch_ms(
        fila["inicio_ventana_medicion_utc"]
    )

    fin = epoch_ms(
        fila["fin_ventana_medicion_utc"]
    )

    assert abs(fin - inicio - 60000) < 1

    esperadas = int(fila["solicitudes"])

    ruta = archivos[nombre]

    met_inicio = prefijo + "_request_start_epoch_ms"
    met_duracion = prefijo + "_duration_ms"
    met_errores = prefijo + "_errors"
    met_requests = prefijo + "_requests"
    met_success = prefijo + "_success"

    metricas = {
        met_inicio.encode(),
        met_duracion.encode(),
        met_errores.encode(),
        met_requests.encode(),
        met_success.encode(),
    }

    inicios = defaultdict(list)
    duraciones = defaultdict(list)

    errores = 0
    solicitudes = 0
    exitosas = 0

    h = hashlib.sha256()

    with ruta.open("rb") as f:

        for linea in f:

            h.update(linea)

            if b'"measurement"' not in linea:
                continue

            if not any(m in linea for m in metricas):
                continue

            evento = json.loads(linea)

            if evento.get("type") != "Point":
                continue

            metrica = evento.get("metric")
            datos = evento["data"]
            tags = datos.get("tags", {})

            if tags.get("phase") != "measurement":
                continue

            if tags.get("operation") != operacion:
                continue

            if metrica not in (
                met_inicio,
                met_duracion,
                met_errores,
                met_requests,
                met_success,
            ):
                continue

            assert tags.get("variant") == fila["variante"]
            assert int(tags["repetition"]) == int(
                fila["repeticion"]
            )

            vu = tags.get("vu_id")

            assert vu is not None

            valor = float(datos["value"])

            assert math.isfinite(valor)

            if metrica == met_inicio:
                inicios[vu].append(valor)

            elif metrica == met_duracion:
                assert valor >= 0
                duraciones[vu].append(valor)

            elif metrica == met_errores:
                errores += valor

            elif metrica == met_requests:
                solicitudes += valor

            elif metrica == met_success:
                exitosas += valor

    assert solicitudes == esperadas
    assert exitosas == esperadas
    assert errores == 0

    assert set(inicios) == set(duraciones)

    assert len(inicios) == int(fila["vus"])

    ventanas = [[] for _ in range(6)]
    todas = []
    ajustes_borde = 0

    for vu in inicios:

        marcas = inicios[vu]
        tiempos = duraciones[vu]

        assert len(marcas) == len(tiempos)
        assert marcas == sorted(marcas)

        for marca, latencia in zip(marcas, tiempos):

            desplazamiento = marca - inicio

            # Tolerancia temporal del protocolo original.
            assert -100 <= desplazamiento < 60100, (
                f"Inicio fuera de ventana: {desplazamiento}"
            )

            if desplazamiento < 0:
                ajustes_borde += 1
                indice = 0

            elif desplazamiento >= 60000:
                ajustes_borde += 1
                indice = 5

            else:
                indice = int(desplazamiento // 10000)

            ventanas[indice].append(latencia)
            todas.append(latencia)

    assert len(todas) == esperadas

    p95_reconstruido = percentil(todas, 0.95)
    p95_original = float(fila["latencia_p95_ms"])

    diferencia_p95 = abs(
        p95_reconstruido - p95_original
    )

    assert diferencia_p95 <= 0.002, (
        f"P95 diferente: {diferencia_p95}"
    )

    comun = {
        "prueba": nombre,
        "variante": fila["variante"],
        "operacion": operacion,
        "dataset": fila["dataset"],
        "vus": int(fila["vus"]),
        "repeticion": int(fila["repeticion"]),
    }

    filas_segmentos = []
    valores_p95 = []
    valores_throughput = []

    for indice, valores in enumerate(ventanas):

        assert valores, "Segmento sin solicitudes"

        p95 = percentil(valores, 0.95)
        throughput = len(valores) / 10

        valores_p95.append(p95)
        valores_throughput.append(throughput)

        filas_segmentos.append({
            **comun,
            "segmento": indice + 1,
            "inicio_s": indice * 10,
            "fin_s": (indice + 1) * 10,
            "solicitudes": len(valores),
            "throughput_req_s": throughput,
            "latencia_promedio_ms": statistics.mean(valores),
            "latencia_p50_ms": percentil(valores, 0.50),
            "latencia_p90_ms": percentil(valores, 0.90),
            "latencia_p95_ms": p95,
            "latencia_p99_ms": percentil(valores, 0.99),
        })

    ultimos_30 = [
        v for ventana in ventanas[3:]
        for v in ventana
    ]

    primeros_30 = [
        v for ventana in ventanas[:3]
        for v in ventana
    ]

    resumen = {
        **comun,
        "solicitudes": esperadas,
        "p95_original_ms": p95_original,
        "p95_reconstruido_ms": p95_reconstruido,
        "diferencia_p95_ms": diferencia_p95,
        "p95_primer_segmento_ms": valores_p95[0],
        "p95_ultimo_segmento_ms": valores_p95[-1],
        "cambio_p95_percent": cambio(
            valores_p95[0], valores_p95[-1]
        ),
        "cambio_throughput_percent": cambio(
            valores_throughput[0],
            valores_throughput[-1]
        ),
        "cv_p95_percent": cv(valores_p95),
        "cv_throughput_percent": cv(valores_throughput),
        "p95_primeros_30s_ms": percentil(
            primeros_30, 0.95
        ),
        "p95_ultimos_30s_ms": percentil(
            ultimos_30, 0.95
        ),
        "throughput_primeros_30s": len(primeros_30) / 30,
        "throughput_ultimos_30s": len(ultimos_30) / 30,
        "ajustes_borde": ajustes_borde,
    }

    evidencia = {
        "prueba": nombre,
        "archivo": ruta.name,
        "bytes": ruta.stat().st_size,
        "sha256": h.hexdigest(),
    }

    return filas_segmentos, resumen, evidencia


for numero, fila in enumerate(plan, 1):

    try:

        s, e, i = analizar(fila)

        segmentos.extend(s)
        ejecuciones.append(e)
        inventario.append(i)

        print(
            f"[{numero}/720]",
            fila["prueba"],
            "VALIDADA",
            flush=True,
        )

    except Exception as error:

        incidencias.append({
            "prueba": fila["prueba"],
            "tipo": type(error).__name__,
            "detalle": str(error),
        })

        print(
            f"[{numero}/720]",
            fila["prueba"],
            "OBSERVADA",
            repr(error),
            flush=True,
        )

    if numero % 30 == 0:

        guardar_csv(
            SALIDA / "segmentos_temporales.csv",
            segmentos,
        )

        guardar_csv(
            SALIDA / "estabilidad_ejecuciones.csv",
            ejecuciones,
        )

        guardar_csv(
            SALIDA / "inventario_trazas.csv",
            inventario,
        )

        (SALIDA / "incidencias.json").write_text(
            json.dumps(incidencias, indent=2),
            encoding="utf-8",
        )


guardar_csv(
    SALIDA / "segmentos_temporales.csv",
    segmentos,
)

guardar_csv(
    SALIDA / "estabilidad_ejecuciones.csv",
    ejecuciones,
)

guardar_csv(
    SALIDA / "inventario_trazas.csv",
    inventario,
)

(SALIDA / "incidencias.json").write_text(
    json.dumps(incidencias, indent=2),
    encoding="utf-8",
)

total_solicitudes = sum(
    x["solicitudes"] for x in ejecuciones
)

resumen = {
    "planificadas": 720,
    "validadas": len(ejecuciones),
    "observadas": len(incidencias),
    "segmentos": len(segmentos),
    "solicitudes": total_solicitudes,
    "solicitudes_esperadas": 1627878,
    "ajustes_borde": sum(
        x["ajustes_borde"] for x in ejecuciones
    ),
    "dataset_sha256": sha256(DATASET),
    "trazas_sha256_registradas": len(inventario),
}

if ejecuciones:

    resumen.update({
        "cambio_mediano_p95_percent": statistics.median(
            x["cambio_p95_percent"]
            for x in ejecuciones
        ),
        "cambio_mediano_throughput_percent": statistics.median(
            x["cambio_throughput_percent"]
            for x in ejecuciones
        ),
        "cv_mediano_p95_percent": statistics.median(
            x["cv_p95_percent"]
            for x in ejecuciones
        ),
        "cv_mediano_throughput_percent": statistics.median(
            x["cv_throughput_percent"]
            for x in ejecuciones
        ),
        "ejecuciones_reduccion_p95": sum(
            x["cambio_p95_percent"] < 0
            for x in ejecuciones
        ),
        "p95_variacion_absoluta_mayor_20": sum(
            abs(x["cambio_p95_percent"]) > 20
            for x in ejecuciones
        ),
        "throughput_variacion_absoluta_mayor_20": sum(
            abs(x["cambio_throughput_percent"]) > 20
            for x in ejecuciones
        ),
    })

completo = (
    len(ejecuciones) == 720
    and len(segmentos) == 4320
    and total_solicitudes == 1627878
    and not incidencias
)

resumen["estado"] = (
    "COMPLETADO" if completo else "CON_OBSERVACIONES"
)

(SALIDA / "resumen_temporal.json").write_text(
    json.dumps(resumen, indent=2),
    encoding="utf-8",
)

print("\nRESUMEN TEMPORAL ORIGINAL")
print(json.dumps(resumen, indent=2))
print("DIRECTORIO:", SALIDA)

if completo:
    print("ANALISIS_TEMPORAL_ORIGINAL_COMPLETADO")
else:
    raise SystemExit(1)
