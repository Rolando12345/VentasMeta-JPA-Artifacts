
import csv
import json
import math
import hashlib
import statistics
from pathlib import Path
from datetime import datetime, timezone
from itertools import product

ROOT = Path.home() / "VentasMeta-JPA-Experiment"

DIR_CONVERGENCIA = (
    ROOT
    / "analisis_convergencia_estadistica"
    / "20261201_161957_380311"
)

DIR_PARETO = (
    ROOT
    / "analisis_interacciones_pareto"
    / "20261201_163107_646819"
)

SALIDA = (
    ROOT
    / "framework_decision_jpa"
    / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
)

UMBRALES = [5.0, 10.0, 20.0]

METRICAS = [
    "P95", "Throughput", "CPU", "RSS"
]

CONFIG = {
    "Original": {
        "prefijo": "T",
        "escalas": ["S1", "S2", "S3"],
        "vus": [1, 10, 25],
    },
    "Complementaria": {
        "prefijo": "C",
        "escalas": ["S1", "S3"],
        "vus": [1, 25],
    },
}

ESTRATEGIAS = {
    0: "Baseline",
    1: "Pagination",
    2: "DTO projection",
    3: "Combined optimization",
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


def leer_json(path):

    with path.open(
        "r", encoding="utf-8-sig"
    ) as f:

        return json.load(f)


def guardar_csv(nombre, filas):

    if not filas:
        raise ValueError("Tabla vacia: " + nombre)

    campos = list(dict.fromkeys(
        k for f in filas for k in f
    ))

    with (SALIDA / nombre).open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:

        w = csv.DictWriter(
            f, fieldnames=campos
        )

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


def booleano(valor):

    x = str(valor).strip().lower()

    if x in ["true", "1", "si", "yes"]:
        return True

    if x in ["false", "0", "no"]:
        return False

    raise ValueError(
        "Booleano no reconocido: " + str(valor)
    )


def numero(valor):

    x = float(valor)

    if not math.isfinite(x):
        raise ValueError("Numero no finito")

    return x


def campo(fila, opciones, obligatorio=True):

    mapa = {
        k.strip().lower(): k
        for k in fila
    }

    for nombre in opciones:

        clave = mapa.get(nombre.lower())

        if clave is not None:

            valor = fila[clave]

            if valor is not None and str(valor).strip():
                return valor

    if obligatorio:

        raise ValueError(
            "Campo no encontrado: "
            + str(opciones)
            + " | Columnas: "
            + str(list(fila.keys()))
        )

    return None


def auditar_directorio(carpeta):

    inventario = leer_csv(
        carpeta / "inventario_evidencias.csv"
    )

    comprobados = []

    for fila in inventario:

        nombre = campo(
            fila,
            ["archivo", "ruta", "nombre", "file"]
        )

        esperado = campo(
            fila,
            ["sha256", "hash_sha256"]
        ).lower()

        archivo = carpeta / nombre

        if not archivo.is_file():
            raise FileNotFoundError(archivo)

        actual = sha256(archivo)

        if actual != esperado:
            raise RuntimeError(
                "SHA incorrecto: " + str(archivo)
            )

        tamano = campo(
            fila,
            ["bytes", "tamano_bytes", "size_bytes"],
            obligatorio=False,
        )

        if tamano is not None:

            assert archivo.stat().st_size == int(
                tamano
            )

        comprobados.append({
            "directorio": str(carpeta),
            "archivo": nombre,
            "sha256": actual,
            "bytes": archivo.stat().st_size,
            "integridad": "VERIFICADA",
        })

    return comprobados


def cargar_pareto():

    filas = leer_csv(
        DIR_PARETO / "fronteras_pareto.csv"
    )

    assert len(filas) == 312

    resultado = {}

    for f in filas:

        clave = (
            f["campana"],
            f["operacion"],
            f["escala"],
            int(f["vus"]),
            f["tratamiento"],
            numero(f["umbral_mejora_pct"]),
        )

        assert clave not in resultado

        resultado[clave] = {
            m: numero(f[m])
            for m in METRICAS
        }

        resultado[clave]["no_dominado"] = (
            booleano(f["no_dominado"])
        )

        resultado[clave]["frontera"] = (
            f["frontera"]
        )

    return resultado


def cargar_efectos():

    filas = leer_csv(
        DIR_PARETO / "efectos_relativos.csv"
    )

    assert len(filas) == 312

    resultado = {}

    for f in filas:

        clave = (
            f["campana"],
            f["operacion"],
            f["escala"],
            int(f["vus"]),
            f["tratamiento"],
            f["metrica"],
        )

        assert clave not in resultado

        resultado[clave] = numero(
            f["mejora_pct"]
        )

    return resultado


def cargar_bootstrap():

    filas = leer_csv(
        DIR_CONVERGENCIA / "intervalos_bootstrap.csv"
    )

    assert len(filas) == 648

    resultado = {}

    for f in filas:

        metrica = campo(
            f, ["metrica", "metric"]
        )

        if metrica.strip().upper() != "P95":
            continue

        b = int(float(campo(
            f,
            [
                "remuestreos",
                "n_bootstrap",
                "bootstrap_b",
                "bootstrap_B",
                "B",
                "b",
                "n_resamples",
                "iteraciones",
            ],
        )))

        if b != 20000:
            continue

        tratamiento = campo(
            f,
            [
                "tratamiento",
                "variante",
                "tratamiento_comparado",
                "variant",
            ],
        )

        operacion = campo(
            f, ["operacion", "operation"]
        )

        escala = campo(
            f, ["escala", "dataset", "scale"]
        )

        vus = int(float(campo(
            f, ["vus", "vu", "concurrencia"]
        )))

        inferior = numero(campo(
            f,
            [
                "ic_inferior_pct",
                "ic95_inferior_pct",
                "ic95_inferior",
                "ic_inferior",
                "ci_lower",
                "ci_low",
                "ci_low_pct",
                "limite_inferior",
                "limite_inferior_pct",
                "inferior_pct",
                "ic95_low_pct",
                "ci95_lower_pct",
            ],
        ))

        superior = numero(campo(
            f,
            [
                "ic_superior_pct",
                "ic95_superior_pct",
                "ic95_superior",
                "ic_superior",
                "ci_upper",
                "ci_high",
                "ci_high_pct",
                "limite_superior",
                "limite_superior_pct",
                "superior_pct",
                "ic95_high_pct",
                "ci95_upper_pct",
            ],
        ))

        assert inferior <= superior

        clave = (
            operacion,
            escala,
            vus,
            tratamiento,
        )

        assert clave not in resultado

        resultado[clave] = (
            inferior, superior
        )

    assert len(resultado) == 54, (
        "Se esperaban 54 intervalos P95 "
        "con 20000 remuestreos"
    )

    return resultado


def cargar_consistencia():

    filas = leer_csv(
        DIR_PARETO / "comparacion_campanas.csv"
    )

    assert len(filas) == 96

    resultado = {}

    for f in filas:

        clave = (
            f["operacion"],
            f["escala"],
            int(f["vus"]),
            int(f["tratamiento_original"][1:]),
            f["metrica"],
        )

        assert clave not in resultado

        resultado[clave] = {
            "original": numero(
                f["mejora_original_pct"]
            ),
            "complementaria": numero(
                f["mejora_complementaria_pct"]
            ),
            "coincide": booleano(
                f["direccion_coincidente"]
            ),
        }

    return resultado


def relevancia_puntual(efecto, umbral):

    if efecto >= umbral:
        return "FAVORABLE"

    if efecto <= -umbral:
        return "DESFAVORABLE"

    return "CAMBIO_REDUCIDO"


def relevancia_intervalo(inferior, superior, umbral):

    if inferior >= umbral:
        return "FAVORABLE"

    if superior <= -umbral:
        return "DESFAVORABLE"

    if inferior > -umbral and superior < umbral:
        return "CAMBIO_REDUCIDO"

    return "INDETERMINADO"


def consistencia_p95(
    consistencia, o, e, v, indice, umbral
):

    clave = (o, e, v, indice, "P95")

    if clave not in consistencia:
        return "SIN_ESCENARIO_COMUN"

    c = consistencia[clave]

    a = relevancia_puntual(
        c["original"], umbral
    )

    b = relevancia_puntual(
        c["complementaria"], umbral
    )

    if a == "FAVORABLE" and b == "FAVORABLE":
        return "BENEFICIO_EN_AMBAS"

    if a == "DESFAVORABLE" and b == "DESFAVORABLE":
        return "DETERIORO_EN_AMBAS"

    if a == "CAMBIO_REDUCIDO" and b == "CAMBIO_REDUCIDO":
        return "CAMBIO_REDUCIDO_EN_AMBAS"

    if {a, b} == {"FAVORABLE", "DESFAVORABLE"}:
        return "CONFLICTO_PRACTICO"

    if c["coincide"]:
        return "DIRECCION_COINCIDENTE"

    return "DIRECCION_DIFERENTE"


def evaluar_recursos(efectos, umbral):

    deterioros = [
        m for m in ["Throughput", "CPU", "RSS"]
        if efectos[m] <= -umbral
    ]

    return deterioros


def decidir(
    efecto,
    umbral,
    no_dominado,
    intervalo,
    consistencia,
    deterioros,
):

    if not no_dominado:
        return "NO_PRIORIZAR_DOMINADO"

    if efecto <= -umbral:
        return "NO_PRIORIZAR_LATENCIA"

    if efecto < umbral:
        return "ALTERNATIVA_SIN_BENEFICIO_P95_RELEVANTE"

    if intervalo == "DESFAVORABLE":
        return "REVISAR_INCONSISTENCIA"

    if consistencia == "CONFLICTO_PRACTICO":
        return "VALIDAR_CONFLICTO_ENTRE_CAMPANAS"

    if deterioros:
        return "CANDIDATO_CON_COMPROMISOS"

    if (
        intervalo == "FAVORABLE"
        and consistencia == "BENEFICIO_EN_AMBAS"
    ):
        return "CANDIDATO_CON_RESPALDO_CONVERGENTE"

    if intervalo == "FAVORABLE":
        return "CANDIDATO_CON_RESPALDO_NOMINAL"

    if consistencia == "BENEFICIO_EN_AMBAS":
        return "CANDIDATO_CON_CONSISTENCIA_DESCRIPTIVA"

    return "CANDIDATO_REQUIERE_VALIDACION"


def construir_matriz(
    pareto, efectos, bootstrap, consistencia
):

    filas = []

    for campana, config in CONFIG.items():

        prefijo = config["prefijo"]

        for o, e, v, indice, umbral in product(
            ["O1", "O2"],
            config["escalas"],
            config["vus"],
            [1, 2, 3],
            UMBRALES,
        ):

            t = f"{prefijo}{indice}"

            clave = (campana, o, e, v, t)

            p = pareto[clave + (0.0,)]

            mejoras = {
                m: efectos[clave + (m,)]
                for m in METRICAS
            }

            puntual = relevancia_puntual(
                mejoras["P95"], umbral
            )

            inferior = None
            superior = None

            intervalo = "NO_EVALUADO"

            if campana == "Original":

                inferior, superior = bootstrap[
                    (o, e, v, t)
                ]

                intervalo = relevancia_intervalo(
                    inferior, superior, umbral
                )

            consist = consistencia_p95(
                consistencia,
                o, e, v, indice, umbral,
            )

            deterioros = evaluar_recursos(
                mejoras, umbral
            )

            decision = decidir(
                mejoras["P95"],
                umbral,
                p["no_dominado"],
                intervalo,
                consist,
                deterioros,
            )

            filas.append({
                "campana": campana,
                "operacion": o,
                "escala": e,
                "vus": v,
                "tratamiento": t,
                "estrategia": ESTRATEGIAS[indice],
                "umbral_pct": umbral,
                "p95_ms": p["P95"],
                "throughput_req_s": p["Throughput"],
                "cpu_promedio_pct": p["CPU"],
                "rss_mb": p["RSS"],
                "mejora_p95_pct": mejoras["P95"],
                "mejora_throughput_pct": mejoras["Throughput"],
                "mejora_cpu_pct": mejoras["CPU"],
                "mejora_rss_pct": mejoras["RSS"],
                "relevancia_puntual_p95": puntual,
                "ic95_nominal_inferior_pct": inferior,
                "ic95_nominal_superior_pct": superior,
                "relevancia_intervalo_p95": intervalo,
                "consistencia_p95": consist,
                "pareto_estricto": p["no_dominado"],
                "pareto_umbral_1": pareto[
                    clave + (1.0,)
                ]["no_dominado"],
                "pareto_umbral_5": pareto[
                    clave + (5.0,)
                ]["no_dominado"],
                "deterioros_secundarios": "|".join(
                    deterioros
                ),
                "decision": decision,
                "validacion_local_requerida": True,
            })

    assert len(filas) == 234

    return filas


def construir_escenarios(matriz, pareto):

    filas = []

    for campana, config in CONFIG.items():

        prefijo = config["prefijo"]

        for o, e, v, umbral in product(
            ["O1", "O2"],
            config["escalas"],
            config["vus"],
            UMBRALES,
        ):

            g = [
                f for f in matriz
                if f["campana"] == campana
                and f["operacion"] == o
                and f["escala"] == e
                and f["vus"] == v
                and f["umbral_pct"] == umbral
            ]

            assert len(g) == 3

            referencia = f"{prefijo}0"

            frontera = pareto[
                (
                    campana, o, e, v,
                    referencia, 0.0
                )
            ]["frontera"]

            candidatos = [
                f["tratamiento"]
                for f in g
                if f["decision"].startswith(
                    "CANDIDATO"
                )
            ]

            conflictos = [
                f["tratamiento"]
                for f in g
                if f["decision"].startswith(
                    "VALIDAR_CONFLICTO"
                )
            ]

            compromisos = [
                f["tratamiento"]
                for f in g
                if f["decision"] == (
                    "CANDIDATO_CON_COMPROMISOS"
                )
            ]

            if candidatos:
                recomendacion = (
                    "EVALUAR_CANDIDATOS_SEGUN_PRIORIDADES"
                )

            elif conflictos:
                recomendacion = (
                    "RESOLVER_CONFLICTO_ANTES_DE_SELECCIONAR"
                )

            elif referencia in frontera.split("|"):
                recomendacion = (
                    "CONSERVAR_REFERENCIA_COMO_OPCION"
                )

            else:
                recomendacion = (
                    "REVISAR_OBJETIVOS_SECUNDARIOS"
                )

            filas.append({
                "campana": campana,
                "operacion": o,
                "escala": e,
                "vus": v,
                "umbral_pct": umbral,
                "referencia": referencia,
                "frontera_pareto": frontera,
                "referencia_no_dominada": (
                    referencia in frontera.split("|")
                ),
                "candidatos": "|".join(candidatos),
                "numero_candidatos": len(candidatos),
                "candidatos_con_compromisos": "|".join(
                    compromisos
                ),
                "conflictos": "|".join(conflictos),
                "recomendacion": recomendacion,
                "validacion_local_requerida": True,
            })

    assert len(filas) == 78

    return filas


def construir_prioridades(pareto):

    filas = []

    for campana, config in CONFIG.items():

        prefijo = config["prefijo"]

        for o, e, v, metrica in product(
            ["O1", "O2"],
            config["escalas"],
            config["vus"],
            METRICAS,
        ):

            candidatos = {}

            for i in range(4):

                t = f"{prefijo}{i}"

                p = pareto[
                    (campana, o, e, v, t, 0.0)
                ]

                if p["no_dominado"]:
                    candidatos[t] = p[metrica]

            assert candidatos

            if metrica == "Throughput":
                mejor = max(candidatos.values())
            else:
                mejor = min(candidatos.values())

            seleccionados = [
                t for t, valor in candidatos.items()
                if valor == mejor
            ]

            filas.append({
                "campana": campana,
                "operacion": o,
                "escala": e,
                "vus": v,
                "prioridad": metrica,
                "sentido": (
                    "MAXIMIZAR"
                    if metrica == "Throughput"
                    else "MINIMIZAR"
                ),
                "tratamientos_preferidos": "|".join(
                    seleccionados
                ),
                "valor_observado": mejor,
                "numero_opciones_pareto": len(
                    candidatos
                ),
                "caracter": (
                    "PREFERENCIA_DESCRIPTIVA_UNIOBJETIVO"
                ),
            })

    assert len(filas) == 104

    return filas


def resumir_matriz(matriz):

    filas = []

    for campana, o, umbral in product(
        CONFIG,
        ["O1", "O2"],
        UMBRALES,
    ):

        g = [
            f for f in matriz
            if f["campana"] == campana
            and f["operacion"] == o
            and f["umbral_pct"] == umbral
        ]

        filas.append({
            "campana": campana,
            "operacion": o,
            "umbral_pct": umbral,
            "alternativas_evaluadas": len(g),
            "beneficio_p95_relevante": sum(
                f["relevancia_puntual_p95"] == "FAVORABLE"
                for f in g
            ),
            "deterioro_p95_relevante": sum(
                f["relevancia_puntual_p95"] == "DESFAVORABLE"
                for f in g
            ),
            "cambio_reducido_p95": sum(
                f["relevancia_puntual_p95"] == "CAMBIO_REDUCIDO"
                for f in g
            ),
            "no_dominados": sum(
                f["pareto_estricto"] for f in g
            ),
            "candidatos": sum(
                f["decision"].startswith("CANDIDATO")
                for f in g
            ),
            "respaldo_convergente": sum(
                f["decision"] == (
                    "CANDIDATO_CON_RESPALDO_CONVERGENTE"
                )
                for f in g
            ),
            "candidatos_con_compromisos": sum(
                f["decision"] == (
                    "CANDIDATO_CON_COMPROMISOS"
                )
                for f in g
            ),
            "conflictos_practicos": sum(
                f["consistencia_p95"] == "CONFLICTO_PRACTICO"
                for f in g
            ),
        })

    assert len(filas) == 12

    return filas


def sensibilidad_umbrales(matriz):

    grupos = {}

    for f in matriz:

        clave = (
            f["campana"],
            f["operacion"],
            f["escala"],
            f["vus"],
            f["tratamiento"],
        )

        grupos.setdefault(clave, {})[
            f["umbral_pct"]
        ] = f

    filas = []

    for clave, g in sorted(grupos.items()):

        assert set(g) == set(UMBRALES)

        decisiones = [
            g[u]["decision"] for u in UMBRALES
        ]

        campana, o, e, v, t = clave

        filas.append({
            "campana": campana,
            "operacion": o,
            "escala": e,
            "vus": v,
            "tratamiento": t,
            "decision_5_pct": decisiones[0],
            "decision_10_pct": decisiones[1],
            "decision_20_pct": decisiones[2],
            "decision_estable": (
                len(set(decisiones)) == 1
            ),
            "candidato_5_pct": decisiones[0].startswith(
                "CANDIDATO"
            ),
            "candidato_10_pct": decisiones[1].startswith(
                "CANDIDATO"
            ),
            "candidato_20_pct": decisiones[2].startswith(
                "CANDIDATO"
            ),
        })

    assert len(filas) == 78

    return filas


def casos_aplicados(matriz):

    filas = [
        f for f in matriz
        if f["escala"] == "S3"
        and f["vus"] == 25
        and f["umbral_pct"] == 10.0
    ]

    assert len(filas) == 12

    return filas


def pruebas_reglas():

    assert relevancia_puntual(10, 10) == "FAVORABLE"

    assert relevancia_puntual(-10, 10) == "DESFAVORABLE"

    assert relevancia_puntual(0, 10) == "CAMBIO_REDUCIDO"

    assert relevancia_intervalo(
        11, 25, 10
    ) == "FAVORABLE"

    assert relevancia_intervalo(
        -25, -11, 10
    ) == "DESFAVORABLE"

    assert relevancia_intervalo(
        -3, 4, 10
    ) == "CAMBIO_REDUCIDO"

    assert relevancia_intervalo(
        -2, 15, 10
    ) == "INDETERMINADO"

    assert decidir(
        25, 10, False,
        "FAVORABLE",
        "BENEFICIO_EN_AMBAS",
        [],
    ) == "NO_PRIORIZAR_DOMINADO"

    assert decidir(
        25, 10, True,
        "FAVORABLE",
        "BENEFICIO_EN_AMBAS",
        [],
    ) == "CANDIDATO_CON_RESPALDO_CONVERGENTE"

    assert decidir(
        25, 10, True,
        "FAVORABLE",
        "BENEFICIO_EN_AMBAS",
        ["RSS"],
    ) == "CANDIDATO_CON_COMPROMISOS"

    assert decidir(
        25, 10, True,
        "INDETERMINADO",
        "CONFLICTO_PRACTICO",
        [],
    ) == "VALIDAR_CONFLICTO_ENTRE_CAMPANAS"

    assert decidir(
        -15, 10, True,
        "DESFAVORABLE",
        "DETERIORO_EN_AMBAS",
        [],
    ) == "NO_PRIORIZAR_LATENCIA"

    return 12


def main():

    print("=" * 70)
    print("FRAMEWORK DE DECISION JPA")
    print("=" * 70)

    pruebas = pruebas_reglas()

    print("Pruebas de reglas:", pruebas, "OK")

    auditoria = []

    for carpeta in [
        DIR_CONVERGENCIA, DIR_PARETO
    ]:

        registros = auditar_directorio(carpeta)

        auditoria.extend(registros)

        print(
            "Integridad:",
            carpeta.parent.name,
            "| archivos:", len(registros),
            "| OK",
        )

    pareto = cargar_pareto()

    efectos = cargar_efectos()

    bootstrap = cargar_bootstrap()

    consistencia = cargar_consistencia()

    print("Registros Pareto:", len(pareto))
    print("Efectos relativos:", len(efectos))
    print("Intervalos P95:", len(bootstrap))
    print("Comparaciones:", len(consistencia))

    matriz = construir_matriz(
        pareto,
        efectos,
        bootstrap,
        consistencia,
    )

    escenarios = construir_escenarios(
        matriz, pareto
    )

    prioridades = construir_prioridades(
        pareto
    )

    resumen = resumir_matriz(matriz)

    sensibilidad = sensibilidad_umbrales(
        matriz
    )

    casos = casos_aplicados(matriz)

    SALIDA.mkdir(
        parents=True, exist_ok=False
    )

    tablas = {
        "auditoria_fuentes.csv": auditoria,
        "matriz_decision.csv": matriz,
        "recomendaciones_escenarios.csv": escenarios,
        "prioridades_operativas.csv": prioridades,
        "resumen_decisiones.csv": resumen,
        "sensibilidad_umbrales.csv": sensibilidad,
        "casos_aplicados_s3_vu25.csv": casos,
    }

    for nombre, filas in tablas.items():

        guardar_csv(nombre, filas)

    reglas = {
        "nombre": (
            "Context-aware JPA optimization "
            "decision framework"
        ),
        "naturaleza": (
            "Retrospective empirical decision framework"
        ),
        "reglas": [
            {
                "id": "R1",
                "criterio": (
                    "Definir operacion, escala "
                    "y concurrencia."
                ),
            },
            {
                "id": "R2",
                "criterio": (
                    "Evaluar P95, throughput, "
                    "CPU promedio y RSS."
                ),
            },
            {
                "id": "R3",
                "criterio": (
                    "Clasificar el efecto P95 mediante "
                    "umbrales retrospectivos de "
                    "5, 10 y 20 por ciento."
                ),
            },
            {
                "id": "R4",
                "criterio": (
                    "Identificar opciones no dominadas "
                    "mediante Pareto estricto."
                ),
            },
            {
                "id": "R5",
                "criterio": (
                    "Evaluar intervalos bootstrap "
                    "nominales disponibles de la "
                    "campana original."
                ),
            },
            {
                "id": "R6",
                "criterio": (
                    "Examinar consistencia descriptiva "
                    "entre escenarios correspondientes."
                ),
            },
            {
                "id": "R7",
                "criterio": (
                    "Emitir candidatos condicionados "
                    "a prioridades y compromisos."
                ),
            },
            {
                "id": "R8",
                "criterio": (
                    "Exigir validacion local "
                    "antes del despliegue."
                ),
            },
        ],
        "umbrales_pct": UMBRALES,
        "ponderaciones_arbitrarias": False,
        "seleccion_universal": False,
        "validacion_externa": False,
        "validacion_predictiva": False,
        "validacion_logica_reglas": pruebas,
        "limitaciones": [
            "Framework derivado retrospectivamente.",
            "Evaluacion interna con los mismos datos "
            "utilizados para formular las reglas.",
            "Los 26 escenarios no son observaciones "
            "independientes para validar el framework.",
            "Los umbrales no constituyen SLA universales.",
            "Los intervalos originales son nominales "
            "y exploratorios.",
            "La incertidumbre complementaria no se "
            "incorpora en esta implementacion.",
            "La consistencia entre campanas no implica "
            "equivalencia experimental.",
            "Pareto utiliza medias observadas.",
            "CPU promedio no equivale a CPU por solicitud.",
            "RSS no equivale a heap.",
            "La regla de candidatura prioriza P95.",
            "Las prioridades alternativas se presentan "
            "por separado, sin puntuacion agregada.",
            "La no seleccion no implica inutilidad "
            "de una estrategia para otros objetivos.",
            "No se extrapola a contextos no evaluados.",
            "No se realizan nuevos experimentos.",
        ],
    }

    guardar_json(
        "reglas_framework.json",
        reglas,
    )

    resumen_json = {
        "fecha_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "script_sha256": sha256(Path(__file__)),
        "ejecuciones_fuente": 880,
        "escenarios_originales": 18,
        "escenarios_complementarios": 8,
        "escenarios_totales": 26,
        "alternativas_sin_referencia": 78,
        "umbrales_pct": UMBRALES,
        "reglas_verificadas": pruebas,
        "fuentes_verificadas": len(auditoria),
        "registros_por_tabla": {
            nombre: len(filas)
            for nombre, filas in tablas.items()
        },
        "resumen_decisiones": resumen,
        "decisiones_estables_umbrales": sum(
            f["decision_estable"]
            for f in sensibilidad
        ),
        "validacion_externa": False,
        "nuevos_experimentos": 0,
    }

    guardar_json(
        "resumen_framework.json",
        resumen_json,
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
    print("RESUMEN DE DECISIONES")
    print("=" * 70)

    for f in resumen:

        print(
            f["campana"],
            f["operacion"],
            "| umbral:", f["umbral_pct"],
            "| alternativas:", f["alternativas_evaluadas"],
            "| beneficio P95:", f["beneficio_p95_relevante"],
            "| candidatos:", f["candidatos"],
            "| convergentes:", f["respaldo_convergente"],
            "| compromisos:", f["candidatos_con_compromisos"],
        )

    print()
    print("=" * 70)
    print("CASOS APLICADOS S3 - 25 VUs - UMBRAL 10%")
    print("=" * 70)

    for f in casos:

        print(
            f["campana"],
            f["operacion"],
            f["tratamiento"],
            "| mejora P95:",
            round(f["mejora_p95_pct"], 6),
            "| Pareto:", f["pareto_estricto"],
            "| decision:", f["decision"],
        )

    print()
    print("=" * 70)
    print("SENSIBILIDAD A UMBRALES")
    print("=" * 70)

    for campana in CONFIG:

        g = [
            f for f in sensibilidad
            if f["campana"] == campana
        ]

        print(
            campana,
            "| decisiones estables:",
            f'{sum(f["decision_estable"] for f in g)}/{len(g)}',
        )

    print()
    print("=" * 70)
    print("FRAMEWORK GENERADO CORRECTAMENTE")
    print("=" * 70)

    print("Escenarios operativos: 26")
    print("Alternativas evaluadas: 78")
    print("Evaluaciones con umbrales: 234")
    print("Recomendaciones por escenario: 78")
    print("Prioridades operativas: 104")
    print("Nuevos experimentos: 0")
    print("Validacion externa: NO")

    for nombre, filas in tablas.items():

        print(nombre, ":", len(filas))

    print("Archivos generados:", len(inventario) + 1)
    print("Evidencias:", SALIDA)


if __name__ == "__main__":
    main()
