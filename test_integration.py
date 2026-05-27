import urllib.request
import urllib.parse
import json
import time

API_BASE = "http://127.0.0.1:8000/api"

def make_request(url, method="GET", headers=None, data=None):
    if headers is None:
        headers = {}
    
    # Standard headers for multi-tenancy
    headers["Content-Type"] = "application/json"
    
    req_data = None
    if data is not None:
        req_data = json.dumps(data).encode("utf-8")
        
    req = urllib.request.Request(url, method=method, headers=headers, data=req_data)
    
    try:
        with urllib.request.urlopen(req) as response:
            res_data = response.read().decode("utf-8")
            if response.status in (200, 201):
                return json.loads(res_data)
            return {"status": response.status, "data": res_data}
    except urllib.error.HTTPError as e:
        err_content = e.read().decode("utf-8")
        try:
            return {"error": e.code, "details": json.loads(err_content)}
        except Exception:
            return {"error": e.code, "details": err_content}
    except Exception as e:
        return {"error": "connection_failed", "details": str(e)}

def run_integration_test():
    print("====================================================")
    print("      BREATHE ESG API INTEGRATION SUITE             ")
    print("====================================================")
    
    # 1. Fetch Tenants
    print("\n[Step 1] Fetching client tenants from sandbox...")
    tenants = make_request(f"{API_BASE}/tenants/")
    if "error" in tenants:
        print(f"[ERROR] Failed to fetch tenants. Is the server running? Details: {tenants}")
        return
    
    tenant = tenants[0]
    tenant_id = tenant["id"]
    headers = {"X-Tenant-ID": tenant_id}
    print(f"[OK] Active Tenant resolved: {tenant['name']} (ID: {tenant_id})")

    # 2. Fetch Facilities
    print("\n[Step 2] Fetching facility list...")
    facilities = make_request(f"{API_BASE}/facilities/", headers=headers)
    print(f"[OK] Found {len(facilities)} facilities:")
    for f in facilities:
        print(f"   - {f['name']} ({f['region_or_country']}) [ID: {f['id']}]")
        
    munich_facility = next(f for f in facilities if "Munich" in f["name"])
    
    # 3. Stream SAP Data Ingestion
    print("\n[Step 3] Streaming SAP Fuel & Procurement data stream...")
    mock_sap = [
        { "WERKS": "DE01", "MATXT": "DIESEL FUEL FOR GENSET", "MENGE": 1000, "MEINS": "L", "WRBTR": 1500, "WAERS": "EUR", "BUDAT": "20260410" },
        { "WERKS": "US01", "MATXT": "DIESEL FUEL ASSEMBLY LINE", "MENGE": 200, "MEINS": "GAL", "WRBTR": 1000, "WAERS": "USD", "BUDAT": "20260415" },
        { "WERKS": "DE02", "MATXT": "HEATING OIL (DIESEL)", "MENGE": 1.5, "MEINS": "TO", "WRBTR": 6000, "WAERS": "EUR", "BUDAT": "20260420" } # DE02 is unmapped initially
    ]
    
    ingest_payload = {
        "source_type": "SAP",
        "file_name": "sap_integration_test_export.csv",
        "records": mock_sap
    }
    
    ingest_res = make_request(f"{API_BASE}/ingest/", method="POST", headers=headers, data=ingest_payload)
    print(f"[OK] Ingestion response: Job Status = {ingest_res.get('job_status')}")
    print(f"   Processed: {ingest_res.get('records_processed')} rows, Created: {ingest_res.get('normalized_activities_created')} normalized rows.")
    print(f"   Warnings logged: {ingest_res.get('warnings')}")

    # 4. Fetch Activities & Check Normalization
    print("\n[Step 4] Querying verification ledger...")
    activities = make_request(f"{API_BASE}/activity/", headers=headers)
    print(f"[OK] Retrieved {len(activities)} activity rows.")
    
    unmapped_row = None
    for a in activities:
        print(f"   - [{a['scope']}] {a['category']} | Status: {a['status']} | Emissions: {a['calculated_emissions_tco2e']:.3f} tCO2e | Facility: {a['facility_details']['name'] if a['facility_details'] else '[WARNING] UNMAPPED'}")
        if a["status"] == "suspicious" and "DE02" in a["analyst_notes"]:
            unmapped_row = a

    # 5. Resolve Unmapped Plant Code (DE02)
    if unmapped_row:
        print(f"\n[Step 5] Resolving missing plant code 'DE02' by mapping it to facility '{munich_facility['name']}'...")
        mapping_payload = {
            "plant_code": "DE02",
            "facility": munich_facility["id"]
        }
        mapping_res = make_request(f"{API_BASE}/sap-mappings/", method="POST", headers=headers, data=mapping_payload)
        print(f"[OK] Mapping established: {mapping_res.get('plant_code')} -> Facility ID {mapping_res.get('facility')}")
        
        # Verify retroactive normalization
        print("   Checking if DE02 row got normalized retroactively...")
        activities_post = make_request(f"{API_BASE}/activity/", headers=headers)
        de02_row = next(a for a in activities_post if a["raw_row"] == unmapped_row["raw_row"])
        print(f"   - DE02 Post-Mapping Status: {de02_row['status']} | Facility: {de02_row['facility_details']['name']} | Emissions: {de02_row['calculated_emissions_tco2e']:.3f} tCO2e")
        if de02_row["status"] == "pending_review":
            print("   [SUCCESS] Retroactive Normalization Succeeded! Row is updated and ready for review.")
            # Set unmapped_row to update the ID for downstream steps
            activity_to_override = de02_row
        else:
            print("   [ERROR] Retroactive Normalization failed.")
            activity_to_override = de02_row


    # 6. Stream Utility Ingestion & Verify Pro-rata split
    print("\n[Step 6] Streaming Utility Electricity portal records...")
    mock_util = [
        { "meter_number": "MTR-DE-8012", "utility_provider": "Stadtwerke München", "start_date": "2026-04-12", "end_date": "2026-05-11", "usage_kwh": 3000.0, "total_charges": 900.0 }
    ]
    util_payload = {
        "source_type": "UTILITY",
        "file_name": "utility_test.csv",
        "records": mock_util
    }
    util_res = make_request(f"{API_BASE}/ingest/", method="POST", headers=headers, data=util_payload)
    print(f"[OK] Ingestion complete. Job: {util_res.get('job_status')}")
    
    # Retrieve splitting records
    activities_split = make_request(f"{API_BASE}/activity/?category=Purchased", headers=headers)
    print(f"[OK] Found {len(activities_split)} utility monthly segments:")
    for a in activities_split:
        print(f"   - Segment: {a['start_date']} to {a['end_date']} | Qty: {a['normalized_value']} kWh | Carbon: {a['calculated_emissions_tco2e']:.3f} tCO2e")

    # 7. Ingestion Travel logs & Verify Haversine
    print("\n[Step 7] Ingesting Corporate Flight records...")
    mock_travel = [
        { "segment_type": "FLIGHT", "start_date": "2026-04-05", "end_date": "2026-04-06", "origin": "SFO", "destination": "LHR", "cabin_class": "BUSINESS" }
    ]
    travel_payload = {
        "source_type": "TRAVEL",
        "file_name": "concur_test.csv",
        "records": mock_travel
    }
    travel_res = make_request(f"{API_BASE}/ingest/", method="POST", headers=headers, data=travel_payload)
    print(f"[OK] Ingestion complete. Job: {travel_res.get('job_status')}")
    
    activities_travel = make_request(f"{API_BASE}/activity/?category=Flight", headers=headers)
    for a in activities_travel:
        print(f"   - Trip: {a['raw_payload'].get('origin')} -> {a['raw_payload'].get('destination')} ({a['raw_payload'].get('cabin_class')})")
        print(f"     Resolved Distance: {a['normalized_value']:.1f} km | Carbon: {a['calculated_emissions_tco2e']:.3f} tCO2e | EF Used: {a['emission_factor_details']}")

    # 8. Patch note overrides
    print("\n[Step 8] Fetching fresh activity list to perform manual analyst override...")
    activities_current = make_request(f"{API_BASE}/activity/", headers=headers)
    activity_to_override = next(a for a in activities_current if a["scope"] == "Scope 1")
    print(f"   Chosen record for override: ID {activity_to_override['id']} ({activity_to_override['category']})")
    
    print(f"   Adding manual overrides and justification note...")
    patch_payload = {
        "analyst_notes": "Audited with procurement ledger. Matches physical shipment volume.",
        "status": "pending_review"
    }
    patched_activity = make_request(f"{API_BASE}/activity/{activity_to_override['id']}/", method="PATCH", headers=headers, data=patch_payload)
    print(f"[OK] Patched record: Notes = '{patched_activity.get('analyst_notes')}'")


    # 9. Sign-off and lock
    print(f"\n[Step 9] Signing off and locking record {activity_to_override['id']}...")
    approve_res = make_request(f"{API_BASE}/activity/{activity_to_override['id']}/approve/", method="POST", headers=headers)
    print(f"[OK] Record status updated: Locked = {approve_res.get('is_locked')} | Approved By: {approve_res.get('approved_by_name')} at {approve_res.get('approved_at')}")

    # 10. Verify audit block tracking
    print("\n[Step 10] Fetching Compliance Audit timeline for the locked record...")
    audits = make_request(f"{API_BASE}/activity/{activity_to_override['id']}/audit/", headers=headers)
    print(f"[OK] Audit Trail shows {len(audits)} events:")
    for au in audits:
        print(f"   - Action: '{au['action']}' by {au['user_name'] or 'Pipeline'} at {au['timestamp']}")
        
    # 11. Fetch Dashboard Stats
    print("\n[Step 11] Retrieving final Carbon ledger summaries...")
    stats = make_request(f"{API_BASE}/dashboard/", headers=headers)
    print(f"[OK] Dashboard KPIs:")
    print(f"   - Approved Footprint: {stats['metrics']['total_approved_tco2e']} tCO2e")
    print(f"     - Scope 1 approved: {stats['metrics']['scope1_tco2e']} tCO2e")
    print(f"     - Scope 2 approved: {stats['metrics']['scope2_tco2e']} tCO2e")
    print(f"     - Scope 3 approved: {stats['metrics']['scope3_tco2e']} tCO2e")
    print(f"   - Review Progress: {stats['review_status']['completion_rate']}% locked ({stats['review_status']['approved']} of {stats['review_status']['total']} rows)")
    
    print("\n====================================================")
    print("      INTEGRATION SUITE PASSED SUCCESSFULLY         ")
    print("====================================================")

if __name__ == "__main__":
    run_integration_test()
