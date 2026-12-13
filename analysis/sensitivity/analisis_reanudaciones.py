
import csv
import json
import hashlib
import re
import math
import statistics
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path.home() / "VentasMeta-JPA-Experiment"

AUDITORIA = ROOT / "auditoria_cientifica_20261127_131356"

BENCHMARKS = ROOT / "experiment" / "benchmarks"

DATASET = AUDITORIA / "dataset_maestro.csv"

INCIDENCIAS = AUDITORIA / "incidencias_experimentales.json"

OFICIAL = BENCHMARKS / "resultados_oficial_720"

SALIDA = ROOT / "analisis_reanudaciones" / datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

SHA_ESPERADO = (
    "094b63797dcc50aca34d9a468f4f1aa0c"
    "86de3b8ec6792d1db167188f859056e"
)

METRICAS = {
    "P95": "latencia_p95_ms",
    "Throughput": "throughput_req_s",
    "CPU": "cpu_promedio_percent",
    "RSS": "ram_promedio_mb",
}

SUFIJOS = [
    ".estado.json",
    ".eventos_k6.json",
    ".json",
    ".log",
    ".monitor.log",
    ".recursos.csv",
]

TRATAMIENTOS = ["T0", "T1", "T2", "T3"]
OPERACIONES = ["O1", "O2"]
ESCALAS = ["S1", "S2", "S3"]
VUS = [1, 10, 25]

PATRON = re.compile(
    r"^(T[0-3]_O[12]_S[123]_VU(?:1|10|25)_R\d{2})"
    r"(\.estado\.json|\.eventos_k6\.json|\.monitor\.log|"
    r"\.recursos\.csv|\.json|\.log)$"
)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def leer_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def leer_json(path):
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def guardar_csv(nombre, filas):
    path = SALIDA / nombre
    if not filas:
        path.write_text("", encoding="utf-8")
        return

    campos = list(dict.fromkeys(
        k for fila in filas for k in fila.keys()
    ))

    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(filas)


def guardar_json(nombre, datos):
    with (SALIDA / nombre).open("w", encoding="utf-8") as f:
        json.dump(
            datos,
            f,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )


def media(filas, campo):
    valores = [float(f[campo]) for f in filas]
    if not valores or not all(math.isfinite(v) for v in valores):
        raise ValueError("Valores invalidos: " + campo)
    return statistics.mean(valores)


def mediana(filas, campo):
    return statistics.median(float(f[campo]) for f in filas)


def cambio_pct(original, nuevo):
    if original == 0:
        return None
    return 100 * (nuevo - original) / original


def mejora_pct(base, tratamiento, metrica):
    if base == 0:
        return None

    if metrica == "Throughput":
        return 100 * (tratamiento - base) / base

    return 100 * (base - tratamiento) / base


def signo(valor):
    return (valor > 0) - (valor < 0)


def grupo(filas, t, o, e, v):
    return [
        f for f in filas
        if f["variante"] == t
        and f["operacion"] == o
        and f["dataset"] == e
        and int(f["vus"]) == v
    ]


def condicion(prueba):
    return prueba.rsplit("_R", 1)[0]


def clasificacion(valor, umbral):
    if valor >= umbral:
        return "FAVORABLE"
    if valor <= -umbral:
        return "DESFAVORABLE"
    return "CAMBIO_REDUCIDO"


def auditar_dataset(datos):
    assert len(datos) == 720, "Cantidad incorrecta"

    ids = [f["prueba"] for f in datos]

    assert len(set(ids)) == 720, "Identificadores duplicados"

    for f in datos:
        assert f["estado"] == "COMPLETADA"
        assert int(f["codigo_salida"]) == 0
        assert int(f["errores"]) == 0
        assert int(f["solicitudes"]) == int(f["exitosas"])

        esperado = (
            f'{f["variante"]}_{f["operacion"]}_'
            f'{f["dataset"]}_VU{int(f["vus"])}_'
            f'R{int(f["repeticion"]):02d}'
        )

        assert f["prueba"] == esperado

        for campo in METRICAS.values():
            valor = float(f[campo])
            assert math.isfinite(valor)
            assert valor >= 0

    condiciones = 0

    for t in TRATAMIENTOS:
        for o in OPERACIONES:
            for e in ESCALAS:
                for v in VUS:
                    g = grupo(datos, t, o, e, v)

                    assert len(g) == 10

                    assert sorted(
                        int(f["repeticion"]) for f in g
                    ) == list(range(1, 11))

                    condiciones += 1

    assert condiciones == 72

    return {
        "ejecuciones": len(datos),
        "condiciones": condiciones,
        "solicitudes": sum(
            int(f["solicitudes"]) for f in datos
        ),
        "exitosas": sum(
            int(f["exitosas"]) for f in datos
        ),
        "errores": sum(
            int(f["errores"]) for f in datos
        ),
    }


