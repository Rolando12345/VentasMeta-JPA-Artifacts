
import csv
import json
import math
from pathlib import Path
from datetime import datetime
from collections import Counter, defaultdict

ROOT = Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-Experiment'
SOURCE = ROOT / "auditoria_cientifica_20261127_131356"

def load_json(name):
    return json.loads(
        (SOURCE / name).read_text(encoding="utf-8-sig")
    )

with (SOURCE / "dataset_maestro.csv").open(
    encoding="utf-8-sig", newline=""
) as f:
    rows = list(csv.DictReader(f))

states = {
    x["prueba"]: x["contenido"]
    for x in load_json("estados_individuales.json")
}

traces = {
    x["prueba"]: x
    for x in load_json("trazas_consolidadas.json")
}

alerts = []
validated = []
groups = defaultdict(list)

def check(test, field, actual, expected, tolerance=0):
    try:
        valid = math.isclose(
            float(actual), float(expected),
            rel_tol=1e-9, abs_tol=tolerance
        )
    except (ValueError, TypeError):
        valid = actual == expected

    if not valid:
        alerts.append({
            "prueba": test,
            "campo": field,
            "observado": actual,
            "esperado": expected
        })

def timestamp(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

print("=" * 65)
print("VALIDACION CIENTIFICA AVANZADA")
print("=" * 65)

for row in rows:
    test = row["prueba"]
    previous_alerts = len(alerts)

    try:
        state = states[test]
        trace = traces[test]
        agg = trace["agregados"]
        operation = row["operacion"].lower()
        vus = int(row["vus"])

        start = timestamp(
            state["inicio_ventana_medicion_utc"]
        )
        end = timestamp(
            state["fin_ventana_medicion_utc"]
        )

        duration = (end - start).total_seconds()

        check(test, "ventana_segundos", duration, 60)
        check(test, "codigo_salida", state["codigo_salida"], 0)
        check(test, "estado", state["estado"], "COMPLETADA")

        for field in [
            "variante", "operacion", "dataset", "vus",
            "repeticion", "solicitudes", "exitosas",
            "errores", "tasa_error", "throughput_req_s",
            "latencia_promedio_ms", "latencia_mediana_ms",
            "latencia_p90_ms", "latencia_p95_ms",
            "latencia_p99_ms", "latencia_min_ms",
            "latencia_max_ms", "muestras_cpu_ram",
            "cpu_promedio_percent", "cpu_max_percent",
            "ram_promedio_mb", "ram_max_mb"
        ]:
            check(
                test, "csv_vs_estado_" + field,
                row[field], state[field], 1e-6
            )

        latency = agg[
            operation + "_duration_ms|measurement"
        ]

        requests = agg[
            operation + "_requests|measurement"
        ]

        success = agg[
            operation + "_success|measurement"
        ]

        errors = agg[
            operation + "_errors|measurement"
        ]

        starts = agg[
            operation + "_request_start_epoch_ms|measurement"
        ]

        markers = agg[
            operation + "_measurement_start_epoch_ms|measurement"
        ]

        check(
            test, "solicitudes_traza",
            requests["sum"], state["solicitudes"]
        )

        check(
            test, "exitosas_traza",
            success["sum"], state["exitosas"]
        )

        check(
            test, "errores_traza",
            errors["sum"], state["errores"]
        )

        check(
            test, "eventos_medicion",
            latency["n"], state["eventos_medicion"]
        )

        check(
            test, "inicios_http",
            starts["n"], state["solicitudes"]
        )

        for key, field in [
            ("mean", "latencia_promedio_ms"),
            ("median", "latencia_mediana_ms"),
            ("min", "latencia_min_ms"),
            ("max", "latencia_max_ms")
        ]:
            check(
                test, "traza_" + field,
                latency[key], state[field], 1e-6
            )

        check(
            test, "throughput_recalculado",
            state["throughput_req_s"],
            state["solicitudes"] / duration,
            1e-6
        )

        check(
            test, "marcas_inicio_escenario",
            markers["n"], vus
        )

        start_ms = start.timestamp() * 1000
        end_ms = end.timestamp() * 1000

        check(
            test, "sincronizacion_inicio_min",
            markers["min"], start_ms, 1
        )

        check(
            test, "sincronizacion_inicio_max",
            markers["max"], start_ms, 1
        )

        check(
            test, "inicio_http_dentro_ventana",
            starts["min"] >= start_ms - 1, True
        )

        check(
            test, "ultimo_http_dentro_ventana",
            starts["max"] < end_ms, True
        )

        first_event = timestamp(
            state["primer_evento_medicion_utc"]
        )

        last_event = timestamp(
            state["ultimo_evento_medicion_utc"]
        )

        result = {
            "prueba": test,
            "variante": row["variante"],
            "operacion": row["operacion"],
            "dataset": row["dataset"],
            "vus": vus,
            "repeticion": int(row["repeticion"]),
            "solicitudes": state["solicitudes"],
            "exitosas": state["exitosas"],
            "errores": state["errores"],
            "ventana_segundos": duration,
            "primer_inicio_offset_ms": (
                starts["min"] - start_ms
            ),
            "ultimo_inicio_offset_ms": (
                starts["max"] - start_ms
            ),
            "primer_evento_offset_ms": (
                first_event - start
            ).total_seconds() * 1000,
            "ultimo_evento_offset_ms": (
                last_event - start
            ).total_seconds() * 1000,
            "alertas": len(alerts) - previous_alerts
        }

        validated.append(result)

        key = (
            row["variante"], row["operacion"],
            row["dataset"], vus
        )
        groups[key].append(result)

    except Exception as e:
        alerts.append({
            "prueba": test,
            "campo": "excepcion",
            "observado": str(e),
            "esperado": "procesamiento correcto"
        })

for key, group in groups.items():
    check(
        str(key), "repeticiones_por_combinacion",
        len(group), 10
    )

check("GLOBAL", "filas_dataset", len(rows), 720)
check("GLOBAL", "estados", len(states), 720)
check("GLOBAL", "trazas", len(traces), 720)
check("GLOBAL", "combinaciones", len(groups), 72)

summary = {
    "ejecuciones_procesadas": len(validated),
    "ejecuciones_sin_alertas": sum(
        x["alertas"] == 0 for x in validated
    ),
    "combinaciones": len(groups),
    "total_solicitudes": sum(
        x["solicitudes"] for x in validated
    ),
    "total_exitosas": sum(
        x["exitosas"] for x in validated
    ),
    "total_errores": sum(
        x["errores"] for x in validated
    ),
    "ventanas_60_segundos": sum(
        x["ventana_segundos"] == 60 for x in validated
    ),
    "total_alertas": len(alerts),
    "alertas_por_campo": dict(Counter(
        x["campo"] for x in alerts
    )),
    "alertas": alerts,
    "limitaciones": [
        "No recalcula P90, P95 y P99 desde eventos crudos.",
        "No verifica equivalencia funcional entre tratamientos.",
        "No verifica aislamiento multi-tenant.",
        "No verifica individualmente timestamps de CPU y RAM.",
        "La comparacion utiliza trazas previamente consolidadas."
    ]
}

out_json = SOURCE / "validacion_cientifica_avanzada.json"
out_csv = SOURCE / "validacion_temporal.csv"

out_json.write_text(
    json.dumps(summary, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

if validated:
    with out_csv.open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(validated[0])
        )
        writer.writeheader()
        writer.writerows(validated)

print("\nRESULTADOS DE VALIDACION")
print("-" * 65)

for key, value in summary.items():
    if key not in ("alertas", "limitaciones"):
        print(f"{key}: {value}")

if alerts:
    print("\nPRIMERAS 10 ALERTAS:")
    for alert in alerts[:10]:
        print(alert)

print("\nARCHIVOS GENERADOS:")
print(out_json)
print(out_csv)
print("\nFIN")
