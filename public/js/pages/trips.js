import { api } from '../api.js';
import { icons } from '../icons.js';
import { navigate } from '../state.js';
import { esc, fmtDate, fmtTime, inr, statusBadge, toast } from '../utils.js';

export async function renderTrips(container) {
  let activeTab = 'upcoming';
  container.innerHTML = `<div class="text-secondary">Loading your trips…</div>`;
  let data;
  let itineraries = [];
  try {
    const [tripsRes, itinRes] = await Promise.all([api.get('/api/trips'), api.get('/api/itineraries')]);
    data = tripsRes;
    itineraries = itinRes.itineraries || [];
  } catch (err) {
    toast(err.message, 'error');
    return;
  }

  const tabs = [
    ['upcoming', `Upcoming (${data.upcoming.length})`],
    ['itineraries', `Flight → Cab (${itineraries.length})`],
    ['joined', `Joined Groups (${data.joined.length})`],
    ['created', `Created Groups (${data.created.length})`],
    ['bookings', `Bookings (${data.bookings.length})`],
    ['cabs', `Cab Reservations (${data.cabs.length})`],
    ['completed', `Completed (${data.completed.length})`],
  ];

  const render = () => {
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>My Trips</h1>
          <p>Manage your upcoming cohorts, created groups, demo booking confirmations, and airport cab shares.</p>
        </div>
        <button class="btn btn-lime" onclick="location.hash='#/create'">${icons.plusCircle()} Create Group</button>
      </div>
      <div class="tabs">
        ${tabs.map(([k, lbl]) => `<button class="tab-btn ${activeTab === k ? 'active' : ''}" data-t="${k}">${lbl}</button>`).join('')}
      </div>
      <div id="trips-body"></div>
    `;
    container.querySelectorAll('.tab-btn').forEach((b) => b.addEventListener('click', () => { activeTab = b.dataset.t; render(); }));
    const body = container.querySelector('#trips-body');

    if (['upcoming', 'joined', 'created', 'completed'].includes(activeTab)) {
      const list = data[activeTab];
      if (!list.length) {
        body.innerHTML = `<div class="card empty-state"><h3>No trips in this section</h3><p>Explore active travel groups or create a new cohort to get started.</p><button class="btn btn-primary mt-3" onclick="location.hash='#/explore'">Explore Groups</button></div>`;
        return;
      }
      body.innerHTML = `<div class="groups-grid">${list.map((g) => `
        <div class="card card-interactive">
          <div class="flex justify-between items-center">
            ${statusBadge(g.status)}
            <span class="badge badge-muted">${esc(g.member_role === 'organiser' ? 'Organiser' : 'Member')}</span>
          </div>
          <h3 style="font-size:18px;font-weight:800;margin-top:10px">${esc(g.origin_city)} → ${esc(g.destination_city)}</h3>
          <div class="text-xs text-secondary mt-1">${fmtDate(g.departure_date)} • ${g.member_count}/${g.required_members} members</div>
          <div class="progress mt-3"><div class="progress-fill" style="width:${g.progress_pct}%"></div></div>
          <div class="flex justify-between items-center mt-3">
            <span class="text-sm fw-bold">${inr(g.group_fare_estimate)} <span class="text-xs text-lime">est.</span></span>
            <button class="btn btn-ghost btn-sm" data-g="${g.id}">View Details</button>
          </div>
        </div>
      `).join('')}</div>`;
      body.querySelectorAll('[data-g]').forEach((b) => b.addEventListener('click', () => navigate(`#/groups/${b.dataset.g}`)));
    } else if (activeTab === 'itineraries') {
      if (!itineraries.length) {
        body.innerHTML = `<div class="card empty-state"><h3>No connected Flight → Cab itineraries yet</h3><p>Ask the AI Assistant: "Assign the best available driver after my flight lands."</p><button class="btn btn-purple mt-3" onclick="location.hash='#/assistant'">Open AI Assistant</button></div>`;
        return;
      }
      body.innerHTML = `<div class="groups-grid">${itineraries.map((it) => `
        <div class="card">
          <div class="flex justify-between items-center wrap gap-2">
            ${statusBadge(it.status)}
            <span class="badge badge-purple">MCP Itinerary (Demo)</span>
          </div>
          <h3 style="font-size:18px;font-weight:800;margin-top:10px">${esc(it.origin_code)} → ${esc(it.destination_code)} • ${esc(it.flight_number || 'Flight')}</h3>
          <div class="text-xs text-secondary mt-1">${fmtDate(it.flight_date)} • Lands ${esc(it.arrival_time)}${it.delay_minutes ? ` (+${it.delay_minutes}m delayed)` : ''}</div>
          <div class="fare-row">
            <div>
              <div class="text-xs text-muted">Pickup: ${esc(it.pickup_time)} • ${esc(it.destination_area || 'Airport Drop')}</div>
              <div class="fw-bold mt-1">${esc(it.driver_name || 'Driver')} • ${esc(it.vehicle_model || '')}</div>
            </div>
            <div style="text-align:right">
              <div class="fare-save">~${inr(it.estimated_total_savings)}</div>
              <div class="text-xs text-muted">est. savings</div>
            </div>
          </div>
          <div class="flex justify-between items-center wrap gap-2 mt-2">
            <span class="text-xs text-secondary">Est. cab ${inr(it.cab_estimated_fare || 0)}</span>
            <button class="btn btn-ghost btn-sm" data-delay-id="${it.id}">Simulate +1h Flight Delay</button>
          </div>
        </div>
      `).join('')}</div>`;
      body.querySelectorAll('[data-delay-id]').forEach((b) => {
        b.addEventListener('click', async () => {
          b.disabled = true;
          try {
            const res = await api.post(`/api/itineraries/${b.dataset.delayId}/delay`, { delay_minutes: 60 });
            toast(res.message, 'success');
            const refreshed = await api.get('/api/itineraries');
            itineraries = refreshed.itineraries || [];
            render();
          } catch (err) {
            toast(err.message, 'error');
            b.disabled = false;
          }
        });
      });
    } else if (activeTab === 'bookings') {
      if (!data.bookings.length) {
        body.innerHTML = `<div class="card empty-state"><h3>No booking records yet</h3><p>When a group receives a quotation and you confirm participation, it will appear here.</p></div>`;
        return;
      }
      body.innerHTML = `<div class="groups-grid">${data.bookings.map((b) => `
        <div class="card">
          <div class="flex justify-between items-center">
            ${statusBadge(b.booking_status)}
            <span class="badge badge-muted">Demo Transaction</span>
          </div>
          <h3 style="font-size:18px;font-weight:800;margin-top:10px">${esc(b.origin_code)} → ${esc(b.destination_code)}</h3>
          <div class="text-sm text-secondary mt-1">${fmtDate(b.departure_date)} • Ref: <strong>${esc(b.pnr_reference)}</strong></div>
          <div class="fare-row">
            <div><div class="text-xs text-muted">Total (${b.passengers} pax)</div><div class="fare-main">${inr(b.total_amount)}</div></div>
            <button class="btn btn-ghost btn-sm" onclick="location.hash='#/groups/${b.group_id}'">View Group</button>
          </div>
        </div>
      `).join('')}</div>`;
    } else if (activeTab === 'cabs') {
      if (!data.cabs.length) {
        body.innerHTML = `<div class="card empty-state"><h3>No cab reservations yet</h3><p>Join an airport cab-sharing corridor to split fares.</p><button class="btn btn-primary mt-3" onclick="location.hash='#/cabs'">Find Shared Cabs</button></div>`;
        return;
      }
      body.innerHTML = `<div class="groups-grid">${data.cabs.map((c) => `
        <div class="card">
          <div class="flex justify-between items-center">
            <span class="badge badge-blue">${esc(c.vehicle_type)}</span>
            <span class="badge ${c.my_status === 'confirmed' ? 'badge-success' : 'badge-warn'}">${esc(c.my_status)}</span>
          </div>
          <h3 style="font-size:17px;font-weight:800;margin-top:10px">${esc(c.airport_code)} → ${esc(c.destination_area)}</h3>
          <div class="text-xs text-secondary mt-1">${esc(c.pickup_point)} • ${fmtTime(c.arrival_time)}</div>
          <div class="fare-row">
            <div><div class="text-xs text-muted">Your est. share</div><div class="fare-main">${inr(c.per_person_estimate)}</div></div>
            <button class="btn btn-ghost btn-sm" onclick="location.hash='#/cabs'">Manage</button>
          </div>
        </div>
      `).join('')}</div>`;
    }
  };
  render();
}
