"""Genera datos de ventas sintéticos y los carga en PostgreSQL.

Crea (o recrea) las tablas customers, products y sales con 12 meses de ventas
que terminan en el último mes completo. Lee las credenciales del .env.

Uso:
    .venv\\Scripts\\python scripts\\seed_data.py [--customers 300] [--sales 6000] [--seed 42]
"""

from __future__ import annotations

import argparse
import os
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

ROOT = Path(__file__).resolve().parent.parent

SCHEMA_SQL = """
DROP TABLE IF EXISTS sales;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
    customer_id  SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    email        TEXT NOT NULL UNIQUE,
    city         TEXT NOT NULL,
    region       TEXT NOT NULL,
    segment      TEXT NOT NULL CHECK (segment IN ('Consumidor', 'Pyme', 'Corporativo')),
    signup_date  DATE NOT NULL
);

CREATE TABLE products (
    product_id  SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    category    TEXT NOT NULL,
    unit_price  NUMERIC(10, 2) NOT NULL CHECK (unit_price > 0),
    unit_cost   NUMERIC(10, 2) NOT NULL CHECK (unit_cost > 0)
);

CREATE TABLE sales (
    sale_id      SERIAL PRIMARY KEY,
    sale_date    DATE NOT NULL,
    customer_id  INTEGER NOT NULL REFERENCES customers(customer_id),
    product_id   INTEGER NOT NULL REFERENCES products(product_id),
    quantity     INTEGER NOT NULL CHECK (quantity > 0),
    unit_price   NUMERIC(10, 2) NOT NULL,
    discount     NUMERIC(4, 2) NOT NULL DEFAULT 0 CHECK (discount BETWEEN 0 AND 0.5),
    total        NUMERIC(12, 2) NOT NULL,
    channel      TEXT NOT NULL CHECK (channel IN ('Online', 'Tienda', 'Distribuidor'))
);

CREATE INDEX idx_sales_date     ON sales (sale_date);
CREATE INDEX idx_sales_customer ON sales (customer_id);
CREATE INDEX idx_sales_product  ON sales (product_id);

COMMENT ON TABLE customers IS 'Clientes de la empresa';
COMMENT ON TABLE products  IS 'Catálogo de productos con precio de lista y costo';
COMMENT ON TABLE sales     IS 'Ventas: una fila por línea de venta. total = quantity * unit_price * (1 - discount)';
"""

CITIES = {
    "Norte": ["Monterrey", "Chihuahua", "Saltillo", "Hermosillo"],
    "Centro": ["Ciudad de México", "Puebla", "Querétaro", "Toluca"],
    "Occidente": ["Guadalajara", "León", "Aguascalientes", "Morelia"],
    "Sur": ["Mérida", "Oaxaca", "Villahermosa", "Cancún"],
}
REGION_WEIGHTS = {"Norte": 0.25, "Centro": 0.40, "Occidente": 0.22, "Sur": 0.13}
SEGMENTS = [("Consumidor", 0.6), ("Pyme", 0.3), ("Corporativo", 0.1)]
CHANNELS = [("Online", 0.45), ("Tienda", 0.40), ("Distribuidor", 0.15)]

FIRST_NAMES = [
    "Ana", "Luis", "María", "Carlos", "Sofía", "Jorge", "Lucía", "Miguel", "Valeria", "Diego",
    "Fernanda", "Ricardo", "Camila", "Andrés", "Paula", "Javier", "Daniela", "Héctor", "Elena", "Raúl",
]
LAST_NAMES = [
    "García", "Hernández", "López", "Martínez", "González", "Pérez", "Rodríguez", "Sánchez",
    "Ramírez", "Torres", "Flores", "Rivera", "Gómez", "Díaz", "Morales", "Vargas",
]
COMPANY_SUFFIXES = ["Comercial", "Soluciones", "Distribuidora", "Grupo", "Servicios", "Industrias"]

# (categoría, [(nombre, precio)], margen aproximado)
CATALOG = [
    ("Electrónica", [("Laptop Pro 14", 24999), ("Monitor 27\"", 6499), ("Audífonos BT", 1899),
                     ("Tablet 10\"", 7999), ("Smartwatch", 3499)], 0.22),
    ("Hogar", [("Cafetera Express", 2899), ("Licuadora", 1299), ("Aspiradora Robot", 6999),
               ("Juego de Sartenes", 1599), ("Lámpara LED", 499)], 0.35),
    ("Oficina", [("Silla Ergonómica", 4599), ("Escritorio Ajustable", 8999), ("Paquete Papel A4", 129),
                 ("Impresora Láser", 3999), ("Organizador", 249)], 0.30),
    ("Deportes", [("Bicicleta Urbana", 8499), ("Tenis Running", 1799), ("Mancuernas 10kg", 899),
                  ("Tapete Yoga", 399), ("Botella Térmica", 299)], 0.40),
    ("Ropa", [("Chamarra Impermeable", 1499), ("Playera Algodón", 249), ("Jeans", 799),
              ("Sudadera", 699), ("Gorra", 199)], 0.50),
]

# Estacionalidad por mes (1-12): alza en Buen Fin (nov) y diciembre, baja en enero-febrero.
SEASONALITY = {1: 0.75, 2: 0.80, 3: 0.95, 4: 0.95, 5: 1.05, 6: 0.95,
               7: 1.00, 8: 1.05, 9: 0.95, 10: 1.05, 11: 1.35, 12: 1.50}
