import random
from datetime import timedelta

from src.data_engineering.config import (
    DatasetConfig,
    load_dataset_config,
)


REGION_CITIES = {
    "North": ["Delhi", "Jaipur", "Lucknow", "Chandigarh"],
    "South": ["Hyderabad", "Bengaluru", "Chennai", "Kochi"],
    "East": ["Kolkata", "Bhubaneswar", "Patna", "Ranchi"],
    "West": ["Mumbai", "Pune", "Ahmedabad", "Surat"],
    "Central": ["Bhopal", "Indore", "Nagpur", "Raipur"],
}


PRODUCT_CATALOG = {
    "Electronics": (
        ["Headphones", "Keyboard", "Monitor", "Speaker", "Power Bank"],
        500, 35000,
    ),
    "Fashion": (
        ["T-Shirt", "Jeans", "Jacket", "Shoes", "Shirt"],
        300, 5000,
    ),
    "Home and Kitchen": (
        ["Cookware", "Mixer", "Kettle", "Dinner Set", "Storage Box"],
        200, 8000,
    ),
    "Sports and Fitness": (
        ["Dumbbell", "Yoga Mat", "Football", "Resistance Band"],
        200, 6000,
    ),
    "Beauty and Personal Care": (
        ["Shampoo", "Face Wash", "Moisturizer", "Perfume"],
        100, 3000,
    ),
    "Books and Stationery": (
        ["Notebook", "Pen Set", "Textbook", "Planner"],
        50, 1500,
    ),
    "Automotive": (
        ["Car Cover", "Air Filter", "Wiper Blade", "Tyre Inflator"],
        200, 12000,
    ),
    "Grocery": (
        ["Rice Pack", "Cooking Oil", "Tea Pack", "Snack Box"],
        50, 1500,
    ),
    "Furniture": (
        ["Office Chair", "Study Table", "Bookshelf", "Coffee Table"],
        1000, 30000,
    ),
    "Accessories": (
        ["Wallet", "Backpack", "Watch", "Sunglasses"],
        200, 5000,
    ),
}


