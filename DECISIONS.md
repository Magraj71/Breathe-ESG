# Architectural Decisions & Ambiguities Resolved (DECISIONS.md)

This document maps out the ambiguities resolved during development, justifications for our technical selections, the specific scopes of the source systems handled, and strategic questions prepared for the Product Manager.

---

## 1. Ambiguities Resolved & Justifications

### A. SAP Fuel & Procurement Ingestion
*   **Ambiguity**: SAP has dozens of integration interfaces (OData APIs, BAPIs, flat file ALV exports, IDocs). What subset should we support?
*   **Resolution**: We chose **CSV ALV Grid Exports** with German headers (`WERKS`, `MENGE`, `MEINS`, `WRBTR`, `WAERS`, `BUDAT`). In real-world enterprise onboarding, getting direct API access to SAP systems takes months of security clearance. Sustainability teams are practically always handed flat CSV reports exported by the finance or procurement department.
*   **Ignored**: Complex material hierarchies (inventory ledger MSEG tables) and multi-currency exchange rate tables. We implemented a static currency conversion factor (e.g. `USD -> EUR`) for procurement records.

### B. Utility billing periods vs. Calendar reporting
*   **Ambiguity**: Utility bill cycles rarely match calendar reporting boundaries. How do we normalize usage?
*   **Resolution**: We implemented **Pro-rata Calendar Splitting**. For a billing cycle spanning multiple months (e.g., April 12 to May 11), we compute the daily average (`Usage / Days`). We then distribute usage to each month based on the exact number of billing days falling in that month.
*   **Ignored**: Tiered utility rate structures, peak-demand tariffs, and reactive power parameters. We focused strictly on total active energy consumed (`kWh`), which is the sole parameters required for Scope 2 carbon accounting.

### C. Travel Platform Flight details
*   **Ambiguity**: Concur and Navan data exports frequently omit flight distances, providing only IATA airport codes (e.g., `SFO -> LHR`).
*   **Resolution**: We implemented the **Haversine Great Circle Distance Formula** with an embedded high-priority coordinate lookup dictionary of major global corporate hubs.
*   **Ignored**: Ground transport details like rail vs bus fuel types, specific aircraft models (turboprops vs long-haul jets), and taxi/takeoff idling fuel constants. We mapped flights to standard DEFRA haul distance brackets (Short, Medium, Long) with cabin class weight multipliers (e.g., Business class has 1.5x larger footprint than Economy due to seating area allocation).

---

## 2. Questions for the Product Manager (PM)

If we were collaborating on this onboarding sprint, we would align on these three critical product design questions:

> [!IMPORTANT]
> **1. Re-activation / Unlocking of Locked Audits**
> *Product Query*: Once a row is "Approved & Locked for Audit", should we permit admins to unlock it with a mandatory audit-reason note, or should it be permanently read-only?
> *Our Choice*: We chose to strictly lock records to read-only in the UI, logging all transactions. However, the database schema supports unlocking via custom superuser actions to handle late-cycle revisions.
>
> **2. Handling of Non-Standard Units in SAP**
> *Product Query*: If a client company purchases fuel in non-standard units (e.g. "drums", "trucks", or local volume codes), should the pipeline automatically reject the row, or route it to a "Pending Manual Density Input" queue?
> *Our Choice*: We flag unmappable units as **Suspicious (Inconsistent UOM)** and direct them to the analyst review board, allowing manual correction without halting file parsing.
>
> **3. Retroactive Facility Re-Mapping**
> *Product Query*: When an analyst maps an unmapped SAP Plant code `DE02` to a facility post-upload, should the system retroactively re-normalize all previous rows associated with that plant?
> *Our Choice*: We built a retroactive normalization engine! When a mapping is saved, the Django backend automatically queries pending suspicious rows for that code, removes the unmapped placeholders, runs standard carbon normalization, and updates the status to pending review!
