import calendar
from datetime import datetime, date, timedelta
from api.models import RawDataRow, ActivityData, UtilityMeter, EmissionFactor, AuditLog

def parse_utility_date(date_str):
    for fmt in ('%Y-%m-%d', '%d.%m.%Y', '%m/%d/%Y'):
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unable to parse utility date: {date_str}")

def parse_utility_row(raw_row: RawDataRow):
    """
    Parses a utility electricity record, performs a pro-rata billing period split across
    calendar months, maps the meter to a facility, and calculates Scope 2 carbon emissions.
    """
    payload = raw_row.raw_payload
    tenant = raw_row.tenant
    
    meter_number = payload.get('meter_number', '').strip()
    utility_provider = payload.get('utility_provider', '').strip()
    
    start_date = parse_utility_date(payload.get('start_date'))
    end_date = parse_utility_date(payload.get('end_date'))
    usage_kwh = float(payload.get('usage_kwh', 0.0))
    total_charges = float(payload.get('total_charges', 0.0))
    
    if start_date >= end_date:
        raise ValueError(f"Start date ({start_date}) must be before end date ({end_date})")
        
    # 1. Resolve facility from meter number
    meter_mapping = UtilityMeter.objects.filter(tenant=tenant, meter_number=meter_number).first()
    
    status = 'pending_review'
    errors = []
    facility = None
    ef_used = None
    ef_details = ''
    
    if not meter_mapping:
        status = 'suspicious'
        errors.append(f"Unmapped Utility Meter ID '{meter_number}'. Needs manual facility assignment.")
    else:
        facility = meter_mapping.facility
        # Resolve electricity grid emission factor
        grid_region = facility.electrical_grid_region
        ef_used = EmissionFactor.objects.filter(item_key=grid_region).first()
        if not ef_used:
            errors.append(f"No grid emission factor found for region '{grid_region}'.")
            status = 'suspicious'
        else:
            ef_details = f"{ef_used.source} - Grid Factor: {ef_used.factor} kgCO2e/kWh ({grid_region})"

    # 2. Perform Pro-rata split across calendar months
    total_days = (end_date - start_date).days + 1
    daily_usage = usage_kwh / total_days
    daily_charges = total_charges / total_days
    
    # Track splits
    splits = []
    current_date = start_date
    
    while current_date <= end_date:
        # Determine the end of the current month, or the bill end date (whichever comes first)
        year = current_date.year
        month = current_date.month
        last_day_of_month = date(year, month, calendar.monthrange(year, month)[1])
        segment_end = min(last_day_of_month, end_date)
        
        segment_days = (segment_end - current_date).days + 1
        segment_usage = daily_usage * segment_days
        segment_charges = daily_charges * segment_days
        
        splits.append({
            'start': current_date,
            'end': segment_end,
            'days': segment_days,
            'usage_kwh': segment_usage,
            'charges': segment_charges
        })
        
        # Advance to the first of the next month
        current_date = segment_end + timedelta(days=1)
        
    activities = []
    
    # 3. Save a normalized ActivityData row for each split segment
    for i, split in enumerate(splits):
        seg_emissions_tco2e = 0.0
        if ef_used:
            # emissions = kWh * kgCO2e/kWh / 1000
            seg_emissions_tco2e = (split['usage_kwh'] * ef_used.factor) / 1000.0
            
        # Is there a usage anomaly?
        # Let's say if usage is > 100,000 kWh per month, let's flag as suspicious (just an example of logical rules)
        row_status = status
        row_errors = list(errors)
        if split['usage_kwh'] > 100000:
            row_status = 'suspicious'
            row_errors.append(f"Electricity consumption spike detected: {split['usage_kwh']:.1f} kWh in a single month segment.")

        activity = ActivityData.objects.create(
            tenant=tenant,
            raw_row=raw_row,
            facility=facility,
            scope='Scope 2',
            category='Purchased Electricity',
            start_date=split['start'],
            end_date=split['end'],
            original_value=usage_kwh,
            original_unit='KWH',
            normalized_value=split['usage_kwh'],
            normalized_unit='KWH',
            calculated_emissions_tco2e=seg_emissions_tco2e,
            emission_factor_used=ef_used,
            emission_factor_details=ef_details,
            status=row_status,
            analyst_notes=f"Segment {i+1}/{len(splits)} of prorated utility bill. Errors: {', '.join(row_errors)}" if row_errors else f"Segment {i+1}/{len(splits)} of prorated utility bill."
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
        activities.append(activity)
        
    if errors:
        raw_row.validation_status = 'suspicious'
        raw_row.validation_errors = errors
    else:
        raw_row.validation_status = 'approved'
    raw_row.save()
    
    return activities
