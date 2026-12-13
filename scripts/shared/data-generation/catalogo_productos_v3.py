
# -*- coding: utf-8 -*-

import csv
import random
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from familias_comerciales_v2 import FAMILIAS
from marcas_comerciales_v3 import MARCAS


# ============================================
# CONFIGURACION DEL EXPERIMENTO
# ============================================

SEED = 20261112
MAX_NOMBRE = 40

BASE = Path(__file__).resolve().parents[1]

SALIDA = (
    BASE
    / "datasets"
    / "catalogo_maestro_v3.csv"
)


# ============================================
# ABREVIATURAS COMERCIALES
# ============================================

ABREVIATURAS = {
    "universitario": "univ.",
    "cuero sintetico": "c.sint.",
    "alta velocidad": "alta vel.",
    "inalambrico": "inalamb.",
    "cuadriculado": "cuad.",
    "tradicional": "trad.",
    "perfumada": "perf.",
    "ergonomico": "ergon.",
    "impermeable": "imper.",
    "reciclado": "recicl.",
    "sintetica": "sint.",
    "natural": "nat.",
    "pequena": "peq.",
    "mediana": "med.",
    "grande": "gde.",
    " hojas": "h",
    "electrico": "elect.",
    "detergente": "deterg.",
    "vegetal": "veg.",
    "glicerina": "glic.",
    "anticaspa": "anticasp.",
    "deportivo": "deport.",
    "aluminio": "alum.",
    "ceramica": "ceram.",
    "estandar": "est.",
    "sintetico": "sint.",
    "optico": "opt.",
    "anillado": "anill.",
}


def abreviar_nombre(nombre):
    """
    Aplica abreviaturas comerciales.

    No elimina informacion arbitrariamente
    ni corta cadenas por longitud.
    """

    for original, abreviado in sorted(
        ABREVIATURAS.items(),
        key=lambda x: len(x[0]),
        reverse=True
    ):
        nombre = nombre.replace(
            original,
            abreviado
        )

    return " ".join(nombre.split())


# ============================================
# PRECIO SINTETICO
# ============================================

def calcular_precio(precio_base, factor):
    """
    Calcula un precio sintetico en soles.

    El precio base depende de la presentacion.
    El factor representa variacion por marca
    y variante.
    """

    precio = (
        Decimal(str(precio_base)) * factor
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    if precio <= 0:
        raise ValueError(
            "Se genero un precio invalido"
        )

    return precio


# ============================================
# GENERADOR DEL CATALOGO
# ============================================

def generar_catalogo():

    rng = random.Random(SEED)

    productos = []
    nombres = set()

    if set(FAMILIAS) != set(MARCAS):
        raise ValueError(
            "Los rubros de familias y marcas "
            "no coinciden"
        )

    for rubro, familias in FAMILIAS.items():

        marcas = MARCAS[rubro]

        if not marcas:
            raise ValueError(
                f"Rubro sin marcas: {rubro}"
            )

        for familia, variantes, presentaciones, precios in familias:

            if len(presentaciones) != len(precios):
                raise ValueError(
                    f"Precios incompletos: {familia}"
                )

            if not variantes or not presentaciones:
                raise ValueError(
                    f"Familia incompleta: {familia}"
                )

            for marca in marcas:

                for variante in variantes:

                    # Un mismo factor para todas las
                    # presentaciones de esta combinacion.
                    factor = Decimal(
                        str(rng.uniform(0.95, 1.05))
                    )

                    for presentacion, precio_base in zip(
                        presentaciones,
                        precios
                    ):

                        nombre_original = (
                            f"{familia} {marca} "
                            f"{variante} {presentacion}"
                        )

                        nombre = abreviar_nombre(
                            nombre_original
                        )

                        if len(nombre) > MAX_NOMBRE:
                            raise ValueError(
                                "Nombre demasiado largo "
                                f"({len(nombre)}): {nombre}"
                            )

                        clave = nombre.casefold()

                        if clave in nombres:
                            raise ValueError(
                                f"Producto duplicado: {nombre}"
                            )

                        nombres.add(clave)

                        precio = calcular_precio(
                            precio_base,
                            factor
                        )

                        productos.append({
                            "rubro": rubro,
                            "descripcion": nombre,
                            "precio": str(precio)
                        })

    return productos


# ============================================
# VALIDACION FINAL
# ============================================

def validar_catalogo(productos):

    if not productos:
        raise ValueError(
            "El catalogo esta vacio"
        )

    nombres = [
        p["descripcion"].casefold()
        for p in productos
    ]

    contador = Counter(nombres)

    duplicados = sum(
        cantidad - 1
        for cantidad in contador.values()
        if cantidad > 1
    )

    largos = sum(
        len(p["descripcion"]) > MAX_NOMBRE
        for p in productos
    )

    precios_invalidos = sum(
        Decimal(p["precio"]) <= 0
        for p in productos
    )

    rubros = set(
        p["rubro"]
        for p in productos
    )

    esperado = sum(
        len(MARCAS[rubro])
        * len(variantes)
        * len(presentaciones)
        for rubro, familias in FAMILIAS.items()
        for _, variantes, presentaciones, precios
        in familias
    )

    print("VALIDACION_CATALOGO_V3")
    print("TOTAL:", len(productos))
    print("ESPERADO:", esperado)
    print("DUPLICADOS:", duplicados)
    print("NOMBRES_MAYORES_40:", largos)
    print("PRECIOS_INVALIDOS:", precios_invalidos)
    print("RUBROS:", len(rubros))

    if len(productos) != esperado:
        raise ValueError(
            "Cantidad de productos incorrecta"
        )

    if duplicados or largos or precios_invalidos:
        raise ValueError(
            "El catalogo no supera la validacion"
        )

    return True


# ============================================
# GUARDAR CSV
# ============================================

def guardar_catalogo(productos):

    SALIDA.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with SALIDA.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as archivo:

        writer = csv.DictWriter(
            archivo,
            fieldnames=[
                "rubro",
                "descripcion",
                "precio"
            ]
        )

        writer.writeheader()
        writer.writerows(productos)


# ============================================
# PROGRAMA PRINCIPAL
# ============================================

def main():

    productos = generar_catalogo()

    validar_catalogo(productos)

    guardar_catalogo(productos)

    print()
    print("CATALOGO_V3_GENERADO")
    print("ARCHIVO:", SALIDA)

    for rubro in FAMILIAS:

        cantidad = sum(
            p["rubro"] == rubro
            for p in productos
        )

        print(f"{rubro}: {cantidad}")

    print()
    print("GENERACION_FINALIZADA")


if __name__ == "__main__":
    main()
