# Data Sources & Research (SOURCES.md)

This document presents the real-world research behind our three data sources, the structure of the mocked sample datasets, and an honest analysis of what would break in a production deployment.

---

## 1. SAP Fuel & Procurement Data

### A. Real-world Format Researched
Sustainability departments rarely get clean APIs to client SAP instances due to firewall rules. Instead, they are handed manual ALV (ABAP List Viewer) Grid spreadsheets exported from SAP transaction modules like **SAP MM (Materials Management)** or **SAP FI (Financial Accounting)**. 
*   *Key Columns*: `WERKS` (Plant/Facility), `MATNR` (Material ID), `MATXT` (Material Description), `MENGE` (Quantity), `MEINS` (Base Unit of Measure), `WRBTR` (Spend Value), `WAERS` (Currency), and `BUDAT` (Posting Date).
*   *German Technical Headings*: Traditional SAP ALV sheets often default to German headers depending on localized ERP installations.

### B. What our Sample Data Looks Like & Why
Our sandbox mock dataset mimics this ERP export style:
```json
{ 
  "WERKS": "DE01", 
  "MATXT": "DIESEL FUEL FOR GENERATOR", 
  "MENGE": 2400.0, 
  "MEINS": "L", 
  "WRBTR": 3200, 
  "WAERS": "EUR", 
  "BUDAT": "20260410" 
}
```
*   *Why*: It tests:
    1. German and abbreviations parsing (`WERKS`, `MENGE`, `BUDAT`).
    2. Date conversions from the compressed SAP format (`20260410` -> `YYYY-MM-DD`).
    3. Volume and weight conversions: We seeded a Gallon row (`GAL`) and a Metric Ton (`TO`) row to verify that the normalization engine converts them securely to Liters.
    4. Unmapped Facility Exceptions: The sample includes plant `DE02`, which is intentionally unmapped to test the UI's retroactive facility mapper modal.

### C. What Breaks in Production
*   **Custom UOM codes**: Clients configure custom internal abbreviations for units in SAP (e.g. `DRM` for drums, `CRT` for crates, `TK` for trucks). The parser will mark these as Suspicious (Inconsistent UOM) unless analysts map conversions for them.
*   **ERP Text Updates**: A purchase order description changing from `"DIESEL FUEL"` to `"DIESEL SYS REINIGUNG"` (cleaner) will cause the parser to classify it as general procurement Scope 3 spend instead of Scope 1 Fuel Combustion unless AI categorizers are implemented.

---

## 2. Utility Electricity Data

### A. Real-world Format Researched
Commercial facilities teams obtain electricity data by downloading CSV spreadsheets from utility account portals (e.g. Pacific Gas & Electric, National Grid, Consolidated Edison).
*   *Key Columns*: `Meter ID`, `Account Number`, `Service Start Date`, `Service End Date`, `Usage (kWh)`, and `Total Current Charges`.
*   *Key Challenge*: Billing periods do not match calendar reporting months. A bill spans from the 12th of one month to the 11th of the next.

### B. What our Sample Data Looks Like & Why
Our portal CSV scrape contains:
```json
{
  "meter_number": "MTR-DE-8012",
  "utility_provider": "Stadtwerke München",
  "start_date": "2026-04-12",
  "end_date": "2026-05-11",
  "usage_kwh": 14500.0,
  "total_charges": 4200.0
}
```
*   *Why*: It tests:
    1. **Pro-rata Split Calculations**: Verifies that the parser splits the 14,500 kWh pro-rata based on calendar billing days (April gets 19 days, May gets 11 days).
    2. **Grid intensity multipliers**: Links `MTR-DE-8012` to Munich HQ, triggering the German grid factor multiplier (`GRID_DE`).
    3. **Volume anomalies**: Includes a record with 115,000 kWh, which triggers a high-consumption warning badge in the review panel.

### C. What Breaks in Production
*   **Physical Meter Swaps**: When a utility physically replaces a meter at a site, the Meter ID changes. If the mapping registry is not updated, subsequent data streams will show unmapped errors and fail to calculate grid coefficients.
*   **Estimated Bills**: Utilities frequently bill on "estimated usage" when physical meter readings fail. These are later adjusted by credit rows in subsequent statements, leading to duplicate or negative usage figures.

---

## 3. Corporate Travel Data

### A. Real-world Format Researched
Platform APIs and reports from corporate travel management providers like **SAP Concur** or **Navan**.
*   *Key Columns*: `Booking ID`, `Segment Type` (`FLIGHT` | `HOTEL` | `CAR`), `Start Date`, `End Date`, `Origin Code` (IATA airport), `Destination Code`, `Cabin Class` (Economy, Business, First), and `Hotel Nights`.
*   *Distance Challenge*: Reports rarely calculate flight distance.

### B. What our Sample Data Looks Like & Why
Our travel log sample includes:
```json
{
  "segment_type": "FLIGHT",
  "start_date": "2026-04-05",
  "end_date": "2026-04-06",
  "origin": "SFO",
  "destination": "LHR",
  "cabin_class": "BUSINESS"
}
```
*   *Why*: It tests:
    1. **Haversine Distance Solver**: Looks up coordinate vectors for `SFO` and `LHR` and calculates 8,612 km distance automatically.
    2. **Weight multipliers**: Applies `1.5x` business class emission factor penalties.
    3. **Hotel coordinates**: Maps country hotels (e.g. London, UK) to national indexes.
    4. **Unmapped Exceptions**: Includes a flight with invalid airport code `XYZ` which flags the row as suspicious.

### C. What Breaks in Production
*   **Multi-leg flight bookings**: If a corporate flight goes SFO -> LHR -> SIN but is exported as a single record `SFO -> SIN`, the Haversine solver calculates direct Great Circle distance, under-accounting for the extra takeoff emissions and detours of individual legs.
*   **Charter flights & Private strips**: Executive or specialized travel using private, local, or military airfields whose codes are absent in standard IATA dictionaries.
