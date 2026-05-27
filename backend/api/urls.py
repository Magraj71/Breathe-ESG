from django.urls import path
from api import views

urlpatterns = [
    # Metadata / tenants
    path('tenants/', views.list_tenants, name='list_tenants'),
    
    # Dashboard stats
    path('dashboard/', views.dashboard_kpis, name='dashboard_kpis'),
    
    # Activity list and edit
    path('activity/', views.list_activity_data, name='list_activity_data'),
    path('activity/<uuid:pk>/', views.activity_detail, name='activity_detail'),
    path('activity/<uuid:pk>/approve/', views.approve_activity, name='approve_activity'),
    path('activity/<uuid:pk>/audit/', views.get_audit_trail, name='get_audit_trail'),
    path('activity/bulk-approve/', views.bulk_approve, name='bulk_approve'),
    
    # Ingestion endpoint
    path('ingest/', views.ingest_data_stream, name='ingest_data_stream'),
    
    # Config / mapping helpers
    path('facilities/', views.list_facilities, name='list_facilities'),
    path('facilities/create/', views.create_facility, name='create_facility'),
    path('sap-mappings/', views.sap_mappings, name='sap_mappings'),
    path('utility-mappings/', views.utility_mappings, name='utility_mappings'),
]
