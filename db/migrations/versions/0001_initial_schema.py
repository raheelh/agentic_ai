"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-01-15

Mirrors db/init.sql (the fast-bootstrap path used by local docker-compose).
This file is the source of truth for staging/production; init.sql is kept in
sync manually since it must remain a single plain .sql file for postgres's
docker-entrypoint-initdb.d mechanism.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS stores (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name TEXT NOT NULL,
    region TEXT NOT NULL,
    hours JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS customers (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email TEXT UNIQUE,
    phone TEXT,
    loyalty_tier TEXT NOT NULL DEFAULT 'standard',
    allergy_profile TEXT[] NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS menu_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    store_id UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    base_price NUMERIC(10, 2) NOT NULL,
    allergens TEXT[] NOT NULL DEFAULT '{}',
    calories INT,
    is_available BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS menu_item_embeddings (
    item_id UUID PRIMARY KEY REFERENCES menu_items(id) ON DELETE CASCADE,
    embedding vector(1536)
);

CREATE TABLE IF NOT EXISTS policy_docs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    title TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_embeddings (
    doc_id UUID PRIMARY KEY REFERENCES policy_docs(id) ON DELETE CASCADE,
    embedding vector(1536)
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    store_id UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    qty_on_hand NUMERIC(10, 2) NOT NULL DEFAULT 0,
    reorder_point NUMERIC(10, 2) NOT NULL DEFAULT 0,
    reorder_qty NUMERIC(10, 2) NOT NULL DEFAULT 0,
    use_by_date DATE,
    UNIQUE (store_id, sku)
);

CREATE TABLE IF NOT EXISTS orders (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    store_id UUID NOT NULL REFERENCES stores(id),
    customer_id UUID REFERENCES customers(id),
    channel TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'created',
    subtotal NUMERIC(10, 2) NOT NULL,
    discount_total NUMERIC(10, 2) NOT NULL DEFAULT 0,
    total NUMERIC(10, 2) NOT NULL,
    delivery_address TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS order_lines (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    menu_item_id UUID NOT NULL REFERENCES menu_items(id),
    quantity INT NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10, 2) NOT NULL,
    modifiers TEXT[] NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS reservations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    store_id UUID NOT NULL REFERENCES stores(id),
    customer_id UUID NOT NULL REFERENCES customers(id),
    party_time TIMESTAMPTZ NOT NULL,
    party_size INT NOT NULL CHECK (party_size > 0),
    status TEXT NOT NULL DEFAULT 'confirmed'
);

CREATE TABLE IF NOT EXISTS supplier_orders (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    inventory_item_id UUID NOT NULL REFERENCES inventory_items(id),
    qty NUMERIC(10, 2) NOT NULL,
    cost NUMERIC(10, 2) NOT NULL,
    status TEXT NOT NULL DEFAULT 'submitted',
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS deliveries (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id),
    courier_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    eta TIMESTAMPTZ,
    route JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS refunds (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES orders(id),
    amount NUMERIC(10, 2) NOT NULL,
    reason TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS feedback (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID REFERENCES orders(id),
    channel TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    sentiment_score NUMERIC(4, 3),
    category TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS escalations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID REFERENCES orders(id),
    store_id UUID REFERENCES stores(id),
    customer_id UUID REFERENCES customers(id),
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    assigned_to TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS guardrail_audit (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    service TEXT NOT NULL,
    action TEXT NOT NULL,
    allowed BOOLEAN NOT NULL,
    requires_human BOOLEAN NOT NULL,
    reason TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    trace_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_orders_store_created ON orders (store_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_inventory_store_sku ON inventory_items (store_id, sku);
CREATE INDEX IF NOT EXISTS idx_menu_items_store ON menu_items (store_id);
CREATE INDEX IF NOT EXISTS idx_escalations_status ON escalations (status);
CREATE INDEX IF NOT EXISTS idx_refunds_order ON refunds (order_id);

CREATE INDEX IF NOT EXISTS idx_menu_item_embeddings_ivfflat
    ON menu_item_embeddings USING ivfflat (embedding vector_cosine_ops) WITH (lists = 10);
CREATE INDEX IF NOT EXISTS idx_policy_embeddings_ivfflat
    ON policy_embeddings USING ivfflat (embedding vector_cosine_ops) WITH (lists = 10);
"""

_DOWNGRADE_SQL = """
DROP TABLE IF EXISTS guardrail_audit;
DROP TABLE IF EXISTS escalations;
DROP TABLE IF EXISTS feedback;
DROP TABLE IF EXISTS refunds;
DROP TABLE IF EXISTS deliveries;
DROP TABLE IF EXISTS supplier_orders;
DROP TABLE IF EXISTS reservations;
DROP TABLE IF EXISTS order_lines;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS inventory_items;
DROP TABLE IF EXISTS policy_embeddings;
DROP TABLE IF EXISTS policy_docs;
DROP TABLE IF EXISTS menu_item_embeddings;
DROP TABLE IF EXISTS menu_items;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS stores;
"""


def upgrade() -> None:
    op.execute(_SCHEMA_SQL)


def downgrade() -> None:
    op.execute(_DOWNGRADE_SQL)
