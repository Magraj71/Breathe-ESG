import json
from datetime import datetime
from django.db import transaction
from django.contrib.auth.models import User
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from api.models import (
    Tenant, Facility, SAPPlantMapping, UtilityMeter,
    EmissionFactor, IngestionJob, RawDataRow, ActivityData, AuditLog
)
from api.serializers import (
    TenantSerializer, FacilitySerializer, SAPPlantMappingSerializer,
    UtilityMeterSerializer, EmissionFactorSerializer, IngestionJobSerializer,
    RawDataRowSerializer, ActivityDataSerializer, AuditLogSerializer
)
from api.parsers.sap_parser import parse_sap_row
from api.parsers.utility_parser import parse_utility_row
from api.parsers.travel_parser import parse_travel_row

# Helper to get tenant context from headers
def get_tenant_from_request(request):
    tenant_id = request.headers.get('X-Tenant-ID')
    if tenant_id:
        try:
            return Tenant.objects.get(id=tenant_id)
        except Tenant.DoesNotExist:
            pass
    # Fallback to first tenant for local development/simulation
    tenant = Tenant.objects.first()
    if not tenant:
        tenant = Tenant.objects.create(name="Breathe ESG Enterprises", industry="Logistics")
    return tenant

# Helper to get the logged-in analyst
def get_analyst_user():
    user = User.objects.filter(username='analyst').first()
    if not user:
        user = User.objects.create_superuser('analyst', 'analyst@breatheesg.com', 'password123')
    return user

@api_view(['GET'])
def list_tenants(request):
    tenants = Tenant.objects.all()
    serializer = TenantSerializer(tenants, many=True)
    return Response(serializer.data)

@api_view(['GET'])
def dashboard_kpis(request):
    tenant = get_tenant_from_request(request)
    
    # Approved emissions
    approved_activities = ActivityData.objects.filter(tenant=tenant, status='approved')
    total_approved_co2e = sum(r.calculated_emissions_tco2e for r in approved_activities)
    
    scope1_approved = sum(r.calculated_emissions_tco2e for r in approved_activities if r.scope == 'Scope 1')
    scope2_approved = sum(r.calculated_emissions_tco2e for r in approved_activities if r.scope == 'Scope 2')
    scope3_approved = sum(r.calculated_emissions_tco2e for r in approved_activities if r.scope == 'Scope 3')
    
    # Total row counts for review progress
    all_activities = ActivityData.objects.filter(tenant=tenant)
    total_rows = all_activities.count()
    approved_rows = all_activities.filter(status='approved').count()
    suspicious_rows = all_activities.filter(status='suspicious').count()
    pending_rows = all_activities.filter(status='pending_review').count()
    rejected_rows = all_activities.filter(status='rejected').count()
    
    # Emissions by Category
    categories = {}
    for r in approved_activities:
        cat = r.category
        categories[cat] = categories.get(cat, 0.0) + r.calculated_emissions_tco2e
        
    return Response({
        'tenant_name': tenant.name,
        'metrics': {
            'total_approved_tco2e': round(total_approved_co2e, 2),
            'scope1_tco2e': round(scope1_approved, 2),
            'scope2_tco2e': round(scope2_approved, 2),
            'scope3_tco2e': round(scope3_approved, 2),
        },
        'review_status': {
            'total': total_rows,
            'approved': approved_rows,
            'suspicious': suspicious_rows,
            'pending': pending_rows,
            'rejected': rejected_rows,
            'completion_rate': round((approved_rows / total_rows * 100), 1) if total_rows > 0 else 100.0
        },
        'category_breakdown': [
            {'category': cat, 'emissions': round(val, 2)} for cat, val in categories.items()
        ]
    })

