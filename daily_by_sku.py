"""Отчёт «артикул – день» по выгрузке заказов.

Читает пути из config.py, считает по каждому артикулу и дню число заказов
и выручку по выкупленным заказам, сохраняет daily_by_sku.csv.

Запуск: python daily_by_sku.py
"""

import csv
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import config

PROJECT_DIR = Path(__file__).parent
REPORT_NAME = "daily_by_sku.csv"
REQUIRED_COLUMNS = ["order_id", "order_date", "sku", "quantity", "price", "status"]
# Варианты написания статусов, которые встречаются в выгрузках
STATUS_ALIASES = {"canceled": "cancelled"}
KNOWN_STATUSES = {"delivered", "cancelled"}


def load_paths() -> tuple[Path, Path]:
    """Пути из config.py. Относительные пути считаются от папки проекта, пустая папка — сама папка проекта."""
    input_path = PROJECT_DIR / config.raw_sales
    output_dir = PROJECT_DIR / (config.path_to_save or ".")
    return input_path, output_dir / REPORT_NAME


def normalize_status(value: str) -> str:
    status = value.strip().lower()
    return STATUS_ALIASES.get(status, status)


def read_orders(path: Path) -> tuple[list[dict], dict]:
    """Читает выгрузку, чистит значения и убирает повторы заказов.

    Возвращает список уникальных заказов и статистику по найденным проблемам.
    """
    stats = defaultdict(int)
    warnings = []
    orders = {}  # order_id -> заказ; первая встреченная строка побеждает

    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f"В файле {path} нет колонок: {', '.join(missing)}")

        for line_no, row in enumerate(reader, start=2):  # строка 1 — заголовки
            stats["rows"] += 1
            raw_status = row["status"]
            row = {k: (row[k] or "").strip() for k in REQUIRED_COLUMNS}
            row["status"] = normalize_status(raw_status)
            if row["status"] != raw_status:
                stats["status_fixed"] += 1

            try:
                date.fromisoformat(row["order_date"])
            except ValueError:
                warnings.append(f"строка {line_no}: непонятная дата {row['order_date']!r} — строка пропущена")
                continue

            if row["status"] not in KNOWN_STATUSES:
                warnings.append(f"строка {line_no}: неизвестный статус {raw_status!r} — заказ учтён без выручки")

            previous = orders.get(row["order_id"])
            if previous is not None:
                stats["duplicates"] += 1
                if previous != row:
                    warnings.append(f"строка {line_no}: заказ {row['order_id']} повторяется с другими данными — "
                                    "оставлена первая строка")
                continue
            orders[row["order_id"]] = row

    return list(orders.values()), {**stats, "warnings": warnings}


def order_revenue(order: dict, warnings: list) -> Decimal:
    """Выручка заказа: quantity × price для выкупленных, 0 для остальных."""
    if order["status"] != "delivered":
        return Decimal(0)
    try:
        return int(order["quantity"]) * Decimal(order["price"])
    except (ValueError, InvalidOperation):
        warnings.append(f"заказ {order['order_id']}: не удалось посчитать выручку "
                        f"(quantity={order['quantity']!r}, price={order['price']!r}) — учтён без выручки")
        return Decimal(0)


def build_report(orders: list[dict], warnings: list) -> list[dict]:
    daily = defaultdict(lambda: {"orders": 0, "revenue": Decimal(0)})
    for order in orders:
        cell = daily[(order["sku"], order["order_date"])]
        cell["orders"] += 1
        cell["revenue"] += order_revenue(order, warnings)
    return [{"sku": sku, "order_date": day, **values} for (sku, day), values in sorted(daily.items())]


def write_report(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["sku", "order_date", "orders", "revenue"])
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    input_path, output_path = load_paths()
    if not input_path.exists():
        sys.exit(f"Не найден файл с данными: {input_path}")

    orders, stats = read_orders(input_path)
    warnings = stats["warnings"]
    report = build_report(orders, warnings)
    write_report(report, output_path)

    print(f"Прочитано строк:          {stats['rows']}")
    print(f"Удалено повторов заказов: {stats['duplicates']}")
    print(f"Исправлено статусов:      {stats['status_fixed']}")
    print(f"Уникальных заказов:       {sum(r['orders'] for r in report)}")
    print(f"Выручка, руб.:            {sum(r['revenue'] for r in report)}")
    print(f"Строк в отчёте:           {len(report)}")
    if warnings:
        print(f"\nПредупреждения ({len(warnings)}):")
        for w in warnings:
            print("  -", w)
    print(f"\nОтчёт сохранён: {output_path}")


if __name__ == "__main__":
    main()
