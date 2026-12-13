
import csv
import json
import math
import hashlib
import random
import statistics
from pathlib import Path
from datetime import datetime, timezone
from itertools import product

ROOT = Path.home() / "VentasMeta-JPA-Experiment"

DATASET = (
    ROOT
    / "auditoria_cientifica_20261127_131356"
    / "dataset_maestro.csv"
)

SALIDA = (
    ROOT
    / "analisis_convergencia_estadistica"
    / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
)

SHA_ESPERADO = (
    "094b63797dcc50aca34d9a468f4f1aa0c"
    "86de3b8ec6792d1db167188f859056e"
)

SEMILLA = 20261201

METRICAS = {
    "P95": "latencia_p95_ms",
    "Throughput": "throughput_req_s",
    "CPU": "cpu_promedio_percent",
    "RSS": "ram_promedio_mb",
}

TRATAMIENTOS = ["T0", "T1", "T2", "T3"]
OPERACIONES = ["O1", "O2"]
ESCALAS = ["S1", "S2", "S3"]
VUS = [1, 10, 25]

UMBRALES = [5, 10, 20]
REMUESTREOS = [2000, 10000, 20000]


def sha256(path):
    h = hashlib.sha256()

    with path.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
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

        writer = csv.DictWriter(f, fieldnames=campos)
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


def percentil(valores, p):
    x = sorted(valores)

    if not x:
        raise ValueError("Lista vacia")

    posicion = (len(x) - 1) * p

    inferior = math.floor(posicion)
    superior = math.ceil(posicion)

    if inferior == superior:
        return x[inferior]

    peso = posicion - inferior

    return (
        x[inferior] * (1 - peso)
        + x[superior] * peso
    )


def diferencia_pct(referencia, valor):
    if referencia == 0:
        raise ValueError("Referencia igual a cero")

    return 100 * (valor - referencia) / referencia


def mejora_pct(base, tratamiento, metrica):
    if base <= 0:
        raise ValueError("Referencia no positiva")

    if metrica == "Throughput":
        return 100 * (tratamiento - base) / base

    return 100 * (base - tratamiento) / base


def signo(x):
    return (x > 0) - (x < 0)


def clasificar(x, umbral):
    if x >= umbral:
        return "FAVORABLE"

    if x <= -umbral:
        return "DESFAVORABLE"

    return "CAMBIO_REDUCIDO"


def clasificar_intervalo(inferior, superior, umbral):
    if inferior >= umbral:
        return "INTERVALO_FAVORABLE"

    if superior <= -umbral:
        return "INTERVALO_DESFAVORABLE"

    if inferior > -umbral and superior < umbral:
        return "INTERVALO_CAMBIO_REDUCIDO"

    return "INTERVALO_INDETERMINADO"


def cv(valores):
    m = statistics.mean(valores)

    if m == 0:
        return None

    return 100 * statistics.stdev(valores) / abs(m)


def clave_condicion(t, o, e, v):
    return (t, o, e, v)


def nombre_condicion(clave):
    t, o, e, v = clave
    return f"{t}_{o}_{e}_VU{v}"


def cargar_dataset():

    hash_dataset = sha256(DATASET)

    if hash_dataset != SHA_ESPERADO:
        raise RuntimeError(
            "SHA-256 del dataset maestro incorrecto"
        )

    datos = leer_csv(DATASET)

    assert len(datos) == 720
    assert len({f["prueba"] for f in datos}) == 720

    grupos = {}

    for fila in datos:

        assert fila["estado"] == "COMPLETADA"
        assert int(fila["codigo_salida"]) == 0
        assert int(fila["errores"]) == 0

        assert (
            int(fila["solicitudes"])
            == int(fila["exitosas"])
        )

        clave = clave_condicion(
            fila["variante"],
            fila["operacion"],
            fila["dataset"],
            int(fila["vus"]),
        )

        esperado = (
            nombre_condicion(clave)
            + f'_R{int(fila["repeticion"]):02d}'
        )

        assert fila["prueba"] == esperado

        for campo in METRICAS.values():

            valor = float(fila[campo])

            assert math.isfinite(valor)
            assert valor > 0

        grupos.setdefault(clave, []).append(fila)

    assert len(grupos) == 72

    for clave in product(
        TRATAMIENTOS, OPERACIONES, ESCALAS, VUS
    ):

        g = grupos[clave]

        g.sort(key=lambda f: int(f["repeticion"]))

        assert len(g) == 10

        assert [
            int(f["repeticion"]) for f in g
        ] == list(range(1, 11))

    return datos, grupos, hash_dataset


