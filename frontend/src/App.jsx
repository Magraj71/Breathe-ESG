import { useState, useEffect } from 'react';

// API BASE URL pointing to our local Django dev server
const API_BASE = 'http://localhost:8000/api';

function App() {
  const [activeTab, setActiveTab] = useState('dashboard');
  const [tenants, setTenants] = useState([]);
  const [selectedTenant, setSelectedTenant] = useState(null);
  
  // Dashboard & Activity State
  const [dashboardData, setDashboardData] = useState(null);
  const [activities, setActivities] = useState([]);
  const [selectedActivity, setSelectedActivity] = useState(null);
  const [auditLogs, setAuditLogs] = useState([]);
  
  // Filtering states
  const [filterScope, setFilterScope] = useState('');
  const [filterStatus, setFilterStatus] = useState('');
  const [searchCategory, setSearchCategory] = useState('');
  
  // Multi-select for bulk actions
  const [selectedRowIds, setSelectedRowIds] = useState([]);
  
  // Mapping modals
  const [facilities, setFacilities] = useState([]);
  const [sapMappings, setSapMappings] = useState([]);
  const [utilityMappings, setUtilityMappings] = useState([]);
  const [mappingModal, setMappingModal] = useState(null); // 'sap' | 'utility' | null
  const [unmappedCodeToResolve, setUnmappedCodeToResolve] = useState('');
  const [mappingFacilityId, setMappingFacilityId] = useState('');

  // Uploader logs
  const [uploadStatus, setUploadStatus] = useState(null);

  // Fetch initial configuration on mount
  useEffect(() => {
    fetchTenants();
  }, []);

  // Fetch data whenever tenant changes
  useEffect(() => {
    if (selectedTenant) {
      refreshData();
      fetchConfiguration();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedTenant]);

  // Refresh whenever filter status updates
  useEffect(() => {
    if (selectedTenant) {
      fetchActivities();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filterScope, filterStatus, searchCategory]);

  function refreshData() {
    fetchDashboard();
    fetchActivities();
  }

  async function fetchTenants() {
    try {
      const res = await fetch(`${API_BASE}/tenants/`);
      const data = await res.json();
      setTenants(data);
      if (data.length > 0) {
        setSelectedTenant(data[0]);
      }
    } catch (err) {
      console.error('Failed to fetch tenants:', err);
    }
  }

  async function fetchDashboard() {
    try {
      const res = await fetch(`${API_BASE}/dashboard/`, {
        headers: { 'X-Tenant-ID': selectedTenant.id }
      });
      const data = await res.json();
      setDashboardData(data);
    } catch (err) {
      console.error('Failed to fetch dashboard:', err);
    }
  }

  async function fetchActivities() {
    try {
      let url = `${API_BASE}/activity/?`;
      if (filterScope) url += `scope=${filterScope}&`;
      if (filterStatus) url += `status=${filterStatus}&`;
      if (searchCategory) url += `category=${searchCategory}&`;
      
      const res = await fetch(url, {
        headers: { 'X-Tenant-ID': selectedTenant.id }
      });
      const data = await res.json();
      setActivities(data);
      setSelectedRowIds([]);
    } catch (err) {
      console.error('Failed to fetch activities:', err);
    }
  }

  async function fetchConfiguration() {
    try {
      const headers = { 'X-Tenant-ID': selectedTenant.id };
      
      const [facRes, sapRes, utilRes] = await Promise.all([
        fetch(`${API_BASE}/facilities/`, { headers }),
        fetch(`${API_BASE}/sap-mappings/`, { headers }),
        fetch(`${API_BASE}/utility-mappings/`, { headers })
      ]);
      
      setFacilities(await facRes.json());
      setSapMappings(await sapRes.json());
      setUtilityMappings(await utilRes.json());
    } catch (err) {
      console.error('Failed to fetch configurations:', err);
    }
  }

  // Drawer detail selection
  const handleSelectRow = async (activity) => {
    setSelectedActivity(activity);
    try {
      const res = await fetch(`${API_BASE}/activity/${activity.id}/audit/`, {
        headers: { 'X-Tenant-ID': selectedTenant.id }
      });
      const data = await res.json();
      setAuditLogs(data);
    } catch (err) {
      console.error('Failed to fetch audit log:', err);
    }
  };

  // Approve a single row
  const handleApproveRow = async (id) => {
    try {
      const res = await fetch(`${API_BASE}/activity/${id}/approve/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Tenant-ID': selectedTenant.id
        }
      });
      const updated = await res.json();
      if (selectedActivity && selectedActivity.id === id) {
        setSelectedActivity(updated);
        // Refresh audit logs
        handleSelectRow(updated);
      }
      refreshData();
    } catch (err) {
      console.error('Failed to approve row:', err);
    }
  };

  // Bulk Approve
  const handleBulkApprove = async () => {
    if (selectedRowIds.length === 0) return;
    try {
      const res = await fetch(`${API_BASE}/activity/bulk-approve/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Tenant-ID': selectedTenant.id
        },
        body: JSON.stringify({ ids: selectedRowIds })
      });
      const out = await res.json();
      alert(out.message || 'Bulk approval successful');
      refreshData();
    } catch (err) {
      console.error('Failed to bulk approve:', err);
    }
  };

  // Edit / Override analyst fields
  const handleSaveOverrides = async (id, value, notes, statusText) => {
    try {
      const res = await fetch(`${API_BASE}/activity/${id}/`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          'X-Tenant-ID': selectedTenant.id
        },
        body: JSON.stringify({
          normalized_value: value,
          analyst_notes: notes,
          status: statusText
        })
      });
      const updated = await res.json();
      if (updated.error) {
        alert(updated.error);
        return;
      }
      setSelectedActivity(updated);
      handleSelectRow(updated);
      refreshData();
    } catch (err) {
      console.error('Failed to save manual overrides:', err);
    }
  };

  // Save new facility mappings
  const handleSaveMapping = async (e) => {
    e.preventDefault();
    if (!unmappedCodeToResolve || !mappingFacilityId) return;

    try {
      const headers = {
        'Content-Type': 'application/json',
        'X-Tenant-ID': selectedTenant.id
      };
      
      let endpoint = '';
      let body = {};
      
      if (mappingModal === 'sap') {
        endpoint = `${API_BASE}/sap-mappings/`;
        body = { plant_code: unmappedCodeToResolve, facility: mappingFacilityId };
      } else {
        endpoint = `${API_BASE}/utility-mappings/`;
        body = { meter_number: unmappedCodeToResolve, facility: mappingFacilityId };
      }
      
      const res = await fetch(endpoint, {
        method: 'POST',
        headers,
        body: JSON.stringify(body)
      });
      
      await res.json();
      setMappingModal(null);
      setUnmappedCodeToResolve('');
      setMappingFacilityId('');
      
      // Auto refresh configuration and re-run retro-active normalization!
      await fetchConfiguration();
      refreshData();
      alert('Mapping saved successfully! System has re-normalized all related pending activity rows.');
    } catch (err) {
      console.error('Failed to save mapping:', err);
    }
  };

  // Open Resolver Modal
  const openResolverModal = (type, code) => {
    setMappingModal(type);
    setUnmappedCodeToResolve(code);
    if (facilities.length > 0) {
      setMappingFacilityId(facilities[0].id);
    }
  };

  // Multi-select helpers
  const handleToggleSelectAll = () => {
    if (selectedRowIds.length === activities.length) {
      setSelectedRowIds([]);
    } else {
      setSelectedRowIds(activities.map(a => a.id));
    }
  };

  const handleToggleSelectRow = (id) => {
    if (selectedRowIds.includes(id)) {
      setSelectedRowIds(selectedRowIds.filter(x => x !== id));
    } else {
      setSelectedRowIds([...selectedRowIds, id]);
    }
  };

  // MOCK SAMPLE DATA INGESTION
  const mockSAPData = [
    { WERKS: "DE01", MATXT: "DIESEL FUEL FOR GENERATOR", MENGE: 2400.0, MEINS: "L", WRBTR: 3200, WAERS: "EUR", BUDAT: "20260410" },
    { WERKS: "US01", MATXT: "DIESEL FUEL IN ASSEMBLY LINE", MENGE: 450.0, MEINS: "GAL", WRBTR: 1550, WAERS: "USD", BUDAT: "20260415" },
    { WERKS: "DE02", MATXT: "HEAVY HEATING OIL (DIESEL)", MENGE: 2.5, MEINS: "TO", WRBTR: 9100, WAERS: "EUR", BUDAT: "20260420" }, // DE02 is Unmapped
    { WERKS: "GB01", MATXT: "OFFICE SUPPLIES PROCUREMENT", MENGE: 10, MEINS: "ST", WRBTR: 5200, WAERS: "GBP", BUDAT: "20260425" } // Scope 3 Goods
  ];

  const mockUtilityData = [
    { meter_number: "MTR-DE-8012", utility_provider: "Stadtwerke München", start_date: "2026-04-12", end_date: "2026-05-11", usage_kwh: 14500.0, total_charges: 4200.0 },
    { meter_number: "MTR-US-5124", utility_provider: "Austin Energy", start_date: "2026-04-15", end_date: "2026-05-14", usage_kwh: 48000.0, total_charges: 12100.0 },
    { meter_number: "MTR-GB-9921", utility_provider: "British Gas", start_date: "2026-04-01", end_date: "2026-04-30", usage_kwh: 115000.0, total_charges: 28500.0 }, // Over consumption spike
    { meter_number: "MTR-UNMAPPED-99", utility_provider: "Pacific Gas & Electric", start_date: "2026-05-01", end_date: "2026-05-31", usage_kwh: 9200.0, total_charges: 2100.0 } // Unmapped Meter
  ];

  const mockTravelData = [
    { segment_type: "FLIGHT", start_date: "2026-04-05", end_date: "2026-04-06", origin: "SFO", destination: "LHR", cabin_class: "BUSINESS" }, // Long-haul business
    { segment_type: "FLIGHT", start_date: "2026-04-12", end_date: "2026-04-12", origin: "SFO", destination: "JFK", cabin_class: "ECONOMY" }, // Medium-haul economy
    { segment_type: "HOTEL", start_date: "2026-04-05", end_date: "2026-04-09", destination: "LONDON, UK", hotel_nights: 4 }, // UK Hotel Nights
    { segment_type: "HOTEL", start_date: "2026-04-15", end_date: "2026-04-20", destination: "MUNICH, GERMANY", hotel_nights: 5 }, // DE Hotel Nights
    { segment_type: "FLIGHT", start_date: "2026-05-02", end_date: "2026-05-04", origin: "XYZ", destination: "LHR", cabin_class: "ECONOMY" } // Failed coords
  ];

  const triggerIngest = async (type, mockSet) => {
    setUploadStatus(`Uploading and parsing ${type} stream...`);
    try {
      const res = await fetch(`${API_BASE}/ingest/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Tenant-ID': selectedTenant.id
        },
        body: JSON.stringify({
          source_type: type,
          file_name: `mock_${type.toLowerCase()}_export_2026.csv`,
          records: mockSet
        })
      });
      const data = await res.json();
      if (res.status === 201) {
        setUploadStatus(`Ingestion Successful! Created ${data.normalized_activities_created} records. Warnings: ${data.warnings.length}`);
        refreshData();
      } else {
        setUploadStatus(`Ingestion Failed: ${data.error}`);
      }
    } catch (err) {
      setUploadStatus(`Upload failed: ${err.message}`);
    }
  };

  return (
    <div className="app-container">
      {/* Sidebar Navigation */}
      <aside className="sidebar">
        <div className="logo-container">
          <div className="logo-dot"></div>
          <span className="logo-text">Breathe ESG</span>
          <span className="logo-badge">Audit</span>
        </div>

        {/* Workspace Multi-tenancy Simulator */}
        <div className="workspace-selector">
          <span className="workspace-label">Current Client Workspace</span>
          <select 
            className="workspace-select"
            value={selectedTenant ? selectedTenant.id : ''}
            onChange={(e) => {
              const selected = tenants.find(t => t.id === e.target.value);
              setSelectedTenant(selected);
            }}
          >
            {tenants.map(t => (
              <option key={t.id} value={t.id}>{t.name}</option>
            ))}
          </select>
        </div>

        <ul className="nav-menu">
          <li className={`nav-item ${activeTab === 'dashboard' ? 'active' : ''}`} onClick={() => setActiveTab('dashboard')}>
            📊 Dashboard Summary
          </li>
          <li className={`nav-item ${activeTab === 'review' ? 'active' : ''}`} onClick={() => { setActiveTab('review'); fetchActivities(); }}>
            🛡️ Analyst Review Board
          </li>
          <li className={`nav-item ${activeTab === 'ingestion' ? 'active' : ''}`} onClick={() => setActiveTab('ingestion')}>
            📥 Data Ingestion Hub
          </li>
          <li className={`nav-item ${activeTab === 'configs' ? 'active' : ''}`} onClick={() => setActiveTab('configs')}>
            ⚙️ Scope Mappings
          </li>
        </ul>
      </aside>

      {/* Main Workspace Dashboard Content */}
      <main className="main-content">
        <header className="top-header">
          <div className="header-title">
            <h1>{activeTab === 'dashboard' ? 'ESG Carbon Ledger HUD' : activeTab === 'review' ? 'Verification & Sign-off Console' : activeTab === 'ingestion' ? 'Multi-Source Ingestion Console' : 'Scope Lookup Configuration'}</h1>
            <p>Active Tenant Sandbox: <strong style={{color: '#6366f1'}}>{selectedTenant?.name}</strong> • Normalization Standard: GHG Protocol</p>
          </div>
          <button className="btn btn-secondary" onClick={refreshData}>🔄 Refresh Ledger</button>
        </header>

        {/* TAB 1: DASHBOARD SUMMARY */}
        {activeTab === 'dashboard' && dashboardData && (
          <>
            <div className="kpi-grid">
              <div className="glass-card kpi-card">
                <span className="kpi-label">Approved Footprint</span>
                <div className="kpi-value">{dashboardData.metrics.total_approved_tco2e.toLocaleString()} <span style={{fontSize: '14px', color: 'var(--text-secondary)'}}>tCO2e</span></div>
                <span className="kpi-sub">Total verified corporate footprint</span>
              </div>
              <div className="glass-card kpi-card scope1">
                <span className="kpi-label">Scope 1 (Direct)</span>
                <div className="kpi-value" style={{color: 'var(--scope1)'}}>{dashboardData.metrics.scope1_tco2e.toLocaleString()} <span style={{fontSize: '14px', color: 'var(--text-secondary)'}}>tCO2e</span></div>
                <span className="kpi-sub">Fuel combustion & chemical leaks</span>
              </div>
              <div className="glass-card kpi-card scope2">
                <span className="kpi-label">Scope 2 (Indirect)</span>
                <div className="kpi-value" style={{color: 'var(--scope2)'}}>{dashboardData.metrics.scope2_tco2e.toLocaleString()} <span style={{fontSize: '14px', color: 'var(--text-secondary)'}}>tCO2e</span></div>
                <span className="kpi-sub">Purchased electricity & heating</span>
              </div>
              <div className="glass-card kpi-card scope3">
                <span className="kpi-label">Scope 3 (Value Chain)</span>
                <div className="kpi-value" style={{color: 'var(--scope3)'}}>{dashboardData.metrics.scope3_tco2e.toLocaleString()} <span style={{fontSize: '14px', color: 'var(--text-secondary)'}}>tCO2e</span></div>
                <span className="kpi-sub">Business travel & procurement</span>
              </div>
            </div>

            {/* Scope Visualizer Chart */}
            <div className="glass-card">
              <h3>Scope Breakdown Proportions</h3>
              <div className="hud-progress">
                {(() => {
                  const s1Val = dashboardData.metrics.scope1_tco2e;
                  const s2Val = dashboardData.metrics.scope2_tco2e;
                  const s3Val = dashboardData.metrics.scope3_tco2e;
                  const totalVal = s1Val + s2Val + s3Val;
                  
                  if (totalVal === 0) return <div style={{width: '100%', background: 'rgba(255,255,255,0.05)'}}></div>;
                  
                  const p1 = (s1Val / totalVal) * 100;
                  const p2 = (s2Val / totalVal) * 100;
                  const p3 = (s3Val / totalVal) * 100;

                  return (
                    <>
                      <div className="hud-progress-seg s1" style={{width: `${p1}%`}} title={`Scope 1: ${p1.toFixed(1)}%`}></div>
                      <div className="hud-progress-seg s2" style={{width: `${p2}%`}} title={`Scope 2: ${p2.toFixed(1)}%`}></div>
                      <div className="hud-progress-seg s3" style={{width: `${p3}%`}} title={`Scope 3: ${p3.toFixed(1)}%`}></div>
                    </>
                  );
                })()}
              </div>
              <div style={{display: 'flex', gap: '24px', marginTop: '16px', fontSize: '13px'}}>
                <span style={{display: 'flex', alignItems: 'center', gap: '6px'}}><span style={{width: 8, height: 8, borderRadius: '50%', background: 'var(--scope1)'}}></span> Scope 1</span>
                <span style={{display: 'flex', alignItems: 'center', gap: '6px'}}><span style={{width: 8, height: 8, borderRadius: '50%', background: 'var(--scope2)'}}></span> Scope 2</span>
                <span style={{display: 'flex', alignItems: 'center', gap: '6px'}}><span style={{width: 8, height: 8, borderRadius: '50%', background: 'var(--scope3)'}}></span> Scope 3</span>
              </div>
            </div>

            {/* Quality Hud card */}
            <div className="kpi-grid" style={{gridTemplateColumns: '1fr 1fr'}}>
              <div className="glass-card">
                <h3>Verification Progress Summary</h3>
                <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '20px 0'}}>
                  <span style={{fontSize: '32px', fontWeight: 8}}>{dashboardData.review_status.completion_rate}%</span>
                  <span style={{color: 'var(--text-secondary)'}}>{dashboardData.review_status.approved} of {dashboardData.review_status.total} rows locked</span>
                </div>
                <div className="hud-progress" style={{height: '6px'}}>
                  <div style={{background: 'var(--success)', width: `${dashboardData.review_status.completion_rate}%`}}></div>
                </div>
                <div style={{display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 10, marginTop: '20px', fontSize: '12px', textAlign: 'center'}}>
                  <div style={{background: 'rgba(255,255,255,0.02)', padding: '8px', borderRadius: '8px'}}>
                    <div style={{color: 'var(--success)', fontWeight: 7}}>{dashboardData.review_status.approved}</div>
                    <div style={{color: 'var(--text-muted)'}}>Approved</div>
                  </div>
                  <div style={{background: 'rgba(255,255,255,0.02)', padding: '8px', borderRadius: '8px'}}>
                    <div style={{color: 'var(--warning)', fontWeight: 7}}>{dashboardData.review_status.suspicious}</div>
                    <div style={{color: 'var(--text-muted)'}}>Suspicious</div>
                  </div>
                  <div style={{background: 'rgba(255,255,255,0.02)', padding: '8px', borderRadius: '8px'}}>
                    <div style={{color: 'var(--text-secondary)', fontWeight: 7}}>{dashboardData.review_status.pending}</div>
                    <div style={{color: 'var(--text-muted)'}}>Pending</div>
                  </div>
                  <div style={{background: 'rgba(255,255,255,0.02)', padding: '8px', borderRadius: '8px'}}>
                    <div style={{color: 'var(--danger)', fontWeight: 7}}>{dashboardData.review_status.rejected}</div>
                    <div style={{color: 'var(--text-muted)'}}>Rejected</div>
                  </div>
                </div>
              </div>

              {/* Category distribution */}
              <div className="glass-card">
                <h3>Emissions Category Ledger</h3>
                <div style={{display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '16px'}}>
                  {dashboardData.category_breakdown.length === 0 ? (
                    <span style={{color: 'var(--text-muted)', fontSize: '14px'}}>No approved category emissions yet. Go verify records in the review board.</span>
                  ) : (
                    dashboardData.category_breakdown.map((c, i) => (
                      <div key={i} style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '14px'}}>
                        <span>{c.category}</span>
                        <strong style={{fontFamily: 'var(--font-mono)'}}>{c.emissions.toLocaleString()} tCO2e</strong>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </>
        )}

        {/* TAB 2: REVIEW BOARD */}
        {activeTab === 'review' && (
          <div className="glass-card" style={{display: 'flex', flexDirection: 'column', gap: '20px'}}>
            
            {/* Search/Filters */}
            <div className="filter-bar">
              <input 
                type="text" 
                placeholder="Search Categories (e.g. Electricity, Fuel...)"
                className="search-input"
                value={searchCategory}
                onChange={(e) => setSearchCategory(e.target.value)}
              />
              <select className="filter-select" value={filterScope} onChange={(e) => setFilterScope(e.target.value)}>
                <option value="">All Scopes</option>
                <option value="Scope 1">Scope 1</option>
                <option value="Scope 2">Scope 2</option>
                <option value="Scope 3">Scope 3</option>
              </select>
              <select className="filter-select" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
                <option value="">All Verification Statuses</option>
                <option value="pending_review">Pending Review</option>
                <option value="suspicious">Suspicious / Anomalies</option>
                <option value="approved">Approved & Locked</option>
                <option value="rejected">Rejected</option>
              </select>

              {/* Bulk actions */}
              {selectedRowIds.length > 0 && (
                <button 
                  className="btn btn-success" 
                  onClick={handleBulkApprove}
                  style={{marginLeft: 'auto'}}
                >
                  🔒 Bulk Approve Selected ({selectedRowIds.length})
                </button>
              )}
            </div>

            {/* Activities Table */}
            <div className="data-table-container">
              <table className="data-table">
                <thead>
                  <tr>
                    <th style={{width: '40px'}}>
                      <input 
                        type="checkbox" 
                        checked={activities.length > 0 && selectedRowIds.length === activities.length} 
                        onChange={handleToggleSelectAll} 
                      />
                    </th>
                    <th>Scope</th>
                    <th>Category</th>
                    <th>Resolved Location</th>
                    <th>Normalized Timeline</th>
                    <th>Original Input</th>
                    <th>Normalized Activity</th>
                    <th>Carbon (tCO2e)</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {activities.length === 0 ? (
                    <tr>
                      <td colSpan="9" style={{textAlign: 'center', color: 'var(--text-muted)', padding: '40px'}}>
                        No corporate activity records found matching active filters. Go to the Ingestion Hub to stream data.
                      </td>
                    </tr>
                  ) : (
                    activities.map((a) => {
                      const isSelected = selectedRowIds.includes(a.id);
                      return (
                        <tr 
                          key={a.id} 
                          className={selectedActivity?.id === a.id ? 'selected' : ''}
                          onClick={() => handleSelectRow(a)}
                        >
                          <td onClick={(e) => { e.stopPropagation(); handleToggleSelectRow(a.id); }}>
                            <input 
                              type="checkbox" 
                              checked={isSelected}
                              disabled={a.is_locked}
                              onChange={() => {}} 
                            />
                          </td>
                          <td>
                            <span className={`badge scope-${a.scope === 'Scope 1' ? '1' : a.scope === 'Scope 2' ? '2' : '3'}`}>
                              {a.scope}
                            </span>
                          </td>
                          <td style={{fontWeight: 6}}>{a.category}</td>
                          <td>{a.facility_details ? a.facility_details.name : <span style={{color: 'var(--warning)', cursor: 'pointer'}} onClick={(e) => {
                            e.stopPropagation();
                            // Detect source code mapping required
                            const raw = a.raw_payload;
                            if (a.scope === 'Scope 1') {
                              openResolverModal('sap', raw.WERKS || raw.plant_code);
                            } else {
                              openResolverModal('utility', raw.meter_number);
                            }
                          }}>⚠️ Map Location</span>}</td>
                          <td>{a.start_date} {a.start_date !== a.end_date ? `to ${a.end_date}` : ''}</td>
                          <td style={{fontFamily: 'var(--font-mono)'}}>{a.original_value.toLocaleString()} {a.original_unit}</td>
                          <td style={{fontFamily: 'var(--font-mono)'}}>{a.normalized_value.toLocaleString()} {a.normalized_unit}</td>
                          <td style={{fontFamily: 'var(--font-mono)', fontWeight: 7}}>{a.calculated_emissions_tco2e.toFixed(3)} t</td>
                          <td>
                            <span className={`badge status-${a.status.replace('_', '')}`}>
                              {a.status === 'pending_review' ? 'Pending' : a.status === 'suspicious' ? 'Anomalous' : a.status}
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 3: DATA INGESTION HUB */}
        {activeTab === 'ingestion' && (
          <div style={{display: 'flex', flexDirection: 'column', gap: '32px'}}>
            <div className="glass-card">
              <h2>Onboard and Load Mock Data Streams</h2>
              <p style={{color: 'var(--text-secondary)', marginTop: '8px', marginBottom: '24px'}}>
                Breathe ESG normalized ingestion pipeline supports uploading client exports from multiple platforms. Click the templates below to seed highly complex, realistic real-world data logs, simulate plant mapping exceptions, and analyze pro-rata splitting.
              </p>
              
              <div className="upload-grid">
                <div className="uploader-card" onClick={() => triggerIngest('SAP', mockSAPData)}>
                  <div className="uploader-icon">🏢</div>
                  <div className="uploader-title">SAP Fuel & Procurement ALV Export</div>
                  <div className="uploader-desc">Simulate German fields, inconsistent units (gallon/tons), and plant mappings.</div>
                </div>

                <div className="uploader-card" onClick={() => triggerIngest('UTILITY', mockUtilityData)}>
                  <div className="uploader-icon">⚡</div>
                  <div className="uploader-title">Utility Electricity CSV Portal Scrapes</div>
                  <div className="uploader-desc">Simulate pro-rata calendar splitting, meter locations, and usage spikes.</div>
                </div>

                <div className="uploader-card" onClick={() => triggerIngest('TRAVEL', mockTravelData)}>
                  <div className="uploader-icon">✈️</div>
                  <div className="uploader-title">Concur Corporate Travel Export</div>
                  <div className="uploader-desc">Simulate flight codes (Haversine distances), business classes, and hotel nights.</div>
                </div>
              </div>

              {uploadStatus && (
                <div style={{marginTop: '24px', padding: '16px', background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-glass)', borderRadius: '12px', fontSize: '14px', color: '#a7f3d0'}}>
                  <strong>Pipeline Status:</strong> {uploadStatus}
                </div>
              )}
            </div>

            {/* Ingestion Engine Explanation */}
            <div className="glass-card">
              <h3>Technical Ingestion Pipeline Flow</h3>
              <div style={{display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '20px', marginTop: '16px', fontSize: '13px', color: 'var(--text-secondary)'}}>
                <div style={{background: 'rgba(255,255,255,0.01)', padding: '16px', border: '1px solid var(--border-glass)', borderRadius: '10px'}}>
                  <strong style={{color: '#fff', display: 'block', marginBottom: '8px'}}>1. Ingestion Log</strong>
                  Immutable storage of uploaded raw JSON blocks (`RawDataRow`) linked to parent jobs. Maintains raw integrity for ESG audit logs.
                </div>
                <div style={{background: 'rgba(255,255,255,0.01)', padding: '16px', border: '1px solid var(--border-glass)', borderRadius: '10px'}}>
                  <strong style={{color: '#fff', display: 'block', marginBottom: '8px'}}>2. Density & Math Engine</strong>
                  Translates German codes, converts Gallons/Tons to standard Liters, splits calendar-month pro-rata, and models IATA-to-distance.
                </div>
                <div style={{background: 'rgba(255,255,255,0.01)', padding: '16px', border: '1px solid var(--border-glass)', borderRadius: '10px'}}>
                  <strong style={{color: '#fff', display: 'block', marginBottom: '8px'}}>3. Verification Board</strong>
                  Flag anomalies, missing mapping warnings, allow analyst comments, overrides, and final locking for immutable auditor exports.
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: CONFIGURATION */}
        {activeTab === 'configs' && (
          <div style={{display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '32px'}}>
            
            {/* SAP plant mapping config */}
            <div className="glass-card" style={{display: 'flex', flexDirection: 'column', gap: '20px'}}>
              <h3>🏢 SAP Plant Codes (WERKS) Mapping</h3>
              <p style={{color: 'var(--text-secondary)', fontSize: '13px'}}>Maps internal SAP plant codes (e.g. DE01) to physical, geo-located facility objects. Required to calculate regional emissions factors correctly.</p>
              
              <div className="data-table-container">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>SAP Plant Code</th>
                      <th>Mapped Facility</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sapMappings.map((m) => (
                      <tr key={m.id}>
                        <td style={{fontFamily: 'var(--font-mono)', fontWeight: 7}}>{m.plant_code}</td>
                        <td>{m.facility_name}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Utility Meter mapping config */}
            <div className="glass-card" style={{display: 'flex', flexDirection: 'column', gap: '20px'}}>
              <h3>⚡ Utility Meter Mappings</h3>
              <p style={{color: 'var(--text-secondary)', fontSize: '13px'}}>Maps facilities department meter account numbers to facilities. Resolves regional grid emission intensities (e.g. eGRID ERCOT vs UK Grid).</p>
              
              <div className="data-table-container">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Meter Number</th>
                      <th>Provider</th>
                      <th>Mapped Facility</th>
                    </tr>
                  </thead>
                  <tbody>
                    {utilityMappings.map((m) => (
                      <tr key={m.id}>
                        <td style={{fontFamily: 'var(--font-mono)', fontWeight: 7}}>{m.meter_number}</td>
                        <td>{m.utility_provider}</td>
                        <td>{m.facility_name}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* INSPECTOR DRAWER SIDE-PANEL */}
      {selectedActivity && (
        <div className="drawer-backdrop" onClick={() => setSelectedActivity(null)}>
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
              <h2>Auditor Activity Inspector</h2>
              <button 
                className="btn btn-secondary" 
                style={{padding: '6px 12px', fontSize: '12px'}} 
                onClick={() => setSelectedActivity(null)}
              >
                ✕ Close
              </button>
            </div>

            <div>
              <span className={`badge scope-${selectedActivity.scope === 'Scope 1' ? '1' : selectedActivity.scope === 'Scope 2' ? '2' : '3'}`} style={{marginBottom: '8px'}}>
                {selectedActivity.scope}
              </span>
              <h3>{selectedActivity.category}</h3>
              <p style={{color: 'var(--text-secondary)', fontSize: '13px', marginTop: '4px'}}>Record UUID: {selectedActivity.id}</p>
            </div>

            {/* Raw vs Normalized Compare Block */}
            <div className="compare-container">
              <div className="compare-box">
                <span className="compare-title">Immutable Source of Truth (Raw JSON Upload)</span>
                <pre className="json-block">
                  {JSON.stringify(selectedActivity.raw_payload, null, 2)}
                </pre>
              </div>
              
              <div className="compare-box" style={{borderColor: 'rgba(99,102,241,0.2)'}}>
                <span className="compare-title" style={{color: '#6366f1'}}>Normalized Carbon Ledger Properties</span>
                <div style={{display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '13px', marginTop: '8px'}}>
                  <div style={{display: 'flex', justifyContent: 'space-between'}}>
                    <span style={{color: 'var(--text-secondary)'}}>Resolved Location:</span>
                    <strong>{selectedActivity.facility_details?.name || 'Unresolved mapping exception'}</strong>
                  </div>
                  <div style={{display: 'flex', justifyContent: 'space-between'}}>
                    <span style={{color: 'var(--text-secondary)'}}>Electrical Grid Region:</span>
                    <strong>{selectedActivity.facility_details?.electrical_grid_region || 'N/A'}</strong>
                  </div>
                  <div style={{display: 'flex', justifyContent: 'space-between'}}>
                    <span style={{color: 'var(--text-secondary)'}}>Start Date:</span>
                    <strong>{selectedActivity.start_date}</strong>
                  </div>
                  <div style={{display: 'flex', justifyContent: 'space-between'}}>
                    <span style={{color: 'var(--text-secondary)'}}>End Date:</span>
                    <strong>{selectedActivity.end_date}</strong>
                  </div>
                  <div style={{display: 'flex', justifyContent: 'space-between'}}>
                    <span style={{color: 'var(--text-secondary)'}}>Original Quantity:</span>
                    <strong>{selectedActivity.original_value.toLocaleString()} {selectedActivity.original_unit}</strong>
                  </div>
                  <div style={{display: 'flex', justifyContent: 'space-between'}}>
                    <span style={{color: 'var(--text-secondary)'}}>Normalized Quantity:</span>
                    <strong>{selectedActivity.normalized_value.toLocaleString()} {selectedActivity.normalized_unit}</strong>
                  </div>
                </div>
              </div>
            </div>

            {/* Auditable math block */}
            <div className="compare-box" style={{background: 'rgba(99,102,241,0.02)', borderColor: 'rgba(99,102,241,0.25)'}}>
              <span className="compare-title" style={{color: '#6366f1'}}>Auditable Carbon Calculation math</span>
              <div style={{margin: '8px 0'}}>
                <span style={{fontSize: '18px', fontWeight: 7, fontFamily: 'var(--font-mono)'}}>
                  {selectedActivity.normalized_value.toLocaleString()} {selectedActivity.normalized_unit} x {selectedActivity.emission_factor_details ? selectedActivity.emission_factor_details.split(' - ')[1]?.split('Factor:')[1]?.split(' ')[1] || '0.12' : '0.12'} = {selectedActivity.calculated_emissions_tco2e.toFixed(3)} tCO2e
                </span>
              </div>
              <p style={{fontSize: '11px', color: 'var(--text-muted)'}}>
                Emission Database Factor Ref: {selectedActivity.emission_factor_details || 'Breathe ESG Seeded EEIO Factor'}
              </p>
            </div>

            {/* Action buttons */}
            <div style={{display: 'flex', flexDirection: 'column', gap: '16px'}}>
              <h3>Verification Notes & Override controls</h3>
              <div style={{display: 'flex', flexDirection: 'column', gap: '8px'}}>
                <label style={{fontSize: '12px', color: 'var(--text-secondary)'}}>Analyst Verification Justification Notes</label>
                <textarea 
                  className="search-input" 
                  style={{width: '100%', minHeight: '80px', maxWidth: '100%', fontSize: '13px'}}
                  value={selectedActivity.analyst_notes}
                  disabled={selectedActivity.is_locked}
                  onChange={(e) => setSelectedActivity({...selectedActivity, analyst_notes: e.target.value})}
                  placeholder="Provide compliance notes or override reasons..."
                />
              </div>

              {!selectedActivity.is_locked ? (
                <div style={{display: 'flex', gap: '12px'}}>
                  <button 
                    className="btn btn-success"
                    style={{flexGrow: 1}}
                    onClick={() => handleApproveRow(selectedActivity.id)}
                  >
                    🔒 Approve & Lock for Audit
                  </button>
                  <button 
                    className="btn btn-secondary"
                    style={{background: 'rgba(245,158,11,0.1)', color: 'var(--warning)', borderColor: 'rgba(245,158,11,0.2)'}}
                    onClick={() => handleSaveOverrides(selectedActivity.id, selectedActivity.normalized_value, selectedActivity.analyst_notes, 'suspicious')}
                  >
                    ⚠️ Flag Suspicious
                  </button>
                  <button 
                    className="btn btn-secondary"
                    style={{background: 'rgba(244,63,94,0.1)', color: 'var(--danger)', borderColor: 'rgba(244,63,94,0.2)'}}
                    onClick={() => handleSaveOverrides(selectedActivity.id, selectedActivity.normalized_value, selectedActivity.analyst_notes, 'rejected')}
                  >
                    ✕ Reject Row
                  </button>
                </div>
              ) : (
                <div style={{background: 'rgba(16, 185, 129, 0.05)', border: '1px solid var(--success)', borderRadius: '12px', padding: '16px', display: 'flex', alignItems: 'center', gap: '12px'}}>
                  <span style={{fontSize: '24px'}}>🛡️</span>
                  <div>
                    <strong style={{color: 'var(--success)', display: 'block', fontSize: '14px'}}>Verified & Locked for Audit</strong>
                    <span style={{fontSize: '11px', color: 'var(--text-secondary)'}}>
                      Approved by {selectedActivity.approved_by_name} at {new Date(selectedActivity.approved_at).toLocaleString()}
                    </span>
                  </div>
                </div>
              )}
            </div>

            {/* Audit Log Timeline */}
            <div style={{display: 'flex', flexDirection: 'column', gap: '16px'}}>
              <h3>Compliance Audit Trail</h3>
              <div className="timeline">
                {auditLogs.map((log, index) => (
                  <div className="timeline-item" key={log.id}>
                    <div className={`timeline-dot ${index === 0 ? 'active' : ''}`}></div>
                    <div className="timeline-content">
                      <span className="timeline-text">
                        Record <strong>{log.action}</strong> {log.user_name ? `by ${log.user_name}` : 'by System Ingestion Pipeline'}
                      </span>
                      {log.before_state && log.after_state && (
                        <span className="timeline-time" style={{color: 'var(--text-muted)', fontSize: '11px'}}>
                          Changed status from {log.before_state.status || 'unknown'} to {log.after_state.status || 'unknown'}
                        </span>
                      )}
                      <span className="timeline-time">{new Date(log.timestamp).toLocaleString()}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* DYNAMIC RESOLUTION MAPPING MODAL */}
      {mappingModal && (
        <div className="modal-backdrop">
          <form className="modal" onSubmit={handleSaveMapping}>
            <div>
              <h2 style={{fontSize: '20px'}}>⚠️ Mapping Lookup Resolver</h2>
              <p style={{color: 'var(--text-secondary)', fontSize: '13px', marginTop: '6px'}}>
                The {mappingModal === 'sap' ? 'SAP plant code' : 'Utility Meter number'} <strong>"{unmappedCodeToResolve}"</strong> has no mapped physical facility. Choose a facility below to establish the mapping and retroactively normalize pending activities.
              </p>
            </div>

            <div style={{display: 'flex', flexDirection: 'column', gap: '8px'}}>
              <label style={{fontSize: '12px', color: 'var(--text-secondary)'}}>Choose Physical Facility</label>
              <select 
                className="filter-select" 
                style={{width: '100%'}}
                value={mappingFacilityId}
                onChange={(e) => setMappingFacilityId(e.target.value)}
              >
                {facilities.map(f => (
                  <option key={f.id} value={f.id}>{f.name} ({f.region_or_country})</option>
                ))}
              </select>
            </div>

            <div style={{display: 'flex', gap: '12px', marginTop: '10px'}}>
              <button className="btn btn-primary" style={{flexGrow: 1}} type="submit">Establish Mapping</button>
              <button className="btn btn-secondary" type="button" onClick={() => setMappingModal(null)}>Cancel</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default App;
