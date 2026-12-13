
import csv
import json
import math
import hashlib
import statistics
from pathlib import Path
from datetime import datetime, timezone
from itertools import product, combinations

ROOT = Path.home() / "VentasMeta-JPA-Experiment"

COMPLEMENTARIO = (
    Path.home() / "VentasMeta-JPA-Complementario"
)

ORIGINAL = (
    ROOT
    / "auditoria_cientifica_20261127_131356"
    / "dataset_maestro.csv"
)

SALIDA = (
    ROOT
    / "analisis_interacciones_pareto"
    / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
)

SHA_ORIGINAL = (
    "094b63797dcc50aca34d9a468f4f1aa0c"
    "86de3b8ec6792d1db167188f859056e"
)

SHA_COMPLEMENTARIO = (
    "2180a4389ecc8615e84dfbe1e5a094246"
    "543928314ddb691b6f4c35d2b128822"
)

METRICAS = {
    "P95": "latencia_p95_ms",
    "Throughput": "throughput_req_s",
    "CPU": "cpu_promedio_percent",
    "RSS": "ram_promedio_mb",
}

ALIAS = {
    "prueba": [
        "prueba", "id_prueba", "run_id", "nombre"
    ],
    "variante": [
        "variante", "tratamiento", "variant", "treatment"
    ],
    "operacion": [
        "operacion", "operation"
    ],
    "dataset": [
        "dataset", "escala", "scale"
    ],
    "vus": [
        "vus", "vu", "concurrencia"
    ],
    "repeticion": [
        "repeticion", "rep", "repetition"
    ],
    "latencia_p95_ms": [
        "latencia_p95_ms", "p95_ms", "p95"
    ],
    "throughput_req_s": [
        "throughput_req_s", "throughput",
        "throughput_rps"
    ],
    "cpu_promedio_percent": [
        "cpu_promedio_percent", "cpu_promedio_pct",
        "cpu_mean_pct", "cpu_avg_pct"
    ],
    "ram_promedio_mb": [
        "ram_promedio_mb", "rss_promedio_mb",
        "rss_mean_mb", "rss_avg_mb"
    ],
    "errores": [
        "errores", "errors"
    ],
    "solicitudes": [
        "solicitudes", "requests"
    ],
    "exitosas": [
        "exitosas", "success", "successful_requests"
    ],
}

CONFIG = {
    "Original": {
        "tratamientos": ["T0", "T1", "T2", "T3"],
        "escalas": ["S1", "S2", "S3"],
        "vus": [1, 10, 25],
        "repeticiones": 10,
        "ejecuciones": 720,
        "condiciones": 72,
        "solicitudes": 1627878,
    },
    "Complementaria": {
        "tratamientos": ["C0", "C1", "C2", "C3"],
        "escalas": ["S1", "S3"],
        "vus": [1, 25],
        "repeticiones": 5,
        "ejecuciones": 160,
        "condiciones": 32,
        "solicitudes": 484289,
    },
}


def sha256(path):

    h = hashlib.sha256()

    with path.open("rb") as f:
        for bloque in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            h.update(bloque)

    return h.hexdigest()


def leer_csv(path):

    with path.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))


def guardar_csv(nombre, filas):

    if not filas:
        raise ValueError("Tabla vacia: " + nombre)

    campos = list(dict.fromkeys(
        k for fila in filas for k in fila
    ))

    with (SALIDA / nombre).open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:

        writer = csv.DictWriter(
            f, fieldnames=campos
        )

        writer.writeheader()
        writer.writerows(filas)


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


def localizar_complementario():

    carpeta = (
        COMPLEMENTARIO
        / "experiment"
        / "benchmarks"
        / "campana_complementaria"
    )

    if not carpeta.is_dir():
        raise FileNotFoundError(carpeta)

    candidatos = sorted(
        carpeta.rglob("dataset_complementario.csv")
    )

    for archivo in candidatos:

        if sha256(archivo) == SHA_COMPLEMENTARIO:
            return archivo

    raise RuntimeError(
        "No se encontro el dataset complementario "
        "con el SHA-256 esperado. Candidatos: "
        + str([str(p) for p in candidatos])
    )