class SyntheticDataGenerator:
    """Generate reproducible fictional enterprise records."""

    def __init__(self, config: DatasetConfig):
        self.config = config
        self.rng = random.Random(config.random_seed)

    def city_for_region(self, region: str) -> str:
        cities = REGION_CITIES.get(region, [f"{region} City"])
        return self.rng.choice(cities)

    def generate_categories(self) -> list[dict]:
        return [
            {
                "category_id": index,
                "category_name": name,
            }
            for index, name in enumerate(
                self.config.categories, start=1
            )
        ]

    def generate_customers(self) -> list[dict]:
        customers = []

        for customer_id in range(
            1, self.config.customer_count + 1
        ):
            region = self.rng.choice(self.config.regions)

            registration_date = (
                self.config.start_date
                - timedelta(days=self.rng.randint(0, 730))
            )

            customers.append({
                "customer_id": customer_id,
                "customer_name": f"Synthetic Customer {customer_id:05d}",
                "city": self.city_for_region(region),
                "region": region,
                "segment": self.rng.choice(
                    self.config.customer_segments
                ),
                "registration_date": registration_date.isoformat(),
            })

        return customers

    def generate_suppliers(self) -> list[dict]:
        suppliers = []

        for supplier_id in range(
            1, self.config.supplier_count + 1
        ):
            region = self.rng.choice(self.config.regions)

            suppliers.append({
                "supplier_id": supplier_id,
                "supplier_name": f"Synthetic Supplier {supplier_id:03d}",
                "city": self.city_for_region(region),
                "lead_time_days": self.rng.randint(2, 21),
                "reliability_score": round(
                    self.rng.uniform(65, 99.5), 2
                ),
            })

        return suppliers

    def generate_products(
        self,
        categories: list[dict],
        suppliers: list[dict],
    ) -> list[dict]:
        products = []

        for product_id in range(
            1, self.config.product_count + 1
        ):
            category = categories[
                (product_id - 1) % len(categories)
            ]

            supplier = self.rng.choice(suppliers)

            names, minimum, maximum = PRODUCT_CATALOG.get(
                category["category_name"],
                ([category["category_name"]], 100, 5000),
            )

            base_name = self.rng.choice(names)

            selling_price = (
                self.rng.randint(minimum, maximum) * 100
            )

            cost_percentage = self.rng.randint(45, 85)

            unit_cost = (
                selling_price * cost_percentage // 100
            )

            products.append({
                "product_id": product_id,
                "sku": f"NR-{product_id:05d}",
                "product_name": f"{base_name} Model {product_id:03d}",
                "category_id": category["category_id"],
                "supplier_id": supplier["supplier_id"],
                "unit_cost_paise": unit_cost,
                "selling_price_paise": selling_price,
                "active": 1,
            })

        return products

    def generate_warehouses(self) -> list[dict]:
        warehouses = []

        for warehouse_id in range(
            1, self.config.warehouse_count + 1
        ):
            region = self.config.regions[
                (warehouse_id - 1) % len(self.config.regions)
            ]

            city = self.city_for_region(region)

            warehouses.append({
                "warehouse_id": warehouse_id,
                "warehouse_name": (
                    f"NovaRetail {region} Hub {warehouse_id:02d}"
                ),
                "city": city,
                "region": region,
            })

        return warehouses

    def generate_inventory(
        self,
        products: list[dict],
        warehouses: list[dict],
    ) -> list[dict]:
        inventory = []

        for product in products:
            for warehouse in warehouses:
                reorder_level = self.rng.randint(10, 40)

                probability = self.rng.random()

                if probability < 0.05:
                    quantity = 0

                elif probability < 0.20:
                    quantity = self.rng.randint(
                        1, reorder_level - 1
                    )

                elif probability < 0.90:
                    quantity = self.rng.randint(
                        reorder_level, reorder_level * 5
                    )

                else:
                    quantity = self.rng.randint(
                        reorder_level * 6,
                        reorder_level * 12,
                    )

                inventory.append({
                    "inventory_id": len(inventory) + 1,
                    "product_id": product["product_id"],
                    "warehouse_id": warehouse["warehouse_id"],
                    "quantity_on_hand": quantity,
                    "reorder_level": reorder_level,
                    "last_updated": self.config.end_date.isoformat(),
                })

        return inventory

    def generate_master_data(self) -> dict[str, list[dict]]:
        self.rng.seed(self.config.random_seed)

        categories = self.generate_categories()
        customers = self.generate_customers()
        suppliers = self.generate_suppliers()
        products = self.generate_products(categories, suppliers)
        warehouses = self.generate_warehouses()
        inventory = self.generate_inventory(products, warehouses)

        return {
            "categories": categories,
            "customers": customers,
            "suppliers": suppliers,
            "products": products,
            "warehouses": warehouses,
            "inventory": inventory,
        }


if __name__ == "__main__":
    config = load_dataset_config()

    generator = SyntheticDataGenerator(config)

    data = generator.generate_master_data()

    print("===== MASTER DATA GENERATION =====")

    for table, records in data.items():
        print(f"{table}: {len(records):,}")

    total = sum(len(records) for records in data.values())

    print(f"\nTotal master records: {total:,}")

    inventory = data["inventory"]

    stockouts = sum(
        row["quantity_on_hand"] == 0
        for row in inventory
    )

    low_stock = sum(
        0 < row["quantity_on_hand"] < row["reorder_level"]
        for row in inventory
    )

    print(f"Out-of-stock records: {stockouts}")
    print(f"Low-stock records: {low_stock}")

    print("\n===== SAMPLE PRODUCT =====")
    print(data["products"][0])

    print("\nMaster data generation completed.")
