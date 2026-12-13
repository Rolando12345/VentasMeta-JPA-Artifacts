
# -*- coding: utf-8 -*-

"""
VentasMeta - JPA Query Optimization Experiment
Pilot S1 MySQL Loader

Target: ventasmeta_complementario only.
Atomic transaction, FK validation and rollback.
"""

import getpass
import os
from collections import Counter
from decimal import Decimal

import bcrypt
import mysql.connector

from escalas_experimento import ESCALAS, SEED
from generador_datos import (
    cargar_catalogo,
    generar_empresas,
    generar_clientes,
    generar_usuarios,
    generar_inventario,
    generar_ventas,
    validar_datos,
)

import random


DATABASE = "ventasmeta_complementario"

TABLES = [
    "empresa",
    "cliente",
    "usuario",
    "rol",
    "usuario_roles",
    "inventario",
    "venta",
    "producto_vendido",
]

ROLES = [
    "ROLE_SUPER_ADMIN",
    "ROLE_ADMIN",
    "ROLE_VENDEDOR",
]


def conectar():
    password = os.environ.get(
        "VENTASMETA_COMP_DB_PASSWORD"
    )

    if not password:
        raise RuntimeError(
            "Falta VENTASMETA_COMP_DB_PASSWORD"
        )

    conn = mysql.connector.connect(
        host="localhost",
        port=3306,
        user="ventasmeta_comp",
        password=password,
        database=DATABASE,
        autocommit=False,
        connection_timeout=15,
    )

    cursor = conn.cursor()
    cursor.execute("SELECT DATABASE()")
    actual = cursor.fetchone()[0]

    if actual != DATABASE:
        raise RuntimeError(
            "Base de datos incorrecta"
        )

    return conn


def comprobar_vacio(cursor):
    for tabla in TABLES:
        cursor.execute(
            f"SELECT COUNT(*) FROM `{tabla}`"
        )

        cantidad = cursor.fetchone()[0]

        if cantidad != 0:
            raise RuntimeError(
                f"Tabla no vacia: {tabla}={cantidad}"
            )


def preparar_datos(escala):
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

    return (
        empresas, clientes, usuarios,
        inventario, ventas, detalles
    )