def normalizar_fila(fila):

    resultado = {}

    for campo, alternativas in ALIAS.items():

        encontrado = next(
            (
                a for a in alternativas
                if a in fila
                and fila[a] is not None
                and str(fila[a]).strip() != ""
            ),
            None,
        )

        if encontrado is None:

            raise ValueError(
                "Campo obligatorio no encontrado: "
                + campo
                + " | Columnas disponibles: "
                + str(list(fila.keys()))
            )

        resultado[campo] = fila[encontrado]

    for campo in [
        "vus", "repeticion", "errores",
        "solicitudes", "exitosas"
    ]:

        numero = float(resultado[campo])

        if not numero.is_integer():
            raise ValueError(
                "Campo entero invalido: " + campo
            )

        resultado[campo] = int(numero)

    for campo in METRICAS.values():

        valor = float(resultado[campo])

        assert math.isfinite(valor)
        assert valor > 0

        resultado[campo] = valor

    for campo in [
        "prueba", "variante", "operacion", "dataset"
    ]:

        resultado[campo] = str(
            resultado[campo]
        ).strip()

    if "estado" in fila:

        assert fila["estado"].strip().upper() in [
            "COMPLETADA",
            "COMPLETADO",
            "ACEPTADA",
            "COMPLETED",
            "ACCEPTED",
        ]

    if "codigo_salida" in fila:
        assert int(fila["codigo_salida"]) == 0

    return resultado


def cargar_campana(nombre, archivo, hash_esperado):

    config = CONFIG[nombre]

    hash_actual = sha256(archivo)

    if hash_actual != hash_esperado:
        raise RuntimeError(
            "SHA-256 incorrecto: " + nombre
        )

    filas = [
        normalizar_fila(f)
        for f in leer_csv(archivo)
    ]

    assert len(filas) == config["ejecuciones"]

    assert len({
        f["prueba"] for f in filas
    }) == len(filas)

    grupos = {}

    for f in filas:

        assert f["errores"] == 0
        assert f["solicitudes"] == f["exitosas"]

        clave = (
            f["variante"],
            f["operacion"],
            f["dataset"],
            f["vus"],
        )

        grupos.setdefault(clave, []).append(f)

    assert len(grupos) == config["condiciones"]

    for clave in product(
        config["tratamientos"],
        ["O1", "O2"],
        config["escalas"],
        config["vus"],
    ):

        g = grupos[clave]

        assert len(g) == config["repeticiones"]

        assert sorted(
            f["repeticion"] for f in g
        ) == list(
            range(1, config["repeticiones"] + 1)
        )

    solicitudes = sum(
        f["solicitudes"] for f in filas
    )

    assert solicitudes == config["solicitudes"]

    auditoria = {
        "campana": nombre,
        "archivo": str(archivo),
        "sha256": hash_actual,
        "ejecuciones": len(filas),
        "condiciones": len(grupos),
        "solicitudes": solicitudes,
        "errores": 0,
    }

    return grupos, auditoria


def mejora_pct(base, tratamiento, metrica):

    assert base > 0

    if metrica == "Throughput":
        return 100 * (tratamiento - base) / base

    return 100 * (base - tratamiento) / base


def signo(valor):
    return (valor > 0) - (valor < 0)


def medias_condiciones(nombre, grupos):

    filas = []
    medias = {}

    for clave, g in sorted(grupos.items()):

        t, o, e, v = clave

        valores = {}

        for metrica, campo in METRICAS.items():

            x = [f[campo] for f in g]

            valores[metrica] = statistics.mean(x)

            filas.append({
                "campana": nombre,
                "tratamiento": t,
                "operacion": o,
                "escala": e,
                "vus": v,
                "metrica": metrica,
                "n": len(x),
                "media": statistics.mean(x),
                "mediana": statistics.median(x),
                "desviacion_estandar": (
                    statistics.stdev(x)
                ),
                "cv_pct": (
                    100 * statistics.stdev(x)
                    / statistics.mean(x)
                ),
            })

        medias[clave] = valores

    return medias, filas


