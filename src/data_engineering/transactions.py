import random
from datetime import date, timedelta

from src.data_engineering.config import (
    DatasetConfig,
    load_dataset_config,
)

from src.data_engineering.generator import (
    SyntheticDataGenerator,
)


REGION_DEMAND = {
    "North": 1.20,
    "South": 1.35,
    "East": 0.80,
    "West": 1.25,
    "Central": 0.70,
}


class TransactionGenerator:
    """Generate reproducible synthetic business transactions."""

    def __init__(self, config: DatasetConfig):
        self.config = config
        self.rng = random.Random(config.random_seed + 1)

    def date_weight(self, day: date) -> float:
        weight = 1.0

        if day.month in (10, 11):
            weight *= 1.8

        elif day.month == 12:
            weight *= 1.4

        if day.weekday() >= 5:
            weight *= 1.15

        if day.year == 2025:
            weight *= 1.12

        # Deliberate demand anomaly for future evaluation.
        if day.year == 2025 and day.month == 8:
            weight *= 0.35

        return weight

    def generate_order_dates(self) -> list[date]:
        duration = (
            self.config.end_date - self.config.start_date
        ).days + 1

        dates = [
            self.config.start_date + timedelta(days=i)
            for i in range(duration)
        ]

        weights = [
            self.date_weight(day)
            for day in dates
        ]

        selected = self.rng.choices(
            dates,
            weights=weights,
            k=self.config.order_count,
        )

        return sorted(selected)

    def generate_transactions(
        self,
        master_data: dict[str, list[dict]],
    ) -> dict[str, list[dict]]:

        self.rng.seed(self.config.random_seed + 1)

        customers = master_data["customers"]
        products = master_data["products"]
        warehouses = master_data["warehouses"]

        orders = []
        order_items = []
        payments = []
        shipments = []
        returns = []

        customer_weights = [
            REGION_DEMAND.get(customer["region"], 1.0)
            for customer in customers
        ]

        order_dates = self.generate_order_dates()

        selected_customers = self.rng.choices(
            customers,
            weights=customer_weights,
            k=self.config.order_count,
        )

        for order_id, order_date in enumerate(
            order_dates, start=1
        ):
            customer = selected_customers[order_id - 1]

            channel = self.rng.choice(
                self.config.sales_channels
            )

            matching_warehouses = [
                warehouse
                for warehouse in warehouses
                if warehouse["region"] == customer["region"]
            ]

            warehouse = self.rng.choice(
                matching_warehouses or warehouses
            )

            expected_delivery = (
                order_date
                + timedelta(days=self.rng.randint(3, 7))
            )

            outcome = self.rng.random()

            shipped_date = None
            actual_delivery = None

            if outcome < 0.06:
                order_status = "Cancelled"
                payment_status = "Failed"
                shipment_status = "Cancelled"

            elif outcome < 0.10:
                order_status = "Pending"
                payment_status = "Pending"
                shipment_status = "Pending"

            else:
                payment_status = "Paid"

                planned_ship_date = (
                    order_date
                    + timedelta(days=self.rng.randint(0, 2))
                )

                delay = self.rng.choices(
                    [-1, 0, 1, 2, 3, 5],
                    weights=[25, 55, 8, 6, 4, 2],
                    k=1,
                )[0]

                planned_delivery = max(
                    planned_ship_date,
                    expected_delivery + timedelta(days=delay),
                )

                if planned_ship_date > self.config.end_date:
                    order_status = "Pending"
                    shipment_status = "Pending"

                elif planned_delivery > self.config.end_date:
                    order_status = "Shipped"
                    shipment_status = "In Transit"
                    shipped_date = planned_ship_date

                else:
                    order_status = "Completed"
                    shipment_status = "Delivered"
                    shipped_date = planned_ship_date
                    actual_delivery = planned_delivery

            orders.append({
                "order_id": order_id,
                "customer_id": customer["customer_id"],
                "order_date": order_date.isoformat(),
                "region": customer["region"],
                "sales_channel": channel,
                "status": order_status,
            })

            item_count = self.rng.randint(
                self.config.min_items_per_order,
                self.config.max_items_per_order,
            )

            selected_products = self.rng.sample(
                products,
                k=item_count,
            )

            order_total = 0

            for product in selected_products:
                quantity = self.rng.choices(
                    [1, 2, 3, 4, 5],
                    weights=[55, 25, 12, 5, 3],
                    k=1,
                )[0]

                unit_price = product["selling_price_paise"]
                unit_cost = product["unit_cost_paise"]

                discount_percent = self.rng.choices(
                    [0, 5, 10, 15],
                    weights=[50, 25, 15, 10],
                    k=1,
                )[0]

                gross_amount = quantity * unit_price

                discount = (
                    gross_amount * discount_percent // 100
                )

                net_amount = gross_amount - discount

                order_total += net_amount

                item_id = len(order_items) + 1

                order_items.append({
                    "order_item_id": item_id,
                    "order_id": order_id,
                    "product_id": product["product_id"],
                    "quantity": quantity,
                    "unit_price_paise": unit_price,
                    "unit_cost_paise": unit_cost,
                    "discount_paise": discount,
                })

                if (
                    order_status == "Completed"
                    and self.rng.random() < 0.045
                ):
                    return_date = (
                        actual_delivery
                        + timedelta(days=self.rng.randint(1, 14))
                    )

                    if return_date <= self.config.end_date:
                        returned_quantity = self.rng.randint(
                            1, quantity
                        )

                        refund = (
                            net_amount * returned_quantity
                            // quantity
                        )

                        reason = self.rng.choice([
                            "Damaged product",
                            "Wrong item",
                            "Quality issue",
                            "Changed mind",
                            "Size mismatch",
                        ])

                        return_status = self.rng.choices(
                            ["Refunded", "Approved", "Requested", "Rejected"],
                            weights=[70, 15, 10, 5],
                            k=1,
                        )[0]

                        returns.append({
                            "return_id": len(returns) + 1,
                            "order_item_id": item_id,
                            "return_date": return_date.isoformat(),
                            "quantity": returned_quantity,
                            "refund_amount_paise": (
                                refund
                                if return_status == "Refunded"
                                else 0
                            ),
                            "reason": reason,
                            "status": return_status,
                        })

            payments.append({
                "payment_id": order_id,
                "order_id": order_id,
                "payment_date": order_date.isoformat(),
                "amount_paise": order_total,
                "payment_method": self.rng.choice(
                    self.config.payment_methods
                ),
                "status": payment_status,
            })

            shipments.append({
                "shipment_id": order_id,
                "order_id": order_id,
                "warehouse_id": warehouse["warehouse_id"],
                "shipped_date": (
                    shipped_date.isoformat()
                    if shipped_date else None
                ),
                "expected_delivery_date": (
                    expected_delivery.isoformat()
                ),
                "actual_delivery_date": (
                    actual_delivery.isoformat()
                    if actual_delivery else None
                ),
                "status": shipment_status,
            })

        return {
            "orders": orders,
            "order_items": order_items,
            "payments": payments,
            "shipments": shipments,
            "returns": returns,
        }

    def generate_full_dataset(self) -> dict[str, list[dict]]:
        master_data = SyntheticDataGenerator(
            self.config
        ).generate_master_data()

        transactions = self.generate_transactions(
            master_data
        )

        return {
            **master_data,
            **transactions,
        }


if __name__ == "__main__":
    config = load_dataset_config()

    generator = TransactionGenerator(config)

    data = generator.generate_full_dataset()

    print("===== COMPLETE DATASET GENERATION =====")

    for table, records in data.items():
        print(f"{table}: {len(records):,}")

    total = sum(
        len(records)
        for records in data.values()
    )

    print(f"\nTotal enterprise records: {total:,}")

    print("\n===== ORDER STATUS =====")

    from collections import Counter

    for status, count in sorted(
        Counter(
            row["status"]
            for row in data["orders"]
        ).items()
    ):
        print(f"{status}: {count:,}")

    print("\n===== PAYMENT STATUS =====")

    for status, count in sorted(
        Counter(
            row["status"]
            for row in data["payments"]
        ).items()
    ):
        print(f"{status}: {count:,}")

    print("\n===== SAMPLE ORDER =====")
    print(data["orders"][0])

    print("\n===== SAMPLE ORDER ITEM =====")
    print(data["order_items"][0])

    print("\nFull dataset generation completed.")
