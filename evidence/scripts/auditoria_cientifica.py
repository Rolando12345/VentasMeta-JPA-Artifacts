
import csv
import json
import hashlib
import zipfile
import statistics
import re
import math
from pathlib import Path
from collections import Counter
from datetime import datetime
from itertools import product

ROOT = Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-Experiment'
EXP = ROOT / "experiment"
BENCH = EXP / "benchmarks"
RESULTS = BENCH / "resultados_oficial_720"

OUT = ROOT / (
    "auditoria_cientifica_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
OUT.mkdir(parents=True, exist_ok=True)

issues = []
inventory = []
traces = []
resources = []
states = []
zip_checks = []

expected = {
    f"{t}_{o}_{s}_VU{v}_R{r:02d}"
    for t, o, s, v, r in product(
        ["T0", "T1", "T2", "T3"],
        ["O1", "O2"],
        ["S1", "S2", "S3"],
        [1, 10, 25],
        range(1, 11)
    )
}

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()

def save_json(name, data):
    with (OUT / name).open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2,
                  default=str)

def save_csv(name, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(
        k for row in rows for k in row
    ))
    with (OUT / name).open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

def issue(test, kind, detail):
    issues.append({
        "prueba": test,
        "tipo": kind,
        "detalle": str(detail)
    })

def read_csv(path):
    with path.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        sample = f.read(8192)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(
                sample, delimiters=",;\t"
            )
        except csv.Error:
            dialect = csv.excel
        return list(csv.DictReader(f, dialect=dialect))

def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None

def json_records(path):
    with path.open("r", encoding="utf-8-sig") as f:
        try:
            obj = json.load(f)
        except json.JSONDecodeError:
            f.seek(0)
            for line in f:
                if line.strip():
                    yield json.loads(line)
            return

    if isinstance(obj, list):
        yield from obj
    else:
        yield obj

