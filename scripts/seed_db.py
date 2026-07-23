"""Seed the local/dev database with two sample stores, a menu, customers,
inventory, and policy docs so the agents have something real to talk about.

Run via `make seed` (docker-compose) or directly:
    DATABASE_URL=postgresql://savora:savora@localhost:5432/savora python -m scripts.seed_db

Embeddings here are deterministic pseudo-random vectors (hash of the text),
NOT real semantic embeddings — good enough to exercise the pgvector
plumbing end-to-end locally without calling an embeddings API. Swap
`fake_embedding()` for a real `voyageai`/`anthropic`/OpenAI embeddings call
before relying on RAG relevance in a real deployment.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import random

import asyncpg

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://savora:savora@localhost:5432/savora"
).replace("+asyncpg", "")

EMBEDDING_DIM = 1536


def fake_embedding(text: str) -> list[float]:
    seed = int(hashlib.sha256(text.encode()).hexdigest(), 16) % (2**32)
    rng = random.Random(seed)
    return [rng.uniform(-1, 1) for _ in range(EMBEDDING_DIM)]


STORES = [
    {"name": "Savora Downtown", "region": "US-West", "hours": {"mon-sun": "11:00-22:00"}},
    {"name": "Savora Riverside", "region": "US-East", "hours": {"mon-sun": "11:00-23:00"}},
]

MENU_TEMPLATE = [
    {"name": "Margherita Pizza", "description": "San Marzano tomato, fresh mozzarella, basil.", "base_price": 14.00, "allergens": ["gluten", "dairy"], "calories": 780},
    {"name": "Pepperoni Pizza", "description": "Classic pepperoni, mozzarella, tomato sauce.", "base_price": 15.50, "allergens": ["gluten", "dairy"], "calories": 900},
    {"name": "Caesar Salad", "description": "Romaine, parmesan, croutons, house Caesar dressing.", "base_price": 9.50, "allergens": ["dairy", "gluten", "egg"], "calories": 420},
    {"name": "Grilled Salmon", "description": "Herb-grilled salmon, seasonal vegetables.", "base_price": 22.00, "allergens": ["fish"], "calories": 560},
    {"name": "Pad Thai", "description": "Rice noodles, tofu, egg, peanuts, tamarind sauce.", "base_price": 13.50, "allergens": ["peanut", "egg", "soy"], "calories": 640},
    {"name": "Chocolate Lava Cake", "description": "Warm chocolate cake, molten center, vanilla ice cream.", "base_price": 8.00, "allergens": ["gluten", "dairy", "egg"], "calories": 510},
    {"name": "Garden Veggie Wrap", "description": "Grilled vegetables, hummus, spinach wrap.", "base_price": 10.50, "allergens": ["gluten"], "calories": 380},
    {"name": "Iced Matcha Latte", "description": "Ceremonial-grade matcha, oat milk, ice.", "base_price": 5.50, "allergens": [], "calories": 150},
]

CUSTOMERS = [
    {"email": "amelia@example.com", "phone": "415-555-0101", "loyalty_tier": "gold", "allergy_profile": ["peanut"]},
    {"email": "raj@example.com", "phone": "415-555-0102", "loyalty_tier": "standard", "allergy_profile": []},
    {"email": "sofia@example.com", "phone": "415-555-0103", "loyalty_tier": "silver", "allergy_profile": ["shellfish", "dairy"]},
]

POLICY_DOCS = [
    {
        "title": "Refund Policy",
        "body": (
            "Refunds up to $35 for order quality issues (cold food, wrong item, late "
            "delivery beyond 20 minutes of quoted ETA) may be issued without manager "
            "approval, provided the guest has not received more than 2 refunds in the "
            "trailing 30 days. Any complaint mentioning allergic reaction, illness, or "
            "a foreign object must be escalated to a shift manager immediately and is "
            "never auto-resolved, regardless of dollar amount."
        ),
    },
    {
        "title": "Allergy Safety Protocol",
        "body": (
            "Before confirming an order that contains an allergen on file for the "
            "guest, staff (or the ordering agent) must read back the specific "
            "allergen and obtain explicit confirmation the guest still wants the "
            "item. Never substitute an allergen-containing ingredient silently."
        ),
    },
    {
        "title": "Supplier Reordering Policy",
        "body": (
            "Kitchen staff (or the kitchen-ops agent) may auto-submit a supplier "
            "reorder up to $500 once on-hand inventory drops below its reorder "
            "point. Reorders above $500 additionally require the demand forecast "
            "to corroborate near-term need; otherwise queue for manager approval."
        ),
    },
]


async def main() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        store_ids = []
        for store in STORES:
            store_id = await conn.fetchval(
                "INSERT INTO stores (name, region, hours) VALUES ($1, $2, $3) RETURNING id",
                store["name"], store["region"], store["hours"],
            )
            store_ids.append(store_id)
            print(f"seeded store {store['name']} -> {store_id}")

        for store_id in store_ids:
            for item in MENU_TEMPLATE:
                item_id = await conn.fetchval(
                    """INSERT INTO menu_items (store_id, name, description, base_price, allergens, calories)
                       VALUES ($1, $2, $3, $4, $5, $6) RETURNING id""",
                    store_id, item["name"], item["description"], item["base_price"], item["allergens"], item["calories"],
                )
                embedding = fake_embedding(f"{item['name']} {item['description']}")
                await conn.execute(
                    "INSERT INTO menu_item_embeddings (item_id, embedding) VALUES ($1, $2)",
                    item_id, str(embedding),
                )

                sku = item["name"].lower().replace(" ", "_")
                await conn.execute(
                    """INSERT INTO inventory_items (store_id, sku, name, qty_on_hand, reorder_point, reorder_qty, use_by_date)
                       VALUES ($1, $2, $3, $4, $5, $6, CURRENT_DATE + INTERVAL '5 days')""",
                    store_id, sku, item["name"], 40, 10, 50,
                )
            print(f"seeded {len(MENU_TEMPLATE)} menu items + inventory for store {store_id}")

        for customer in CUSTOMERS:
            customer_id = await conn.fetchval(
                """INSERT INTO customers (email, phone, loyalty_tier, allergy_profile)
                   VALUES ($1, $2, $3, $4) RETURNING id""",
                customer["email"], customer["phone"], customer["loyalty_tier"], customer["allergy_profile"],
            )
            print(f"seeded customer {customer['email']} -> {customer_id}")

        for doc in POLICY_DOCS:
            doc_id = await conn.fetchval(
                "INSERT INTO policy_docs (title, body) VALUES ($1, $2) RETURNING id",
                doc["title"], doc["body"],
            )
            embedding = fake_embedding(doc["body"])
            await conn.execute(
                "INSERT INTO policy_embeddings (doc_id, embedding) VALUES ($1, $2)",
                doc_id, str(embedding),
            )
            print(f"seeded policy doc {doc['title']} -> {doc_id}")

        print("Seed complete.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