def valores_grupo(grupos, clave, metrica):

    campo = METRICAS[metrica]

    return [
        float(f[campo])
        for f in grupos[clave]
    ]


def analizar_convergencia(grupos):

    progresiva = []
    estabilidad = []
    exclusiones = []

    for clave, filas in sorted(grupos.items()):

        t, o, e, v = clave

        for metrica in METRICAS:

            x = valores_grupo(
                grupos, clave, metrica
            )

            media_final = statistics.mean(x)
            mediana_final = statistics.median(x)

            desviacion = statistics.stdev(x)

            errores_prefijos = {}

            for n in range(2, 11):

                parcial = x[:n]

                m = statistics.mean(parcial)

                error = diferencia_pct(
                    media_final, m
                )

                errores_prefijos[n] = abs(error)

                progresiva.append({
                    "condicion": nombre_condicion(clave),
                    "tratamiento": t,
                    "operacion": o,
                    "escala": e,
                    "vus": v,
                    "metrica": metrica,
                    "n": n,
                    "media_parcial": m,
                    "mediana_parcial": statistics.median(
                        parcial
                    ),
                    "cv_parcial_pct": cv(parcial),
                    "media_10": media_final,
                    "desviacion_relativa_pct": error,
                    "desviacion_absoluta_pct": abs(error),
                    "dentro_5_pct": abs(error) <= 5,
                    "dentro_10_pct": abs(error) <= 10,
                    "dentro_20_pct": abs(error) <= 20,
                })

            errores_loo = []

            for i in range(10):

                reducido = x[:i] + x[i + 1:]

                m = statistics.mean(reducido)

                error = diferencia_pct(
                    media_final, m
                )

                errores_loo.append(abs(error))

                exclusiones.append({
                    "condicion": nombre_condicion(clave),
                    "metrica": metrica,
                    "prueba_excluida": filas[i]["prueba"],
                    "repeticion_excluida": i + 1,
                    "valor_excluido": x[i],
                    "media_original": media_final,
                    "media_sin_repeticion": m,
                    "cambio_pct": error,
                    "cambio_absoluto_pct": abs(error),
                })

            estabilidad.append({
                "condicion": nombre_condicion(clave),
                "tratamiento": t,
                "operacion": o,
                "escala": e,
                "vus": v,
                "metrica": metrica,
                "n": len(x),
                "media": media_final,
                "mediana": mediana_final,
                "desviacion_estandar": desviacion,
                "cv_pct": cv(x),
                "minimo": min(x),
                "maximo": max(x),
                "desviacion_n3_pct": errores_prefijos[3],
                "desviacion_n5_pct": errores_prefijos[5],
                "desviacion_n7_pct": errores_prefijos[7],
                "desviacion_n9_pct": errores_prefijos[9],
                "max_cambio_loo_pct": max(errores_loo),
                "mediana_cambio_loo_pct": statistics.median(
                    errores_loo
                ),
            })

    assert len(progresiva) == 2592
    assert len(estabilidad) == 288
    assert len(exclusiones) == 2880

    return progresiva, estabilidad, exclusiones