def calcular_efectos(nombre, medias):

    config = CONFIG[nombre]
    base = config["tratamientos"][0]

    efectos = {}
    filas = []

    for o, e, v in product(
        ["O1", "O2"],
        config["escalas"],
        config["vus"],
    ):

        referencia = medias[(base, o, e, v)]

        for t in config["tratamientos"][1:]:

            actual = medias[(t, o, e, v)]

            for metrica in METRICAS:

                efecto = mejora_pct(
                    referencia[metrica],
                    actual[metrica],
                    metrica,
                )

                efectos[(t, o, e, v, metrica)] = efecto

                filas.append({
                    "campana": nombre,
                    "tratamiento": t,
                    "referencia": base,
                    "operacion": o,
                    "escala": e,
                    "vus": v,
                    "metrica": metrica,
                    "media_referencia": referencia[metrica],
                    "media_tratamiento": actual[metrica],
                    "mejora_pct": efecto,
                })

    return efectos, filas


def calcular_interacciones(nombre, efectos):

    config = CONFIG[nombre]
    filas = []

    def registrar(
        t, metrica, factor, nivel_a,
        nivel_b, contexto, a, b
    ):

        filas.append({
            "campana": nombre,
            "tratamiento": t,
            "metrica": metrica,
            "factor": factor,
            "nivel_a": nivel_a,
            "nivel_b": nivel_b,
            "contexto": contexto,
            "mejora_a_pct": a,
            "mejora_b_pct": b,
            "interaccion_descriptiva_pp": b - a,
            "magnitud_absoluta_pp": abs(b - a),
            "cambio_direccion": signo(a) != signo(b),
        })

    for t, metrica in product(
        config["tratamientos"][1:],
        METRICAS,
    ):

        # Tratamiento por operacion

        for e, v in product(
            config["escalas"], config["vus"]
        ):

            a = efectos[(t, "O1", e, v, metrica)]
            b = efectos[(t, "O2", e, v, metrica)]

            registrar(
                t, metrica, "Operacion",
                "O1", "O2",
                f"{e}_VU{v}",
                a, b,
            )

        # Tratamiento por escala

        for o, v in product(
            ["O1", "O2"], config["vus"]
        ):

            for e1, e2 in combinations(
                config["escalas"], 2
            ):

                a = efectos[(t, o, e1, v, metrica)]
                b = efectos[(t, o, e2, v, metrica)]

                registrar(
                    t, metrica, "Escala",
                    e1, e2,
                    f"{o}_VU{v}",
                    a, b,
                )

        # Tratamiento por concurrencia

        for o, e in product(
            ["O1", "O2"], config["escalas"]
        ):

            for v1, v2 in combinations(
                config["vus"], 2
            ):

                a = efectos[(t, o, e, v1, metrica)]
                b = efectos[(t, o, e, v2, metrica)]

                registrar(
                    t, metrica, "Concurrencia",
                    v1, v2,
                    f"{o}_{e}",
                    a, b,
                )

    return filas


def resumir_interacciones(filas):

    resumen = []

    claves = sorted({
        (
            f["campana"],
            f["metrica"],
            f["factor"],
        )
        for f in filas
    })

    for campana, metrica, factor in claves:

        g = [
            f for f in filas
            if f["campana"] == campana
            and f["metrica"] == metrica
            and f["factor"] == factor
        ]

        x = [
            f["magnitud_absoluta_pp"]
            for f in g
        ]

        resumen.append({
            "campana": campana,
            "metrica": metrica,
            "factor": factor,
            "comparaciones": len(g),
            "mediana_magnitud_pp": (
                statistics.median(x)
            ),
            "media_magnitud_pp": statistics.mean(x),
            "max_magnitud_pp": max(x),
            "cambios_direccion": sum(
                f["cambio_direccion"] for f in g
            ),
            "magnitud_mayor_5_pp": sum(
                v > 5 for v in x
            ),
            "magnitud_mayor_10_pp": sum(
                v > 10 for v in x
            ),
            "magnitud_mayor_20_pp": sum(
                v > 20 for v in x
            ),
        })

    return resumen


