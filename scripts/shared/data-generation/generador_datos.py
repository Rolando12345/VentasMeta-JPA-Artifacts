
# -*- coding: utf-8 -*-

"""
VentasMeta - JPA Query Optimization Experiment
Synthetic Data Generator - Phase 3

Generates:
- Companies
- Customers
- Users
- Inventory
- Sales
- Sale details

Deterministic and tenant-aware.
No MySQL insertions.
"""

import csv
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from escalas_experimento import ESCALAS, SEED


BASE_DIR = Path(__file__).resolve().parents[1]
CATALOGO = BASE_DIR / "datasets" / "catalogo_maestro_v3.csv"

CENTAVOS = Decimal("0.01")

RUBROS = [
    "Libreria", "Abarrotes", "Ferreteria",
    "Tecnologia", "Limpieza", "Hogar",
    "Cuidado personal", "Ropa", "Accesorios",
]

NOMBRES = [
    "Carlos", "Maria", "Jose", "Ana",
    "Luis", "Rosa", "Pedro", "Elena",
    "Jorge", "Lucia", "Miguel", "Carmen",
    "Raul", "Julia", "Victor", "Diana",
]

APELLIDOS = [
    "Quispe", "Huaman", "Condori",
    "Flores", "Mamani", "Torres",
    "Vargas", "Rojas", "Paredes",
    "Salazar", "Castro", "Medina",
    "Chavez", "Lopez", "Garcia",
]


def generar_empresas(config, rng):
    empresas = []

    for i in range(1, config["empresas"] + 1):
        empresas.append({
            "codigo": i,
            "nombre": f"Comercial Experimental {i:03d}",
            "ruc": f"20{i:09d}",
            "telefono": f"9{i:08d}",
            "direccion": f"Av. Experimental {i}",
            "rubro": RUBROS[(i - 1) % len(RUBROS)],
        })

    return empresas


def generar_clientes(empresas, config, rng):
    clientes = []

    for empresa in empresas:
        for i in range(
            1, config["clientes_por_empresa"] + 1
        ):
            nombre = rng.choice(NOMBRES)
            apellido = rng.choice(APELLIDOS)

            clientes.append({
                "codigo": (
                    f"C{empresa['codigo']:03d}-{i:06d}"
                ),
                "empresa_codigo": empresa["codigo"],
                "nombre": f"{nombre} {apellido} {i}",
            })

    return clientes


def generar_usuarios(empresas, config, rng):
    usuarios = []

    for empresa in empresas:
        for i in range(
            1, config["usuarios_por_empresa"] + 1
        ):
            nombre = rng.choice(NOMBRES)
            apellido = rng.choice(APELLIDOS)

            usuarios.append({
                "codigo": (
                    f"U{empresa['codigo']:03d}-{i:04d}"
                ),
                "empresa_codigo": empresa["codigo"],
                "nombre_completo": f"{nombre} {apellido}",
                "email": (
                    f"usuario{i}.empresa"
                    f"{empresa['codigo']}@example.com"
                ),
                "estado": "ACTIVO",
                "enabled": True,
                "premium": False,
            })

    return usuarios


def cargar_catalogo():
    productos = []

    with CATALOGO.open(
        "r", encoding="utf-8-sig", newline=""
    ) as archivo:
        lector = csv.DictReader(archivo)

        requeridas = {
            "rubro", "descripcion", "precio"
        }

        if not requeridas.issubset(
            set(lector.fieldnames or [])
        ):
            raise ValueError("Columnas CSV invalidas")

        for fila in lector:
            precio = Decimal(fila["precio"].strip())
            descripcion = fila["descripcion"].strip()
            rubro = fila["rubro"].strip()

            assert rubro in RUBROS
            assert 0 < len(descripcion) <= 40
            assert Decimal("0.01") <= precio
            assert precio <= Decimal("99999999.99")
            assert precio.as_tuple().exponent >= -2

            productos.append({
                "rubro": rubro,
                "descripcion": descripcion,
                "precio": precio,
            })

    assert len(productos) == 900

    return productos


