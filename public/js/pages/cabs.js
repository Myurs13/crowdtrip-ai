import { api } from '../api.js';
import { icons } from '../icons.js';
import { CrowdTripRealMap } from '../map_real.js';
import { state } from '../state.js';
import { avatarHtml, esc, fmtDate, fmtTime, inr, openModal, toast } from '../utils.js';

let cabMap = null;
let cabDocClick = null;

export function destroyCabs() {
  if (cabDocClick) {
    document.removeEventListener('click', cabDocClick);
    cabDocClick = null;
  }
  if (cabMap) {
    cabMap.destroy();
    cabMap = null;
  }
}

export async function renderCabs(container) {
  destroyCabs();
  const areas = state.config.bengaluru_areas?.length
    ? state.config.bengaluru_areas
    : ['Whitefield', 'Electronic City', 'Indiranagar', 'Koramangala', 'HSR Layout', 'Marathahalli', 'Hebbal', 'Yelahanka', 'Rajajinagar', 'MG Road'];

  let allCabs = [];
  let aiScores = new Map();
  let pickMode = null; // 'pickup' | 'dropoff' | null
  let plannedPickup = { name: 'Whitefield (East)', short: 'Whitefield', lat: 12.9698, lng: 77.7500 };
  let plannedDropoff = { name: 'Electronic City (South)', short: 'Electronic City', lat: 12.8452, lng: 77.6602 };
  let plannedRouteInfo = null;
  let suggestedWaypoints = [];

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Bengaluru City-Wide Cab Sharing</h1>
        <p>Explore the entire Bengaluru metropolitan road network, plan real OSRM routes, and share rides across all zones.</p>
      </div>
      <div class="flex gap-2 wrap">
        <button class="btn btn-purple btn-sm" id="cab-ai-suggest-btn">${icons.sparkles()} AI Route Match</button>
        <button class="btn btn-lime btn-sm" id="create-cab-btn">${icons.plusCircle()} Create Cab Group</button>
      </div>
    </div>

    <div class="cab-grid">
      <div class="flex-col gap-3">
        <div class="card" style="padding:0;overflow:hidden;height:620px;position:relative">
          <div class="map-canvas-wrap" id="cab-map-canvas"></div>

          <div class="map-overlay-top" style="align-items:flex-start">
            <div class="glass" style="padding:10px 14px;border-radius:14px;max-width:340px">
              <strong style="font-size:13.5px">Bengaluru 3D Road Network (OSM + OSRM)</strong>
              <div class="text-xs text-secondary mt-1" id="cab-route-status">
                Click any cab pin, search a Bengaluru locality, or click the map to pinpoint Pickup/Drop-off.
              </div>
            </div>
            <div class="flex gap-2 wrap">
              <button class="filter-chip active" id="cab-style-btn">Dark 3D</button>
              <button class="filter-chip" id="cab-full-btn">⛶</button>
            </div>
          </div>

          <div id="cab-float-slot"></div>

          <form class="map-ai-bar glass" id="cab-ai-form">
            <span class="text-purple" style="display:grid;place-items:center">${icons.sparkles()}</span>
            <input id="cab-ai-input" placeholder='AI Route Match: "Whitefield to Electronic City" or "near Marathahalli"' autocomplete="off" />
            <button type="submit" class="btn btn-purple btn-sm" style="padding:6px 12px">Match</button>
          </form>

          <div class="map-controls">
            <button class="map-ctrl-btn" id="cab-zin">${icons.plus()}</button>
            <button class="map-ctrl-btn" id="cab-zout">${icons.minus()}</button>
            <button class="map-ctrl-btn" id="cab-tilt">3D</button>
            <button class="map-ctrl-btn" id="cab-locate" title="My location">◎</button>
            <button class="map-ctrl-btn" id="cab-reset">⌖</button>
          </div>
        </div>

        <!-- Route Planner Card -->
        <div class="card">
          <div class="flex items-center justify-between wrap gap-2 mb-3">
            <div>
              <h3 style="font-size:16px;font-weight:700">Plan Any Bengaluru Cab Route</h3>
              <p class="text-xs text-secondary">Real OpenStreetMap geocoding & OSRM driving routes (primary + alternatives).</p>
            </div>
            <div class="flex gap-2">
              <button type="button" class="btn btn-ghost btn-sm" id="pick-origin-btn">Pick Pickup on Map</button>
              <button type="button" class="btn btn-ghost btn-sm" id="pick-dest-btn">Pick Drop-off on Map</button>
            </div>
          </div>

          <div class="form-grid" style="gap:10px">
            <div class="field" style="position:relative">
              <label>Pickup Location (any Bengaluru street/layout)</label>
              <input class="input" id="plan-orig-inp" value="${esc(plannedPickup.name)}" autocomplete="off" />
              <div class="map-autocomplete" id="plan-orig-ac" style="display:none"></div>
            </div>
            <div class="field" style="position:relative">
              <label>Drop-off Location (any Bengaluru street/layout)</label>
              <input class="input" id="plan-dest-inp" value="${esc(plannedDropoff.name)}" autocomplete="off" />
              <div class="map-autocomplete" id="plan-dest-ac" style="display:none"></div>
            </div>
          </div>

          <div class="flex items-center justify-between wrap gap-2 mt-3">
            <div class="text-xs text-secondary" id="plan-route-summary">Click "Calculate Road Route" to fetch live OSRM distance & ETA.</div>
            <div class="flex gap-2">
              <button type="button" class="btn btn-primary btn-sm" id="calc-route-btn">Calculate Road Route</button>
              <button type="button" class="btn btn-lime btn-sm" id="publish-planned-btn">Create Cab from Route</button>
            </div>
          </div>
          <div id="plan-waypoints-slot" class="mt-2"></div>
        </div>
      </div>

      <!-- Right Column: Filters + Cab Groups -->
      <div class="flex-col gap-3">
        <div class="card">
          <div class="flex items-center justify-between mb-2">
            <h3 style="font-size:15px;font-weight:700">Filter Bengaluru Cab Groups</h3>
            <button type="button" class="btn btn-ghost btn-sm" id="cab-filter-reset">Reset</button>
          </div>
          <div class="form-grid" style="gap:8px">
            <div class="field">
              <label>Pickup Area</label>
              <input class="input" id="cf-pickup" placeholder="e.g. Whitefield, T1, Hebbal" />
            </div>
            <div class="field">
              <label>Destination Area</label>
              <input class="input" id="cf-dest" placeholder="e.g. Electronic City, HSR" />
            </div>
            <div class="field">
              <label>Max Fare / Person (₹)</label>
              <input class="input" type="number" id="cf-fare" placeholder="e.g. 500" />
            </div>
            <div class="field">
              <label>Filter Preset</label>
              <select class="select" id="cf-preset">
                <option value="all">All Cab Groups</option>
                <option value="seats">Available Seats Only</option>
                <option value="ai">AI Recommended Matches</option>
                <option value="shared">Shared Routes (2+ riders)</option>
              </select>
            </div>
          </div>
        </div>

        <div id="cab-ai-banner" style="display:none" class="ai-insight-box"></div>
        <div id="cab-list-slot" class="flex-col gap-3"></div>
        <div class="disclaimer-note">${icons.shield()}<span>No cab is booked automatically. Groups confirm participation together and book via their preferred provider.</span></div>
      </div>
    </div>
  `;

  const mapWrap = container.querySelector('#cab-map-canvas');
  const cabFloatSlot = container.querySelector('#cab-float-slot');
  let cabStyle = 'dark';

  const showCabFloatingCard = (c, routeInfo = null) => {
    if (!c) {
      cabFloatSlot.innerHTML = '';
      return;
    }
    const routeLine = routeInfo?.available
      ? `${routeInfo.distance_km} km • ~${routeInfo.duration_mins} min (OSRM live)`
      : `${c.distance_km} km corridor`;
    cabFloatSlot.innerHTML = `
      <div class="map-floating-card glass" style="bottom:74px;width:350px">
        <div class="flex items-center justify-between gap-2">
          <span class="badge badge-blue">${esc(c.vehicle_type)} • ${c.seats_available} open</span>
          <button class="icon-btn" style="width:26px;height:26px;font-size:12px" id="close-cab-float">✕</button>
        </div>
        <h3 style="font-size:16.5px;font-weight:800;margin-top:8px">${esc(c.pickup_point)} → ${esc(c.destination_area)}</h3>
        <div class="text-xs text-secondary mt-1">${esc(routeLine)} • ${fmtTime(c.arrival_time)}</div>
        <div class="flex items-center justify-between mt-3">
          <div>
            <div class="text-xs text-muted">Total est. ${inr(c.estimated_total_fare)}</div>
            <div class="fw-bold text-lime" style="font-size:17px">${inr(c.is_member ? c.per_person_estimate : c.per_person_if_joined)}/person</div>
          </div>
          <div class="flex gap-2">
            ${c.is_member
              ? `<button class="btn btn-danger btn-sm" id="float-cab-leave">Leave</button>`
              : `<button class="btn btn-lime btn-sm" ${c.seats_available <= 0 ? 'disabled' : ''} id="float-cab-join">${c.seats_available > 0 ? 'Join Cab' : 'Full'}</button>`}
          </div>
        </div>
      </div>
    `;
    cabFloatSlot.querySelector('#close-cab-float')?.addEventListener('click', () => showCabFloatingCard(null));
    cabFloatSlot.querySelector('#float-cab-join')?.addEventListener('click', async () => {
      try {
        const res = await api.post(`/api/cabs/${c.id}/join`, { seats: 1, luggage_count: 1 });
        toast(res.message, 'success');
        await loadCabs(c.id);
      } catch (err) { toast(err.message, 'error'); }
    });
    cabFloatSlot.querySelector('#float-cab-leave')?.addEventListener('click', async () => {
      try {
        await api.post(`/api/cabs/${c.id}/cancel`);
        toast('Left shared cab group.', 'info');
        showCabFloatingCard(null);
        await loadCabs();
      } catch (err) { toast(err.message, 'error'); }
    });
  };

  cabMap = new CrowdTripRealMap(mapWrap, {
    mode: 'cabs',
    layers: { flights: false, cabs: true, groups: false, destinations: false, heatmap: false },
    onMarkerClick: (m) => {
      if (m.kind === 'cab' && m.data) {
        showCabFloatingCard(m.data);
        const el = container.querySelector(`[data-cab-card="${m.data.id}"]`);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    },
    onRouteInfo: (info) => {
      const st = container.querySelector('#cab-route-status');
      if (st) {
        st.textContent = info.available
          ? `${info.cab.pickup_point} → ${info.cab.destination_area}: ${info.distance_km} km • ~${info.duration_mins} min (OSRM live road route)`
          : (info.error || 'Live OSRM routing unavailable.');
      }
      if (info.cab) showCabFloatingCard(info.cab, info);
    },
    onMapClick: async ({ lat, lng }) => {
      if (!pickMode) return;
      const mode = pickMode;
      pickMode = null;
      container.querySelector('#pick-origin-btn')?.classList.remove('btn-lime');
      container.querySelector('#pick-dest-btn')?.classList.remove('btn-lime');
      try {
        const res = await api.get(`/api/map/geocode?lat=${lat}&lng=${lng}`);
        const picked = res.results?.[0] || { name: `${lat.toFixed(4)}, ${lng.toFixed(4)}`, short: 'Custom Point', lat, lng };
        if (mode === 'pickup') {
          plannedPickup = picked;
          container.querySelector('#plan-orig-inp').value = picked.name;
        } else {
          plannedDropoff = picked;
          container.querySelector('#plan-dest-inp').value = picked.name;
        }
        cabMap.setPlannedRoute({ origin: plannedPickup, dest: plannedDropoff, waypoints: suggestedWaypoints });
        await calculatePlannedRoute();
      } catch (err) {
        toast(err.message, 'error');
      }
    },
  });

  // Setup autocomplete for Pickup & Drop-off
  const bindAutocomplete = (inputSel, boxSel, onPick) => {
    const inp = container.querySelector(inputSel);
    const box = container.querySelector(boxSel);
    let timer = null;
    const run = async (q) => {
      try {
        const res = await api.get(`/api/map/geocode?scope=bengaluru&q=${encodeURIComponent(q)}`);
        const items = res.results || [];
        if (!items.length) { box.style.display = 'none'; return; }
        box.style.display = 'block';
        box.innerHTML = items.map((it, idx) => `
          <button type="button" class="map-ac-item" data-idx="${idx}">
            <span>${esc(it.name)}</span>
            <span class="text-xs text-muted">${esc(it.category || '')}</span>
          </button>
        `).join('');
        box.querySelectorAll('.map-ac-item').forEach((btn) => {
          btn.addEventListener('click', () => {
            const picked = items[Number(btn.dataset.idx)];
            inp.value = picked.name;
            box.style.display = 'none';
            onPick(picked);
          });
        });
      } catch { box.style.display = 'none'; }
    };
    inp.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => run(inp.value.trim()), 240); });
    inp.addEventListener('focus', () => run(inp.value.trim()));
  };

  bindAutocomplete('#plan-orig-inp', '#plan-orig-ac', (p) => { plannedPickup = p; calculatePlannedRoute(); });
  bindAutocomplete('#plan-dest-inp', '#plan-dest-ac', (p) => { plannedDropoff = p; calculatePlannedRoute(); });

  cabDocClick = (e) => {
    if (!e.target.closest('.field')) {
      container.querySelector('#plan-orig-ac').style.display = 'none';
      container.querySelector('#plan-dest-ac').style.display = 'none';
    }
  };
  document.addEventListener('click', cabDocClick);

  const calculatePlannedRoute = async () => {
    const sumEl = container.querySelector('#plan-route-summary');
    sumEl.textContent = 'Fetching live OSRM road route…';
    try {
      const wpStr = suggestedWaypoints.map((w) => `${w.lat},${w.lng}`).join(';');
      const url = `/api/map/route?from_lat=${plannedPickup.lat}&from_lng=${plannedPickup.lng}&to_lat=${plannedDropoff.lat}&to_lng=${plannedDropoff.lng}${wpStr ? `&waypoints=${encodeURIComponent(wpStr)}` : ''}`;
      const res = await api.get(url);
      if (!res.available) {
        sumEl.textContent = res.error || 'Live routing unavailable.';
        return;
      }
      plannedRouteInfo = res;
      const altText = res.alternatives?.length
        ? ` • ${res.alternatives.length} alternative route(s): ${res.alternatives.map((a) => `${a.distance_km}km/${a.duration_mins}m`).join(', ')}`
        : '';
      sumEl.innerHTML = `<strong class="text-lime">${res.distance_km} km</strong> • <strong>~${res.duration_mins} min</strong> via real OSM roads${esc(altText)}`;
      cabMap.setPlannedRoute({
        origin: plannedPickup,
        dest: plannedDropoff,
        waypoints: suggestedWaypoints,
        primaryGeo: res.geometry,
        altGeos: (res.alternatives || []).map((a) => a.geometry),
      });
    } catch (err) {
      sumEl.textContent = `Routing unavailable: ${err.message}`;
    }
  };

  container.querySelector('#pick-origin-btn')?.addEventListener('click', (e) => {
    pickMode = 'pickup';
    e.target.classList.add('btn-lime');
    container.querySelector('#pick-dest-btn')?.classList.remove('btn-lime');
    toast('Click anywhere on the Bengaluru map to set Pickup.', 'info');
  });
  container.querySelector('#pick-dest-btn')?.addEventListener('click', (e) => {
    pickMode = 'dropoff';
    e.target.classList.add('btn-lime');
    container.querySelector('#pick-origin-btn')?.classList.remove('btn-lime');
    toast('Click anywhere on the Bengaluru map to set Drop-off.', 'info');
  });
  container.querySelector('#calc-route-btn')?.addEventListener('click', calculatePlannedRoute);

  // Controls
  container.querySelector('#cab-style-btn')?.addEventListener('click', (e) => {
    cabStyle = cabStyle === 'dark' ? 'satellite' : 'dark';
    e.target.textContent = cabStyle === 'dark' ? 'Dark 3D' : 'Satellite';
    cabMap.setStyleMode(cabStyle);
  });
  container.querySelector('#cab-zin')?.addEventListener('click', () => cabMap.zoomIn());
  container.querySelector('#cab-zout')?.addEventListener('click', () => cabMap.zoomOut());
  container.querySelector('#cab-tilt')?.addEventListener('click', () => cabMap.togglePitch());
  container.querySelector('#cab-reset')?.addEventListener('click', () => cabMap.resetCamera());
  container.querySelector('#cab-full-btn')?.addEventListener('click', () => cabMap.toggleFullscreen(mapWrap.parentElement));
  container.querySelector('#cab-locate')?.addEventListener('click', () => {
    cabMap.locateUser((r) => toast(r.ok ? 'Centered on your location.' : r.error, r.ok ? 'success' : 'error'));
  });

  const applyFiltersAndRender = () => {
    const fPick = container.querySelector('#cf-pickup').value.trim().toLowerCase();
    const fDest = container.querySelector('#cf-dest').value.trim().toLowerCase();
    const fMax = Number(container.querySelector('#cf-fare').value) || 0;
    const preset = container.querySelector('#cf-preset').value;

    let filtered = allCabs.filter((c) => {
      if (fPick && !`${c.pickup_point} ${c.airport_name}`.toLowerCase().includes(fPick)) return false;
      if (fDest && !c.destination_area.toLowerCase().includes(fDest)) return false;
      if (fMax > 0 && c.per_person_if_joined > fMax) return false;
      if (preset === 'seats' && c.seats_available <= 0) return false;
      if (preset === 'shared' && c.seats_taken < 2) return false;
      if (preset === 'ai' && (aiScores.get(c.id) ?? c.cab_match_score ?? 0) < 60) return false;
      return true;
    });
    if (aiScores.size) {
      filtered.sort((a, b) => (aiScores.get(b.id) ?? 0) - (aiScores.get(a.id) ?? 0));
    }
    cabMap.setData({ cabs: filtered, landmarks: state.config.bengaluru_landmarks || [] });
    renderList(filtered);
  };

  const loadCabs = async (focusCabId = null) => {
    try {
      const res = await api.get('/api/cabs');
      allCabs = res.cabs || [];
      applyFiltersAndRender();
      if (focusCabId) {
        await cabMap.selectCabRoute(focusCabId);
        const found = allCabs.find((c) => c.id === focusCabId);
        if (found) showCabFloatingCard(found);
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  const renderList = (cabs) => {
    const slot = container.querySelector('#cab-list-slot');
    if (!cabs.length) {
      slot.innerHTML = `<div class="card empty-state"><h3>No matching rides</h3><p>Adjust filters or create a cab group from your planned Bengaluru route.</p></div>`;
      return;
    }
    slot.innerHTML = cabs.map((c) => {
      const score = aiScores.get(c.id) ?? c.cab_match_score;
      return `
      <div class="card card-interactive" data-cab-card="${c.id}">
        <div class="flex items-center justify-between gap-2">
          <div>
            <span class="badge ${c.seats_available > 0 ? 'badge-blue' : 'badge-muted'}">${esc(c.vehicle_type)}</span>
            ${score ? `<span class="badge badge-purple" style="margin-left:4px">${score}% match</span>` : ''}
          </div>
          <span class="text-xs text-secondary">${c.distance_km} km</span>
        </div>
        <h4 style="font-size:15.5px;font-weight:800;margin-top:8px">${esc(c.pickup_point)} → ${esc(c.destination_area)}</h4>
        <div class="text-xs text-secondary mt-1">${fmtDate(c.arrival_time)} • ${fmtTime(c.arrival_time)} (±${c.departure_window_mins} min)</div>

        <div class="fare-row">
          <div>
            <div class="text-xs text-muted">Est. total ${inr(c.estimated_total_fare)}</div>
            <div class="fare-main">${inr(c.is_member ? c.per_person_estimate : c.per_person_if_joined)} <span class="text-xs text-lime">est./person</span></div>
          </div>
          <div style="text-align:right">
            <div class="fare-save">${c.seats_available} seat${c.seats_available === 1 ? '' : 's'} left</div>
            <div class="text-xs text-muted">${c.seats_taken}/${c.max_seats} riders</div>
          </div>
        </div>

        <div class="flex items-center justify-between gap-2 mb-3">
          <div class="avatar-stack">
            ${(c.passengers || []).map((p) => avatarHtml(p.full_name, '', 'avatar-sm')).join('')}
          </div>
          <span class="text-xs text-secondary">${(c.passengers || []).map((p) => esc(p.full_name.split(' ')[0])).join(', ')}</span>
        </div>

        <div class="flex gap-2">
          ${c.is_member ? `
            ${c.my_status === 'confirmed'
              ? `<span class="badge badge-success" style="flex:1;justify-content:center">✓ Confirmed Share</span>`
              : `<button class="btn btn-lime btn-sm" style="flex:1" data-confirm-cab="${c.id}">Confirm Participation</button>`}
            <button class="btn btn-danger btn-sm" data-cancel-cab="${c.id}">Leave</button>
          ` : `
            <button class="btn btn-primary btn-sm btn-block" ${c.seats_available <= 0 ? 'disabled' : ''} data-join-cab="${c.id}">
              ${c.seats_available > 0 ? 'Join Cab Share' : 'Ride Full'}
            </button>
          `}
        </div>
      </div>`;
    }).join('');

    slot.querySelectorAll('[data-cab-card]').forEach((card) => {
      card.addEventListener('click', (e) => {
        if (e.target.closest('button')) return;
        cabMap.selectCabRoute(card.dataset.cabCard);
      });
    });
    slot.querySelectorAll('[data-join-cab]').forEach((b) => b.addEventListener('click', async () => {
      try {
        const res = await api.post(`/api/cabs/${b.dataset.joinCab}/join`, { seats: 1, luggage_count: 1 });
        toast(res.message, 'success');
        loadCabs();
      } catch (err) { toast(err.message, 'error'); }
    }));
    slot.querySelectorAll('[data-confirm-cab]').forEach((b) => b.addEventListener('click', async () => {
      try {
        const res = await api.post(`/api/cabs/${b.dataset.confirmCab}/confirm`);
        toast(res.message, 'success');
        loadCabs();
      } catch (err) { toast(err.message, 'error'); }
    }));
    slot.querySelectorAll('[data-cancel-cab]').forEach((b) => b.addEventListener('click', async () => {
      try {
        await api.post(`/api/cabs/${b.dataset.cancelCab}/cancel`);
        toast('Left shared cab group.', 'info');
        loadCabs();
      } catch (err) { toast(err.message, 'error'); }
    }));
  };

  // AI Route Match
  const runCabAiMatch = async (prompt) => {
    try {
      const res = await api.post('/api/cabs/ai-match', { prompt });
      aiScores = new Map((res.matches || []).map((m) => [m.id, m.cab_match_score]));
      const banner = container.querySelector('#cab-ai-banner');
      banner.style.display = 'block';
      banner.innerHTML = `
        <div class="flex items-center justify-between gap-2">
          <span class="badge badge-purple">${icons.sparkles()} AI Route Match</span>
          <button class="btn btn-ghost btn-sm" id="close-cab-ai">Hide</button>
        </div>
        <p class="text-sm mt-2">${esc(res.summary)}</p>
        ${res.suggested_pickups?.length ? `
          <div class="flex wrap gap-1 mt-2">
            ${res.suggested_pickups.map((p) => `<button type="button" class="tag-chip" data-wp='${esc(JSON.stringify(p))}'>+ Stop: ${esc(p.name)}</button>`).join('')}
          </div>
        ` : ''}
      `;
      banner.querySelector('#close-cab-ai')?.addEventListener('click', () => { banner.style.display = 'none'; });
      banner.querySelectorAll('[data-wp]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const wp = JSON.parse(btn.dataset.wp);
          if (!suggestedWaypoints.some((x) => x.name === wp.name)) {
            suggestedWaypoints.push(wp);
            calculatePlannedRoute();
            toast(`Added shared pickup stop: ${wp.name}`, 'success');
          }
        });
      });

      if (res.plan_origin && res.plan_dest) {
        plannedPickup = res.plan_origin;
        plannedDropoff = res.plan_dest;
        container.querySelector('#plan-orig-inp').value = plannedPickup.name;
        container.querySelector('#plan-dest-inp').value = plannedDropoff.name;
        await calculatePlannedRoute();
      }
      applyFiltersAndRender();
      if (res.highlight_cab_ids?.length) cabMap.selectCabRoute(res.highlight_cab_ids[0]);
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  container.querySelector('#cab-ai-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const q = container.querySelector('#cab-ai-input').value.trim();
    if (q) runCabAiMatch(q);
  });
  container.querySelector('#cab-ai-suggest-btn')?.addEventListener('click', () => {
    runCabAiMatch(`Find people travelling from ${plannedPickup.short || plannedPickup.name} to ${plannedDropoff.short || plannedDropoff.name}`);
  });

  ['#cf-pickup', '#cf-dest', '#cf-fare'].forEach((s) => container.querySelector(s)?.addEventListener('input', applyFiltersAndRender));
  container.querySelector('#cf-preset')?.addEventListener('change', applyFiltersAndRender);
  container.querySelector('#cab-filter-reset')?.addEventListener('click', () => {
    ['#cf-pickup', '#cf-dest', '#cf-fare'].forEach((s) => { container.querySelector(s).value = ''; });
    container.querySelector('#cf-preset').value = 'all';
    aiScores.clear();
    applyFiltersAndRender();
  });

  const openCreateModal = (usePlanned = false) => {
    let modalPick = usePlanned ? plannedPickup : { name: 'Whitefield', short: 'Whitefield', lat: 12.9698, lng: 77.7500 };
    let modalDrop = usePlanned ? plannedDropoff : { name: 'Electronic City', short: 'Electronic City', lat: 12.8452, lng: 77.6602 };
    const defDist = usePlanned && plannedRouteInfo?.distance_km ? plannedRouteInfo.distance_km : 24.0;
    const defFare = Math.round((180 + defDist * 24) / 10) * 10;

    openModal('Create Shared Bengaluru Cab', `
      <form id="cc-form" class="flex-col gap-3">
        <div class="form-grid">
          <div class="field" style="position:relative">
            <label>Pickup Location (Bengaluru)</label>
            <input class="input" id="m-pick-inp" name="pickup_point" value="${esc(modalPick.short || modalPick.name)}" autocomplete="off" required />
            <div class="map-autocomplete" id="m-pick-ac" style="display:none"></div>
          </div>
          <div class="field" style="position:relative">
            <label>Drop-off Location (Bengaluru)</label>
            <input class="input" id="m-drop-inp" name="destination_area" value="${esc(modalDrop.short || modalDrop.name)}" autocomplete="off" required />
            <div class="map-autocomplete" id="m-drop-ac" style="display:none"></div>
          </div>
        </div>
        <div class="form-grid">
          <div class="field"><label>Vehicle Type</label>
            <select class="select" name="vehicle_type"><option>SUV (6-seater)</option><option>Sedan (4-seater)</option><option>XL Van (7-seater)</option></select>
          </div>
          <div class="field"><label>Est. Total Fare (₹)</label><input class="input" type="number" name="estimated_total_fare" value="${defFare}" min="200" /></div>
        </div>
        <div class="form-grid">
          <div class="field"><label>Max Seats</label><input class="input" type="number" name="max_seats" value="4" min="2" max="6" /></div>
          <div class="field"><label>Luggage Capacity</label><input class="input" type="number" name="luggage_capacity" value="4" min="2" max="8" /></div>
        </div>
        <div class="field"><label>Notes</label><textarea class="textarea" name="notes" placeholder="Pickup landmark, departure window, or luggage notes…"></textarea></div>
        <button type="submit" class="btn btn-lime btn-block">Publish & Pinpoint on Map</button>
      </form>
    `, (mb, close) => {
      const bindModalAc = (inpEl, acEl, onSelect) => {
        let tm = null;
        const fetchAc = async (q) => {
          const r = await api.get(`/api/map/geocode?scope=bengaluru&q=${encodeURIComponent(q)}`);
          const items = r.results || [];
          if (!items.length) { acEl.style.display = 'none'; return; }
          acEl.style.display = 'block';
          acEl.innerHTML = items.map((it, i) => `<button type="button" class="map-ac-item" data-i="${i}"><span>${esc(it.name)}</span></button>`).join('');
          acEl.querySelectorAll('.map-ac-item').forEach((b) => b.addEventListener('click', () => {
            const p = items[Number(b.dataset.i)];
            inpEl.value = p.short || p.name;
            acEl.style.display = 'none';
            onSelect(p);
          }));
        };
        inpEl.addEventListener('input', () => { clearTimeout(tm); tm = setTimeout(() => fetchAc(inpEl.value.trim()), 220); });
        inpEl.addEventListener('focus', () => fetchAc(inpEl.value.trim()));
      };
      bindModalAc(mb.querySelector('#m-pick-inp'), mb.querySelector('#m-pick-ac'), (p) => { modalPick = p; });
      bindModalAc(mb.querySelector('#m-drop-inp'), mb.querySelector('#m-drop-ac'), (p) => { modalDrop = p; });

      mb.querySelector('#cc-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          const created = await api.post('/api/cabs', {
            airport_code: 'BLR',
            pickup_point: fd.get('pickup_point'),
            destination_area: fd.get('destination_area'),
            origin_lat: modalPick.lat,
            origin_lng: modalPick.lng,
            dest_lat: modalDrop.lat,
            dest_lng: modalDrop.lng,
            distance_km: defDist,
            estimated_total_fare: Number(fd.get('estimated_total_fare')),
            vehicle_type: fd.get('vehicle_type'),
            max_seats: Number(fd.get('max_seats')),
            luggage_capacity: Number(fd.get('luggage_capacity')),
            notes: fd.get('notes'),
          });
          close();
          toast('Shared cab request pinpointed on the Bengaluru map!', 'success');
          await loadCabs(created.cab.id);
        } catch (err) { toast(err.message, 'error'); }
      });
    });
  };

  container.querySelector('#create-cab-btn')?.addEventListener('click', () => openCreateModal(false));
  container.querySelector('#publish-planned-btn')?.addEventListener('click', () => openCreateModal(true));

  await loadCabs();
}