def analizar_convergencia_contrastes(grupos):

    filas = []

    for metrica in METRICAS:

        for o, e, v in product(
            OPERACIONES, ESCALAS, VUS
        ):

            base = valores_grupo(
                grupos,
                ("T0", o, e, v),
                metrica,
            )

            for t in ["T1", "T2", "T3"]:

                tratamiento = valores_grupo(
                    grupos,
                    (t, o, e, v),
                    metrica,
                )

                efecto_final = mejora_pct(
                    statistics.mean(base),
                    statistics.mean(tratamiento),
                    metrica,
                )

                for n in range(2, 11):

                    efecto = mejora_pct(
                        statistics.mean(base[:n]),
                        statistics.mean(tratamiento[:n]),
                        metrica,
                    )

                    filas.append({
                        "metrica": metrica,
                        "operacion": o,
                        "escala": e,
                        "vus": v,
                        "tratamiento": t,
                        "n_por_grupo": n,
                        "mejora_parcial_pct": efecto,
                        "mejora_10_pct": efecto_final,
                        "diferencia_pp": efecto - efecto_final,
                        "diferencia_absoluta_pp": abs(
                            efecto - efecto_final
                        ),
                        "direccion_conservada": (
                            signo(efecto) == signo(efecto_final)
                        ),
                    })

    assert len(filas) == 1944

    return filas


def bootstrap_contraste(
    base, tratamiento, metrica, semilla
):

    rng = random.Random(semilla)

    n0 = len(base)
    nt = len(tratamiento)

    efectos = []
    resultados = []

    for i in range(1, max(REMUESTREOS) + 1):

        mb = sum(
            rng.choices(base, k=n0)
        ) / n0

        mt = sum(
            rng.choices(tratamiento, k=nt)
        ) / nt

        efectos.append(
            mejora_pct(mb, mt, metrica)
        )

        if i in REMUESTREOS:

            inferior = percentil(efectos, 0.025)
            superior = percentil(efectos, 0.975)

            resultados.append({
                "remuestreos": i,
                "semilla": semilla,
                "ic95_inferior_pct": inferior,
                "ic95_superior_pct": superior,
                "amplitud_ic95_pp": superior - inferior,
                "incluye_cero": inferior <= 0 <= superior,
                "media_bootstrap_pct": statistics.mean(
                    efectos
                ),
                "mediana_bootstrap_pct": statistics.median(
                    efectos
                ),
            })

    return resultados


def analizar_bootstrap(grupos):

    intervalos = []
    sensibilidad = []
    clasificaciones = []

    contador = 0

    for metrica in METRICAS:

        for o, e, v in product(
            OPERACIONES, ESCALAS, VUS
        ):

            base = valores_grupo(
                grupos,
                ("T0", o, e, v),
                metrica,
            )

            for t in ["T1", "T2", "T3"]:

                tratamiento = valores_grupo(
                    grupos,
                    (t, o, e, v),
                    metrica,
                )

                contador += 1

                semilla = SEMILLA + contador

                efecto = mejora_pct(
                    statistics.mean(base),
                    statistics.mean(tratamiento),
                    metrica,
                )

                identificador = {
                    "metrica": metrica,
                    "operacion": o,
                    "escala": e,
                    "vus": v,
                    "tratamiento": t,
                    "n_base": len(base),
                    "n_tratamiento": len(tratamiento),
                    "mejora_observada_pct": efecto,
                }

                resultados = bootstrap_contraste(
                    base,
                    tratamiento,
                    metrica,
                    semilla,
                )

                referencia = resultados[-1]

                for resultado in resultados:

                    intervalos.append({
                        **identificador,
                        **resultado,
                        "metodo": "BOOTSTRAP_PERCENTIL_IID",
                        "caracter": "EXPLORATORIO_NOMINAL",
                    })

                    if resultado["remuestreos"] < 20000:

                        diferencia_inferior = (
                            resultado["ic95_inferior_pct"]
                            - referencia["ic95_inferior_pct"]
                        )

                        diferencia_superior = (
                            resultado["ic95_superior_pct"]
                            - referencia["ic95_superior_pct"]
                        )

                        sensibilidad.append({
                            **identificador,
                            "remuestreos": resultado[
                                "remuestreos"
                            ],
                            "referencia_remuestreos": 20000,
                            "diferencia_limite_inferior_pp": (
                                diferencia_inferior
                            ),
                            "diferencia_limite_superior_pp": (
                                diferencia_superior
                            ),
                            "max_diferencia_limites_pp": max(
                                abs(diferencia_inferior),
                                abs(diferencia_superior),
                            ),
                            "cambio_inclusion_cero": (
                                resultado["incluye_cero"]
                                != referencia["incluye_cero"]
                            ),
                        })

                for umbral in UMBRALES:

                    inferior = referencia[
                        "ic95_inferior_pct"
                    ]

                    superior = referencia[
                        "ic95_superior_pct"
                    ]

                    clasificaciones.append({
                        **identificador,
                        "umbral_pct": umbral,
                        "clasificacion_puntual": clasificar(
                            efecto, umbral
                        ),
                        "ic95_inferior_pct": inferior,
                        "ic95_superior_pct": superior,
                        "clasificacion_intervalo": (
                            clasificar_intervalo(
                                inferior,
                                superior,
                                umbral,
                            )
                        ),
                        "caracter_umbral": (
                            "RETROSPECTIVO_NO_VALIDADO"
                        ),
                    })

                if contador % 18 == 0:

                    print(
                        "Bootstrap:",
                        contador,
                        "/ 216 contrastes",
                        flush=True,
                    )

    assert contador == 216
    assert len(intervalos) == 648
    assert len(sensibilidad) == 432
    assert len(clasificaciones) == 648

    return intervalos, sensibilidad, clasificaciones