def main():

    print("=" * 65)
    print("ANALISIS CIENTIFICO DE REANUDACIONES")
    print("=" * 65)

    hash_inicial = sha256(DATASET)

    if hash_inicial != SHA_ESPERADO:
        raise RuntimeError(
            "El SHA-256 del dataset maestro no coincide"
        )

    datos = leer_csv(DATASET)
    auditoria = auditar_dataset(datos)

    print("Dataset maestro: INTEGRO")
    print("Ejecuciones:", auditoria["ejecuciones"])
    print("Condiciones:", auditoria["condiciones"])

    incidencias = leer_json(INCIDENCIAS)
    assert len(incidencias) == 3

    registros = []
    repeticiones = []
    antes_despues = []
    sensibilidad_condiciones = []
    sensibilidad_tratamientos = []
    sensibilidad_promedios = []
    intentos = []
    respaldos = []
    inventario_fuentes = []

    por_id = {f["prueba"]: f for f in datos}

    ordenados = sorted(
        datos,
        key=lambda f: datetime.fromisoformat(f["inicio"])
    )

    ids_excluir = set()

    SALIDA.mkdir(parents=True, exist_ok=False)

    for i, incidencia in enumerate(incidencias, 1):

        info = incidencia["contenido"]
        etiqueta = f"R{i}"
        prueba = info["siguiente"]
        completadas = int(info["completadas"])

        assert completadas + int(info["pendientes"]) == 720
        assert info["reinicio_jvm"] is True
        assert prueba in por_id
        assert prueba not in ids_excluir

        fecha_reanudacion = datetime.fromisoformat(info["fecha"])

        anterior = [
            f for f in ordenados
            if datetime.fromisoformat(f["fin"]) <= fecha_reanudacion
        ]

        assert len(anterior) == completadas

        assert ordenados[completadas]["prueba"] == prueba

        ids_excluir.add(prueba)

        aceptada = por_id[prueba]
        inicio = datetime.fromisoformat(aceptada["inicio"])

        assert inicio >= fecha_reanudacion

        registro = {
            "reanudacion": etiqueta,
            "fecha": info["fecha"],
            "completadas": completadas,
            "pendientes": info["pendientes"],
            "siguiente": prueba,
            "reinicio_jvm": info["reinicio_jvm"],
            "inicio_aceptado": aceptada["inicio"],
            "segundos_hasta_inicio": (
                inicio - fecha_reanudacion
            ).total_seconds(),
            "estado_aceptado": aceptada["estado"],
            "solicitudes": int(aceptada["solicitudes"]),
            "errores": int(aceptada["errores"]),
        }

        registros.append(registro)

        print()
        print(etiqueta, prueba)
        print("Ejecuciones previas verificadas:", completadas)

        # Auditoria de respaldo acumulativo

        ruta_registro = (
            ROOT / "experiment" / incidencia["archivo"]
        )

        carpeta = ruta_registro.parent

        if not carpeta.is_dir():
            raise FileNotFoundError(carpeta)

        info_local = leer_json(ruta_registro)

        assert info_local == info, (
            "Registro de reanudacion inconsistente"
        )

        paquetes = {}

        for archivo in carpeta.iterdir():

            if not archivo.is_file():
                continue

            match = PATRON.fullmatch(archivo.name)

            if match:
                nombre, sufijo = match.groups()

                paquetes.setdefault(nombre, {})[sufijo] = archivo

        completos = 0
        incompletos = 0

        for nombre, archivos in sorted(paquetes.items()):

            faltantes = [
                s for s in SUFIJOS if s not in archivos
            ]

            vacios = [
                s for s, a in archivos.items()
                if a.stat().st_size == 0
            ]

            completo = not faltantes and not vacios

            if completo:
                completos += 1
            else:
                incompletos += 1

            if not completo or nombre == prueba:

                estado_oficial = por_id.get(nombre, {}).get(
                    "estado", "NO_IDENTIFICADO"
                )

                fila = {
                    "reanudacion": etiqueta,
                    "prueba": nombre,
                    "archivos_presentes": len(archivos),
                    "faltantes": "|".join(faltantes),
                    "vacios": "|".join(vacios),
                    "paquete_completo": completo,
                    "estado_oficial": estado_oficial,
                    "es_siguiente_reanudacion": nombre == prueba,
                    "clasificacion": (
                        "PAQUETE_COMPLETO"
                        if completo
                        else "EVIDENCIA_INCOMPLETA"
                    ),
                }

                intentos.append(fila)

                # Hash de evidencias incompletas o recuperadas

                for sufijo, archivo in archivos.items():

                    inventario_fuentes.append({
                        "reanudacion": etiqueta,
                        "prueba": nombre,
                        "archivo": str(archivo.relative_to(ROOT)),
                        "bytes": archivo.stat().st_size,
                        "sha256": sha256(archivo),
                    })

        resumen_respaldo = carpeta / "resumen.csv"

        respaldos.append({
            "reanudacion": etiqueta,
            "carpeta": carpeta.name,
            "identificadores": len(paquetes),
            "paquetes_completos": completos,
            "paquetes_incompletos": incompletos,
            "completadas_registradas": completadas,
            "siguiente_presente": prueba in paquetes,
            "resumen_csv_presente": resumen_respaldo.is_file(),
        })

        for archivo in [ruta_registro, resumen_respaldo]:

            if archivo.is_file():
                inventario_fuentes.append({
                    "reanudacion": etiqueta,
                    "prueba": "",
                    "archivo": str(archivo.relative_to(ROOT)),
                    "bytes": archivo.stat().st_size,
                    "sha256": sha256(archivo),
                })

        print("Paquetes completos:", completos)
        print("Paquetes incompletos:", incompletos)

        # Repeticiones de la condicion afectada

        c = condicion(prueba)

        g = sorted(
            [f for f in datos if condicion(f["prueba"]) == c],
            key=lambda f: int(f["repeticion"]),
        )

        assert len(g) == 10

        rep = int(aceptada["repeticion"])

        pre = [
            f for f in g
            if int(f["repeticion"]) < rep
        ]

        post = [
            f for f in g
            if int(f["repeticion"]) >= rep
        ]

        sin_primera = [
            f for f in g if f["prueba"] != prueba
        ]

        assert len(pre) + len(post) == 10
        assert len(sin_primera) == 9

        for f in g:

            numero = int(f["repeticion"])

            repeticiones.append({
                "reanudacion": etiqueta,
                "segmento": (
                    "ANTES" if numero < rep else "DESPUES"
                ),
                "primera_post_reinicio": numero == rep,
                **f,
            })

        for metrica, campo in METRICAS.items():

            a = media(pre, campo)
            b = media(post, campo)

            antes_despues.append({
                "reanudacion": etiqueta,
                "condicion": c,
                "metrica": metrica,
                "n_antes": len(pre),
                "n_despues": len(post),
                "media_antes": a,
                "media_despues": b,
                "mediana_antes": mediana(pre, campo),
                "mediana_despues": mediana(post, campo),
                "cambio_pct": cambio_pct(a, b),
                "primera_post_reinicio": float(aceptada[campo]),
                "ultima_pre_reinicio": float(pre[-1][campo]),
                "cambio_inmediato_pct": cambio_pct(
                    float(pre[-1][campo]),
                    float(aceptada[campo]),
                ),
                "interpretacion": "DESCRIPTIVA_NO_CAUSAL",
            })

            original = media(g, campo)
            sensibilidad = media(sin_primera, campo)

            sensibilidad_condiciones.append({
                "reanudacion": etiqueta,
                "condicion": c,
                "metrica": metrica,
                "n_original": 10,
                "n_sensibilidad": 9,
                "media_original": original,
                "media_sensibilidad": sensibilidad,
                "cambio_pct": cambio_pct(
                    original, sensibilidad
                ),
            })

    # Sensibilidad global frente al tratamiento T0

    sensibilidad = [
        f for f in datos if f["prueba"] not in ids_excluir
    ]

    assert len(sensibilidad) == 717
    assert len(repeticiones) == 30

    for metrica, campo in METRICAS.items():

        for o in OPERACIONES:
            for e in ESCALAS:
                for v in VUS:

                    base_original = grupo(
                        datos, "T0", o, e, v
                    )

                    base_sensible = grupo(
                        sensibilidad, "T0", o, e, v
                    )

                    a0 = media(base_original, campo)
                    b0 = media(base_sensible, campo)

                    for t in ["T1", "T2", "T3"]:

                        trat_original = grupo(
                            datos, t, o, e, v
                        )

                        trat_sensible = grupo(
                            sensibilidad, t, o, e, v
                        )

                        a = media(trat_original, campo)
                        b = media(trat_sensible, campo)

                        x = mejora_pct(a0, a, metrica)
                        y = mejora_pct(b0, b, metrica)

                        assert x is not None
                        assert y is not None

                        fila = {
                            "metrica": metrica,
                            "operacion": o,
                            "escala": e,
                            "vus": v,
                            "tratamiento": t,
                            "n_base_original": len(base_original),
                            "n_base_sensibilidad": len(base_sensible),
                            "n_trat_original": len(trat_original),
                            "n_trat_sensibilidad": len(trat_sensible),
                            "base_original": a0,
                            "base_sensibilidad": b0,
                            "trat_original": a,
                            "trat_sensibilidad": b,
                            "mejora_original_pct": x,
                            "mejora_sensibilidad_pct": y,
                            "diferencia_pp": y - x,
                            "cambio_signo": signo(x) != signo(y),
                        }

                        for u in [5, 10, 20]:

                            clase_x = clasificacion(x, u)
                            clase_y = clasificacion(y, u)

                            fila[f"clase_original_{u}"] = clase_x

                            fila[f"clase_sensibilidad_{u}"] = clase_y

                            fila[f"cambio_clase_{u}"] = (
                                clase_x != clase_y
                            )

                        sensibilidad_tratamientos.append(fila)

    assert len(sensibilidad_tratamientos) == 216

    resumen_metricas = {}

    for metrica in METRICAS:

        filas = [
            f for f in sensibilidad_tratamientos
            if f["metrica"] == metrica
        ]

        assert len(filas) == 54

        resumen_metricas[metrica] = {
            "comparaciones": len(filas),
            "cambios_signo": sum(
                f["cambio_signo"] for f in filas
            ),
            "comparaciones_modificadas": sum(
                abs(f["diferencia_pp"]) > 1e-9
                for f in filas
            ),
            "max_diferencia_absoluta_pp": max(
                abs(f["diferencia_pp"]) for f in filas
            ),
            "cambios_clase_5": sum(
                f["cambio_clase_5"] for f in filas
            ),
            "cambios_clase_10": sum(
                f["cambio_clase_10"] for f in filas
            ),
            "cambios_clase_20": sum(
                f["cambio_clase_20"] for f in filas
            ),
        }

        for o in OPERACIONES:
            for t in ["T1", "T2", "T3"]:

                g = [
                    f for f in filas
                    if f["operacion"] == o
                    and f["tratamiento"] == t
                ]

                assert len(g) == 9

                a = media(g, "mejora_original_pct")
                b = media(g, "mejora_sensibilidad_pct")

                sensibilidad_promedios.append({
                    "metrica": metrica,
                    "operacion": o,
                    "tratamiento": t,
                    "condiciones": len(g),
                    "mejora_original_pct": a,
                    "mejora_sensibilidad_pct": b,
                    "diferencia_pp": b - a,
                    "cambio_signo": signo(a) != signo(b),
                })

    # Segmentos cronologicos de ejecuciones aceptadas

    limites = [0] + [
        int(r["completadas"]) for r in registros
    ] + [720]

    segmentos = []

    for i in range(len(limites) - 1):

        inicio = limites[i]
        fin = limites[i + 1]

        g = ordenados[inicio:fin]

        segmentos.append({
            "segmento": i + 1,
            "primera_posicion": inicio + 1,
            "ultima_posicion": fin,
            "ejecuciones": len(g),
            "primera_prueba": g[0]["prueba"],
            "ultima_prueba": g[-1]["prueba"],
            "inicio": g[0]["inicio"],
            "fin": g[-1]["fin"],
        })

    # Verificacion final de integridad

    hash_final = sha256(DATASET)

    assert hash_final == hash_inicial

    for archivo in [DATASET, INCIDENCIAS, Path(__file__)]:

        inventario_fuentes.append({
            "reanudacion": "",
            "prueba": "",
            "archivo": str(archivo.relative_to(ROOT)),
            "bytes": archivo.stat().st_size,
            "sha256": sha256(archivo),
        })

    resumen = {
        "fecha_analisis_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "tipo": "ANALISIS_RETROSPECTIVO_DE_SENSIBILIDAD",
        "dataset_sha256": hash_final,
        "dataset_original_modificado": False,
        "auditoria_dataset": auditoria,
        "reanudaciones": len(registros),
        "ejecuciones_originales": len(datos),
        "ejecuciones_sensibilidad": len(sensibilidad),
        "ids_excluidos_analiticamente": sorted(ids_excluir),
        "repeticiones_afectadas": len(repeticiones),
        "comparaciones_antes_despues": len(antes_despues),
        "comparaciones_condiciones": len(sensibilidad_condiciones),
        "comparaciones_tratamientos": len(
            sensibilidad_tratamientos
        ),
        "segmentos": segmentos,
        "respaldos": respaldos,
        "metricas": resumen_metricas,
        "umbrales_practicos_retrospectivos_pct": [5, 10, 20],
        "limitaciones": [
            "Los respaldos son acumulativos.",
            "La presencia de seis archivos no demuestra por si sola "
            "la aceptacion de un intento.",
            "La evidencia incompleta no permite determinar "
            "el numero total de intentos interrumpidos.",
            "Las comparaciones antes y despues son descriptivas.",
            "El reinicio no fue asignado aleatoriamente.",
            "La tercera reanudacion solo tiene una repeticion posterior.",
            "La exclusion analitica no modifica el dataset oficial.",
            "No se demuestra ausencia de efectos persistentes del reinicio.",
            "Los umbrales practicos no son pruebas de significacion.",
            "Las medias de P95 corresponden a percentiles por ejecucion, "
            "no a percentiles de solicitudes agrupadas.",
            "Los hashes de los respaldos son calculados retrospectivamente.",
        ],
    }

    guardar_csv("registro_reanudaciones.csv", registros)

    guardar_csv("segmentos_cronologicos.csv", segmentos)

    guardar_csv("repeticiones_afectadas.csv", repeticiones)

    guardar_csv(
        "comparacion_antes_despues.csv",
        antes_despues,
    )

    guardar_csv(
        "sensibilidad_condiciones.csv",
        sensibilidad_condiciones,
    )

    guardar_csv(
        "sensibilidad_tratamientos.csv",
        sensibilidad_tratamientos,
    )

    guardar_csv(
        "sensibilidad_promedios.csv",
        sensibilidad_promedios,
    )

    guardar_csv("intentos_recuperados.csv", intentos)

    guardar_csv("auditoria_respaldos.csv", respaldos)

    guardar_csv("inventario_fuentes.csv", inventario_fuentes)

    guardar_json("resumen_reanudaciones.json", resumen)

    inventario = []

    for archivo in sorted(SALIDA.iterdir()):

        if archivo.is_file():

            inventario.append({
                "archivo": archivo.name,
                "bytes": archivo.stat().st_size,
                "sha256": sha256(archivo),
            })

    guardar_csv("inventario_evidencias.csv", inventario)

    print()
    print("=" * 65)
    print("RESULTADOS GLOBALES")
    print("=" * 65)

    for metrica, info in resumen_metricas.items():

        print()
        print("METRICA:", metrica)
        print("Comparaciones:", info["comparaciones"])
        print("Cambios de signo:", info["cambios_signo"])
        print(
            "Comparaciones modificadas:",
            info["comparaciones_modificadas"],
        )
        print(
            "Maxima diferencia absoluta (pp):",
            round(info["max_diferencia_absoluta_pp"], 6),
        )
        print("Cambios de clase 5%:", info["cambios_clase_5"])
        print("Cambios de clase 10%:", info["cambios_clase_10"])
        print("Cambios de clase 20%:", info["cambios_clase_20"])

    print()
    print("=" * 65)
    print("ANALISIS FINALIZADO CORRECTAMENTE")
    print("=" * 65)
    print("Reanudaciones:", len(registros))
    print("Ejecuciones originales:", len(datos))
    print("Ejecuciones sensibilidad:", len(sensibilidad))
    print("Repeticiones afectadas:", len(repeticiones))
    print("Comparaciones globales:", len(sensibilidad_tratamientos))
    print("Dataset original intacto: SI")
    print("SHA-256 verificado:", hash_final)
    print("Archivos generados:", len(inventario) + 1)
    print("Evidencias:", SALIDA)


if __name__ == "__main__":
    main()