def analizar_interacciones_superiores(
    nombre, efectos
):

    config = CONFIG[nombre]
    filas = []

    # Diferencia de diferencias de mejoras
    # relativas, expresadas en puntos porcentuales.

    for t, metrica in product(
        config["tratamientos"][1:],
        METRICAS,
    ):

        for v in config["vus"]:

            for e1, e2 in combinations(
                config["escalas"], 2
            ):

                o1 = (
                    efectos[(t, "O1", e2, v, metrica)]
                    - efectos[(t, "O1", e1, v, metrica)]
                )

                o2 = (
                    efectos[(t, "O2", e2, v, metrica)]
                    - efectos[(t, "O2", e1, v, metrica)]
                )

                filas.append({
                    "campana": nombre,
                    "tratamiento": t,
                    "metrica": metrica,
                    "interaccion": (
                        "Tratamiento_Operacion_Escala"
                    ),
                    "contexto": f"VU{v}",
                    "nivel_a": e1,
                    "nivel_b": e2,
                    "diferencia_O1_pp": o1,
                    "diferencia_O2_pp": o2,
                    "diferencia_de_diferencias_pp": o2 - o1,
                })

        for e in config["escalas"]:

            for v1, v2 in combinations(
                config["vus"], 2
            ):

                o1 = (
                    efectos[(t, "O1", e, v2, metrica)]
                    - efectos[(t, "O1", e, v1, metrica)]
                )

                o2 = (
                    efectos[(t, "O2", e, v2, metrica)]
                    - efectos[(t, "O2", e, v1, metrica)]
                )

                filas.append({
                    "campana": nombre,
                    "tratamiento": t,
                    "metrica": metrica,
                    "interaccion": (
                        "Tratamiento_Operacion_Concurrencia"
                    ),
                    "contexto": e,
                    "nivel_a": v1,
                    "nivel_b": v2,
                    "diferencia_O1_pp": o1,
                    "diferencia_O2_pp": o2,
                    "diferencia_de_diferencias_pp": o2 - o1,
                })

    return filas


def clasificar_secuencia(valores):

    cambios = [
        b - a
        for a, b in zip(valores, valores[1:])
    ]

    if all(x == 0 for x in cambios):
        return "CONSTANTE"

    if all(x >= 0 for x in cambios):
        return "NO_DECRECIENTE"

    if all(x <= 0 for x in cambios):
        return "NO_CRECIENTE"

    return "NO_MONOTONICA"


def analizar_monotonicidad(nombre, medias):

    config = CONFIG[nombre]
    filas = []

    def registrar(
        t, o, metrica, factor,
        contexto, niveles, valores
    ):

        filas.append({
            "campana": nombre,
            "tratamiento": t,
            "operacion": o,
            "metrica": metrica,
            "factor": factor,
            "contexto": contexto,
            "niveles": "|".join(
                str(n) for n in niveles
            ),
            "valores": "|".join(
                str(x) for x in valores
            ),
            "n_niveles": len(niveles),
            "clasificacion": clasificar_secuencia(
                valores
            ),
            "permite_detectar_no_monotonicidad": (
                len(niveles) >= 3
            ),
            "razon_final_inicial": (
                valores[-1] / valores[0]
            ),
            "cambio_final_inicial_pct": (
                100 * (valores[-1] - valores[0])
                / valores[0]
            ),
        })

    for t, o, metrica in product(
        config["tratamientos"],
        ["O1", "O2"],
        METRICAS,
    ):

        for v in config["vus"]:

            valores = [
                medias[(t, o, e, v)][metrica]
                for e in config["escalas"]
            ]

            registrar(
                t, o, metrica, "Escala",
                f"VU{v}",
                config["escalas"],
                valores,
            )

        for e in config["escalas"]:

            valores = [
                medias[(t, o, e, v)][metrica]
                for v in config["vus"]
            ]

            registrar(
                t, o, metrica, "Concurrencia",
                e,
                config["vus"],
                valores,
            )

    return filas