def resumir_convergencia(progresiva):

    resumen = []

    for metrica in METRICAS:

        for n in range(2, 11):

            g = [
                f for f in progresiva
                if f["metrica"] == metrica
                and f["n"] == n
            ]

            assert len(g) == 72

            errores = [
                f["desviacion_absoluta_pct"]
                for f in g
            ]

            resumen.append({
                "metrica": metrica,
                "n": n,
                "condiciones": len(g),
                "mediana_desviacion_pct": (
                    statistics.median(errores)
                ),
                "media_desviacion_pct": (
                    statistics.mean(errores)
                ),
                "p90_desviacion_pct": percentil(
                    errores, 0.90
                ),
                "max_desviacion_pct": max(errores),
                "condiciones_dentro_5_pct": sum(
                    x <= 5 for x in errores
                ),
                "condiciones_dentro_10_pct": sum(
                    x <= 10 for x in errores
                ),
                "condiciones_dentro_20_pct": sum(
                    x <= 20 for x in errores
                ),
            })

    return resumen


def resumir_contrastes(contrastes):

    resumen = []

    for metrica in METRICAS:

        for n in range(2, 11):

            g = [
                f for f in contrastes
                if f["metrica"] == metrica
                and f["n_por_grupo"] == n
            ]

            assert len(g) == 54

            diferencias = [
                f["diferencia_absoluta_pp"]
                for f in g
            ]

            resumen.append({
                "metrica": metrica,
                "n_por_grupo": n,
                "contrastes": len(g),
                "direccion_conservada": sum(
                    f["direccion_conservada"]
                    for f in g
                ),
                "mediana_diferencia_pp": (
                    statistics.median(diferencias)
                ),
                "max_diferencia_pp": max(diferencias),
                "contrastes_dentro_5_pp": sum(
                    x <= 5 for x in diferencias
                ),
                "contrastes_dentro_10_pp": sum(
                    x <= 10 for x in diferencias
                ),
            })

    return resumen