@api_view(['GET'])
def list_activity_data(request):
    tenant = get_tenant_from_request(request)
    
    activities = ActivityData.objects.filter(tenant=tenant).order_by('-created_at')
    
    # Apply Filters
    status_filter = request.query_params.get('status')
    scope_filter = request.query_params.get('scope')
    facility_filter = request.query_params.get('facility')
    category_filter = request.query_params.get('category')
    
    if status_filter:
        activities = activities.filter(status=status_filter)
    if scope_filter:
        activities = activities.filter(scope=scope_filter)
    if category_filter:
        activities = activities.filter(category__icontains=category_filter)
    if facility_filter:
        activities = activities.filter(facility_id=facility_filter)
        
    serializer = ActivityDataSerializer(activities, many=True)
    return Response(serializer.data)

@api_view(['GET', 'PATCH'])
def activity_detail(request, pk):
    tenant = get_tenant_from_request(request)
    try:
        activity = ActivityData.objects.get(pk=pk, tenant=tenant)
    except ActivityData.DoesNotExist:
        return Response({'error': 'Activity record not found'}, status=status.HTTP_404_NOT_FOUND)
        
    if request.method == 'GET':
        serializer = ActivityDataSerializer(activity)
        return Response(serializer.data)
        
    elif request.method == 'PATCH':
        if activity.is_locked:
            return Response({'error': 'This record is approved and locked. It cannot be edited.'}, status=status.HTTP_400_BAD_REQUEST)
            
        before_state = {
            "value": activity.normalized_value,
            "unit": activity.normalized_unit,
            "notes": activity.analyst_notes,
            "status": activity.status
        }
        
        # Track manual overrides
        data = request.data
        if 'normalized_value' in data:
            activity.normalized_value = float(data['normalized_value'])
            # Re-calculate emissions if value is edited
            if activity.emission_factor_used:
                activity.calculated_emissions_tco2e = (activity.normalized_value * activity.emission_factor_used.factor) / 1000.0
            else:
                # Custom calculation for car rentals or missing EFs
                if 'CAR' in activity.category.upper():
                    activity.calculated_emissions_tco2e = (activity.normalized_value * 15.0) / 1000.0
                elif 'GOODS' in activity.category.upper():
                    activity.calculated_emissions_tco2e = (activity.normalized_value * 0.12) / 1000.0
                    
        if 'analyst_notes' in data:
            activity.analyst_notes = data['analyst_notes']
            
        if 'status' in data:
            new_status = data['status']
            if new_status in dict(ActivityData.STATUS_CHOICES):
                activity.status = new_status
                if new_status == 'approved':
                    activity.is_locked = True
                    activity.approved_by = get_analyst_user()
                    activity.approved_at = datetime.now()
            else:
                return Response({'error': 'Invalid status'}, status=status.HTTP_400_BAD_REQUEST)
                
        activity.save()
        
        # Log Audit Trail
        after_state = {
            "value": activity.normalized_value,
            "unit": activity.normalized_unit,
            "notes": activity.analyst_notes,
            "status": activity.status
        }
        
        AuditLog.objects.create(
            tenant=tenant,
            activity_data=activity,
            user=get_analyst_user(),
            action="edited" if data.get('status') != 'approved' else "approved",
            before_state=before_state,
            after_state=after_state
        )
        
        serializer = ActivityDataSerializer(activity)
        return Response(serializer.data)

@api_view(['POST'])
def approve_activity(request, pk):
    tenant = get_tenant_from_request(request)
    try:
        activity = ActivityData.objects.get(pk=pk, tenant=tenant)
    except ActivityData.DoesNotExist:
        return Response({'error': 'Record not found'}, status=status.HTTP_404_NOT_FOUND)
        
    if activity.is_locked:
        return Response({'warning': 'Record already locked'}, status=status.HTTP_200_OK)

    before_state = {"status": activity.status, "is_locked": activity.is_locked}
    
    activity.status = 'approved'
    activity.is_locked = True
    activity.approved_by = get_analyst_user()
    activity.approved_at = datetime.now()
    activity.save()
    
    AuditLog.objects.create(
        tenant=tenant,
        activity_data=activity,
        user=get_analyst_user(),
        action="approved",
        before_state=before_state,
        after_state={"status": "approved", "is_locked": True}
    )
    
    return Response(ActivityDataSerializer(activity).data)

