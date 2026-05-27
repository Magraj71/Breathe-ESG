import os
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from api.models import Tenant, Facility, SAPPlantMapping, UtilityMeter, EmissionFactor

class Command(BaseCommand):
    help = "Seeds the database with baseline Breathe ESG data for a demo tenant, including mapping tables and emission factors."

    def handle(self, *args, **options):
        self.stdout.write("Seeding data...")

        # 1. Create a Demo Tenant
        tenant, created = Tenant.objects.get_or_create(
            name="Breathe ESG Enterprises",
            defaults={"industry": "Manufacturing & Logistics"}
        )
        if created:
            self.stdout.write(self.style.SUCCESS(f"Created Tenant: {tenant.name}"))
        else:
            self.stdout.write(f"Tenant already exists: {tenant.name}")

        # 2. Create default analyst user
        user, created = User.objects.get_or_create(
            username="analyst",
            defaults={
                "first_name": "ESG",
                "last_name": "Analyst",
                "email": "analyst@breatheesg.com",
                "is_staff": True,
                "is_superuser": True, # Make them superuser for administrative convenience in DRF/Admin
            }
        )
        if created:
            user.set_password("password123")
            user.save()
            self.stdout.write(self.style.SUCCESS("Created superuser 'analyst' with password 'password123'"))
        else:
            self.stdout.write("Superuser 'analyst' already exists.")

        # 3. Create Facilities
        munich_hq, _ = Facility.objects.get_or_create(
            tenant=tenant,
            name="Munich Corporate HQ",
            defaults={
                "region_or_country": "DE",
                "electrical_grid_region": "GRID_DE"
            }
        )
        austin_plant, _ = Facility.objects.get_or_create(
            tenant=tenant,
            name="Austin Assembly Plant",
            defaults={
                "region_or_country": "US",
                "electrical_grid_region": "GRID_ERCOT"
            }
        )
        london_office, _ = Facility.objects.get_or_create(
            tenant=tenant,
            name="London Regional Office",
            defaults={
                "region_or_country": "GB",
                "electrical_grid_region": "GRID_UK"
            }
        )
        self.stdout.write("Created facilities.")

        # 4. SAP Plant Mappings
        SAPPlantMapping.objects.get_or_create(tenant=tenant, plant_code="DE01", defaults={"facility": munich_hq})
        SAPPlantMapping.objects.get_or_create(tenant=tenant, plant_code="US01", defaults={"facility": austin_plant})
        SAPPlantMapping.objects.get_or_create(tenant=tenant, plant_code="GB01", defaults={"facility": london_office})
        self.stdout.write("Created SAP Plant mappings.")

        # 5. Utility Meter Mappings
        UtilityMeter.objects.get_or_create(tenant=tenant, meter_number="MTR-DE-8012", defaults={"utility_provider": "Stadtwerke München", "facility": munich_hq})
        UtilityMeter.objects.get_or_create(tenant=tenant, meter_number="MTR-US-5124", defaults={"utility_provider": "Austin Energy", "facility": austin_plant})
        UtilityMeter.objects.get_or_create(tenant=tenant, meter_number="MTR-GB-9921", defaults={"utility_provider": "British Gas", "facility": london_office})
        self.stdout.write("Created Utility Meter mappings.")

        # 6. Global Emission Factors
        factors = [
            # Scope 1 - Fuels
            {
                "scope": "Scope 1",
                "category": "Fuel Combustion",
                "item_key": "DIESEL",
                "factor": 2.68,
                "unit": "L",
                "source": "US EPA 2024"
            },
            {
                "scope": "Scope 1",
                "category": "Fuel Combustion",
                "item_key": "PETROL",
                "factor": 2.31,
                "unit": "L",
                "source": "US EPA 2024"
            },
            {
                "scope": "Scope 1",
                "category": "Fuel Combustion",
                "item_key": "NATURAL_GAS",
                "factor": 2.03,
                "unit": "M3",
                "source": "US EPA 2024"
            },
            
            # Scope 2 - Electricity (Grid Emissions per kWh)
            {
                "scope": "Scope 2",
                "category": "Purchased Electricity",
                "item_key": "GRID_DE",
                "factor": 0.38,
                "unit": "KWH",
                "source": "EEA 2023"
            },
            {
                "scope": "Scope 2",
                "category": "Purchased Electricity",
                "item_key": "GRID_ERCOT",
                "factor": 0.42,
                "unit": "KWH",
                "source": "US EPA eGRID 2024"
            },
            {
                "scope": "Scope 2",
                "category": "Purchased Electricity",
                "item_key": "GRID_UK",
                "factor": 0.21,
                "unit": "KWH",
                "source": "DEFRA 2024"
            },
            
            # Scope 3 - Flights (per passenger km)
            {
                "scope": "Scope 3",
                "category": "Business Travel - Flights",
                "item_key": "FLIGHT_SHORT",
                "factor": 0.15, # < 300 miles / 480 km
                "unit": "KM",
                "source": "DEFRA 2024"
            },
            {
                "scope": "Scope 3",
                "category": "Business Travel - Flights",
                "item_key": "FLIGHT_MEDIUM", # 300 to 1000 miles
                "factor": 0.18,
                "unit": "KM",
                "source": "DEFRA 2024"
            },
            {
                "scope": "Scope 3",
                "category": "Business Travel - Flights",
                "item_key": "FLIGHT_LONG", # > 1000 miles
                "factor": 0.20,
                "unit": "KM",
                "source": "DEFRA 2024"
            },
            
            # Scope 3 - Hotels (per room night in country)
            {
                "scope": "Scope 3",
                "category": "Business Travel - Hotels",
                "item_key": "HOTEL_DE",
                "factor": 25.0,
                "unit": "ROOM_NIGHT",
                "source": "Cornell Hotel Sustainability Index"
            },
            {
                "scope": "Scope 3",
                "category": "Business Travel - Hotels",
                "item_key": "HOTEL_US",
                "factor": 32.4,
                "unit": "ROOM_NIGHT",
                "source": "US EPA 2024"
            },
            {
                "scope": "Scope 3",
                "category": "Business Travel - Hotels",
                "item_key": "HOTEL_GB",
                "factor": 18.2,
                "unit": "ROOM_NIGHT",
                "source": "DEFRA 2024"
            },
            # Generic catch-all hotel factor
            {
                "scope": "Scope 3",
                "category": "Business Travel - Hotels",
                "item_key": "HOTEL_GENERIC",
                "factor": 22.0,
                "unit": "ROOM_NIGHT",
                "source": "DEFRA 2024"
            },
        ]

        for factor_data in factors:
            factor_obj, created = EmissionFactor.objects.get_or_create(
                tenant=None, # Global
                scope=factor_data["scope"],
                category=factor_data["category"],
                item_key=factor_data["item_key"],
                defaults={
                    "factor": factor_data["factor"],
                    "unit": factor_data["unit"],
                    "source": factor_data["source"]
                }
            )
            if created:
                self.stdout.write(f"Created EF: {factor_obj}")
            else:
                self.stdout.write(f"EF already exists: {factor_obj}")

        self.stdout.write(self.style.SUCCESS("Demo database successfully seeded! Ready for audit dashboard simulations."))