def domina(a, b, tolerancia=0.0):

    # Todas las metricas se orientan
    # hacia minimizacion.

    x = [
        a["P95"],
        -a["Throughput"],
        a["CPU"],
        a["RSS"],
    ]

    y = [
        b["P95"],
        -b["Throughput"],
        b["CPU"],
        b["RSS"],
    ]

    if tolerancia == 0:

        no_peor = all(
            i <= j for i, j in zip(x, y)
        )

        mejor = any(
            i < j for i, j in zip(x, y)
        )

    else:

        # Dominancia conservadora:
        # no empeora ninguna metrica y mejora
        # al menos una por el umbral indicado.

        no_peor = all(
            i <= j for i, j in zip(x, y)
        )

        mejor = any(
            (j - i) / abs(j) >= tolerancia
            for i, j in zip(x, y)
        )

    return no_peor and mejor


def analizar_pareto(nombre, medias):

    config = CONFIG[nombre]
    filas = []
    relaciones = []

    for o, e, v in product(
        ["O1", "O2"],
        config["escalas"],
        config["vus"],
    ):

        candidatos = {
            t: medias[(t, o, e, v)]
            for t in config["tratamientos"]
        }

        for tolerancia in [0.0, 0.01, 0.05]:

            dominadores = {
                t: [] for t in candidatos
            }

            for a, b in product(
                candidatos, candidatos
            ):

                if a == b:
                    continue

                resultado = domina(
                    candidatos[a],
                    candidatos[b],
                    tolerancia,
                )

                if resultado:
                    dominadores[b].append(a)

                relaciones.append({
                    "campana": nombre,
                    "operacion": o,
                    "escala": e,
                    "vus": v,
                    "umbral_mejora_pct": (
                        tolerancia * 100
                    ),
                    "tratamiento_a": a,
                    "tratamiento_b": b,
                    "a_domina_b": resultado,
                })

            frontera = [
                t for t in candidatos
                if not dominadores[t]
            ]

            assert frontera

            for t, valores in candidatos.items():

                filas.append({
                    "campana": nombre,
                    "operacion": o,
                    "escala": e,
                    "vus": v,
                    "umbral_mejora_pct": (
                        tolerancia * 100
                    ),
                    "tratamiento": t,
                    "P95": valores["P95"],
                    "Throughput": valores["Throughput"],
                    "CPU": valores["CPU"],
                    "RSS": valores["RSS"],
                    "no_dominado": t in frontera,
                    "dominado_por": "|".join(
                        dominadores[t]
                    ),
                    "tamano_frontera": len(frontera),
                    "frontera": "|".join(frontera),
                })

    return filas, relaciones


def resumir_pareto(filas):

    resumen = []

    claves = sorted({
        (
            f["campana"],
            f["operacion"],
            f["tratamiento"],
            f["umbral_mejora_pct"],
        )
        for f in filas
    })

    for campana, o, t, umbral in claves:

        g = [
            f for f in filas
            if f["campana"] == campana
            and f["operacion"] == o
            and f["tratamiento"] == t
            and f["umbral_mejora_pct"] == umbral
        ]

        frecuencia = sum(
            f["no_dominado"] for f in g
        )

        resumen.append({
            "campana": campana,
            "operacion": o,
            "tratamiento": t,
            "umbral_mejora_pct": umbral,
            "escenarios": len(g),
            "no_dominado": frecuencia,
            "dominado": len(g) - frecuencia,
            "frecuencia_no_dominado_pct": (
                100 * frecuencia / len(g)
            ),
        })

    return resumen


