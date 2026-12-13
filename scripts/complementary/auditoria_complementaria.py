
import csv
import json
import hashlib
from pathlib import Path
from collections import Counter
from datetime import datetime

import orquestador_complementario as o

ROOT = o.ROOT
PLAN = ROOT / "plan_experimental.json"

manifiesto = json.loads(
    PLAN.read_text(encoding="utf-8")
)

plan = manifiesto["plan"]

assert len(plan) == 160
assert len({p["nombre"] for p in plan}) == 160

condiciones = Counter(
    (
        p["variante"],
        p["operacion"],
        p["escala"],
        p["vus"],
    )
    for p in plan
)

assert len(condiciones) == 32
assert set(condiciones.values()) == {5}

dataset = ROOT / "dataset_complementario.csv"

with dataset.open(encoding="utf-8", newline="") as f:
    filas = list(csv.DictReader(f))

assert len(filas) == 160

consolidado = {f["prueba"]: f for f in filas}

assert len(consolidado) == 160
assert set(consolidado) == {p["nombre"] for p in plan}

salida = ROOT / (
    "auditoria_integral_"
    + datetime.now().strftime("%Y%m%d_%H%M%S")
)

salida.mkdir()

resultados = []
inventario = []
incidencias = []
solicitudes = 0
exitosas = 0
errores = 0
muestras = 0


def sha256(ruta):
    h = hashlib.sha256()

    with ruta.open("rb") as f:
        for bloque in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            h.update(bloque)

    return h.hexdigest()


for numero, prueba in enumerate(plan, 1):

    nombre = prueba["nombre"]
    carpeta = ROOT / "ejecuciones" / nombre

    registro = {
        "prueba": nombre,
        "orden": prueba["orden"],
        "bloque": prueba["bloque"],
        "estado": "PENDIENTE",
    }

    try:
        intentos = sorted(carpeta.glob("intento_*"))

        validos = [
            i for i in intentos
            if o.intento_valido(i, prueba)
        ]

        for intento in intentos:
            if intento not in validos:
                incidencias.append({
                    "prueba": nombre,
                    "intento": intento.name,
                    "tipo": "INTENTO_NO_ACEPTADO",
                })

        assert len(validos) == 1, (
            f"Intentos validos: {len(validos)}"
        )

        intento = validos[0]

        assert consolidado[nombre]["intento"] == intento.name

        o.configurar_motor(intento)

        assert o.motor.prueba_completada(
            nombre,
            prueba["vus"],
            prueba["operacion"],
        ), "Validacion profunda fallida"

        estado = json.loads(
            (intento / f"{nombre}.estado.json")
            .read_text(encoding="utf-8")
        )

        metadata = json.loads(
            (intento / "metadata.json")
            .read_text(encoding="utf-8")
        )

        assert estado["estado"] == "COMPLETADA"
        assert metadata["estado"] == "COMPLETADA"
        assert metadata["recursos_validados"] is True
        assert metadata["cierre_validado"] is True

        assert estado["variante"] == prueba["variante"]
        assert estado["operacion"] == prueba["operacion"]
        assert estado["dataset"] == prueba["escala"]
        assert estado["vus"] == prueba["vus"]
        assert estado["repeticion"] == prueba["repeticion"]

        assert estado["solicitudes"] > 0
        assert estado["solicitudes"] == estado["exitosas"]
        assert estado["errores"] == 0
        assert estado["tasa_error"] == 0
        assert estado["codigo_salida"] == 0

        assert (
            estado["eventos_medicion"]
            == estado["solicitudes"]
        )

        assert (
            estado["inicios_http_verificados"]
            == estado["solicitudes"]
        )

        inicio = datetime.fromisoformat(
            estado["inicio_ventana_medicion_utc"]
        )

        fin = datetime.fromisoformat(
            estado["fin_ventana_medicion_utc"]
        )

        duracion = (fin - inicio).total_seconds()

        assert abs(duracion - 60) < 0.001

        assert abs(
            estado["throughput_req_s"]
            - estado["solicitudes"] / 60
        ) < 0.00001

        assert estado["muestras_cpu_ram"] >= 84
        assert estado["cpu_promedio_percent"] > 0
        assert estado["ram_promedio_mb"] > 0

        for campo, valor in estado.items():
            assert campo in consolidado[nombre]

            esperado = "" if valor is None else str(valor)

            assert consolidado[nombre][campo] == esperado, (
                f"Diferencia en consolidado: {campo}"
            )

        for archivo in sorted(intento.iterdir()):
            if archivo.is_file():

                inventario.append({
                    "prueba": nombre,
                    "intento": intento.name,
                    "archivo": str(
                        archivo.relative_to(ROOT)
                    ),
                    "bytes": archivo.stat().st_size,
                    "sha256": sha256(archivo),
                })

        solicitudes += estado["solicitudes"]
        exitosas += estado["exitosas"]
        errores += estado["errores"]
        muestras += estado["muestras_cpu_ram"]

        registro.update({
            "estado": "VALIDADA",
            "intento": intento.name,
            "pid_java": metadata["pid_java"],
            "solicitudes": estado["solicitudes"],
            "exitosas": estado["exitosas"],
            "errores": estado["errores"],
            "duracion_medicion_s": duracion,
            "muestras_cpu_ram": estado["muestras_cpu_ram"],
        })

    except Exception as error:

        registro["estado"] = "OBSERVADA"
        registro["error"] = str(error)

        incidencias.append({
            "prueba": nombre,
            "tipo": "ERROR_AUDITORIA",
            "detalle": str(error),
        })

    resultados.append(registro)

    print(
        f"[{numero}/160]",
        nombre,
        registro["estado"],
        flush=True,
    )


def guardar_csv(ruta, registros):

    if not registros:
        return

    campos = list(dict.fromkeys(
        clave
        for registro in registros
        for clave in registro
    ))

    with ruta.open(
        "w", encoding="utf-8", newline=""
    ) as f:

        escritor = csv.DictWriter(
            f, fieldnames=campos
        )

        escritor.writeheader()
        escritor.writerows(registros)


guardar_csv(
    salida / "01_validacion_ejecuciones.csv",
    resultados,
)

guardar_csv(
    salida / "02_inventario_evidencias.csv",
    inventario,
)

(salida / "03_incidencias.json").write_text(
    json.dumps(incidencias, indent=2),
    encoding="utf-8",
)

validadas = sum(
    r["estado"] == "VALIDADA"
    for r in resultados
)

resumen = {
    "planificadas": 160,
    "validadas": validadas,
    "observadas": 160 - validadas,
    "condiciones": len(condiciones),
    "repeticiones_por_condicion": 5,
    "solicitudes": solicitudes,
    "exitosas": exitosas,
    "errores": errores,
    "muestras_cpu_ram": muestras,
    "archivos_evidencia": len(inventario),
    "incidencias": len(incidencias),
    "dataset_sha256": sha256(dataset),
    "plan_sha256": sha256(PLAN),
}

(salida / "04_resumen_auditoria.json").write_text(
    json.dumps(resumen, indent=2),
    encoding="utf-8",
)

print("\nRESUMEN AUDITORIA")
print(json.dumps(resumen, indent=2))
print("DIRECTORIO:", salida)

if validadas == 160:
    print("AUDITORIA_INTEGRAL_SUPERADA")
else:
    print("AUDITORIA_CON_OBSERVACIONES")
    raise SystemExit(1)