CATEGORY_SEASON_BOOST = {("Deportes", 1): 1.6, ("Oficina", 8): 1.5, ("Electrónica", 11): 1.4,
                         ("Electrónica", 12): 1.3, ("Ropa", 12): 1.4, ("Hogar", 5): 1.4}


def money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def weighted(rng: random.Random, pairs):
    items, weights = zip(*pairs)
    return rng.choices(items, weights=weights, k=1)[0]


def period() -> tuple[date, date]:
    """12 meses completos que terminan en el último mes cerrado."""
    first_of_this_month = date.today().replace(day=1)
    end = first_of_this_month - timedelta(days=1)
    start_year = end.year if end.month == 12 else end.year - 1
    start_month = 1 if end.month == 12 else end.month + 1
    return date(start_year, start_month, 1), end


def build_customers(rng: random.Random, n: int, start: date) -> list[tuple]:
    rows = []
    for i in range(1, n + 1):
        segment = weighted(rng, SEGMENTS)
        region = weighted(rng, REGION_WEIGHTS.items())
        city = rng.choice(CITIES[region])
        if segment == "Consumidor":
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} {rng.choice(LAST_NAMES)}"
        else:
            # El orden de las llamadas a rng importa: cambiarlo altera todos los datos generados.
            prefix, surname = rng.choice(COMPANY_SUFFIXES), rng.choice(LAST_NAMES)
            name = f"{prefix} {surname} {rng.choice(['SA de CV', 'S de RL', 'SC'])}"
        email = f"cliente{i:04d}@ejemplo.com"
        signup = start - timedelta(days=rng.randint(0, 3 * 365))
        rows.append((name, email, city, region, segment, signup))
    return rows


def build_products() -> list[tuple]:
    rows = []
    for category, items, margin in CATALOG:
        for name, price in items:
            rows.append((name, category, money(price), money(price * (1 - margin))))
    return rows


def build_sales(rng: random.Random, n: int, start: date, end: date,
                customers: list[tuple], products: list[tuple]) -> list[tuple]:
    days = [start + timedelta(days=d) for d in range((end - start).days + 1)]
    day_weights = [SEASONALITY[d.month] * (1.15 if d.weekday() >= 5 else 1.0) for d in days]
    # Unos pocos clientes compran mucho más (distribución tipo Pareto).
    # Tope en 15 para que un solo cliente no acapare las ventas.
    segment_factor = {"Corporativo": 3.0, "Pyme": 1.5, "Consumidor": 1.0}
    customer_weights = [min(rng.paretovariate(1.5), 15.0) * segment_factor[c[4]] for c in customers]
    # Productos baratos se venden más seguido.
    base_product_weights = [1 / (float(p[2]) ** 0.35) for p in products]

    rows = []
    sale_days = rng.choices(days, weights=day_weights, k=n)
    for sale_date in sorted(sale_days):
        weights = [w * CATEGORY_SEASON_BOOST.get((p[1], sale_date.month), 1.0)
                   for w, p in zip(base_product_weights, products)]
        p_idx = rng.choices(range(len(products)), weights=weights, k=1)[0]
        c_idx = rng.choices(range(len(customers)), weights=customer_weights, k=1)[0]
        segment = customers[c_idx][4]
        unit_price = products[p_idx][2]
        max_qty = {"Consumidor": 3, "Pyme": 10, "Corporativo": 40}[segment]
        quantity = max(1, int(rng.triangular(1, max_qty, 1)))
        discount = Decimal("0")
        if sale_date.month in (11, 12) and rng.random() < 0.5:
            discount = Decimal(rng.choice(["0.10", "0.15", "0.20"]))
        elif segment == "Corporativo" and quantity >= 10:
            discount = Decimal(rng.choice(["0.05", "0.08", "0.12"]))
        elif rng.random() < 0.08:
            discount = Decimal("0.05")
        total = (unit_price * quantity * (1 - discount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        channel = "Distribuidor" if segment == "Corporativo" and rng.random() < 0.5 else weighted(rng, CHANNELS)
        rows.append((sale_date, c_idx + 1, p_idx + 1, quantity, unit_price, discount, total, channel))
    return rows


def connect():
    load_dotenv(ROOT / ".env")
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--customers", type=int, default=300)
    parser.add_argument("--sales", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    start, end = period()
    customers = build_customers(rng, args.customers, start)
    products = build_products()
    sales = build_sales(rng, args.sales, start, end, customers, products)

    conn = connect()
    try:
        with conn, conn.cursor() as cur:  # una sola transacción: todo o nada
            cur.execute(SCHEMA_SQL)
            execute_values(cur, "INSERT INTO customers (name, email, city, region, segment, signup_date) VALUES %s",
                           customers)
            execute_values(cur, "INSERT INTO products (name, category, unit_price, unit_cost) VALUES %s", products)
            execute_values(cur, "INSERT INTO sales (sale_date, customer_id, product_id, quantity, unit_price, "
                                "discount, total, channel) VALUES %s", sales, page_size=1000)
            cur.execute("SELECT COUNT(*), MIN(sale_date), MAX(sale_date), SUM(total) FROM sales")
            count, min_d, max_d, revenue = cur.fetchone()
    finally:
        conn.close()

    print(f"Clientes: {len(customers)} | Productos: {len(products)} | Ventas: {count}")
    print(f"Periodo: {min_d} a {max_d} | Ingresos totales: ${revenue:,.2f}")


if __name__ == "__main__":
    main()