def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            if isinstance(value, (dict, list)):
                yield from walk(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from walk(item)

print("=" * 70)
print("AUDITORIA CIENTIFICA VENTASMETA JPA")
print("=" * 70)

if not RESULTS.is_dir():
    raise SystemExit(f"No existe: {RESULTS}")

# 1. Verificacion de paquetes originales

print("\n[1/7] Verificando paquetes ZIP...")

packages = sorted(
    ROOT.glob("paquetes_cientificos_*"),
    reverse=True
)

if packages:
    package = packages[0]
    manifests = list(package.glob("manifiesto*.json"))
    manifest = None

    if manifests:
        manifest = json.loads(
            manifests[0].read_text(encoding="utf-8-sig")
        )
        save_json("manifiesto_original.json", manifest)

    for path in sorted(package.glob("*.zip")):
        print("Verificando:", path.name, flush=True)

        try:
            digest = sha256(path)
            with zipfile.ZipFile(path) as z:
                bad = z.testzip()
                count = len(z.infolist())

            declared = []
            if manifest is not None:
                for obj in walk(manifest):
                    if path.name in obj.values():
                        declared.extend(
                            str(v).lower()
                            for v in obj.values()
                            if isinstance(v, str)
                            and re.fullmatch(
                                r"[a-fA-F0-9]{64}", v
                            )
                        )

            zip_checks.append({
                "archivo": path.name,
                "bytes": path.stat().st_size,
                "sha256": digest,
                "sha256_coincide": (
                    digest in declared if declared else None
                ),
                "crc_correcto": bad is None,
                "miembros": count,
                "archivo_danado": bad
            })

            if bad:
                issue(path.name, "CRC", bad)

            if declared and digest not in declared:
                issue(path.name, "SHA256", "No coincide")

        except Exception as e:
            issue(path.name, "ZIP", e)
else:
    issue("GLOBAL", "PAQUETES", "Carpeta no encontrada")

save_json("integridad_paquetes.json", zip_checks)

# 2. Auditoria del resumen oficial

print("\n[2/7] Auditando resumen.csv...")

rows = read_csv(RESULTS / "resumen.csv")
counts = Counter(row.get("prueba", "") for row in rows)

missing = sorted(expected - set(counts))
unexpected = sorted(set(counts) - expected)
duplicates = {
    k: v for k, v in counts.items() if v > 1
}

for test in missing:
    issue(test, "FALTANTE", "No aparece en resumen.csv")

for test in unexpected:
    issue(test, "INESPERADA", "Fuera del diseno factorial")

for test, count in duplicates.items():
    issue(test, "DUPLICADO", count)

metrics = [
    "solicitudes", "exitosas", "errores",
    "tasa_error", "throughput_req_s",
    "latencia_promedio_ms", "latencia_mediana_ms",
    "latencia_p90_ms", "latencia_p95_ms",
    "latencia_p99_ms", "latencia_min_ms",
    "latencia_max_ms", "eventos_medicion",
    "muestras_cpu_ram", "cpu_promedio_percent",
    "cpu_max_percent", "ram_promedio_mb",
    "ram_max_mb"
]

for row in rows:
    test = row.get("prueba", "")

    if row.get("estado", "").strip().upper() != "COMPLETADA":
        issue(test, "ESTADO", row.get("estado"))

    for metric in metrics:
        value = number(row.get(metric))
        if value is None or value < 0:
            issue(test, "METRICA_INVALIDA", metric)

    total = number(row.get("solicitudes"))
    success = number(row.get("exitosas"))
    errors = number(row.get("errores"))

    if None not in (total, success, errors):
        if total != success + errors:
            issue(test, "CONTEO", "Solicitudes != exitosas + errores")

    ordered = [
        number(row.get(k))
        for k in [
            "latencia_min_ms", "latencia_mediana_ms",
            "latencia_p90_ms", "latencia_p95_ms",
            "latencia_p99_ms", "latencia_max_ms"
        ]
    ]

    if all(v is not None for v in ordered):
        if ordered != sorted(ordered):
            issue(test, "PERCENTILES", "Orden inconsistente")

    for avg, maximum in [
        ("cpu_promedio_percent", "cpu_max_percent"),
        ("ram_promedio_mb", "ram_max_mb")
    ]:
        a = number(row.get(avg))
        b = number(row.get(maximum))
        if a is not None and b is not None and a > b:
            issue(test, "RECURSOS", f"{avg} > {maximum}")

    if row.get("error_validacion", "").strip():
        issue(test, "VALIDACION", row["error_validacion"])

save_csv("dataset_maestro.csv", rows)

# 3. Inventario y huellas de evidencias

print("\n[3/7] Inventariando evidencias individuales...")

files = {
    p.name: p
    for p in RESULTS.iterdir()
    if p.is_file()
}

suffixes = [
    ".estado.json",
    ".json",
    ".eventos_k6.json",
    ".recursos.csv",
    ".log",
    ".monitor.log"
]

for index, test in enumerate(sorted(expected), 1):
    for suffix in suffixes:
        name = test + suffix
        path = files.get(name)

        if path is None:
            issue(test, "ARCHIVO_FALTANTE", name)
            continue

        inventory.append({
            "prueba": test,
            "archivo": name,
            "bytes": path.stat().st_size,
            "sha256": sha256(path)
        })

    if index % 60 == 0:
        print(f"Inventario: {index}/720", flush=True)

save_csv("inventario_evidencias.csv", inventory)

# 4. Inspeccion de estados y trazas k6

print("\n[4/7] Inspeccionando JSON y trazas k6...")

for index, test in enumerate(sorted(expected), 1):
    state_path = RESULTS / (test + ".estado.json")

    if state_path.exists():
        try:
            state = json.loads(
                state_path.read_text(encoding="utf-8-sig")
            )
            states.append({
                "prueba": test,
                "contenido": state
            })
        except Exception as e:
            issue(test, "ESTADO_JSON", e)

    summary_path = RESULTS / (test + ".json")

    if summary_path.exists():
        try:
            for record in json_records(summary_path):
                pass
        except Exception as e:
            issue(test, "RESULTADO_JSON", e)

    path = RESULTS / (test + ".eventos_k6.json")

    if path.exists():
        try:
            types = Counter()
            metric_counts = Counter()
            phases = Counter()
            metric_values = {}
            timestamps = []
            record_count = 0

            for record in json_records(path):
                record_count += 1

                for obj in walk(record):
                    typ = obj.get("type")
                    metric = obj.get("metric")
                    data = obj.get("data")

                    if isinstance(typ, str):
                        types[typ] += 1

                    if not isinstance(data, dict):
                        data = obj

                    tags = data.get("tags", {})
                    if not isinstance(tags, dict):
                        tags = {}

                    phase = tags.get(
                        "phase", data.get("phase")
                    )

                    if phase is not None:
                        phases[str(phase)] += 1

                    if isinstance(metric, str):
                        metric_counts[metric] += 1

                        value = number(data.get("value"))
                        if value is not None:
                            key = (
                                metric + "|" +
                                str(phase or "sin_fase")
                            )
                            metric_values.setdefault(
                                key, []
                            ).append(value)

                    timestamp = data.get("time")
                    if isinstance(timestamp, str):
                        timestamps.append(timestamp)

            aggregates = {}

            for key, values in metric_values.items():
                aggregates[key] = {
                    "n": len(values),
                    "min": min(values),
                    "max": max(values),
                    "mean": statistics.fmean(values),
                    "median": statistics.median(values),
                    "sum": math.fsum(values)
                }

            traces.append({
                "prueba": test,
                "registros_raiz": record_count,
                "tipos": dict(types),
                "metricas": dict(metric_counts),
                "fases": dict(phases),
                "agregados": aggregates,
                "primer_timestamp": (
                    min(timestamps) if timestamps else None
                ),
                "ultimo_timestamp": (
                    max(timestamps) if timestamps else None
                )
            })

        except Exception as e:
            issue(test, "TRAZA_K6", e)

    if index % 60 == 0:
        print(f"Trazas: {index}/720", flush=True)

save_json("estados_individuales.json", states)
save_json("trazas_consolidadas.json", traces)

# 5. Registros de CPU y RAM

print("\n[5/7] Consolidando recursos computacionales...")

for test in sorted(expected):
    path = RESULTS / (test + ".recursos.csv")

    if not path.exists():
        continue

    try:
        data = read_csv(path)
        result = {
            "prueba": test,
            "filas": len(data)
        }

        if not data:
            issue(test, "RECURSOS_VACIOS", path.name)
        else:
            for column in data[0]:
                if not any(
                    k in column.lower()
                    for k in ("cpu", "ram", "memory", "rss")
                ):
                    continue

                values = [
                    number(row.get(column))
                    for row in data
                ]
                values = [
                    v for v in values if v is not None
                ]

                if values:
                    result[column + "_n"] = len(values)
                    result[column + "_min"] = min(values)
                    result[column + "_max"] = max(values)
                    result[column + "_mean"] = (
                        statistics.fmean(values)
                    )
                    result[column + "_median"] = (
                        statistics.median(values)
                    )

        resources.append(result)

    except Exception as e:
        issue(test, "RECURSOS_CSV", e)

save_csv("recursos_consolidados.csv", resources)

# 6. Estadistica descriptiva por combinacion

print("\n[6/7] Generando estadistica descriptiva...")

groups = {}

for row in rows:
    key = tuple(
        row.get(k, "")
        for k in ("variante", "operacion", "dataset", "vus")
    )
    groups.setdefault(key, []).append(row)

descriptive = []

for key, group in sorted(groups.items()):
    result = dict(zip(
        ["variante", "operacion", "dataset", "vus"],
        key
    ))
    result["repeticiones"] = len(group)

    for metric in metrics:
        values = [
            number(row.get(metric))
            for row in group
        ]
        values = [v for v in values if v is not None]

        if not values:
            continue

        mean = statistics.fmean(values)
        sd = statistics.stdev(values) if len(values) > 1 else 0

        result[metric + "_n"] = len(values)
        result[metric + "_mean"] = mean
        result[metric + "_median"] = statistics.median(values)
        result[metric + "_sd"] = sd
        result[metric + "_min"] = min(values)
        result[metric + "_max"] = max(values)
        result[metric + "_cv_pct"] = (
            100 * sd / mean if mean else None
        )

    descriptive.append(result)

save_csv("estadistica_descriptiva.csv", descriptive)

# 7. Incidencias y documentacion metodologica

print("\n[7/7] Recuperando documentacion experimental...")

resumptions = []

for path in BENCH.glob(
    "respaldo_reanudacion_*/registro_reanudacion.json"
):
    try:
        resumptions.append({
            "archivo": str(path.relative_to(EXP)),
            "contenido": json.loads(
                path.read_text(encoding="utf-8-sig")
            )
        })
    except Exception as e:
        issue("GLOBAL", "REANUDACION", e)

save_json("incidencias_experimentales.json", resumptions)

method_inventory = []

for path in sorted(BENCH.glob("*")):
    if path.is_file() and path.suffix.lower() in {
        ".py", ".js", ".md", ".txt", ".sql"
    }:
        method_inventory.append({
            "archivo": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256(path)
        })

save_json("inventario_metodologico.json", method_inventory)

audit = {
    "fecha_auditoria": datetime.now().isoformat(),
    "ejecuciones_esperadas": len(expected),
    "filas_resumen": len(rows),
    "ejecuciones_unicas": len(counts),
    "estados": dict(Counter(
        row.get("estado", "") for row in rows
    )),
    "combinaciones_observadas": len(groups),
    "faltantes": missing,
    "inesperadas": unexpected,
    "duplicados": duplicates,
    "archivos_inventariados": len(inventory),
    "estados_json_inspeccionados": len(states),
    "trazas_inspeccionadas": len(traces),
    "registros_recursos_inspeccionados": len(resources),
    "paquetes_verificados": zip_checks,
    "registros_reanudacion": len(resumptions),
    "cantidad_alertas": len(issues),
    "alertas_por_tipo": dict(Counter(
        item["tipo"] for item in issues
    )),
    "alertas": issues,
    "alcance": (
        "Auditoria estructural y estadistica preliminar. "
        "No certifica equivalencia funcional, aislamiento "
        "multi-tenant ni validez temporal de las mediciones."
    )
}

save_json("auditoria_integral.json", audit)
save_csv("alertas_auditoria.csv", issues)

print("\n" + "=" * 70)
print("AUDITORIA PRELIMINAR FINALIZADA")
print("=" * 70)
print("Ejecuciones esperadas:", len(expected))
print("Filas encontradas:", len(rows))
print("Ejecuciones unicas:", len(counts))
print("Combinaciones:", len(groups))
print("Estados:", audit["estados"])
print("Evidencias inventariadas:", len(inventory))
print("Trazas inspeccionadas:", len(traces))
print("Registros de recursos:", len(resources))
print("Alertas:", len(issues))
print("Tipos de alerta:", audit["alertas_por_tipo"])
print("Registros de reanudacion:", len(resumptions))
print("\nCARPETA GENERADA:")
print(OUT)

print("\nARCHIVOS GENERADOS:")

for path in sorted(OUT.iterdir()):
    print(f"{path.name}: {path.stat().st_size / 1024:.2f} KB")

print("\nFIN")