def generar_inventario(empresas, config, catalogo, rng):
    por_rubro = defaultdict(list)

    for producto in catalogo:
        por_rubro[producto["rubro"]].append(producto)

    inventario = []
    cantidad = config["productos_por_empresa"]

    for empresa in empresas:
        rubro = empresa["rubro"]
        disponibles = por_rubro[rubro]

        if not disponibles:
            raise ValueError(f"Rubro vacio: {rubro}")

        seleccion = rng.sample(
            disponibles,
            min(cantidad, len(disponibles))
        )

        descripciones = set()
        productos_empresa = []

        for producto in seleccion:
            descripcion = producto["descripcion"]

            if descripcion in descripciones:
                raise ValueError(
                    f"Producto duplicado: {descripcion}"
                )

            descripciones.add(descripcion)

            productos_empresa.append({
                "empresa_codigo": empresa["codigo"],
                "rubro": rubro,
                "descripcion": descripcion,
                "precio": producto["precio"],
                "existencia": rng.randint(10, 200),
                "tipo": "base",
            })

        faltantes = cantidad - len(productos_empresa)
        indice = 1

        while faltantes > 0:
            producto = disponibles[
                (indice - 1) % len(disponibles)
            ]

            sufijo = f" V{indice:04d}"
            longitud = 40 - len(sufijo)

            descripcion = (
                producto["descripcion"][:longitud].rstrip()
                + sufijo
            )

            indice += 1

            if descripcion in descripciones:
                continue

            descripciones.add(descripcion)

            productos_empresa.append({
                "empresa_codigo": empresa["codigo"],
                "rubro": rubro,
                "descripcion": descripcion,
                "precio": producto["precio"],
                "existencia": rng.randint(10, 200),
                "tipo": "variante_sintetica",
            })

            faltantes -= 1

        for i, producto in enumerate(
            productos_empresa, start=1
        ):
            producto["codigo"] = (
                f"P{empresa['codigo']:03d}-{i:06d}"
            )

        inventario.extend(productos_empresa)

    return inventario


def agrupar_por_empresa(registros):
    grupos = defaultdict(list)

    for registro in registros:
        grupos[registro["empresa_codigo"]].append(
            registro
        )

    return grupos


def generar_ventas(
    empresas, clientes, usuarios, inventario, config, rng
):
    clientes_empresa = agrupar_por_empresa(clientes)
    usuarios_empresa = agrupar_por_empresa(usuarios)
    inventario_empresa = agrupar_por_empresa(inventario)

    ventas = []
    detalles = []

    inicio = date(2025, 1, 1)
    dias_periodo = 365

    for empresa in empresas:
        empresa_codigo = empresa["codigo"]

        disponibles_clientes = clientes_empresa[
            empresa_codigo
        ]
        disponibles_usuarios = usuarios_empresa[
            empresa_codigo
        ]
        disponibles_productos = inventario_empresa[
            empresa_codigo
        ]

        for i in range(
            1, config["ventas_por_empresa"] + 1
        ):
            codigo = f"V{empresa_codigo:03d}-{i:07d}"

            cliente = rng.choice(disponibles_clientes)
            usuario = rng.choice(disponibles_usuarios)

            productos = rng.sample(
                disponibles_productos,
                config["productos_por_venta"]
            )

            subtotal = Decimal("0.00")

            for numero_linea, producto in enumerate(
                productos, start=1
            ):
                cantidad = rng.randint(1, 5)
                precio = producto["precio"]

                subtotal += precio * cantidad

                detalles.append({
                    "venta_codigo": codigo,
                    "empresa_codigo": empresa_codigo,
                    "producto_codigo": producto["codigo"],
                    "nombre": producto["descripcion"],
                    "cantidad": cantidad,
                    "precio": precio,
                    "linea": numero_linea,
                })

            subtotal = subtotal.quantize(
                CENTAVOS, rounding=ROUND_HALF_UP
            )

            # 20% of sales receive a 5% discount.
            if rng.random() < 0.20:
                descuento = (
                    subtotal * Decimal("0.05")
                ).quantize(
                    CENTAVOS, rounding=ROUND_HALF_UP
                )
            else:
                descuento = Decimal("0.00")

            total_final = max(
                Decimal("0.00"),
                (subtotal - descuento).quantize(
                    CENTAVOS, rounding=ROUND_HALF_UP
                )
            )

            fecha = inicio + timedelta(
                days=rng.randrange(dias_periodo)
            )

            ventas.append({
                "codigo": codigo,
                "empresa_codigo": empresa_codigo,
                "cliente_codigo": cliente["codigo"],
                "usuario_codigo": usuario["codigo"],
                "fechayhora": fecha,
                "estado": "COMPLETADA",
                "subtotal_calculado": subtotal,
                "descuento": descuento,
                "total_final": total_final,
                "idempotency_key": (
                    f"experiment-{codigo}"
                ),
            })

    return ventas, detalles


