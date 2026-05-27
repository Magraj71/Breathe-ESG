from datetime import datetime
from api.models import RawDataRow, ActivityData, SAPPlantMapping, EmissionFactor, AuditLog

def parse_sap_date(date_str):
    """Parses standard SAP date formats: YYYYMMDD or DD.MM.YYYY."""
    date_str = str(date_str).strip()
    # YYYYMMDD
    if len(date_str) == 8 and date_str.isdigit():
        try:
            return datetime.strptime(date_str, '%Y%m%d').date()
        except ValueError:
            pass
    # DD.MM.YYYY or similar
    for fmt in ('%d.%m.%Y', '%Y-%m-%d', '%m/%d/%Y'):
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unable to parse SAP date: {date_str}")

def parse_sap_row(raw_row: RawDataRow):
    """
    Parses a typical SAP fuel & procurement ALV CSV export row.
    Handles German headers, inconsistent units, plant code resolution, and Scope 1 vs Scope 3 categorization.
    """
    payload = raw_row.raw_payload
    tenant = raw_row.tenant
    
    # 1. Resolve German and internal SAP headers
    # Support both German ALV headers and standard properties
    plant_code = (payload.get('WERKS') or payload.get('plant_code') or '').strip()
    material_desc = (payload.get('MATXT') or payload.get('material_desc') or '').strip().upper()
    material_num = (payload.get('MATNR') or payload.get('material_num') or '').strip()
    qty = float(payload.get('MENGE') or payload.get('quantity') or 0.0)
    unit = (payload.get('MEINS') or payload.get('unit') or '').strip().upper()
    spend = float(payload.get('WRBTR') or payload.get('spend') or 0.0)
    currency = (payload.get('WAERS') or payload.get('currency') or 'EUR').strip().upper()
    posting_date_raw = payload.get('BUDAT') or payload.get('posting_date')
    
    # 2. Parse Date
    try:
        posting_date = parse_sap_date(posting_date_raw)
    except Exception as e:
        raise ValueError(f"SAP date parsing failure: {posting_date_raw}. Details: {str(e)}")

    status = 'pending_review'
    errors = []
    facility = None
    ef_used = None
    ef_details = ''
    
    # 3. Resolve Plant Code WERKS
    plant_mapping = SAPPlantMapping.objects.filter(tenant=tenant, plant_code=plant_code).first()
    if not plant_mapping:
        status = 'suspicious'
        errors.append(f"Unmapped SAP Plant Code '{plant_code}'. Needs facility assignment.")
    else:
        facility = plant_mapping.facility

    # 4. Categorize as Scope 1 (Fuels) or Scope 3 (Procurement/Spend-based)
    is_fuel = False
    fuel_key = None
    
    if 'DIESEL' in material_desc:
        is_fuel = True
        fuel_key = 'DIESEL'
    elif 'PETROL' in material_desc or 'BENZIN' in material_desc or 'GASOLINE' in material_desc:
        is_fuel = True
        fuel_key = 'PETROL'
    elif 'NATURAL GAS' in material_desc or 'ERDGAS' in material_desc:
        is_fuel = True
        fuel_key = 'NATURAL_GAS'
        
    scope = 'Scope 1' if is_fuel else 'Scope 3'
    category = 'Fuel Combustion' if is_fuel else 'Purchased Goods & Services'
    
    # 5. Unit conversions and normalization
    original_value = qty
    original_unit = unit
    normalized_value = qty
    normalized_unit = unit
    
    emissions_tco2e = 0.0
    
    if is_fuel:
        # Convert all liquid fuels to Liters (L) or gases to Cubic Meters (M3)
        # Seeded fuel factors are in L (DIESEL, PETROL) or M3 (NATURAL_GAS)
        if fuel_key in ('DIESEL', 'PETROL'):
            # Convert units to Liters
            if unit in ('L', 'LTR', 'LITER'):
                normalized_value = qty
                normalized_unit = 'L'
            elif unit in ('GAL', 'GLL', 'GALLON'):
                normalized_value = qty * 3.78541
                normalized_unit = 'L'
                ef_details += f"Converted from Gallons ({qty} GAL) to Liters ({normalized_value:.2f} L). "
            elif unit in ('BBL', 'BARREL'):
                normalized_value = qty * 158.987
                normalized_unit = 'L'
                ef_details += f"Converted from Barrels ({qty} BBL) to Liters ({normalized_value:.2f} L). "
            elif unit in ('TO', 'TON', 'TONNE'):
                # 1 metric ton of diesel is approx 1197 Liters (density ~ 0.835 kg/L)
                normalized_value = qty * 1197.6
                normalized_unit = 'L'
                ef_details += f"Converted from Metric Tons ({qty} TO) of diesel to Liters ({normalized_value:.2f} L). "
            else:
                status = 'suspicious'
                errors.append(f"Inconsistent fuel unit '{unit}'. Defaulting to raw count.")
                normalized_unit = 'L'
        elif fuel_key == 'NATURAL_GAS':
            if unit in ('M3', 'CM'):
                normalized_value = qty
                normalized_unit = 'M3'
            elif unit in ('CF', 'CUBIC FEET'):
                # 1 Cubic Foot = 0.0283168 Cubic Meters
                normalized_value = qty * 0.0283168
                normalized_unit = 'M3'
                ef_details += f"Converted from Cubic Feet ({qty} CF) to Cubic Meters ({normalized_value:.2f} M3). "
            else:
                status = 'suspicious'
                errors.append(f"Inconsistent gas unit '{unit}'. Defaulting to raw count.")
                normalized_unit = 'M3'
                
        # Calculate Scope 1 Emissions
        ef_used = EmissionFactor.objects.filter(item_key=fuel_key).first()
        if ef_used:
            # emissions = Normalized Qty * Factor / 1000
            emissions_tco2e = (normalized_value * ef_used.factor) / 1000.0
            ef_details += f"{ef_used.source} - Fuel Factor: {ef_used.factor} kgCO2e/{ef_used.unit}"
        else:
            status = 'suspicious'
            errors.append(f"Emission factor for fuel '{fuel_key}' not found.")
    else:
        # Scope 3 - Procurement (Spend-based)
        # We can implement a simplified EEIO method where we assume standard intensity per currency spend
        # e.g., 0.25 kg CO2e per EUR spent for generic purchased goods.
        # If spent in USD, convert to EUR (assume static 1:1 or 0.9 for simplicity)
        normalized_unit = 'EUR'
        if currency == 'USD':
            normalized_value = spend * 0.92  # Mock conversion
            ef_details += f"Spend converted from USD ({spend} USD) to EUR ({normalized_value:.2f} EUR). "
        elif currency == 'GBP':
            normalized_value = spend * 1.18
            ef_details += f"Spend converted from GBP ({spend} GBP) to EUR ({normalized_value:.2f} EUR). "
        else:
            normalized_value = spend
            
        # Standard generic procurement emission factor
        # Seeded HOTEL factor exists but not generic spend. Let's use standard EEIO multiplier: 0.12 kgCO2e/EUR
        emissions_tco2e = (normalized_value * 0.12) / 1000.0
        ef_details += f"Breathe ESG EEIO Model - Factor: 0.12 kgCO2e/EUR spent for Category: Purchased Goods & Services"

    # Create ActivityData record
    activity = ActivityData.objects.create(
        tenant=tenant,
        raw_row=raw_row,
        facility=facility,
        scope=scope,
        category=category,
        start_date=posting_date,
        end_date=posting_date,
        original_value=original_value,
        original_unit=original_unit,
        normalized_value=normalized_value,
        normalized_unit=normalized_unit,
        calculated_emissions_tco2e=emissions_tco2e,
        emission_factor_used=ef_used,
        emission_factor_details=ef_details,
        status=status,
        analyst_notes=f"SAP ALV import. Warnings: {', '.join(errors)}" if errors else ""
    )
    
    # Audit Log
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
    else:
        raw_row.validation_status = 'approved'
    raw_row.save()
    
    return activity