@api_view(['POST'])
def bulk_approve(request):
    tenant = get_tenant_from_request(request)
    ids = request.data.get('ids', [])
    
    if not ids:
        return Response({'error': 'No IDs provided'}, status=status.HTTP_400_BAD_REQUEST)
        
    activities = ActivityData.objects.filter(id__in=ids, tenant=tenant, is_locked=False)
    count = 0
    
    for activity in activities:
        before_state = {"status": activity.status, "is_locked": activity.is_locked}
        activity.status = 'approved'
        activity.is_locked = True
        activity.approved_by = get_analyst_user()
        activity.approved_at = datetime.now()
        activity.save()
        
        AuditLog.objects.create(
            tenant=tenant,
            activity_data=activity,
            user=get_analyst_user(),
            action="approved",
            before_state=before_state,
            after_state={"status": "approved", "is_locked": True}
        )
        count += 1
        
    return Response({'message': f'Successfully approved and locked {count} activity records.'})

@api_view(['GET'])
def get_audit_trail(request, pk):
    tenant = get_tenant_from_request(request)
    logs = AuditLog.objects.filter(activity_data_id=pk, tenant=tenant).order_by('-timestamp')
    serializer = AuditLogSerializer(logs, many=True)
    return Response(serializer.data)

@api_view(['POST'])
def ingest_data_stream(request):
    """
    Ingest endpoint accepting a POST stream of rows.
    Payload format:
    {
      "source_type": "SAP" | "UTILITY" | "TRAVEL",
      "file_name": "filename.csv",
      "records": [ {row1}, {row2}, ... ]
    }
    """
    tenant = get_tenant_from_request(request)
    source_type = request.data.get('source_type')
    file_name = request.data.get('file_name', 'API_Ingestion_Stream')
    records = request.data.get('records', [])
    
    if not source_type or source_type not in ('SAP', 'UTILITY', 'TRAVEL'):
        return Response({'error': 'Invalid source_type. Must be SAP, UTILITY, or TRAVEL.'}, status=status.HTTP_400_BAD_REQUEST)
        
    if not records:
        return Response({'error': 'No records to ingest.'}, status=status.HTTP_400_BAD_REQUEST)

    # Begin Atomic transaction to guarantee data integrity
    try:
        with transaction.atomic():
            job = IngestionJob.objects.create(
                tenant=tenant,
                source_type=source_type,
                file_name=file_name,
                status='success'
            )
            
            created_count = 0
            warnings = []
            
            for idx, r in enumerate(records):
                # Record the Raw Row for Source of Truth
                raw_row = RawDataRow.objects.create(
                    tenant=tenant,
                    job=job,
                    source_type=source_type,
                    raw_payload=r,
                    validation_status='pending'
                )
                
                try:
                    if source_type == 'SAP':
                        parse_sap_row(raw_row)
                        created_count += 1
                    elif source_type == 'UTILITY':
                        parse_utility_row(raw_row)
                        created_count += 1
                    elif source_type == 'TRAVEL':
                        parse_travel_row(raw_row)
                        created_count += 1
                except Exception as ex:
                    warnings.append(f"Row {idx+1} failed to parse: {str(ex)}")
                    raw_row.validation_status = 'failed'
                    raw_row.validation_errors = [str(ex)]
                    raw_row.save()
            
            # If some rows failed, set warning state
            if warnings:
                job.status = 'completed_with_warnings'
                job.log_messages = warnings
                job.save()
                
            return Response({
                'job_id': job.id,
                'job_status': job.status,
                'records_processed': len(records),
                'normalized_activities_created': created_count,
                'warnings': warnings
            }, status=status.HTTP_201_CREATED)
            
    except Exception as e:
        return Response({'error': f'Database transaction aborted: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def list_facilities(request):
    tenant = get_tenant_from_request(request)
    facilities = Facility.objects.filter(tenant=tenant)
    return Response(FacilitySerializer(facilities, many=True).data)

@api_view(['POST'])
def create_facility(request):
    tenant = get_tenant_from_request(request)
    data = request.data.copy()
    data['tenant'] = str(tenant.id)
    serializer = FacilitySerializer(data=data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET', 'POST'])
def sap_mappings(request):
    tenant = get_tenant_from_request(request)
    if request.method == 'GET':
        mappings = SAPPlantMapping.objects.filter(tenant=tenant)
        return Response(SAPPlantMappingSerializer(mappings, many=True).data)
    elif request.method == 'POST':
        data = request.data.copy()
        data['tenant'] = str(tenant.id)
        
        # Check if already exists to prevent integrity errors
        existing = SAPPlantMapping.objects.filter(tenant=tenant, plant_code=data.get('plant_code')).first()
        if existing:
            # Update
            existing.facility_id = data.get('facility')
            existing.save()
            serializer = SAPPlantMappingSerializer(existing)
            self_normalize_unmapped_rows(tenant, 'SAP', 'plant_code', data.get('plant_code'))
            return Response(serializer.data, status=status.HTTP_200_OK)
            
        serializer = SAPPlantMappingSerializer(data=data)
        if serializer.is_valid():
            serializer.save()
            # Perform retro-active normalization on pending rows! Highly analyst-friendly!
            self_normalize_unmapped_rows(tenant, 'SAP', 'WERKS', data.get('plant_code'))
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET', 'POST'])
def utility_mappings(request):
    tenant = get_tenant_from_request(request)
    if request.method == 'GET':
        mappings = UtilityMeter.objects.filter(tenant=tenant)
        return Response(UtilityMeterSerializer(mappings, many=True).data)
    elif request.method == 'POST':
        data = request.data.copy()
        data['tenant'] = str(tenant.id)
        
        existing = UtilityMeter.objects.filter(tenant=tenant, meter_number=data.get('meter_number')).first()
        if existing:
            existing.facility_id = data.get('facility')
            existing.save()
            serializer = UtilityMeterSerializer(existing)
            self_normalize_unmapped_rows(tenant, 'UTILITY', 'meter_number', data.get('meter_number'))
            return Response(serializer.data, status=status.HTTP_200_OK)
            
        serializer = UtilityMeterSerializer(data=data)
        if serializer.is_valid():
            serializer.save()
            # Perform retro-active normalization on pending rows!
            self_normalize_unmapped_rows(tenant, 'UTILITY', 'meter_number', data.get('meter_number'))
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

def self_normalize_unmapped_rows(tenant, source_type, lookup_field, code):
    """
    Finds RawDataRow objects flagged as 'suspicious' or 'failed' due to missing plant/meter codes,
    re-normalizes them now that mapping is established, and deletes the prior faulty activities.
    """
    rows = RawDataRow.objects.filter(tenant=tenant, source_type=source_type, validation_status='suspicious')
    for row in rows:
        payload = row.raw_payload
        # Extract matching codes
        matching = False
        if source_type == 'SAP':
            matching = (payload.get('WERKS') or payload.get('plant_code')) == code
        elif source_type == 'UTILITY':
            matching = payload.get('meter_number') == code
            
        if matching:
            # Delete prior unmapped normalized rows linked to this raw row
            ActivityData.objects.filter(raw_row=row).delete()
            
            # Re-normalize
            try:
                if source_type == 'SAP':
                    parse_sap_row(row)
                elif source_type == 'UTILITY':
                    parse_utility_row(row)
            except Exception:
                pass # Suppress failures and retain prior raw status
