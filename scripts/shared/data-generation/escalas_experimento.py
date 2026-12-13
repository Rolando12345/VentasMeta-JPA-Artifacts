
# -*- coding: utf-8 -*-

"""
VentasMeta - JPA Query Optimization Experiment
Experimental dataset scale configuration.

Preliminary scales, subject to pilot validation.
"""

SEED = 20261112

ESCALAS = {
    "S1": {
        "empresas": 5,
        "usuarios_por_empresa": 5,
        "productos_por_empresa": 100,
        "clientes_por_empresa": 100,
        "ventas_por_empresa": 200,
        "productos_por_venta": 3,
    },
    "S2": {
        "empresas": 10,
        "usuarios_por_empresa": 10,
        "productos_por_empresa": 300,
        "clientes_por_empresa": 300,
        "ventas_por_empresa": 1000,
        "productos_por_venta": 3,
    },
    "S3": {
        "empresas": 20,
        "usuarios_por_empresa": 10,
        "productos_por_empresa": 600,
        "clientes_por_empresa": 500,
        "ventas_por_empresa": 3000,
        "productos_por_venta": 3,
    },
}


def verificar_escalas():
    for nombre, c in ESCALAS.items():
        empresas = c["empresas"]
        usuarios = empresas * c["usuarios_por_empresa"]
        inventario = empresas * c["productos_por_empresa"]
        clientes = empresas * c["clientes_por_empresa"]
        ventas = empresas * c["ventas_por_empresa"]
        detalles = ventas * c["productos_por_venta"]

        assert c["productos_por_empresa"] <= 900
        assert c["productos_por_venta"] <= c["productos_por_empresa"]

        total = (
            empresas + usuarios + inventario
            + clientes + ventas + detalles
        )

        print(
            f"{nombre}: empresas={empresas}, "
            f"usuarios={usuarios}, "
            f"inventario={inventario}, "
            f"clientes={clientes}, "
            f"ventas={ventas}, "
            f"detalles={detalles}, "
            f"total={total}"
        )


if __name__ == "__main__":
    verificar_escalas()