def comparar_campanas(efectos):

    original = efectos["Original"]
    complementaria = efectos["Complementaria"]

    filas = []

    for i, o, e, v, metrica in product(
        [1, 2, 3],
        ["O1", "O2"],
        ["S1", "S3"],
        [1, 25],
        METRICAS,
    ):

        a = original[
            (f"T{i}", o, e, v, metrica)
        ]

        b = complementaria[
            (f"C{i}", o, e, v, metrica)
        ]

        filas.append({
            "tratamiento_original": f"T{i}",
            "tratamiento_complementario": f"C{i}",
            "operacion": o,
            "escala": e,
            "vus": v,
            "metrica": metrica,
            "mejora_original_pct": a,
            "mejora_complementaria_pct": b,
            "diferencia_pp": b - a,
            "direccion_coincidente": signo(a) == signo(b),
            "caracter": (
                "COMPARACION_DESCRIPTIVA_ENTRE_DISENOS"
            ),
        })

    assert len(filas) == 96

    return filas


def comparar_pareto(filas):

    resultado = []

    for o, e, v, umbral in product(
        ["O1", "O2"],
        ["S1", "S3"],
        [1, 25],
        [0.0, 1.0, 5.0],
    ):

        conjuntos = {}

        for campana in CONFIG:

            conjuntos[campana] = {
                int(f["tratamiento"][1:])
                for f in filas
                if f["campana"] == campana
                and f["operacion"] == o
                and f["escala"] == e
                and f["vus"] == v
                and f["umbral_mejora_pct"] == umbral
                and f["no_dominado"]
            }

        a = conjuntos["Original"]
        b = conjuntos["Complementaria"]

        union = a | b
        interseccion = a & b

        resultado.append({
            "operacion": o,
            "escala": e,
            "vus": v,
            "umbral_mejora_pct": umbral,
            "frontera_original": "|".join(
                f"T{i}" for i in sorted(a)
            ),
            "frontera_complementaria": "|".join(
                f"C{i}" for i in sorted(b)
            ),
            "tamano_original": len(a),
            "tamano_complementaria": len(b),
            "coincidencia_exacta": a == b,
            "indice_jaccard": (
                len(interseccion) / len(union)
            ),
        })

    assert len(resultado) == 24

    return resultado


