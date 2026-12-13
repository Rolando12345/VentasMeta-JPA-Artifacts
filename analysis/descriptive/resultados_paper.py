from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-Experiment'

SOURCE = (
    ROOT
    / "auditoria_cientifica_20261127_131356"
    / "dataset_maestro.csv"
)

df = pd.read_csv(SOURCE, sep=",", encoding="utf-8-sig")

FACTORES = ["variante", "operacion", "dataset", "vus"]

METRICAS = {
    "latencia_p95_ms": "P95",
    "latencia_p99_ms": "P99",
    "latencia_promedio_ms": "LATENCIA_MEDIA",
    "throughput_req_s": "THROUGHPUT",
    "cpu_promedio_percent": "CPU",
    "ram_promedio_mb": "RAM"
}

assert len(df) == 720
assert df["prueba"].nunique() == 720
assert df["estado"].eq("COMPLETADA").all()
assert df.groupby(FACTORES).ngroups == 72
assert df.groupby(FACTORES).size().eq(10).all()

for m in METRICAS:
    df[m] = pd.to_numeric(df[m], errors="raise")
    assert np.isfinite(df[m]).all()
    assert df[m].ge(0).all()

g = df.groupby(FACTORES)

medias = g[list(METRICAS)].mean()
desv = g[list(METRICAS)].std()
medianas = g[list(METRICAS)].median()

comparaciones = []

for op in ["O1", "O2"]:
    for s in ["S1", "S2", "S3"]:
        for vu in [1, 10, 25]:

            base = medias.loc[("T0", op, s, vu)]

            for t in ["T1", "T2", "T3"]:

                actual = medias.loc[(t, op, s, vu)]

                fila = {
                    "tratamiento": t,
                    "operacion": op,
                    "escala": s,
                    "vus": vu
                }

                for m, nombre in METRICAS.items():

                    if base[m] == 0:
                        cambio = np.nan

                    elif m == "throughput_req_s":
                        cambio = (
                            (actual[m] - base[m])
                            / base[m] * 100
                        )

                    else:
                        cambio = (
                            (base[m] - actual[m])
                            / base[m] * 100
                        )

                    fila[nombre + "_T0"] = base[m]
                    fila[nombre + "_T"] = actual[m]
                    fila[nombre + "_CAMBIO_PCT"] = cambio

                comparaciones.append(fila)

comp = pd.DataFrame(comparaciones)

salida = []

def escribir(titulo, datos):
    salida.append("\n" + "=" * 90)
    salida.append(titulo)
    salida.append("=" * 90)
    salida.append(str(datos))

escribir(
    "1. COBERTURA EXPERIMENTAL",
    f"Ejecuciones: {len(df)}\n"
    f"Condiciones: {g.ngroups}\n"
    f"Solicitudes: {df['solicitudes'].sum()}\n"
    f"Errores: {df['errores'].sum()}"
)

escribir(
    "2. MEDIAS POR CONDICION EXPERIMENTAL",
    medias.rename(columns=METRICAS)
    .round(3).to_string()
)

escribir(
    "3. DESVIACIONES ESTANDAR",
    desv.rename(columns=METRICAS)
    .round(3).to_string()
)

escribir(
    "4. MEDIANAS POR CONDICION",
    medianas.rename(columns=METRICAS)
    .round(3).to_string()
)

for nombre in METRICAS.values():

    col = nombre + "_CAMBIO_PCT"

    resumen = comp.groupby(
        ["operacion", "tratamiento"]
    )[col].agg(
        ["mean", "median", "min", "max", "count"]
    )

    escribir(
        f"5. CAMBIO RELATIVO: {nombre}",
        resumen.round(3).to_string()
    )

    extremos = comp[
        ["tratamiento", "operacion", "escala", "vus", col]
    ].sort_values(col)

    escribir(
        f"MEJORES Y PEORES CONDICIONES: {nombre}",
        pd.concat([
            extremos.head(3),
            extremos.tail(3)
        ]).round(3).to_string(index=False)
    )

escalabilidad = []

for t in ["T0", "T1", "T2", "T3"]:
    for op in ["O1", "O2"]:
        for vu in [1, 10, 25]:

            s1 = medias.loc[(t, op, "S1", vu)]
            s3 = medias.loc[(t, op, "S3", vu)]

            escalabilidad.append({
                "tratamiento": t,
                "operacion": op,
                "vus": vu,
                "P95_S1": s1["latencia_p95_ms"],
                "P95_S3": s3["latencia_p95_ms"],
                "P95_RAZON_S3_S1":
                    s3["latencia_p95_ms"]
                    / s1["latencia_p95_ms"],
                "THROUGHPUT_S1":
                    s1["throughput_req_s"],
                "THROUGHPUT_S3":
                    s3["throughput_req_s"]
            })

escribir(
    "6. ESCALABILIDAD S1 VS S3",
    pd.DataFrame(escalabilidad)
    .round(3).to_string(index=False)
)

for op in ["O1", "O2"]:

    sub = medias.xs(op, level="operacion")

    mejores = (
        sub.reset_index()
        .sort_values("latencia_p95_ms")
        .groupby(["dataset", "vus"])
        .first()
    )

    escribir(
        f"7. MENOR P95 POR CONDICION: {op}",
        mejores[["variante", "latencia_p95_ms"]]
        .round(3).to_string()
    )

destino = ROOT / "resultados_paper.txt"

destino.write_text(
    "\n".join(salida),
    encoding="utf-8"
)

print("=" * 60)
print("RESUMEN CUANTITATIVO GENERADO")
print("Ejecuciones analizadas:", len(df))
print("Condiciones:", g.ngroups)
print("Comparaciones contra T0:", len(comp))
print("Archivo:", destino)
print("=" * 60)
