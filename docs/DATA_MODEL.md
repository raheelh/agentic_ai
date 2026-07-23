# Data model

Postgres is the system of record (`db/init.sql` + Alembic migrations in
`db/migrations`). Core tables:

```mermaid
erDiagram
    STORES ||--o{ MENU_ITEMS : offers
    STORES ||--o{ INVENTORY_ITEMS : stocks
    STORES ||--o{ ORDERS : receives
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_LINES : contains
    MENU_ITEMS ||--o{ ORDER_LINES : referenced_by
    ORDERS ||--o| DELIVERIES : fulfilled_by
    ORDERS ||--o{ REFUNDS : may_have
    CUSTOMERS ||--o{ RESERVATIONS : books
    STORES ||--o{ RESERVATIONS : hosts
    INVENTORY_ITEMS ||--o{ SUPPLIER_ORDERS : replenished_by
    MENU_ITEMS ||--o{ MENU_ITEM_EMBEDDINGS : embedded_as
    POLICY_DOCS ||--o{ POLICY_EMBEDDINGS : embedded_as
    ORDERS ||--o{ ESCALATIONS : may_raise
    ORDERS ||--o{ FEEDBACK : receives

    STORES {
        uuid id PK
        text name
        text region
        jsonb hours
    }
    MENU_ITEMS {
        uuid id PK
        uuid store_id FK
        text name
        text description
        numeric base_price
        text[] allergens
        int calories
        bool is_available
    }
    MENU_ITEM_EMBEDDINGS {
        uuid item_id FK
        vector embedding "pgvector, 1536-dim"
    }
    INVENTORY_ITEMS {
        uuid id PK
        uuid store_id FK
        text sku
        text name
        numeric qty_on_hand
        numeric reorder_point
        numeric reorder_qty
        date use_by_date
    }
    CUSTOMERS {
        uuid id PK
        text email
        text phone
        text loyalty_tier
        jsonb allergy_profile
    }
    ORDERS {
        uuid id PK
        uuid store_id FK
        uuid customer_id FK
        text channel
        text status
        numeric subtotal
        numeric discount_total
        numeric total
        timestamptz created_at
    }
    ORDER_LINES {
        uuid id PK
        uuid order_id FK
        uuid menu_item_id FK
        int quantity
        numeric unit_price
        text[] modifiers
    }
    RESERVATIONS {
        uuid id PK
        uuid store_id FK
        uuid customer_id FK
        timestamptz party_time
        int party_size
        text status
    }
    SUPPLIER_ORDERS {
        uuid id PK
        uuid inventory_item_id FK
        numeric qty
        numeric cost
        text status
        text created_by "agent:kitchen-ops | human:<user>"
    }
    DELIVERIES {
        uuid id PK
        uuid order_id FK
        text courier_id
        text status
        timestamptz eta
        jsonb route
    }
    REFUNDS {
        uuid id PK
        uuid order_id FK
        numeric amount
        text reason
        text decided_by "agent:guest-care | human:<user>"
    }
    FEEDBACK {
        uuid id PK
        uuid order_id FK
        text channel
        text raw_text
        numeric sentiment_score
        text category
    }
    ESCALATIONS {
        uuid id PK
        uuid order_id FK
        text reason
        text status
        text assigned_to
        timestamptz created_at
    }
    POLICY_DOCS {
        uuid id PK
        text title
        text body
    }
    POLICY_EMBEDDINGS {
        uuid doc_id FK
        vector embedding "pgvector, 1536-dim"
    }
```

## Event schemas (Kafka)

Defined once as Pydantic models in `shared/savora_common/events/schemas.py` and
serialized as JSON with a `schema_version` field so consumers can evolve
independently. Topics:

| Topic | Producer(s) | Consumer(s) | Payload |
|---|---|---|---|
| `orders.events` | guest-experience-agent | kitchen-ops-agent, logistics-agent | `OrderCreated`, `OrderReady`, `OrderCancelled` |
| `inventory.events` | kitchen-ops-agent | pricing-promo-agent | `InventoryLow`, `InventoryNearExpiry`, `SupplierOrderPlaced` |
| `feedback.events` | api-gateway, guest-experience-agent | guest-care-agent | `FeedbackReceived` |
| `delivery.events` | logistics-agent | guest-experience-agent (notifications) | `DeliveryAssigned`, `DeliveryStatusChanged` |

All events carry `event_id`, `occurred_at`, `store_id`, and a `trace_id` that is the
same OpenTelemetry trace id used on the originating HTTP request, so a single order
can be followed end-to-end across services in Grafana/Tempo.
