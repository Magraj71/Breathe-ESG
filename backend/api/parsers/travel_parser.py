import math
import json
from datetime import datetime
from api.models import RawDataRow, ActivityData, EmissionFactor, AuditLog

# Coordinates for major international corporate travel hubs
AIRPORT_COORDS = {
    'SFO': (37.6213, -122.3790),
    'JFK': (40.6398, -73.7789),
    'LHR': (51.4700, -0.4543),
    'CDG': (49.0097, 2.5479),
    'FRA': (50.0379, 8.5622),
    'SIN': (1.3644, 103.9915),
    'HND': (35.5494, 139.7798),
    'DXB': (25.2532, 55.3657),
    'SYD': (-33.9461, 151.1772),
    'BOM': (19.0896, 72.8656),
    'DEL': (28.5562, 77.1000),
    'BLR': (13.1986, 77.7066),
    'CPT': (-33.9715, 18.6021),
    'AMS': (52.3105, 4.7683),
}

def haversine_distance(lat1, lon1, lat2, lon2):
    """Calculates the great-circle distance between two points on the Earth in kilometers."""
    R = 6371.0  # Earth radius in kilometers
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.asin(math.sqrt(a))
    return R * c

def parse_travel_date(date_str):
    """Attempts to parse dates securely from corporate travel files."""
    for fmt in ('%Y-%m-%d', '%d.%m.%Y', '%m/%d/%Y'):
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unable to parse date string: {date_str}")