def insertar_datos(cursor, datos, password_hash):
    (
        empresas, clientes, usuarios,
        inventario, ventas, detalles
    ) = datos

    ids_empresa = {}
    ids_cliente = {}
    ids_usuario = {}
    ids_venta = {}
    ids_rol = {}

    # 1. Roles
    for nombre in ROLES:
        cursor.execute(
            "INSERT INTO rol (nombre) VALUES (%s)",
            (nombre,),
        )
        ids_rol[nombre] = cursor.lastrowid

    # 2. Companies
    for e in empresas:
        cursor.execute(
            """
            INSERT INTO empresa
            (telefono, ruc, direccion, nombre, rubro)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                e["telefono"],
                e["ruc"],
                e["direccion"],
                e["nombre"],
                e["rubro"],
            ),
        )
        ids_empresa[e["codigo"]] = cursor.lastrowid

    # 3. Customers
    for c in clientes:
        cursor.execute(
            """
            INSERT INTO cliente (empresa_id, nombre)
            VALUES (%s, %s)
            """,
            (
                ids_empresa[c["empresa_codigo"]],
                c["nombre"],
            ),
        )
        ids_cliente[c["codigo"]] = cursor.lastrowid

    # 4. Users and role assignments
    for u in usuarios:
        cursor.execute(
            """
            INSERT INTO usuario
            (
                enabled, premium, empresa_id,
                nombre_completo, email, password, estado
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                1,
                int(u["email"] in (
                    "usuario1.empresa1@example.com",
                    "usuario2.empresa1@example.com",
                )),
                ids_empresa[u["empresa_codigo"]],
                u["nombre_completo"],
                u["email"],
                password_hash,
                u["estado"],
            ),
        )

        user_id = cursor.lastrowid
        ids_usuario[u["codigo"]] = user_id

        # First user of each company is ADMIN.
        numero = int(u["codigo"].split("-")[1])

        rol = (
            "ROLE_ADMIN"
            if numero == 1
            else "ROLE_VENDEDOR"
        )

        cursor.execute(
            """
            INSERT INTO usuario_roles
            (usuario_id, rol_id)
            VALUES (%s, %s)
            """,
            (user_id, ids_rol[rol]),
        )

    # 5. Inventory
    lote = []

    for p in inventario:
        lote.append((
            p["existencia"],
            p["precio"],
            ids_empresa[p["empresa_codigo"]],
            p["descripcion"],
        ))

    cursor.executemany(
        """
        INSERT INTO inventario
        (existencia, precio, empresa_id, descripcion)
        VALUES (%s, %s, %s, %s)
        """,
        lote,
    )

    # 6. Sales
    for v in ventas:
        cursor.execute(
            """
            INSERT INTO venta
            (
                descuento, fechayhora, total_final,
                cliente_id, empresa_id, usuario_id,
                estado, idempotency_key
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                v["descuento"],
                v["fechayhora"],
                v["total_final"],
                ids_cliente[v["cliente_codigo"]],
                ids_empresa[v["empresa_codigo"]],
                ids_usuario[v["usuario_codigo"]],
                v["estado"],
                v["idempotency_key"],
            ),
        )

        ids_venta[v["codigo"]] = cursor.lastrowid

    # 7. Sale details
    lote = []

    for d in detalles:
        lote.append((
            d["cantidad"],
            d["precio"],
            ids_empresa[d["empresa_codigo"]],
            ids_venta[d["venta_codigo"]],
            d["nombre"],
        ))

    cursor.executemany(
        """
        INSERT INTO producto_vendido
        (cantidad, precio, empresa_id, venta_id, nombre)
        VALUES (%s, %s, %s, %s, %s)
        """,
        lote,
    )


def verificar_carga(cursor, escala):
    config = ESCALAS[escala]
    empresas = config["empresas"]
    usuarios = empresas * config["usuarios_por_empresa"]
    ventas = empresas * config["ventas_por_empresa"]
    esperados = {
        "empresa": empresas,
        "cliente": empresas * config["clientes_por_empresa"],
        "usuario": usuarios,
        "rol": 3,
        "usuario_roles": usuarios,
        "inventario": empresas * config["productos_por_empresa"],
        "venta": ventas,
        "producto_vendido": ventas * config["productos_por_venta"],
    }

    for tabla, esperado in esperados.items():
        cursor.execute(
            f"SELECT COUNT(*) FROM `{tabla}`"
        )
        actual = cursor.fetchone()[0]

        print(f"{tabla}: {actual}")

        if actual != esperado:
            raise RuntimeError(
                f"Conteo incorrecto: {tabla}"
            )

    # Verify customer and user tenant ownership.
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM venta v
        JOIN cliente c ON c.id = v.cliente_id
        JOIN usuario u ON u.id = v.usuario_id
        WHERE v.empresa_id <> c.empresa_id
           OR v.empresa_id <> u.empresa_id
           OR v.empresa_id IS NULL
           OR c.empresa_id IS NULL
           OR u.empresa_id IS NULL
        """
    )

    if cursor.fetchone()[0] != 0:
        raise RuntimeError(
            "Error de aislamiento en ventas"
        )

    # Verify sale detail tenant ownership.
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM producto_vendido p
        JOIN venta v ON v.id = p.venta_id
        WHERE p.empresa_id <> v.empresa_id
           OR p.empresa_id IS NULL
           OR v.empresa_id IS NULL
        """
    )

    if cursor.fetchone()[0] != 0:
        raise RuntimeError(
            "Error de aislamiento en detalles"
        )

    # Verify every sale has exactly three details.
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM (
            SELECT v.id
            FROM venta v
            LEFT JOIN producto_vendido p
              ON p.venta_id = v.id
            GROUP BY v.id
            HAVING COUNT(p.id) <> 3
        ) AS incorrectas
        """
    )

    if cursor.fetchone()[0] != 0:
        raise RuntimeError(
            "Ventas con cantidad incorrecta de detalles"
        )

    # Verify financial totals using MySQL decimals.
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM venta v
        JOIN (
            SELECT venta_id,
                   SUM(cantidad * precio) AS subtotal
            FROM producto_vendido
            GROUP BY venta_id
        ) d ON d.venta_id = v.id
        WHERE v.total_final <>
              GREATEST(
                  0,
                  ROUND(d.subtotal - COALESCE(v.descuento, 0), 2)
              )
        """
    )

    if cursor.fetchone()[0] != 0:
        raise RuntimeError(
            "Totales financieros inconsistentes"
        )

    print("RELACIONES_MYSQL_VALIDAS")
    print("TOTALES_MYSQL_VALIDOS")


def main():
    import sys
    if len(sys.argv) != 2 or sys.argv[1] not in ESCALAS:
        raise SystemExit("Uso: python cargar_datos_escala.py S1|S2|S3")
    escala = sys.argv[1]
    print("CARGA_EXPERIMENTAL_" + escala)
    print("DESTINO:", DATABASE)

    datos = preparar_datos(escala)
    print("DATOS_SINTETICOS_VALIDADOS")

    # Do not use a hardcoded password.
    password = getpass.getpass(
        "Contrasena de usuarios experimentales: "
    )

    if len(password) < 12:
        raise RuntimeError(
            "La contrasena debe tener al menos 12 caracteres"
        )

    password_hash = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(rounds=10),
    ).decode("ascii")

    del password

    conn = conectar()

    try:
        cursor = conn.cursor()

        comprobar_vacio(cursor)
        print("BASE_EXPERIMENTAL_VACIA")

        confirmar = input(
            f"Escribe CARGAR_{escala} para confirmar: "
        ).strip()

        if confirmar != "CARGAR_" + escala:
            print("CARGA_CANCELADA")
            return

        insertar_datos(cursor, datos, password_hash)

        verificar_carga(cursor, escala)

        conn.commit()

        print("TRANSACCION_CONFIRMADA")
        print("CARGA_" + escala + "_COMPLETADA")

    except Exception:
        conn.rollback()
        print("ROLLBACK_EJECUTADO")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
