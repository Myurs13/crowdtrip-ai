import { api } from '../api.js';
import { icons } from '../icons.js';
import { navigate, state } from '../state.js';
import { esc, fmtDate, inr, statusBadge, toast } from '../utils.js';

export async function renderExplore(container) {
  const cities = state.config.cities || [];
  let filters = {
    origin: '',
    destination: '',
    date: '',
    max_budget: '',
    min_members: '',
    status: 'all',
    q: state.searchQuery || '',
  };

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Explore Travel Groups</h1>
        <p>Discover cohorts flying to your destination, compare estimated group fares, and join in one click.</p>
      </div>
      <div class="flex gap-2">
        <button class="btn btn-purple" id="exp-ai-match-btn">${icons.sparkles()} AI Match Finder</button>
        <button class="btn btn-lime" id="exp-create-btn">${icons.plusCircle()} Create Group</button>
      </div>
    </div>

    <div class="card mb-3">
      <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px">
        <div class="field">
          <label>Departure</label>
          <select class="select" id="f-origin">
            <option value="">Any City</option>
            ${cities.map((c) => `<option value="${esc(c.code)}">${esc(c.city)} (${esc(c.code)})</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label>Destination</label>
          <select class="select" id="f-dest">
            <option value="">Any Destination</option>
            ${cities.map((c) => `<option value="${esc(c.code)}">${esc(c.city)} (${esc(c.code)})</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label>Travel Date</label>
          <input class="input" type="date" id="f-date" />
        </div>
        <div class="field">
          <label>Max Group Fare (₹)</label>
          <input class="input" type="number" id="f-budget" placeholder="e.g. 5500" />
        </div>
        <div class="field">
          <label>Min Members</label>
          <input class="input" type="number" id="f-min-mem" placeholder="e.g. 8" />
        </div>
        <div class="field">
          <label>Status</label>
          <select class="select" id="f-status">
            <option value="all">All Statuses</option>
            <option value="forming">Forming</option>
            <option value="target_reached">Target Reached</option>
            <option value="quoted">Quote Ready</option>
          </select>
        </div>
      </div>
      <div class="flex items-center justify-between wrap gap-2 mt-3">
        <span class="text-xs text-secondary" id="exp-count">Loading groups…</span>
        <button class="btn btn-ghost btn-sm" id="f-reset">Reset Filters</button>
      </div>
    </div>

    <div id="ai-match-banner" style="display:none" class="ai-insight-box mb-3"></div>
    <div class="groups-grid" id="exp-groups-grid"></div>
    <div class="disclaimer-note mt-4">
      ${icons.info()}
      <span>All fares and savings shown above are illustrative sample estimates, not guaranteed or airline-approved discounts.</span>
    </div>
  `;

  const loadGroups = async () => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => { if (v && v !== 'all') params.set(k, v); });
    try {
      const res = await api.get(`/api/groups?${params.toString()}`);
      renderGrid(res.groups);
      container.querySelector('#exp-count').textContent = `Showing ${res.total} travel group${res.total === 1 ? '' : 's'} ranked by hybrid AI match score`;
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  const renderGrid = (groups) => {
    const grid = container.querySelector('#exp-groups-grid');
    if (!groups.length) {
      grid.innerHTML = `<div class="card empty-state" style="grid-column:1/-1"><h3>No groups match these filters</h3><p>Try widening your budget or date — or start your own cohort!</p><button class="btn btn-lime mt-3" id="empty-create-btn">Create Travel Group</button></div>`;
      grid.querySelector('#empty-create-btn')?.addEventListener('click', () => navigate('#/create'));
      return;
    }

    grid.innerHTML = groups.map((g) => `
      <div class="card card-interactive fade-in flex-col">
        <div class="flex items-center justify-between gap-2">
          ${statusBadge(g.status)}
          <span class="badge badge-purple">${icons.sparkles()} ${g.match_score || 82}% AI match</span>
        </div>

        <div class="route-line">
          <div>
            <div class="airport-code">${esc(g.origin_code)}</div>
            <div class="airport-city">${esc(g.origin_city)}</div>
          </div>
          <div class="route-dash"></div>
          <div style="text-align:right">
            <div class="airport-code">${esc(g.destination_code)}</div>
            <div class="airport-city">${esc(g.destination_city)}</div>
          </div>
        </div>

        <div class="text-sm fw-bold">${esc(g.title)}</div>
        <div class="flex items-center gap-3 text-xs text-secondary mt-1">
          <span>${fmtDate(g.departure_date)}</span>
          <span>• ${esc(g.preferred_airline || 'Any airline')}</span>
        </div>

        <div class="mt-3">
          <div class="flex justify-between text-xs mb-1">
            <span class="text-secondary">Members: <strong style="color:#fff">${g.member_count}/${g.required_members}</strong></span>
            <span class="text-lime fw-bold">${g.progress_pct}% filled</span>
          </div>
          <div class="progress"><div class="progress-fill" style="width:${g.progress_pct}%"></div></div>
        </div>

        <div class="fare-row">
          <div>
            <div class="fare-strike">${inr(g.individual_fare_estimate)} solo est.</div>
            <div class="fare-main">${inr(g.group_fare_estimate)} <span class="text-xs text-secondary" style="font-weight:500">est./person</span></div>
          </div>
          <div style="text-align:right">
            <div class="fare-save">Save ~${inr(g.estimated_savings_pp)}</div>
            <div class="text-xs text-muted">${esc(g.price_status === 'quoted' ? 'Demo quote' : 'Estimated fare')}</div>
          </div>
        </div>

        ${g.match_reasons?.length ? `<div class="text-xs text-secondary mb-3">Why matched: ${esc(g.match_reasons[0])}</div>` : ''}

        <div class="flex gap-2" style="margin-top:auto">
          <button class="btn btn-ghost btn-sm" style="flex:1" data-view="${g.id}">View Details</button>
          ${g.is_member
            ? `<button class="btn btn-primary btn-sm" style="flex:1" data-open="${g.id}">Joined • Chat</button>`
            : `<button class="btn btn-lime btn-sm" style="flex:1" data-join="${g.id}">Join Group</button>`}
        </div>
      </div>
    `).join('');

    grid.querySelectorAll('[data-view]').forEach((b) => b.addEventListener('click', () => navigate(`#/groups/${b.dataset.view}`)));
    grid.querySelectorAll('[data-open]').forEach((b) => b.addEventListener('click', () => navigate(`#/groups/${b.dataset.open}`)));
    grid.querySelectorAll('[data-join]').forEach((b) => {
      b.addEventListener('click', async () => {
        b.disabled = true;
        try {
          const res = await api.post(`/api/groups/${b.dataset.join}/join`);
          toast(res.message + ' Available in My Trips & Group Chat!', 'success');
          loadGroups();
        } catch (err) {
          toast(err.message, 'error');
          b.disabled = false;
        }
      });
    });
  };

  container.querySelector('#exp-create-btn')?.addEventListener('click', () => navigate('#/create'));
  container.querySelector('#exp-ai-match-btn')?.addEventListener('click', async () => {
    try {
      const res = await api.post('/api/ai/match', {
        origin_code: filters.origin || 'BLR',
        destination_code: filters.destination || 'GOI',
        departure_date: filters.date || '2027-01-15',
        budget: Number(filters.max_budget) || 5500,
        flexible_days: 3,
      });
      const banner = container.querySelector('#ai-match-banner');
      banner.style.display = 'block';
      banner.innerHTML = `
        <div class="flex items-center justify-between wrap gap-2">
          <div>
            <span class="badge badge-purple mb-1">${icons.sparkles()} ${esc(res.method)}</span>
            <p style="font-size:14px;font-weight:600;margin-top:4px">${esc(res.summary)}</p>
          </div>
          <button class="btn btn-ghost btn-sm" id="dismiss-match">Hide</button>
        </div>
      `;
      banner.querySelector('#dismiss-match')?.addEventListener('click', () => { banner.style.display = 'none'; });
      renderGrid(res.matches);
    } catch (err) {
      toast(err.message, 'error');
    }
  });

  ['#f-origin', '#f-dest', '#f-date', '#f-budget', '#f-min-mem', '#f-status'].forEach((sel) => {
    container.querySelector(sel)?.addEventListener('change', (e) => {
      const map = { '#f-origin': 'origin', '#f-dest': 'destination', '#f-date': 'date', '#f-budget': 'max_budget', '#f-min-mem': 'min_members', '#f-status': 'status' };
      filters[map[sel]] = e.target.value;
      loadGroups();
    });
  });

  container.querySelector('#f-reset')?.addEventListener('click', () => {
    filters = { origin: '', destination: '', date: '', max_budget: '', min_members: '', status: 'all', q: '' };
    ['#f-origin', '#f-dest', '#f-date', '#f-budget', '#f-min-mem'].forEach((s) => { container.querySelector(s).value = ''; });
    container.querySelector('#f-status').value = 'all';
    state.searchQuery = '';
    loadGroups();
  });

  await loadGroups();
}
