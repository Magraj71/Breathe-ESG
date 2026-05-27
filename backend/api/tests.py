from django.test import TestCase
from datetime import date
from django.contrib.auth.models import User
from api.models import Tenant, Facility, SAPPlantMapping, UtilityMeter, EmissionFactor, IngestionJob, RawDataRow, ActivityData
from api.parsers.sap_parser import parse_sap_row
from api.parsers.utility_parser import parse_utility_row
from api.parsers.travel_parser import parse_travel_row, haversine_distance

class ESGParserTests(TestCase):
    def setUp(self):
        # Set up tenant and base objects
        self.tenant = Tenant.objects.create(name="Siemens Test", industry="Manufacturing")
        self.other_tenant = Tenant.objects.create(name="Acme Corp", industry="Toys")
        
        # Facilities
        self.de_facility = Facility.objects.create(
            tenant=self.tenant,
            name="Berlin HQ",
            region_or_country="DE",
            electrical_grid_region="GRID_DE"
        )
        self.us_facility = Facility.objects.create(
            tenant=self.tenant,
            name="Austin Assembly",
            region_or_country="US",
            electrical_grid_region="GRID_ERCOT"
        )
        
        # Mappings
        SAPPlantMapping.objects.create(tenant=self.tenant, plant_code="DE01", facility=self.de_facility)
        UtilityMeter.objects.create(tenant=self.tenant, meter_number="MTR-800", utility_provider="Stadtwerke", facility=self.de_facility)
        
        # Seed Emission Factors
        EmissionFactor.objects.create(
            scope="Scope 1", category="Fuel Combustion", item_key="DIESEL",
            factor=2.68, unit="L", source="US EPA 2024"
        )
        EmissionFactor.objects.create(
            scope="Scope 2", category="Purchased Electricity", item_key="GRID_DE",
            factor=0.38, unit="KWH", source="EEA 2023"
        )
        EmissionFactor.objects.create(
            scope="Scope 3", category="Business Travel - Flights", item_key="FLIGHT_LONG",
            factor=0.20, unit="KM", source="DEFRA 2024"
        )

        # Base Ingestion Job
        self.job = IngestionJob.objects.create(
            tenant=self.tenant, source_type="SAP", file_name="test.csv", status="success"
        )

    def test_sap_liquid_fuel_conversion_gallons_to_liters(self):
        """Tests that a SAP row specifying GAL is successfully converted to Liters."""
        payload = {
            "WERKS": "DE01",
            "MATXT": "DIESEL COMBUSION FUEL",
            "MENGE": 100.0,  # 100 Gallons
            "MEINS": "GAL",
            "WRBTR": 500,
            "WAERS": "USD",
            "BUDAT": "20260415"
        }
        raw_row = RawDataRow.objects.create(
            tenant=self.tenant, job=self.job, source_type="SAP", raw_payload=payload
        )
        activity = parse_sap_row(raw_row)
        
        # Verify normalization
        self.assertEqual(activity.normalized_unit, 'L')
        # 100 Gallons * 3.78541 = 378.541 Liters
        self.assertAlmostEqual(activity.normalized_value, 378.541, places=3)
        # Verify calculated emissions: 378.541 L * 2.68 kgCO2e/L / 1000 = 1.014 tCO2e
        self.assertAlmostEqual(activity.calculated_emissions_tco2e, 1.01449, places=4)
        self.assertEqual(activity.scope, 'Scope 1')
        self.assertEqual(activity.status, 'pending_review')

    def test_sap_unmapped_plant_warning(self):
        """Tests that a SAP row with an unmapped WERKS plant code is flagged as suspicious."""
        payload = {
            "WERKS": "UNKNOWN_WERKS",
            "MATXT": "DIESEL FUEL",
            "MENGE": 100.0,
            "MEINS": "L",
            "WRBTR": 500,
            "BUDAT": "20260415"
        }
        raw_row = RawDataRow.objects.create(
            tenant=self.tenant, job=self.job, source_type="SAP", raw_payload=payload
        )
        activity = parse_sap_row(raw_row)
        
        self.assertEqual(activity.status, 'suspicious')
        self.assertIn("Unmapped SAP Plant Code", activity.analyst_notes)
        self.assertIsNone(activity.facility)

    def test_utility_prorata_monthly_split(self):
        """Tests that utility bills overlapping calendar months are split proportionally."""
        payload = {
            "meter_number": "MTR-800",
            "utility_provider": "Stadtwerke",
            "start_date": "2026-04-15",
            "end_date": "2026-05-14",  # 30 days total
            "usage_kwh": 3000.0,
            "total_charges": 600.0
        }
        raw_row = RawDataRow.objects.create(
            tenant=self.tenant, job=self.job, source_type="UTILITY", raw_payload=payload
        )
        activities = parse_utility_row(raw_row)
        
        # Should produce two segments:
        # April 15 - April 30 (16 days)
        # May 01 - May 14 (14 days)
        self.assertEqual(len(activities), 2)
        
        # April segment
        apr_segment = activities[0]
        self.assertEqual(apr_segment.start_date, date(2026, 4, 15))
        self.assertEqual(apr_segment.end_date, date(2026, 4, 30))
        # 16 days of usage: 3000 / 30 * 16 = 1600 kWh
        self.assertAlmostEqual(apr_segment.normalized_value, 1600.0)
        # Carbon: 1600 * 0.38 kgCO2e/kWh / 1000 = 0.608 tCO2e
        self.assertAlmostEqual(apr_segment.calculated_emissions_tco2e, 0.608)
        
        # May segment
        may_segment = activities[1]
        self.assertEqual(may_segment.start_date, date(2026, 5, 1))
        self.assertEqual(may_segment.end_date, date(2026, 5, 14))
        # 14 days of usage: 3000 / 30 * 14 = 1400 kWh
        self.assertAlmostEqual(may_segment.normalized_value, 1400.0)

    def test_travel_haversine_distance_and_cabin_class(self):
        """Tests that distances are resolved via airport lookups and business class uses multipliers."""
        payload = {
            "segment_type": "FLIGHT",
            "start_date": "2026-04-05",
            "end_date": "2026-04-06",
            "origin": "SFO",
            "destination": "LHR",  # San Francisco to London
            "cabin_class": "BUSINESS"
        }
        raw_row = RawDataRow.objects.create(
            tenant=self.tenant, job=self.job, source_type="TRAVEL", raw_payload=payload
        )
        activity = parse_travel_row(raw_row)
        
        # Distance between SFO and LHR is roughly 8600 km
        self.assertTrue(8000 < activity.normalized_value < 9000)
        # Emisson Factor used should be FLIGHT_LONG (0.20 kgCO2e/km)
        # Emissions = distance * 0.20 * 1.5 (business multiplier) / 1000
        expected_emissions = (activity.normalized_value * 0.20 * 1.5) / 1000.0
        self.assertAlmostEqual(activity.calculated_emissions_tco2e, expected_emissions)

    def test_multi_tenancy_data_isolation(self):
        """Tests that Tenant A's activity records cannot be viewed or queried under Tenant B."""
        payload = {
            "WERKS": "DE01",
            "MATXT": "DIESEL FUEL",
            "MENGE": 100.0,
            "MEINS": "L",
            "WRBTR": 500,
            "BUDAT": "20260415"
        }
        raw_row = RawDataRow.objects.create(
            tenant=self.tenant, job=self.job, source_type="SAP", raw_payload=payload
        )
        activity = parse_sap_row(raw_row)
        
        # Verify that filtering by Siemens (tenant) fetches the record, while Acme (other_tenant) does not
        self.assertEqual(ActivityData.objects.filter(tenant=self.tenant).count(), 1)
        self.assertEqual(ActivityData.objects.filter(tenant=self.other_tenant).count(), 0)