def parse_travel_row(raw_row: RawDataRow):
    """
    Parses a corporate travel platform row and creates a normalized ActivityData record.
    Supported types: FLIGHT, HOTEL, CAR_RENTAL
    """
    payload = raw_row.raw_payload
    tenant = raw_row.tenant
    
    # 1. Identify travel type
    segment_type = payload.get('segment_type', '').upper()
    if segment_type not in ('FLIGHT', 'HOTEL', 'CAR_RENTAL'):
        raise ValueError(f"Unsupported segment_type: {segment_type}")
        
    start_date = parse_travel_date(payload.get('start_date'))
    end_date = parse_travel_date(payload.get('end_date'))
    
    status = 'pending_review'
    errors = []
    
    # Initialize variables
    facility = None  # Travel is Scope 3 and generally not tied to a specific facility, but could be mapped to home office
    original_value = 0.0
    original_unit = ''
    normalized_value = 0.0
    normalized_unit = ''
    emissions_tco2e = 0.0
    ef_used = None
    ef_details = ''
    
    if segment_type == 'FLIGHT':
        origin = payload.get('origin', '').upper()
        destination = payload.get('destination', '').upper()
        cabin_class = payload.get('cabin_class', 'ECONOMY').upper()
        
        # Calculate or lookup distance
        distance_km = payload.get('distance_km')
        if distance_km is not None:
            distance_km = float(distance_km)
            original_value = distance_km
            original_unit = 'KM'
        else:
            if origin in AIRPORT_COORDS and destination in AIRPORT_COORDS:
                coord1 = AIRPORT_COORDS[origin]
                coord2 = AIRPORT_COORDS[destination]
                distance_km = haversine_distance(coord1[0], coord1[1], coord2[0], coord2[1])
                original_value = distance_km
                original_unit = 'KM (Calculated)'
            else:
                original_value = 0.0
                original_unit = 'KM'
                status = 'suspicious'
                errors.append(f"Missing distance and unable to resolve airport coordinates for {origin} -> {destination}")
        
        normalized_value = distance_km or 0.0
        normalized_unit = 'KM'
        
        if distance_km:
            # Classify short/medium/long haul
            # Short haul < 480km, Medium haul 480-1600km, Long haul > 1600km
            if distance_km < 480:
                ef_key = 'FLIGHT_SHORT'
            elif distance_km <= 1600:
                ef_key = 'FLIGHT_MEDIUM'
            else:
                ef_key = 'FLIGHT_LONG'
                
            ef_used = EmissionFactor.objects.filter(item_key=ef_key).first()
            
            if ef_used:
                # Cabin multipliers
                # Business/First class has larger footprint due to area weighting
                multiplier = 1.0
                if cabin_class == 'BUSINESS':
                    multiplier = 1.5
                elif cabin_class == 'FIRST':
                    multiplier = 2.0
                    
                # Emissions = Distance (km) * factor (kgCO2e/km) * multiplier / 1000 (tons conversion)
                emissions_tco2e = (normalized_value * ef_used.factor * multiplier) / 1000.0
                ef_details = f"{ef_used.source} - Factor: {ef_used.factor} kgCO2e/km (Class multiplier: {multiplier}x for {cabin_class})"
            else:
                errors.append(f"Emission factor {ef_key} not found in database.")
                status = 'suspicious'
                
    elif segment_type == 'HOTEL':
        nights = int(payload.get('hotel_nights', 1))
        city_or_country = payload.get('destination', 'GENERIC').upper()
        
        original_value = float(nights)
        original_unit = 'ROOM_NIGHT'
        normalized_value = original_value
        normalized_unit = 'ROOM_NIGHT'
        
        # Resolve hotel factor by country
        ef_key = 'HOTEL_GENERIC'
        if 'US' in city_or_country or 'USA' in city_or_country or 'AUSTIN' in city_or_country:
            ef_key = 'HOTEL_US'
        elif 'DE' in city_or_country or 'GERMANY' in city_or_country or 'MUNICH' in city_or_country:
            ef_key = 'HOTEL_DE'
        elif 'GB' in city_or_country or 'UK' in city_or_country or 'LONDON' in city_or_country:
            ef_key = 'HOTEL_GB'
            
        ef_used = EmissionFactor.objects.filter(item_key=ef_key).first()
        if not ef_used:
            ef_used = EmissionFactor.objects.filter(item_key='HOTEL_GENERIC').first()
            
        if ef_used:
            emissions_tco2e = (normalized_value * ef_used.factor) / 1000.0
            ef_details = f"{ef_used.source} - Factor: {ef_used.factor} kgCO2e/night ({ef_key})"
        else:
            errors.append("Hotel emission factor not found in database.")
            status = 'suspicious'
            
    elif segment_type == 'CAR_RENTAL':
        # Car rental could be spend-based or distance based. Let's assume distance-based or generic per day.
        # For simplicity, we'll map to standard spend or standard distance
        days = int(payload.get('rental_days', 1))
        original_value = float(days)
        original_unit = 'DAYS'
        normalized_value = original_value
        normalized_unit = 'DAYS'
        
        # We can seed a car rental factor or estimate 15 kgCO2e per day as standard medium gasoline car
        # Let's see if we have a seed or standard calculation
        emissions_tco2e = (days * 15.0) / 1000.0
        ef_details = "Default factor: 15.0 kgCO2e per day (Medium Passenger Car)"

    # Create ActivityData record
    activity = ActivityData.objects.create(
        tenant=tenant,
        raw_row=raw_row,
        facility=facility,
        scope='Scope 3',
        category=f"Business Travel - {segment_type.title()}",
        start_date=start_date,
        end_date=end_date,
        original_value=original_value,
        original_unit=original_unit,
        normalized_value=normalized_value,
        normalized_unit=normalized_unit,
        calculated_emissions_tco2e=emissions_tco2e,
        emission_factor_used=ef_used,
        emission_factor_details=ef_details,
        status=status,
        analyst_notes=f"Travel platform import. Errors: {', '.join(errors)}" if errors else ""
    )
    
    # Audit log creation
    AuditLog.objects.create(
        tenant=tenant,
        activity_data=activity,
        action="ingested",
        after_state={
            "id": str(activity.id),
            "scope": activity.scope,
            "category": activity.category,
            "start_date": str(activity.start_date),
            "end_date": str(activity.end_date),
            "emissions_tco2e": activity.calculated_emissions_tco2e,
            "status": activity.status
        }
    )
    
    if errors:
        raw_row.validation_status = 'suspicious'
        raw_row.validation_errors = errors
        raw_row.save()
    else:
        raw_row.validation_status = 'approved'
        raw_row.save()
        
    return activity
