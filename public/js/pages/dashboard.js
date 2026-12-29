import { api } from '../api.js';
import { icons } from '../icons.js';
import { CrowdTripRealMap } from '../map_real.js';
import { navigate, state } from '../state.js';
import { esc, fmtDate, inr, toast } from '../utils.js';

let dashMap = null;
let docClickHandler = null;

export function destroyDashboard() {
  if (docClickHandler) {
    document.removeEventListener('click', docClickHandler);
    docClickHandler = null;
  }
  if (dashMap) {
    dashMap.destroy();
    dashMap = null;
  }
}

export async function renderDashboard(container) {
  destroyDashboard();
  const layerState = {
    flights: true,
    cabs: true,
    groups: true,
    recommendations: true,
    heatmap: false,
  };
  let styleMode = 'dark';
  let activeExp = 'flights_india';
  const cities = state.config.cities || [];

  container.innerHTML = `
    <div class="dashboard-grid">
      <div class="map-stage" id="dash-map-stage">
        <div class="map-canvas-wrap" id="dash-map-canvas"></div>

        <div class="map-overlay-top" style="align-items:flex-start">
          <div class="flex-col gap-2" style="max-width:440px;width:100%">
            <div class="flex gap-2 wrap">
              <div class="map-search-wrap" style="flex:1;min-width:190px">
                <div class="topbar-search" style="background:var(--bg-glass-strong);padding:7px 13px">
                  ${icons.search()}
                  <input id="map-loc-search" placeholder="Search city, landmark, or airport…" autocomplete="off" />
                </div>
                <div class="map-autocomplete" id="map-loc-ac" style="display:none"></div>
              </div>
              <form class="flex items-center gap-1 glass" id="map-flight-search" style="padding:4px 6px;border-radius:999px">
                <select id="mf-orig" style="background:transparent;border:none;color:#fff;font-size:12px;font-weight:700;padding:4px 6px;outline:none" aria-label="Origin airport">
                  ${cities.map((c) => `<option value="${esc(c.code)}" style="background:#0B0F18" ${c.code === 'BLR' ? 'selected' : ''}>${esc(c.code)}</option>`).join('')}
                </select>
                <span class="text-xs text-muted">→</span>
                <select id="mf-dest" style="background:transparent;border:none;color:#fff;font-size:12px;font-weight:700;padding:4px 6px;outline:none" aria-label="Destination airport">
                  ${cities.map((c) => `<option value="${esc(c.code)}" style="background:#0B0F18" ${c.code === 'GOI' ? 'selected' : ''}>${esc(c.code)}</option>`).join('')}
                </select>
                <button type="submit" class="btn btn-lime btn-sm" style="padding:5px 10px;font-size:11.5px">Flights</button>
              </form>
            </div>
          </div>

          <div class="flex gap-2 wrap" style="justify-content:flex-end">
            <button class="filter-chip active" id="exp-flights-btn">India Flight Map</button>
            <button class="filter-chip" id="exp-cabs-btn">City 3D Cab Map</button>
            <button class="filter-chip" id="m-style-btn">Dark 3D</button>
            <button class="filter-chip" id="m-layers-btn">${icons.layers()} Layers</button>
          </div>
        </div>

        <div class="map-landmark-bar" id="map-landmark-bar"></div>

        <div class="map-layer-popover glass" id="map-layer-popover" style="display:none">
          <div class="text-xs text-secondary fw-bold" style="text-transform:uppercase;letter-spacing:0.05em">Map Layers</div>
          <label class="map-layer-row"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#9875FF;margin-right:6px"></i>Flight Routes</span><input type="checkbox" data-layer="flights" checked /></label>
          <label class="map-layer-row"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#3478F6;margin-right:6px"></i>Cab Routes (OSRM)</span><input type="checkbox" data-layer="cabs" checked /></label>
          <label class="map-layer-row"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#D7FF45;margin-right:6px"></i>Traveller Groups</span><input type="checkbox" data-layer="groups" checked /></label>
          <label class="map-layer-row"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#c084fc;margin-right:6px"></i>AI Recommendations</span><input type="checkbox" data-layer="recommendations" checked /></label>
          <label class="map-layer-row"><span><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#facc15;margin-right:6px"></i>Demand Heatmap</span><input type="checkbox" data-layer="heatmap" /></label>
          <div class="text-xs text-muted mt-1" style="line-height:1.35">Flight lines show airport-to-airport connections, not live aircraft tracking.</div>
        </div>

        <div id="map-float-slot"></div>

        <form class="map-ai-bar glass" id="map-ai-form">
          <span class="text-purple" style="display:grid;place-items:center">${icons.sparkles()}</span>
          <input id="map-ai-input" placeholder='Ask map AI: "Show people travelling to Goa" or "cabs near BLR airport"' autocomplete="off" />
          <button type="submit" class="btn btn-purple btn-sm" style="padding:6px 12px">Ask</button>
        </form>

        <div class="map-controls">
          <button class="map-ctrl-btn" id="m-zoom-in" title="Zoom in">${icons.plus()}</button>
          <button class="map-ctrl-btn" id="m-zoom-out" title="Zoom out">${icons.minus()}</button>
          <button class="map-ctrl-btn" id="m-tilt" title="Toggle 2D / 3D Tilt">3D</button>
          <button class="map-ctrl-btn" id="m-locate" title="Current location">◎</button>
          <button class="map-ctrl-btn" id="m-full" title="Fullscreen">⛶</button>
          <button class="map-ctrl-btn" id="m-reset" title="Reset Bengaluru 3D camera">⌖</button>
        </div>
      </div>

      <aside class="right-panel" id="dash-right-panel">
        <div class="text-secondary text-sm">Loading live travel network…</div>
      </aside>
    </div>
  `;

  let data;
  try {
    data = await api.get('/api/dashboard');
    state.dashboardCache = data;
  } catch (err) {
    container.querySelector('#dash-right-panel').innerHTML = `<div class="card text-secondary">Failed to load dashboard: ${esc(err.message)}</div>`;
    return;
  }

  const floatSlot = container.querySelector('#map-float-slot');
  const stageEl = container.querySelector('#dash-map-stage');

  const showFloatingCard = (marker) => {
    if (!marker) {
      floatSlot.innerHTML = '';
      return;
    }

    if (marker.kind === 'flight' && marker.data) {
      const g = marker.data;
      floatSlot.innerHTML = `
        <div class="map-floating-card glass" style="bottom:74px">
          <div class="flex items-center justify-between gap-2">
            <span class="badge badge-lime">Flight Group</span>
            <button class="icon-btn" style="width:26px;height:26px;font-size:12px" id="close-float">✕</button>
          </div>
          <h3 style="font-size:18px;font-weight:800;margin-top:8px">${esc(g.origin_city)} → ${esc(g.destination_city)}</h3>
          <div class="text-xs text-secondary mt-1">${fmtDate(g.departure_date)} • ${g.member_count}/${g.required_members} members (${g.remaining_needed} open)</div>
          <div class="progress mt-2"><div class="progress-fill" style="width:${g.progress_pct}%"></div></div>
          <div class="flex items-center justify-between mt-3">
            <div>
              <div class="text-xs text-muted" style="text-decoration:line-through">${inr(g.individual_fare_estimate)} solo est.</div>
              <div class="fw-bold" style="font-size:18px">${inr(g.group_fare_estimate)} <span class="text-xs text-lime">est./pax</span></div>
            </div>
            <div class="flex gap-2">
              <button class="btn btn-ghost btn-sm" id="float-view-btn">Details</button>
              ${g.is_member
                ? `<button class="btn btn-primary btn-sm" id="float-chat-btn">Open</button>`
                : `<button class="btn btn-lime btn-sm" id="float-join-btn">Join Group</button>`}
            </div>
          </div>
        </div>
      `;
      floatSlot.querySelector('#close-float')?.addEventListener('click', () => showFloatingCard(null));
      floatSlot.querySelector('#float-view-btn')?.addEventListener('click', () => navigate(`#/groups/${g.id}`));
      floatSlot.querySelector('#float-chat-btn')?.addEventListener('click', () => navigate(`#/groups/${g.id}`));
      floatSlot.querySelector('#float-join-btn')?.addEventListener('click', async () => {
        try {
          const res = await api.post(`/api/groups/${g.id}/join`);
          toast(res.message, 'success');
          renderDashboard(container);
        } catch (err) {
          toast(err.message, 'error');
        }
      });
    } else if (marker.kind === 'cab' && marker.data) {
      const c = marker.data;
      floatSlot.innerHTML = `
        <div class="map-floating-card glass" style="bottom:74px">
          <div class="flex items-center justify-between">
            <span class="badge badge-blue">Shared Cab • OSRM Route</span>
            <button class="icon-btn" style="width:26px;height:26px;font-size:12px" id="close-float">✕</button>
          </div>
          <h3 style="font-size:17px;font-weight:800;margin-top:8px">${esc(c.airport_code)} → ${esc(c.destination_area)}</h3>
          <div class="text-xs text-secondary mt-1" id="float-cab-meta">${esc(c.vehicle_type)} • ${c.seats_available} seat(s) open</div>
          <div class="flex items-center justify-between mt-3">
            <div>
              <div class="text-xs text-muted">Est. total ${inr(c.estimated_total_fare)}</div>
              <div class="fw-bold text-lime" style="font-size:17px">${inr(c.per_person_if_joined)}/person</div>
            </div>
            <button class="btn btn-primary btn-sm" id="float-cab-btn">View Cabs</button>
          </div>
        </div>
      `;
      floatSlot.querySelector('#close-float')?.addEventListener('click', () => showFloatingCard(null));
      floatSlot.querySelector('#float-cab-btn')?.addEventListener('click', () => navigate('#/cabs'));
    } else if (marker.kind === 'landmark' || marker.kind === 'airport') {
      const lm = marker.data;
      floatSlot.innerHTML = `
        <div class="map-floating-card glass" style="bottom:74px">
          <div class="flex items-center justify-between">
            <span class="badge badge-blue">${marker.kind === 'airport' ? 'Airport Hub' : 'Bengaluru Landmark'}</span>
            <button class="icon-btn" style="width:26px;height:26px;font-size:12px" id="close-float">✕</button>
          </div>
          <h3 style="font-size:17px;font-weight:800;margin-top:8px">${esc(lm.name || lm.airport)}</h3>
          <div class="text-xs text-secondary mt-1">Real GPS coordinates • Explore nearby cab-sharing corridors.</div>
          <button class="btn btn-primary btn-sm btn-block mt-3" id="float-lm-cabs">Find Shared Cabs</button>
        </div>
      `;
      floatSlot.querySelector('#close-float')?.addEventListener('click', () => showFloatingCard(null));
      floatSlot.querySelector('#float-lm-cabs')?.addEventListener('click', () => navigate('#/cabs'));
    } else if (marker.kind === 'flight_info' && marker.data) {
      const f = marker.data;
      const g = marker.group;
      const dur = `${Math.floor(f.duration_minutes / 60)}h ${f.duration_minutes % 60}m`;
      floatSlot.innerHTML = `
        <div class="map-floating-card glass" style="bottom:74px">
          <div class="flex items-center justify-between gap-2">
            <span class="badge badge-purple">MCP Flight • ${esc(f.airline)} ${esc(f.flight_number)}</span>
            <button class="icon-btn" style="width:26px;height:26px;font-size:12px" id="close-float">✕</button>
          </div>
          <h3 style="font-size:18px;font-weight:800;margin-top:8px">${esc(f.origin_code)} (${esc(f.origin_city)}) → ${esc(f.destination_code)} (${esc(f.destination_city)})</h3>
          <div class="text-xs text-secondary mt-1">${fmtDate(f.departure_date)} • ${esc(f.departure_time)} → ${esc(f.arrival_time)} (${dur}) • ${f.seats_available} seats</div>
          <div class="flex items-center justify-between mt-3">
            <div>
              <div class="text-xs text-muted" style="text-decoration:line-through">${inr(f.individual_fare)} solo est.</div>
              <div class="fw-bold" style="font-size:18px">${inr(f.estimated_group_fare)} <span class="text-xs text-lime">est. group</span></div>
            </div>
            <div class="flex gap-2">
              ${g ? `<button class="btn btn-lime btn-sm" id="float-fi-grp">Group (${g.member_count}/${g.required_members})</button>` : ''}
              <button class="btn btn-purple btn-sm" id="float-fi-ai">Ask AI</button>
            </div>
          </div>
          <div class="text-xs text-muted mt-2">Airport-to-airport connection (Demo inventory, not live tracking).</div>
        </div>
      `;
      floatSlot.querySelector('#close-float')?.addEventListener('click', () => showFloatingCard(null));
      floatSlot.querySelector('#float-fi-grp')?.addEventListener('click', () => navigate(`#/groups/${g.id}`));
      floatSlot.querySelector('#float-fi-ai')?.addEventListener('click', () => navigate('#/assistant'));
    } else if (marker.kind === 'destination' && marker.data) {
      const d = marker.data;
      floatSlot.innerHTML = `
        <div class="map-floating-card glass" style="bottom:74px">
          <div class="flex items-center justify-between">
            <span class="badge badge-purple">Popular Destination</span>
            <button class="icon-btn" style="width:26px;height:26px;font-size:12px" id="close-float">✕</button>
          </div>
          <h3 style="font-size:18px;font-weight:800;margin-top:8px">${esc(d.city)} (${esc(d.code)})</h3>
          <p class="text-xs text-secondary mt-1">${esc(d.airport)}</p>
          <button class="btn btn-purple btn-sm btn-block mt-3" id="float-dest-btn">Explore Groups</button>
        </div>
      `;
      floatSlot.querySelector('#close-float')?.addEventListener('click', () => showFloatingCard(null));
      floatSlot.querySelector('#float-dest-btn')?.addEventListener('click', () => navigate('#/explore'));
    }
  };

  // Mount REAL 3D Bengaluru map (Mapbox GL v3 if MAPBOX_TOKEN set, else MapLibre GL + OpenFreeMap 3D buildings)
  dashMap = new CrowdTripRealMap(container.querySelector('#dash-map-canvas'), {
    mode: 'dashboard',
    layers: layerState,
    onMarkerClick: showFloatingCard,
    onRouteInfo: (info) => {
      const meta = container.querySelector('#float-cab-meta');
      if (meta && info.available) {
        meta.textContent = `${info.distance_km} km road route • ~${info.duration_mins} min (OSRM live)`;
      } else if (meta && !info.available) {
        meta.textContent = info.error || 'Live road routing unavailable.';
      }
    },
  });
  dashMap.setData({
    groups: data.groups,
    cabs: data.cabs,
    flights: data.flights || [],
    destinations: data.destinations || [],
    landmarks: data.landmarks || [],
  });

  // Landmark quick-jump chips
  const lmBar = container.querySelector('#map-landmark-bar');
  lmBar.innerHTML = (data.landmarks || []).map((lm) => `
    <button class="filter-chip" style="padding:5px 10px;font-size:11px" data-lm-lat="${lm.lat}" data-lm-lng="${lm.lng}" data-lm-name="${esc(lm.short)}">${esc(lm.short)}</button>
  `).join('');
  lmBar.querySelectorAll('button').forEach((btn) => {
    btn.addEventListener('click', () => {
      dashMap.flyTo(Number(btn.dataset.lmLat), Number(btn.dataset.lmLng), 14.2, 60);
    });
  });

  // Location autocomplete search (Photon / OSM + Bengaluru catalog)
  const searchInp = container.querySelector('#map-loc-search');
  const acBox = container.querySelector('#map-loc-ac');
  let acTimer = null;
  const runGeocode = async (q) => {
    try {
      const res = await api.get(`/api/map/geocode?q=${encodeURIComponent(q)}`);
      const items = res.results || [];
      if (!items.length) {
        acBox.style.display = 'none';
        return;
      }
      acBox.style.display = 'block';
      acBox.innerHTML = items.map((it, idx) => `
        <button type="button" class="map-ac-item" data-idx="${idx}">
          <span>${esc(it.name)}</span>
          <span class="text-xs text-muted">${esc(it.category || '')}</span>
        </button>
      `).join('');
      acBox.querySelectorAll('.map-ac-item').forEach((btn) => {
        btn.addEventListener('click', () => {
          const picked = items[Number(btn.dataset.idx)];
          searchInp.value = picked.short || picked.name;
          acBox.style.display = 'none';
          dashMap.flyToSearchResult(picked);
        });
      });
    } catch {
      acBox.style.display = 'none';
    }
  };
  searchInp.addEventListener('input', (e) => {
    clearTimeout(acTimer);
    acTimer = setTimeout(() => runGeocode(e.target.value.trim()), 260);
  });
  searchInp.addEventListener('focus', () => {
    if (!searchInp.value.trim()) runGeocode('');
  });
  docClickHandler = (e) => {
    if (!e.target.closest('.map-search-wrap')) acBox.style.display = 'none';
  };
  document.addEventListener('click', docClickHandler);

  // Style toggle (Dark 3D <-> Satellite)
  const styleBtn = container.querySelector('#m-style-btn');
  styleBtn?.addEventListener('click', () => {
    styleMode = styleMode === 'dark' ? 'satellite' : 'dark';
    styleBtn.textContent = styleMode === 'dark' ? 'Dark 3D' : 'Satellite';
    dashMap.setStyleMode(styleMode);
  });

  // Layer popover toggle
  const layerPop = container.querySelector('#map-layer-popover');
  container.querySelector('#m-layers-btn')?.addEventListener('click', () => {
    layerPop.style.display = layerPop.style.display === 'none' ? 'flex' : 'none';
  });
  layerPop.querySelectorAll('input[data-layer]').forEach((chk) => {
    chk.addEventListener('change', () => {
      layerState[chk.dataset.layer] = chk.checked;
      dashMap.setLayers(layerState);
    });
  });

  // Experience switcher (India-Wide Flight Map <-> City-Level 3D Cab Map)
  const expFlightsBtn = container.querySelector('#exp-flights-btn');
  const expCabsBtn = container.querySelector('#exp-cabs-btn');
  const setExp = (exp) => {
    activeExp = exp;
    expFlightsBtn?.classList.toggle('active', exp === 'flights_india');
    expCabsBtn?.classList.toggle('active', exp === 'cab_city');
    dashMap.switchExperience(exp, 'BLR');
    lmBar.style.display = exp === 'cab_city' ? 'flex' : 'none';
  };
  expFlightsBtn?.addEventListener('click', () => setExp('flights_india'));
  expCabsBtn?.addEventListener('click', () => setExp('cab_city'));
  lmBar.style.display = 'none'; // Hidden in default India-wide flight view; visible in City 3D Cab view

  // Pan-India Flight Search via MCP `search_flights`
  container.querySelector('#map-flight-search')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const orig = container.querySelector('#mf-orig').value;
    const dest = container.querySelector('#mf-dest').value;
    if (orig === dest) {
      toast('Select different origin and destination airports.', 'info');
      return;
    }
    try {
      const rpc = await api.post('/mcp', {
        jsonrpc: '2.0',
        id: Date.now(),
        method: 'tools/call',
        params: { name: 'search_flights', arguments: { origin: orig, destination: dest, passengers: 1 } },
      });
      const flights = rpc?.result?.structuredContent?.flights || [];
      setExp('flights_india');
      dashMap.highlightFlightSearch(flights, orig, dest);
      if (flights.length) {
        const grp = data.groups.find((g) => g.origin_code === orig && g.destination_code === dest) || null;
        showFloatingCard({ kind: 'flight_info', data: flights[0], group: grp });
        toast(`Found ${flights.length} simulated flight(s) ${orig} → ${dest} via MCP`, 'success');
      } else {
        showFloatingCard(null);
        toast(`No simulated flights seeded for ${orig} → ${dest} yet.`, 'info');
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  });

  // Camera controls
  container.querySelector('#m-zoom-in')?.addEventListener('click', () => dashMap.zoomIn());
  container.querySelector('#m-zoom-out')?.addEventListener('click', () => dashMap.zoomOut());
  container.querySelector('#m-tilt')?.addEventListener('click', () => dashMap.togglePitch());
  container.querySelector('#m-reset')?.addEventListener('click', () => dashMap.resetCamera());
  container.querySelector('#m-full')?.addEventListener('click', () => dashMap.toggleFullscreen(stageEl));
  container.querySelector('#m-locate')?.addEventListener('click', () => {
    dashMap.locateUser((res) => {
      if (!res.ok) toast(res.error || 'Could not access location.', 'error');
      else toast('Centered on your current location.', 'success');
    });
  });

  // AI Map Assistant bar
  container.querySelector('#map-ai-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const inp = container.querySelector('#map-ai-input');
    const q = inp.value.trim();
    if (!q) return;
    try {
      const res = await api.post('/api/map/ai-query', { prompt: q });
      Object.assign(layerState, res.layers || {});
      layerPop.querySelectorAll('input[data-layer]').forEach((chk) => { chk.checked = Boolean(layerState[chk.dataset.layer]); });
      dashMap.applyAiDirective(res);
      toast(res.message, 'info');
    } catch (err) {
      toast(err.message, 'error');
    }
  });

  // Render Right Sidebar (preserving existing CrowdTrip AI dashboard content)
  const panel = container.querySelector('#dash-right-panel');
  const engineLabel = state.config.mapbox_token ? 'Mapbox GL v3 (Standard 3D)' : 'MapLibre GL + OpenFreeMap 3D';
  panel.innerHTML = `
    <div class="ai-insight-box">
      <div class="flex items-center justify-between mb-2">
        <span class="badge badge-purple">${icons.sparkles()} AI Match Insight</span>
        <span class="text-xs text-secondary">${esc(data.ai_mode_label)}</span>
      </div>
      <p style="font-size:13px;line-height:1.45">
        <strong>25 travellers</strong> are planning trips to <strong>Goa</strong> around 15–16 Jan 2027. Join a cohort to cut sample fares by ~<strong>₹700/person</strong>.
      </p>
      <button class="btn btn-purple btn-sm btn-block mt-3" id="ask-ai-cta">Open AI Travel Assistant</button>
    </div>

    <div class="form-grid" style="gap:10px">
      <div class="stat-card" style="padding:12px">
        <div class="label">Active Cohorts</div>
        <div class="value" style="font-size:20px">${data.stats.active_groups}</div>
        <div class="delta">${data.stats.total_travellers} travellers</div>
      </div>
      <div class="stat-card" style="padding:12px">
        <div class="label">Est. Group Savings</div>
        <div class="value" style="font-size:20px">${inr(data.stats.estimated_network_savings)}</div>
        <div class="delta">illustrative total</div>
      </div>
    </div>

    <div class="section-title">
      <span>Recommended Journeys</span>
      <a href="#/explore" class="text-blue" style="font-size:11.5px;text-transform:none">See all</a>
    </div>
    <div class="flex-col gap-2">
      ${data.recommended.map((g) => `
        <div class="mini-group-card" data-gid="${g.id}">
          <div class="flex items-center justify-between gap-2">
            <strong style="font-size:13.5px">${esc(g.origin_code)} → ${esc(g.destination_code)} • ${esc(g.destination_city)}</strong>
            <span class="badge badge-lime">${g.match_score}% match</span>
          </div>
          <div class="flex items-center justify-between text-xs text-secondary mt-1">
            <span>${fmtDate(g.departure_date)}</span>
            <span>${g.member_count}/${g.required_members} members</span>
          </div>
          <div class="progress mt-2"><div class="progress-fill" style="width:${g.progress_pct}%"></div></div>
          <div class="flex items-center justify-between mt-2 text-xs">
            <span class="text-secondary">Est. ${inr(g.group_fare_estimate)}/person</span>
            <span class="text-lime fw-bold">Save ~${inr(g.estimated_savings_pp)}</span>
          </div>
        </div>
      `).join('')}
    </div>

    <div class="section-title mt-2">
      <span>Airport Cab Shares</span>
      <a href="#/cabs" class="text-blue" style="font-size:11.5px;text-transform:none">Map view</a>
    </div>
    <div class="flex-col gap-2">
      ${data.cabs.slice(0, 2).map((c) => `
        <div class="mini-group-card" data-cab="${c.id}">
          <div class="flex items-center justify-between">
            <strong style="font-size:13px">${esc(c.airport_code)} → ${esc(c.destination_area)}</strong>
            <span class="badge badge-blue">${c.seats_available} open</span>
          </div>
          <div class="flex items-center justify-between text-xs text-secondary mt-1">
            <span>${esc(c.vehicle_type)}</span>
            <span class="text-lime fw-bold">${inr(c.per_person_if_joined)} est./person</span>
          </div>
        </div>
      `).join('')}
    </div>

    <div class="disclaimer-note mt-2">
      ${icons.info()}
      <span><strong>Map:</strong> ${esc(engineLabel)}. Demo fares are illustrative estimates; flight lines are airport connections, not live tracking.</span>
    </div>
  `;

  panel.querySelector('#ask-ai-cta')?.addEventListener('click', () => navigate('#/assistant'));
  panel.querySelectorAll('.mini-group-card[data-gid]').forEach((card) => {
    card.addEventListener('click', () => {
      const g = data.groups.find((x) => x.id === card.dataset.gid);
      if (g && dashMap) {
        dashMap.flyTo(g.dest_lat, g.dest_lng, 7.2, 42);
        showFloatingCard({ kind: 'flight', data: g });
      }
    });
  });
  panel.querySelectorAll('.mini-group-card[data-cab]').forEach((card) => {
    card.addEventListener('click', () => {
      const c = data.cabs.find((x) => x.id === card.dataset.cab);
      if (c && dashMap) {
        dashMap.selectCabRoute(c.id);
        showFloatingCard({ kind: 'cab', data: c });
      }
    });
  });
}