def resumir_estabilidad(estabilidad):

    resumen = []

    for metrica in METRICAS:

        g = [
            f for f in estabilidad
            if f["metrica"] == metrica
        ]

        cvs = [f["cv_pct"] for f in g]

        loo = [
            f["max_cambio_loo_pct"]
            for f in g
        ]

        resumen.append({
            "metrica": metrica,
            "condiciones": len(g),
            "cv_medio_pct": statistics.mean(cvs),
            "cv_mediano_pct": statistics.median(cvs),
            "cv_maximo_pct": max(cvs),
            "condiciones_cv_mayor_5_pct": sum(
                x > 5 for x in cvs
            ),
            "condiciones_cv_mayor_10_pct": sum(
                x > 10 for x in cvs
            ),
            "condiciones_cv_mayor_20_pct": sum(
                x > 20 for x in cvs
            ),
            "mediana_max_cambio_loo_pct": (
                statistics.median(loo)
            ),
            "max_cambio_loo_pct": max(loo),
            "condiciones_loo_mayor_5_pct": sum(
                x > 5 for x in loo
            ),
        })

    return resumen


def resumir_bootstrap(intervalos, sensibilidad):

    resumen = []

    for metrica in METRICAS:

        for b in REMUESTREOS:

            g = [
                f for f in intervalos
                if f["metrica"] == metrica
                and f["remuestreos"] == b
            ]

            assert len(g) == 54

            fila = {
                "metrica": metrica,
                "remuestreos": b,
                "contrastes": len(g),
                "intervalos_incluyen_cero": sum(
                    f["incluye_cero"] for f in g
                ),
                "intervalos_excluyen_cero": sum(
                    not f["incluye_cero"] for f in g
                ),
                "mediana_amplitud_ic95_pp": (
                    statistics.median(
                        f["amplitud_ic95_pp"] for f in g
                    )
                ),
            }

            s = [
                f for f in sensibilidad
                if f["metrica"] == metrica
                and f["remuestreos"] == b
            ]

            if s:

                fila.update({
                    "cambios_inclusion_cero": sum(
                        f["cambio_inclusion_cero"]
                        for f in s
                    ),
                    "mediana_variacion_limites_pp": (
                        statistics.median(
                            f["max_diferencia_limites_pp"]
                            for f in s
                        )
                    ),
                    "max_variacion_limites_pp": max(
                        f["max_diferencia_limites_pp"]
                        for f in s
                    ),
                })

            resumen.append(fila)

    return resumen


def resumir_umbrales(clasificaciones):

    resumen = []

    for metrica, o, umbral in product(
        METRICAS, OPERACIONES, UMBRALES
    ):

        g = [
            f for f in clasificaciones
            if f["metrica"] == metrica
            and f["operacion"] == o
            and f["umbral_pct"] == umbral
        ]

        assert len(g) == 27

        fila = {
            "metrica": metrica,
            "operacion": o,
            "umbral_pct": umbral,
            "contrastes": len(g),
        }

        for clase in [
            "FAVORABLE",
            "DESFAVORABLE",
            "CAMBIO_REDUCIDO",
        ]:

            fila[clase.lower()] = sum(
                f["clasificacion_puntual"] == clase
                for f in g
            )

        for clase in [
            "INTERVALO_FAVORABLE",
            "INTERVALO_DESFAVORABLE",
            "INTERVALO_CAMBIO_REDUCIDO",
            "INTERVALO_INDETERMINADO",
        ]:

            fila[clase.lower()] = sum(
                f["clasificacion_intervalo"] == clase
                for f in g
            )

        resumen.append(fila)

    return resumen


