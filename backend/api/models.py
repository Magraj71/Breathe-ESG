import uuid
from django.db import models
from django.contrib.auth.models import User

class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    industry = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

class Facility(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='facilities')
    name = models.CharField(max_length=255)
    region_or_country = models.CharField(max_length=100)
    electrical_grid_region = models.CharField(max_length=100, help_text="e.g., US-EPA eGRID CAMX, DE-Grid, etc.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Facilities"

    def __str__(self):
        return f"{self.name} ({self.region_or_country})"

class SAPPlantMapping(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    plant_code = models.CharField(max_length=50)
    facility = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name='sap_mappings')

    class Meta:
        unique_together = ('tenant', 'plant_code')

    def __str__(self):
        return f"SAP {self.plant_code} -> {self.facility.name}"

class UtilityMeter(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    meter_number = models.CharField(max_length=100)
    utility_provider = models.CharField(max_length=255)
    facility = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name='utility_meters')

    class Meta:
        unique_together = ('tenant', 'meter_number')

    def __str__(self):
        return f"Meter {self.meter_number} ({self.utility_provider}) -> {self.facility.name}"

class IngestionJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    source_type = models.CharField(max_length=50, choices=[('SAP', 'SAP Fuel & Procurement'), ('UTILITY', 'Utility Portal Electricity'), ('TRAVEL', 'Corporate Travel Platform')])
    file_name = models.CharField(max_length=255)
    status = models.CharField(max_length=50, choices=[('success', 'Success'), ('failed', 'Failed'), ('completed_with_warnings', 'Completed with Warnings')])
    log_messages = models.JSONField(default=list)
    executed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.source_type} Job - {self.file_name} ({self.status})"

class RawDataRow(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    job = models.ForeignKey(IngestionJob, on_delete=models.CASCADE, related_name='raw_rows')
    source_type = models.CharField(max_length=50)
    raw_payload = models.JSONField(help_text="Immutable original raw data row payload")
    validation_status = models.CharField(max_length=50, choices=[('pending', 'Pending'), ('failed', 'Failed'), ('suspicious', 'Suspicious'), ('approved', 'Approved')])
    validation_errors = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"RawRow {self.id} ({self.source_type})"

class EmissionFactor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, null=True, blank=True, help_text="Null for Global standard factors")
    scope = models.CharField(max_length=50, choices=[('Scope 1', 'Scope 1'), ('Scope 2', 'Scope 2'), ('Scope 3', 'Scope 3')])
    category = models.CharField(max_length=100)
    item_key = models.CharField(max_length=100, help_text="e.g. DIESEL, NATURAL_GAS, GRID_CAMX, FLIGHT_SHORT, FLIGHT_MEDIUM, FLIGHT_LONG, HOTEL_US")
    factor = models.FloatField(help_text="kg CO2e per unit")
    unit = models.CharField(max_length=50, help_text="e.g., L, kWh, km, room_night")
    source = models.CharField(max_length=255, help_text="e.g., US EPA 2024, DEFRA 2024")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.scope} - {self.category} ({self.item_key}): {self.factor} kgCO2e/{self.unit}"

class ActivityData(models.Model):
    STATUS_CHOICES = [
        ('pending_review', 'Pending Review'),
        ('suspicious', 'Suspicious'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected')
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    raw_row = models.ForeignKey(RawDataRow, on_delete=models.SET_NULL, null=True, related_name='normalized_records')
    facility = models.ForeignKey(Facility, on_delete=models.SET_NULL, null=True, blank=True)
    
    scope = models.CharField(max_length=50)
    category = models.CharField(max_length=100)
    
    start_date = models.DateField()
    end_date = models.DateField()
    
    original_value = models.FloatField()
    original_unit = models.CharField(max_length=50)
    
    normalized_value = models.FloatField()
    normalized_unit = models.CharField(max_length=50)
    
    calculated_emissions_tco2e = models.FloatField(help_text="Calculated emissions in metric tons of CO2e")
    emission_factor_used = models.ForeignKey(EmissionFactor, on_delete=models.SET_NULL, null=True)
    emission_factor_details = models.CharField(max_length=255, blank=True, default='')
    
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='pending_review')
    analyst_notes = models.TextField(blank=True, default='')
    
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_records')
    approved_at = models.DateTimeField(null=True, blank=True)
    is_locked = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.scope} - {self.category} - {self.calculated_emissions_tco2e} tCO2e ({self.status})"

class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    activity_data = models.ForeignKey(ActivityData, on_delete=models.CASCADE, related_name='audit_logs')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=100, help_text="e.g. ingested, edited, approved, rejected")
    before_state = models.JSONField(null=True, blank=True)
    after_state = models.JSONField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.action} on {self.activity_data.id} at {self.timestamp}"
