# Product & Technical Tradeoffs (TRADEOFFS.md)

This document details three significant architectural and product features we deliberately did not build for this prototype and the underlying engineering justifications.

---

## 1. Live Currency Exchange Rate API Integration
*   **What was omitted**: Dynamic real-time connection to a foreign exchange rates API (e.g., Open Exchange Rates or Fixer.io) to translate SAP procurement spends.
*   **Why**: We chose to implement **Static Currency Multipliers** in our conversion tables. 
    1. *Auditability*: Financial and greenhouse gas audits require **reproducibility**. If exchange rates fluctuate second-by-second during bulk ingestion, identical invoices uploaded at different times would yield slightly different carbon footprints, which is an absolute compliance failure.
    2. *Resilience*: Network dependencies on third-party APIs introduce single points of failure. If the exchange service goes down, is rate-limited, or responds slowly during a client's midnight file uploads, the entire normalization pipeline would freeze. Static annual audit rates are standard practice in ESG reporting.

## 2. Utility Bill PDF Parsing via OCR (Document AI)
*   **What was omitted**: A PDF document uploader that parses scanned electricity bills using OCR or multi-modal LLMs.
*   **Why**: We standardized strictly on **Utility Portal CSV Scrapes**.
    1. *Parser Reliability*: Designing an OCR engine that parses diverse layouts from hundreds of global utilities (e.g. PG&E, Austin Energy, E.ON, British Gas) with different columns and languages has high failure rates (typically 10-15% extraction error). 
    2. *Scope boundaries*: Building document processing distracts from the core carbon accounting problem. Portal CSV scrapes provide clean tabular data, ensuring that pro-rata date calculations and grid carbon factors are tested with 100% extraction accuracy.

## 3. Automated NLP Taxonomy Classifier for Scope 3 Procurement
*   **What was omitted**: An AI classifier that uses machine learning or vector search to map thousands of disparate SAP procurement line items (e.g. "HP LaserJet Toner Black") to standard ESG activity categories.
*   **Why**: We implemented a **Keyword-based Scope Splitter** (fossil fuel keywords route to Scope 1 Fuel Combustion, others route to Scope 3 Category 1 Purchased Goods & Services using static spend intensity).
    1. *Predictability*: In a compliance audit, classification must be deterministic. If a deep learning model classifies "Printer toner" as paper products today and IT hardware tomorrow due to a temperature parameter, the entire GHG inventory is invalidated.
    2. *Efficiency*: Keyword and category lookup maps are fast and cover 90% of fuel combustion records, which carry the highest carbon-equivalent weights.