def validar_datos(
    empresas, clientes, usuarios,
    inventario, ventas, detalles, config
):
    esperados = {
        "empresas": config["empresas"],
        "clientes": (
            config["empresas"]
            * config["clientes_por_empresa"]
        ),
        "usuarios": (
            config["empresas"]
            * config["usuarios_por_empresa"]
        ),
        "inventario": (
            config["empresas"]
            * config["productos_por_empresa"]
        ),
        "ventas": (
            config["empresas"]
            * config["ventas_por_empresa"]
        ),
    }

    assert len(empresas) == esperados["empresas"]
    assert len(clientes) == esperados["clientes"]
    assert len(usuarios) == esperados["usuarios"]
    assert len(inventario) == esperados["inventario"]
    assert len(ventas) == esperados["ventas"]

    assert len(detalles) == (
        len(ventas) * config["productos_por_venta"]
    )

    codigos_empresa = {
        e["codigo"] for e in empresas
    }

    assert len({
        e["ruc"] for e in empresas
    }) == len(empresas)

    assert all(
        len(e["nombre"]) <= 60
        and len(e["ruc"]) == 11
        and len(e["telefono"]) == 9
        and len(e["direccion"]) <= 60
        and len(e["rubro"]) <= 70
        for e in empresas
    )

    assert all(
        c["empresa_codigo"] in codigos_empresa
        and len(c["nombre"]) <= 40
        for c in clientes
    )

    correos = [u["email"] for u in usuarios]

    assert len(correos) == len(set(correos))

    assert all(
        u["empresa_codigo"] in codigos_empresa
        and len(u["nombre_completo"]) <= 40
        and len(u["email"]) <= 60
        and u["estado"] == "ACTIVO"
        and u["enabled"] is True
        for u in usuarios
    )

    rubros_empresa = {
        e["codigo"]: e["rubro"]
        for e in empresas
    }

    assert all(
        p["empresa_codigo"] in codigos_empresa
        and p["rubro"] == rubros_empresa[
            p["empresa_codigo"]
        ]
        and 0 < len(p["descripcion"]) <= 40
        and p["precio"] > 0
        and p["existencia"] >= 0
        for p in inventario
    )

    for empresa_codigo in codigos_empresa:
        nombres = [
            p["descripcion"]
            for p in inventario
            if p["empresa_codigo"] == empresa_codigo
        ]

        assert len(nombres) == len(set(nombres))

    for registros, esperado in [
        (clientes, config["clientes_por_empresa"]),
        (usuarios, config["usuarios_por_empresa"]),
        (inventario, config["productos_por_empresa"]),
        (ventas, config["ventas_por_empresa"]),
    ]:
        conteos = Counter(
            r["empresa_codigo"] for r in registros
        )

        assert all(
            conteos[codigo] == esperado
            for codigo in codigos_empresa
        )

    mapa_clientes = {
        c["codigo"]: c["empresa_codigo"]
        for c in clientes
    }

    mapa_usuarios = {
        u["codigo"]: u["empresa_codigo"]
        for u in usuarios
    }

    mapa_productos = {
        p["codigo"]: p
        for p in inventario
    }

    mapa_ventas = {
        v["codigo"]: v
        for v in ventas
    }

    assert len(mapa_ventas) == len(ventas)

    claves = [
        v["idempotency_key"] for v in ventas
    ]

    assert len(claves) == len(set(claves))

    for venta in ventas:
        empresa_codigo = venta["empresa_codigo"]

        assert mapa_clientes[
            venta["cliente_codigo"]
        ] == empresa_codigo

        assert mapa_usuarios[
            venta["usuario_codigo"]
        ] == empresa_codigo

        assert venta["estado"] == "COMPLETADA"
        assert venta["descuento"] >= 0

        assert venta["total_final"] == max(
            Decimal("0.00"),
            venta["subtotal_calculado"]
            - venta["descuento"]
        )

    conteo_detalles = Counter()
    subtotales = defaultdict(
        lambda: Decimal("0.00")
    )
    lineas_por_venta = defaultdict(set)

    for detalle in detalles:
        codigo_venta = detalle["venta_codigo"]
        venta = mapa_ventas[codigo_venta]
        producto = mapa_productos[
            detalle["producto_codigo"]
        ]

        assert (
            detalle["empresa_codigo"]
            == venta["empresa_codigo"]
            == producto["empresa_codigo"]
        )

        assert detalle["nombre"] == producto["descripcion"]
        assert detalle["precio"] == producto["precio"]
        assert detalle["cantidad"] > 0

        conteo_detalles[codigo_venta] += 1

        lineas_por_venta[codigo_venta].add(
            detalle["linea"]
        )

        subtotales[codigo_venta] += (
            detalle["precio"] * detalle["cantidad"]
        )

    for venta in ventas:
        codigo = venta["codigo"]

        assert conteo_detalles[codigo] == (
            config["productos_por_venta"]
        )

        assert len(lineas_por_venta[codigo]) == (
            config["productos_por_venta"]
        )

        assert subtotales[codigo] == (
            venta["subtotal_calculado"]
        )