def main():

    print("=" * 70)
    print("INTERACCIONES FACTORIALES Y PARETO")
    print("=" * 70)

    archivo_complementario = localizar_complementario()

    fuentes = {
        "Original": (
            ORIGINAL, SHA_ORIGINAL
        ),
        "Complementaria": (
            archivo_complementario,
            SHA_COMPLEMENTARIO,
        ),
    }

    auditorias = []
    tablas = {
        "medias_condiciones.csv": [],
        "efectos_relativos.csv": [],
        "interacciones_factoriales.csv": [],
        "interacciones_superiores.csv": [],
        "monotonicidad.csv": [],
        "fronteras_pareto.csv": [],
        "relaciones_dominancia.csv": [],
    }

    efectos_campanas = {}

    for nombre, (archivo, hash_esperado) in fuentes.items():

        print()
        print("CAMPANA:", nombre)

        grupos, auditoria = cargar_campana(
            nombre, archivo, hash_esperado
        )

        auditorias.append(auditoria)

        print("Dataset: INTEGRO")
        print("Ejecuciones:", auditoria["ejecuciones"])
        print("Condiciones:", auditoria["condiciones"])
        print("Solicitudes:", auditoria["solicitudes"])

        medias, filas_medias = medias_condiciones(
            nombre, grupos
        )

        efectos, filas_efectos = calcular_efectos(
            nombre, medias
        )

        efectos_campanas[nombre] = efectos

        interacciones = calcular_interacciones(
            nombre, efectos
        )

        superiores = analizar_interacciones_superiores(
            nombre, efectos
        )

        monotonicidad = analizar_monotonicidad(
            nombre, medias
        )

        pareto, relaciones = analizar_pareto(
            nombre, medias
        )

        tablas["medias_condiciones.csv"].extend(
            filas_medias
        )

        tablas["efectos_relativos.csv"].extend(
            filas_efectos
        )

        tablas["interacciones_factoriales.csv"].extend(
            interacciones
        )

        tablas["interacciones_superiores.csv"].extend(
            superiores
        )

        tablas["monotonicidad.csv"].extend(
            monotonicidad
        )

        tablas["fronteras_pareto.csv"].extend(
            pareto
        )

        tablas["relaciones_dominancia.csv"].extend(
            relaciones
        )

    resumen_interacciones = resumir_interacciones(
        tablas["interacciones_factoriales.csv"]
    )

    resumen_pareto = resumir_pareto(
        tablas["fronteras_pareto.csv"]
    )

    comparacion = comparar_campanas(
        efectos_campanas
    )

    comparacion_fronteras = comparar_pareto(
        tablas["fronteras_pareto.csv"]
    )

    no_monotonicas = [
        f for f in tablas["monotonicidad.csv"]
        if f["clasificacion"] == "NO_MONOTONICA"
        and f["permite_detectar_no_monotonicidad"]
    ]

    resumen_monotonicidad = []

    for campana, o, metrica, factor in product(
        CONFIG,
        ["O1", "O2"],
        METRICAS,
        ["Escala", "Concurrencia"],
    ):

        g = [
            f for f in tablas["monotonicidad.csv"]
            if f["campana"] == campana
            and f["operacion"] == o
            and f["metrica"] == metrica
            and f["factor"] == factor
        ]

        evaluables = [
            f for f in g
            if f["permite_detectar_no_monotonicidad"]
        ]

        resumen_monotonicidad.append({
            "campana": campana,
            "operacion": o,
            "metrica": metrica,
            "factor": factor,
            "secuencias": len(g),
            "secuencias_evaluables": len(evaluables),
            "no_monotonicas": sum(
                f["clasificacion"] == "NO_MONOTONICA"
                for f in evaluables
            ),
        })

    tablas["resumen_interacciones.csv"] = (
        resumen_interacciones
    )

    tablas["resumen_pareto.csv"] = resumen_pareto

    tablas["resumen_monotonicidad.csv"] = (
        resumen_monotonicidad
    )

    tablas["comparacion_campanas.csv"] = comparacion

    tablas["comparacion_fronteras.csv"] = (
        comparacion_fronteras
    )

    assert len(tablas["medias_condiciones.csv"]) == 416
    assert len(tablas["efectos_relativos.csv"]) == 312
    assert len(tablas["interacciones_factoriales.csv"]) == 684
    assert len(tablas["interacciones_superiores.csv"]) == 264
    assert len(tablas["monotonicidad.csv"]) == 320
    assert len(tablas["fronteras_pareto.csv"]) == 312
    assert len(tablas["relaciones_dominancia.csv"]) == 936

    for nombre, (archivo, hash_esperado) in fuentes.items():

        assert sha256(archivo) == hash_esperado

    SALIDA.mkdir(parents=True, exist_ok=False)

    for nombre, filas in tablas.items():
        guardar_csv(nombre, filas)

    resumen = {
        "fecha_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "tipo": "ANALISIS_RETROSPECTIVO_DESCRIPTIVO",
        "auditoria_fuentes": auditorias,
        "script_sha256": sha256(Path(__file__)),
        "ejecuciones_totales": 880,
        "solicitudes_totales": 2112167,
        "datasets_originales_modificados": False,
        "registros_por_tabla": {
            nombre: len(filas)
            for nombre, filas in tablas.items()
        },
        "secuencias_no_monotonicas": len(
            no_monotonicas
        ),
        "resumen_interacciones": resumen_interacciones,
        "resumen_monotonicidad": resumen_monotonicidad,
        "resumen_pareto": resumen_pareto,
        "limitaciones": [
            "Las campanas se analizan separadamente.",
            "Las interacciones son diferencias descriptivas "
            "de mejoras relativas, no pruebas ANOVA.",
            "Las interacciones superiores son diferencias "
            "de diferencias en puntos porcentuales.",
            "No se establece causalidad estadistica.",
            "Las escalas modifican varias dimensiones "
            "del volumen de datos simultaneamente.",
            "Dos niveles no permiten identificar "
            "un comportamiento no monotonico.",
            "La monotonicidad se evalua sobre medias "
            "observadas, sin prueba inferencial.",
            "Pareto utiliza medias por condicion.",
            "La frontera de Pareto no incorpora "
            "incertidumbre estadistica.",
            "La no dominancia no demuestra superioridad.",
            "P95, CPU y RSS se minimizan.",
            "Throughput se maximiza.",
            "CPU corresponde al proceso Java, "
            "no al consumo total del sistema.",
            "RSS no equivale a memoria heap.",
            "Los umbrales de Pareto de 1 y 5 por ciento "
            "son retrospectivos.",
            "La dominancia conservadora exige no "
            "empeorar ninguna metrica y mejorar al "
            "menos una por el umbral especificado.",
            "Los tratamientos T y C son estrategias "
            "correspondientes bajo protocolos distintos.",
            "La coincidencia entre fronteras no demuestra "
            "equivalencia entre campanas.",
            "No se modifican ni excluyen ejecuciones.",
        ],
    }

    guardar_json(
        "resumen_interacciones_pareto.json",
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
    print("INTERACCIONES DESCRIPTIVAS P95")
    print("=" * 70)

    for f in resumen_interacciones:

        if f["metrica"] != "P95":
            continue

        print(
            f["campana"],
            "|", f["factor"],
            "| n=", f["comparaciones"],
            "| mediana pp=",
            round(f["mediana_magnitud_pp"], 6),
            "| max pp=",
            round(f["max_magnitud_pp"], 6),
            "| cambios direccion=",
            f["cambios_direccion"],
        )

    print()
    print("=" * 70)
    print("MONOTONICIDAD P95 - O2")
    print("=" * 70)

    for f in tablas["monotonicidad.csv"]:

        if (
            f["operacion"] == "O2"
            and f["metrica"] == "P95"
            and f["campana"] == "Original"
            and f["factor"] == "Escala"
        ):

            print(
                f["tratamiento"],
                f["contexto"],
                "|", f["clasificacion"],
                "| valores=", f["valores"],
            )

    print()
    print("=" * 70)
    print("FRONTERAS PARETO ESTRICTAS")
    print("=" * 70)

    for f in resumen_pareto:

        if f["umbral_mejora_pct"] != 0:
            continue

        print(
            f["campana"],
            f["operacion"],
            f["tratamiento"],
            "| no dominado:",
            f'{f["no_dominado"]}/{f["escenarios"]}',
        )

    print()
    print("=" * 70)
    print("COMPARACION ENTRE CAMPANAS")
    print("=" * 70)

    for metrica in METRICAS:

        g = [
            f for f in comparacion
            if f["metrica"] == metrica
        ]

        coincidencias = sum(
            f["direccion_coincidente"] for f in g
        )

        print(
            metrica,
            "| direccion coincidente:",
            f"{coincidencias}/{len(g)}",
        )

    for umbral in [0.0, 1.0, 5.0]:

        g = [
            f for f in comparacion_fronteras
            if f["umbral_mejora_pct"] == umbral
        ]

        print(
            "Pareto umbral", umbral,
            "| fronteras coincidentes:",
            f'{sum(f["coincidencia_exacta"] for f in g)}/{len(g)}',
            "| Jaccard medio:",
            round(
                statistics.mean(
                    f["indice_jaccard"] for f in g
                ),
                6,
            ),
        )

    print()
    print("=" * 70)
    print("ANALISIS FINALIZADO CORRECTAMENTE")
    print("=" * 70)

    print("Ejecuciones originales: 720")
    print("Ejecuciones complementarias: 160")
    print("Ejecuciones totales: 880")
    print("Solicitudes totales: 2112167")

    for nombre, filas in tablas.items():
        print(nombre, ":", len(filas))

    print("Datasets originales intactos: SI")
    print("Archivos generados:", len(inventario) + 1)
    print("Evidencias:", SALIDA)


if __name__ == "__main__":
    main()