def main():

    print("=" * 70)
    print("ANALISIS DE CONVERGENCIA ESTADISTICA")
    print("=" * 70)

    datos, grupos, hash_inicial = cargar_dataset()

    print("Dataset maestro: INTEGRO")
    print("Ejecuciones:", len(datos))
    print("Condiciones:", len(grupos))
    print("Repeticiones por condicion: 10")

    SALIDA.mkdir(parents=True, exist_ok=False)

    print()
    print("1. Convergencia progresiva...")

    progresiva, estabilidad, exclusiones = (
        analizar_convergencia(grupos)
    )

    print("Registros:", len(progresiva))
    print("Estabilidad:", len(estabilidad))
    print("Exclusiones individuales:", len(exclusiones))

    print()
    print("2. Convergencia de contrastes...")

    contrastes = analizar_convergencia_contrastes(
        grupos
    )

    print("Registros:", len(contrastes))

    print()
    print("3. Sensibilidad bootstrap...")

    intervalos, sensibilidad, clasificaciones = (
        analizar_bootstrap(grupos)
    )

    print()
    print("4. Consolidacion de resultados...")

    resumen_convergencia = resumir_convergencia(
        progresiva
    )

    resumen_contrastes = resumir_contrastes(
        contrastes
    )

    resumen_estabilidad = resumir_estabilidad(
        estabilidad
    )

    resumen_bootstrap = resumir_bootstrap(
        intervalos, sensibilidad
    )

    resumen_umbrales = resumir_umbrales(
        clasificaciones
    )

    tablas = {
        "convergencia_progresiva.csv": progresiva,
        "estabilidad_condiciones.csv": estabilidad,
        "sensibilidad_leave_one_out.csv": exclusiones,
        "convergencia_contrastes.csv": contrastes,
        "intervalos_bootstrap.csv": intervalos,
        "sensibilidad_bootstrap.csv": sensibilidad,
        "clasificacion_umbrales.csv": clasificaciones,
        "resumen_convergencia.csv": resumen_convergencia,
        "resumen_contrastes.csv": resumen_contrastes,
        "resumen_estabilidad.csv": resumen_estabilidad,
        "resumen_bootstrap.csv": resumen_bootstrap,
        "resumen_umbrales.csv": resumen_umbrales,
    }

    for nombre, filas in tablas.items():
        guardar_csv(nombre, filas)

    hash_final = sha256(DATASET)

    assert hash_final == hash_inicial

    resumen = {
        "fecha_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "tipo": "ANALISIS_RETROSPECTIVO_EXPLORATORIO",
        "dataset_sha256": hash_final,
        "script_sha256": sha256(Path(__file__)),
        "dataset_original_modificado": False,
        "ejecuciones": len(datos),
        "condiciones": len(grupos),
        "repeticiones_por_condicion": 10,
        "solicitudes": sum(
            int(f["solicitudes"]) for f in datos
        ),
        "errores": sum(
            int(f["errores"]) for f in datos
        ),
        "semilla_base": SEMILLA,
        "remuestreos_bootstrap": REMUESTREOS,
        "nivel_nominal_intervalos": 0.95,
        "unidad_remuestreo": "EJECUCION_INDIVIDUAL",
        "metodo_bootstrap": "PERCENTIL_IID_NO_PAREADO",
        "remuestreos_anidados": True,
        "umbrales_practicos_pct": UMBRALES,
        "registros_por_tabla": {
            nombre: len(filas)
            for nombre, filas in tablas.items()
        },
        "resumen_convergencia": resumen_convergencia,
        "resumen_contrastes": resumen_contrastes,
        "resumen_estabilidad": resumen_estabilidad,
        "resumen_bootstrap": resumen_bootstrap,
        "resumen_umbrales": resumen_umbrales,
        "limitaciones": [
            "La media de diez repeticiones es una "
            "referencia interna, no el valor poblacional.",
            "Los prefijos son acumulativos y comparten "
            "observaciones con la referencia final.",
            "La desviacion n=10 es cero por construccion.",
            "La convergencia descriptiva no demuestra "
            "suficiencia estadistica de diez repeticiones.",
            "El analisis leave-one-out no constituye "
            "una validacion externa.",
            "La exclusion individual es analitica y "
            "no elimina ejecuciones oficiales.",
            "El bootstrap IID supone independencia "
            "dentro de cada grupo.",
            "La campana original utilizo orden fijo "
            "y reutilizacion de JVM.",
            "La independencia estadistica no esta "
            "garantizada por el diseno experimental.",
            "Los intervalos son nominales y exploratorios.",
            "Los intervalos individuales no poseen "
            "cobertura simultanea ajustada.",
            "Aumentar los remuestreos reduce la "
            "variabilidad Monte Carlo, no los sesgos.",
            "Los remuestreos de 2000 y 10000 son "
            "prefijos del conjunto de 20000.",
            "La estabilidad bootstrap no demuestra "
            "cobertura inferencial correcta.",
            "Los umbrales 5, 10 y 20 por ciento "
            "son retrospectivos y no validados.",
            "La clasificacion por intervalos no "
            "constituye una prueba formal de equivalencia.",
            "Los resultados corresponden exclusivamente "
            "a la campana original de 720 ejecuciones.",
            "El P95 se analiza por ejecucion y no "
            "agrupando solicitudes individuales.",
        ],
    }

    guardar_json(
        "resumen_convergencia_estadistica.json",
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
    print("RESULTADOS DE CONVERGENCIA")
    print("=" * 70)

    for metrica in METRICAS:

        print()
        print("METRICA:", metrica)

        for n in [3, 5, 7, 9]:

            f = next(
                r for r in resumen_convergencia
                if r["metrica"] == metrica
                and r["n"] == n
            )

            c = next(
                r for r in resumen_contrastes
                if r["metrica"] == metrica
                and r["n_por_grupo"] == n
            )

            print(
                f"n={n}: "
                f"mediana desviacion="
                f"{f['mediana_desviacion_pct']:.6f}% | "
                f"dentro 5%="
                f"{f['condiciones_dentro_5_pct']}/72 | "
                f"direccion conservada="
                f"{c['direccion_conservada']}/54"
            )

        f = next(
            r for r in resumen_estabilidad
            if r["metrica"] == metrica
        )

        print(
            "CV mediano:",
            round(f["cv_mediano_pct"], 6),
        )

        print(
            "CV maximo:",
            round(f["cv_maximo_pct"], 6),
        )

        print(
            "Maximo cambio leave-one-out (%):",
            round(f["max_cambio_loo_pct"], 6),
        )

    print()
    print("=" * 70)
    print("SENSIBILIDAD BOOTSTRAP")
    print("=" * 70)

    for metrica in METRICAS:

        print()
        print("METRICA:", metrica)

        for b in REMUESTREOS:

            f = next(
                r for r in resumen_bootstrap
                if r["metrica"] == metrica
                and r["remuestreos"] == b
            )

            print(
                f"B={b}: "
                f"IC excluyen cero="
                f"{f['intervalos_excluyen_cero']}/54 | "
                f"amplitud mediana="
                f"{f['mediana_amplitud_ic95_pp']:.6f} pp"
            )

            if b < 20000:

                print(
                    "  Cambios inclusion cero:",
                    f["cambios_inclusion_cero"],
                )

                print(
                    "  Maxima variacion limites (pp):",
                    round(
                        f["max_variacion_limites_pp"],
                        6,
                    ),
                )

    print()
    print("=" * 70)
    print("UMBRALES PRACTICOS: P95")
    print("=" * 70)

    for f in resumen_umbrales:

        if f["metrica"] != "P95":
            continue

        print(
            f"{f['operacion']} | "
            f"umbral={f['umbral_pct']}% | "
            f"favorables={f['favorable']} | "
            f"desfavorables={f['desfavorable']} | "
            f"cambio reducido={f['cambio_reducido']} | "
            f"intervalos indeterminados="
            f"{f['intervalo_indeterminado']}"
        )

    print()
    print("=" * 70)
    print("ANALISIS FINALIZADO CORRECTAMENTE")
    print("=" * 70)

    print("Ejecuciones:", len(datos))
    print("Condiciones:", len(grupos))
    print("Convergencia progresiva:", len(progresiva))
    print("Estabilidad:", len(estabilidad))
    print("Leave-one-out:", len(exclusiones))
    print("Convergencia contrastes:", len(contrastes))
    print("Intervalos bootstrap:", len(intervalos))
    print("Sensibilidad bootstrap:", len(sensibilidad))
    print("Clasificaciones practicas:", len(clasificaciones))
    print("Remuestreos totales:", 216 * 20000)
    print("Dataset original intacto: SI")
    print("SHA-256:", hash_final)
    print("Archivos generados:", len(inventario) + 1)
    print("Evidencias:", SALIDA)


if __name__ == "__main__":
    main()