def main():
    escala = "S1"
    config = ESCALAS[escala]
    rng = random.Random(SEED)

    catalogo = cargar_catalogo()

    empresas = generar_empresas(config, rng)
    clientes = generar_clientes(empresas, config, rng)
    usuarios = generar_usuarios(empresas, config, rng)

    inventario = generar_inventario(
        empresas, config, catalogo, rng
    )

    ventas, detalles = generar_ventas(
        empresas, clientes, usuarios,
        inventario, config, rng
    )

    validar_datos(
        empresas, clientes, usuarios,
        inventario, ventas, detalles, config
    )

    variantes = sum(
        p["tipo"] == "variante_sintetica"
        for p in inventario
    )

    total_registros = sum([
        len(empresas),
        len(clientes),
        len(usuarios),
        len(inventario),
        len(ventas),
        len(detalles),
    ])

    print("GENERADOR_DATOS_VALIDADO")
    print("ESCALA:", escala)
    print("CATALOGO_BASE:", len(catalogo))
    print("EMPRESAS:", len(empresas))
    print("CLIENTES:", len(clientes))
    print("USUARIOS:", len(usuarios))
    print("INVENTARIO:", len(inventario))
    print("VARIANTES_SINTETICAS:", variantes)
    print("VENTAS:", len(ventas))
    print("DETALLES:", len(detalles))
    print("TOTAL_REGISTROS:", total_registros)

    print("TENANTS_VALIDADOS")
    print("RELACIONES_VALIDADAS")
    print("TOTALES_VALIDADOS")
    print("IDEMPOTENCY_KEYS_UNICAS")

    print("PRIMERA_VENTA:", ventas[0])
    print("PRIMER_DETALLE:", detalles[0])

    print("SIN_INSERCIONES_MYSQL")


if __name__ == "__main__":
    main()
