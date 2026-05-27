# Data Model Design Document (MODEL.md)

This document describes the relational database schema and architecture implemented in the Breathe ESG prototype. It outlines the strategies deployed to handle **multi-tenancy**, **Scope 1/2/3 categorization**, **immutable source tracking**, **unit normalization**, and **audit trails** necessary to satisfy compliance audits.

---

## 1. Relational Schema & Entity-Relationship Diagram

We chose a highly relational PostgreSQL-compatible structure (implemented with SQLite for this sandbox) to guarantee strict referential integrity, which is mandatory for financial and environmental carbon auditing.

```mermaid
erDiagram
    Tenant ||--o{ User : contains
    Tenant ||--o{ Facility : operates
    Tenant ||--o{ SAPPlantMapping : has
    Tenant ||--o{ UtilityMeter : has
    Tenant ||--o{ IngestionJob : triggers
    Tenant ||--o{ RawDataRow : stores
    Tenant ||--o{ ActivityData : aggregates
    
    Facility ||--o{ SAPPlantMapping : targets
    Facility ||--o{ UtilityMeter : targets
    Facility ||--o{ ActivityData : reports_for
    
    IngestionJob ||--o{ RawDataRow : lists
    RawDataRow ||--o{ ActivityData : normalizes_to
    
    EmissionFactor ||--o{ ActivityData : multiplies
    ActivityData ||--o{ AuditLog : records
    
    Tenant {
        uuid id PK
        string name
        string industry
        timestamp created_at
    }
    
    Facility {
        uuid id PK
        uuid tenant_id FK
        string name
        string region_or_country "DE | US | GB"
        string electrical_grid_region "GRID_DE | GRID_ERCOT | GRID_UK"
        timestamp created_at
    }
    
    SAPPlantMapping {
        uuid id PK
        uuid tenant_id FK
        string plant_code "e.g. DE01"
        uuid facility_id FK
    }
    
    UtilityMeter {
        uuid id PK
        uuid tenant_id FK
        string meter_number "e.g. MTR-DE-8012"
        string utility_provider
        uuid facility_id FK
    }

    IngestionJob {
        uuid id PK
        uuid tenant_id FK
        string source_type "SAP | UTILITY | TRAVEL"
        string file_name
        string status "success | completed_with_warnings | failed"
        json log_messages
        timestamp executed_at
    }

    RawDataRow {
        uuid id PK
        uuid tenant_id FK
        uuid job_id FK
        string source_type
        json raw_payload "Original fields"
        string validation_status "pending | failed | suspicious | approved"
        json validation_errors
        timestamp created_at
    }

    EmissionFactor {
        uuid id PK
        uuid tenant_id FK "Null for Global standard factors"
        string scope "Scope 1 | Scope 2 | Scope 3"
        string category "Fuel Combustion | Purchased Electricity | Travel"
        string item_key "DIESEL | GRID_ERCOT | FLIGHT_LONG | HOTEL_US"
        float factor "kg CO2e per unit"
        string unit "L | KWH | KM | ROOM_NIGHT"
        string source "US EPA 2024 | DEFRA 2024"
        timestamp created_at
    }

    ActivityData {
        uuid id PK
        uuid tenant_id FK
        uuid raw_row_id FK "Source tracking link"
        uuid facility_id FK "Resolved physical location"
        string scope "Scope 1 | Scope 2 | Scope 3"
        string category
        date start_date
        date end_date
        float original_value
        string original_unit
        float normalized_value
        string normalized_unit
        float calculated_emissions_tco2e
        uuid emission_factor_used_id FK
        string emission_factor_details "Details snapshot"
        string status "pending_review | suspicious | approved | rejected"
        text analyst_notes
        uuid approved_by_id FK "User link"
        timestamp approved_at
        boolean is_locked
        timestamp created_at
    }

    AuditLog {
        uuid id PK
        uuid tenant_id FK
        uuid activity_data_id FK
        uuid user_id FK
        string action "ingested | edited | approved | rejected"
        json before_state
        json after_state
        timestamp timestamp
    }
```

---

## 2. Core Architectural Decisions & Explanations

### A. Strict Multi-Tenancy
*   **The Design**: Every single model (except global seeded `EmissionFactor` libraries) contains an explicit `tenant` foreign key pointing to the `Tenant` model.
*   **Why**: Under carbon auditing, data leakage is an absolute red flag. Row-level multi-tenancy ensures that requests specify a tenant identifier (`X-Tenant-ID` header mapped in the frontend workspace switcher), preventing Tenant A from ever querying or modifying Tenant B's data.

### B. Original Source-of-Truth Tracking (Audit Integrity)
*   **The Design**: When files are streamed, the pipeline writes a permanent, immutable ledger record `RawDataRow` storing the exact JSON block uploaded. The normalized ledger record `ActivityData` carries an explicit foreign key `raw_row` pointing back to this original upload.
*   **Why**: Corporate sustainability analysts must defend calculations to external third-party auditors (e.g. PwC, EY). If an auditor asks "Where did this 1.2 tons of Scope 1 CO2e on April 15 originate?", the system can fetch the exact unedited raw SAP data payload (`MENGE`, `WERKS`, `MATXT`, `BUDAT`) side-by-side inside the analyst inspector.

### C. Scope 1, 2, and 3 Hierarchy
*   **Scope 1 (Direct)**: Direct combustion emissions. Created from SAP logs where descriptions map to fossil fuels (Diesel, Gasoline, Natural Gas).
*   **Scope 2 (Indirect)**: Electricity and heating purchases. Created from utility meters, split pro-rata across calendar months, and mapped to facility grid coordinates.
*   **Scope 3 (Value Chain)**: Upstream/Downstream. Flights (calculated via coordinates), hotels (room-nights by country), and generic procurement spend (EEIO dollar-intensity multipliers).

### D. Unit & Density Normalization Engine
*   **The Problem**: SAP exports contain incompatible raw units of measurement (Gallons, Cubic Feet, Barrels, Metric Tons).
*   **Our Solution**: The parser normalizes all activity values to standard Metric Units (`L` for fuels, `M3` for gases, `KWH` for electricity, `KM` for flights, and `ROOM_NIGHT` for hotels) before carbon multiplication. We embedded physical density and volume translation constants:
    *   `Gallons` to `Liters`: Multiplied by `3.78541`.
    *   `Barrels` to `Liters`: Multiplied by `158.987`.
    *   `Metric Tons (Diesel)` to `Liters`: Multiplied by `1197.6` based on average diesel density of `0.835 kg/L`.
    *   `Cubic Feet` to `Cubic Meters`: Multiplied by `0.0283168`.

### E. Fully Auditable Compliance Ledger & Locking
*   **The Design**: `ActivityData` rows maintain a `status` field (`pending_review`, `suspicious`, `approved`, `rejected`) and a boolean `is_locked`. When an analyst verifies a row and clicks "Approve", the record is marked `is_locked = True`, disabling subsequent edits at the REST API level.
*   **Audit Trail**: Every mutation triggers an `AuditLog` insert storing the logged user ID, timestamp, action type (`ingested`, `edited`, `approved`), and a before-and-after JSON snapshot of the state. Approved records show a timeline from ingestion to analyst sign-off inside the side-drawer.
