from rest_framework import serializers
from django.contrib.auth.models import User
from api.models import (
    Tenant, Facility, SAPPlantMapping, UtilityMeter,
    EmissionFactor, IngestionJob, RawDataRow, ActivityData, AuditLog
)

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name', 'email']

class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = '__all__'

class FacilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Facility
        fields = '__all__'

class SAPPlantMappingSerializer(serializers.ModelSerializer):
    facility_name = serializers.ReadOnlyField(source='facility.name')
    
    class Meta:
        model = SAPPlantMapping
        fields = '__all__'

class UtilityMeterSerializer(serializers.ModelSerializer):
    facility_name = serializers.ReadOnlyField(source='facility.name')
    
    class Meta:
        model = UtilityMeter
        fields = '__all__'

class EmissionFactorSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmissionFactor
        fields = '__all__'

class IngestionJobSerializer(serializers.ModelSerializer):
    raw_rows_count = serializers.SerializerMethodField()

    class Meta:
        model = IngestionJob
        fields = '__all__'

    def get_raw_rows_count(self, obj):
        return obj.raw_rows.count()

class RawDataRowSerializer(serializers.ModelSerializer):
    class Meta:
        model = RawDataRow
        fields = '__all__'

class ActivityDataSerializer(serializers.ModelSerializer):
    facility_details = FacilitySerializer(source='facility', read_only=True)
    raw_payload = serializers.ReadOnlyField(source='raw_row.raw_payload')
    approved_by_name = serializers.ReadOnlyField(source='approved_by.username')
    audit_trail_count = serializers.SerializerMethodField()

    class Meta:
        model = ActivityData
        fields = '__all__'

    def get_audit_trail_count(self, obj):
        return obj.audit_logs.count()

class AuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()
    
    class Meta:
        model = AuditLog
        fields = ['id', 'tenant', 'activity_data', 'user', 'user_name', 'action', 'before_state', 'after_state', 'timestamp']

    def get_user_name(self, obj):
        return obj.user.username if obj.user else None


