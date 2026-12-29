import { api, realtime } from '../api.js';
import { icons } from '../icons.js';
import { navigate, notifyState, state } from '../state.js';
import { avatarHtml, esc, toast } from '../utils.js';

export async function renderProfile(container, initialTab = 'profile') {
  let tab = initialTab;
  let prefs = state.preferences;
  let trips = { joined: [], created: [] };
  try {
    const [pRes, tRes] = await Promise.all([api.get('/api/preferences'), api.get('/api/trips')]);
    prefs = pRes.preferences || {};
    trips = tRes;
  } catch { /* non-fatal */ }

  const render = () => {
    const u = state.user;
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>${tab === 'settings' ? 'Settings & Privacy' : 'Traveller Profile'}</h1>
          <p>Manage your identity, travel preferences, notifications, and account security.</p>
        </div>
        <button class="btn btn-danger btn-sm" id="prof-logout-btn">${icons.logout()} Log Out</button>
      </div>

      <div class="tabs">
        <button class="tab-btn ${tab === 'profile' ? 'active' : ''}" data-t="profile">Profile</button>
        <button class="tab-btn ${tab === 'settings' ? 'active' : ''}" data-t="settings">Privacy & Notifications</button>
        <button class="tab-btn ${tab === 'security' ? 'active' : ''}" data-t="security">Password & Security</button>
      </div>

      <div id="prof-body"></div>
    `;
    container.querySelectorAll('.tab-btn').forEach((b) => b.addEventListener('click', () => { tab = b.dataset.t; render(); }));
    container.querySelector('#prof-logout-btn')?.addEventListener('click', async () => {
      await api.post('/api/auth/logout');
      realtime.disconnect();
      state.user = null;
      navigate('#/login');
      notifyState();
    });

    const body = container.querySelector('#prof-body');
    if (tab === 'profile') {
      body.innerHTML = `
        <div class="group-detail-grid">
          <div class="card">
            <div class="flex items-center gap-4 mb-4">
              ${avatarHtml(u.full_name, u.avatar_url, 'avatar-xl')}
              <div>
                <h2 style="font-size:22px;font-weight:800">${esc(u.full_name)}</h2>
                <div class="text-sm text-secondary">${esc(u.email)}</div>
                <div class="flex gap-2 wrap mt-2">
                  <span class="badge ${u.phone_verified ? 'badge-success' : 'badge-warn'}">${u.phone_verified ? 'Phone Verified' : 'Phone Unverified'}</span>
                  <span class="badge badge-blue">${esc(u.home_city)}</span>
                </div>
              </div>
            </div>
            <form id="edit-prof-form" class="flex-col gap-3">
              <div class="form-grid">
                <div class="field"><label>Full Name</label><input class="input" name="full_name" value="${esc(u.full_name)}" required /></div>
                <div class="field"><label>Phone Number (private)</label><input class="input" name="phone" value="${esc(u.phone || '')}" /></div>
              </div>
              <div class="field"><label>Home City</label><input class="input" name="home_city" value="${esc(u.home_city || '')}" /></div>
              <div class="field"><label>Bio</label><textarea class="textarea" name="bio">${esc(u.bio || '')}</textarea></div>
              <div class="field"><label>Travel Interests (comma separated)</label><input class="input" name="interests" value="${esc((u.travel_interests || []).join(', '))}" /></div>
              <button type="submit" class="btn btn-lime" style="align-self:flex-start">Save Profile</button>
            </form>
          </div>
          <div class="flex-col gap-3">
            <div class="stat-card">
              <div class="label">Groups Joined</div>
              <div class="value">${trips.joined.length}</div>
            </div>
            <div class="stat-card">
              <div class="label">Groups Organised</div>
              <div class="value text-lime">${trips.created.length}</div>
            </div>
            <div class="disclaimer-note">${icons.shield()}<span>Your phone number and email are kept private and never shown automatically to other travellers.</span></div>
          </div>
        </div>
      `;
      body.querySelector('#edit-prof-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          const res = await api.patch('/api/profile', {
            full_name: fd.get('full_name'),
            phone: fd.get('phone'),
            home_city: fd.get('home_city'),
            bio: fd.get('bio'),
            travel_interests: String(fd.get('interests') || '').split(',').map((s) => s.trim()).filter(Boolean),
          });
          state.user = res.user;
          notifyState();
          toast('Profile updated!', 'success');
          render();
        } catch (err) { toast(err.message, 'error'); }
      });
    } else if (tab === 'settings') {
      const toggles = [
        ['notify_group_joins', 'Group Member Alerts', 'Notify when travellers join your groups'],
        ['notify_messages', 'Chat & DM Alerts', 'Notify on new group or private messages'],
        ['notify_ai_matches', 'AI Match Suggestions', 'Notify when similar cohorts are detected'],
        ['notify_quotes', 'Fare Quotation Updates', 'Notify when group quotes arrive or expire'],
        ['notify_cabs', 'Cab Sharing Matches', 'Notify when riders match your airport corridor'],
        ['show_profile_public', 'Visible Traveller Profile', 'Allow cohort members to view your interests & bio'],
        ['allow_message_requests', 'Allow Message Requests', 'Let fellow travellers send private requests'],
      ];
      body.innerHTML = `
        <form class="card" id="prefs-form" style="max-width:680px">
          <h3 style="font-size:16px;font-weight:700;margin-bottom:8px">Preferences & Notifications</h3>
          ${toggles.map(([k, title, desc]) => `
            <div class="switch-row">
              <div><div class="fw-bold" style="font-size:13.5px">${title}</div><div class="text-xs text-secondary">${desc}</div></div>
              <label class="switch"><input type="checkbox" name="${k}" ${prefs[k] ? 'checked' : ''} /><span class="switch-slider"></span></label>
            </div>
          `).join('')}
          <button type="submit" class="btn btn-lime mt-4">Save Preferences</button>
        </form>
      `;
      body.querySelector('#prefs-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const payload = {};
        toggles.forEach(([k]) => { payload[k] = e.target.querySelector(`[name="${k}"]`).checked; });
        try {
          const res = await api.patch('/api/preferences', payload);
          prefs = res.preferences;
          state.preferences = prefs;
          toast('Settings saved!', 'success');
        } catch (err) { toast(err.message, 'error'); }
      });
    } else {
      body.innerHTML = `
        <form class="card flex-col gap-3" id="pw-form" style="max-width:500px">
          <h3 style="font-size:16px;font-weight:700">Change Password</h3>
          <div class="field"><label>Current Password</label><input class="input" type="password" name="current_password" required /></div>
          <div class="field"><label>New Password (8+ chars, letter & number)</label><input class="input" type="password" name="new_password" required /></div>
          <button type="submit" class="btn btn-lime" style="align-self:flex-start">Update Password</button>
        </form>
      `;
      body.querySelector('#pw-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          const res = await api.post('/api/auth/change-password', {
            current_password: fd.get('current_password'),
            new_password: fd.get('new_password'),
          });
          toast(res.message, 'success');
          e.target.reset();
        } catch (err) { toast(err.message, 'error'); }
      });
    }
  };
  render();
}
