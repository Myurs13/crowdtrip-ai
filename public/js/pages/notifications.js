import { api } from '../api.js';
import { icons } from '../icons.js';
import { navigate, notifyState, state } from '../state.js';
import { esc, fmtRelative, toast } from '../utils.js';

export async function renderNotifications(container) {
  const catLabels = {
    group_join: ['badge-blue', 'Group'],
    group_message: ['badge-blue', 'Chat'],
    direct_message: ['badge-purple', 'DM'],
    target_progress: ['badge-lime', 'Target'],
    ai_match: ['badge-purple', 'AI Match'],
    quote_update: ['badge-lime', 'Quote'],
    poll: ['badge-warn', 'Poll'],
    cab_match: ['badge-blue', 'Cab'],
    booking: ['badge-success', 'Booking'],
  };

  let items = [];
  const load = async () => {
    const res = await api.get('/api/notifications');
    items = res.notifications || [];
    state.unreadNotifications = res.unread || 0;
    notifyState();
    render();
  };

  const render = () => {
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Notifications</h1>
          <p>Stay updated on group target milestones, AI matches, quotes, polls, and cab shares.</p>
        </div>
        <button class="btn btn-ghost btn-sm" id="mark-all-read">${icons.check()} Mark all read</button>
      </div>
      <div class="flex-col gap-2">
        ${items.length ? items.map((n) => {
          const [cls, lbl] = catLabels[n.category] || ['badge-muted', n.category];
          return `
            <div class="card card-interactive flex items-start justify-between gap-3" data-nid="${n.id}" data-link="${esc(n.link_path || '')}" style="${n.is_read ? 'opacity:0.72' : 'border-color:rgba(215,255,69,0.3)'}">
              <div style="flex:1">
                <div class="flex items-center gap-2 wrap">
                  ${!n.is_read ? `<span style="width:8px;height:8px;border-radius:50%;background:var(--lime)"></span>` : ''}
                  <span class="badge ${cls}">${esc(lbl)}</span>
                  <strong>${esc(n.title)}</strong>
                </div>
                <p class="text-sm text-secondary mt-1">${esc(n.body)}</p>
              </div>
              <span class="text-xs text-muted" style="white-space:nowrap">${fmtRelative(n.created_at)}</span>
            </div>
          `;
        }).join('') : `<div class="card empty-state"><h3>All caught up!</h3><p>You have no notifications right now.</p></div>`}
      </div>
    `;

    container.querySelector('#mark-all-read')?.addEventListener('click', async () => {
      await api.post('/api/notifications/read-all');
      toast('All notifications marked read.', 'success');
      load();
    });

    container.querySelectorAll('[data-nid]').forEach((card) => {
      card.addEventListener('click', async () => {
        await api.post(`/api/notifications/${card.dataset.nid}/read`);
        state.unreadNotifications = Math.max(0, state.unreadNotifications - 1);
        notifyState();
        if (card.dataset.link) navigate(card.dataset.link);
        else load();
      });
    });
  };

  await load();
}
