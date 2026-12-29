import { api, realtime } from '../api.js';
import { icons } from '../icons.js';
import { navigate, state } from '../state.js';
import { avatarHtml, esc, fmtRelative, fmtTime, openModal, toast } from '../utils.js';

let unsubMsg = null;
export function destroyMessages() {
  if (unsubMsg) { unsubMsg(); unsubMsg = null; }
}

export async function renderMessages(container) {
  destroyMessages();
  let conversations = [];
  let activeId = null;

  container.innerHTML = `
    <div class="msg-layout">
      <div class="conv-list" id="conv-list">
        <div style="padding:16px;border-bottom:1px solid var(--border)">
          <h2 style="font-size:18px;font-weight:800">Messages</h2>
          <p class="text-xs text-secondary mt-1">Group chats, private DMs & requests</p>
        </div>
        <div id="conv-items" style="flex:1;overflow-y:auto"><div class="text-secondary text-sm" style="padding:16px">Loading conversations…</div></div>
      </div>
      <div class="chat-pane" id="chat-pane">
        <div class="empty-state" style="margin:auto"><h3>Select a conversation</h3><p>Open any joined group chat or private traveller thread.</p></div>
      </div>
    </div>
  `;

  const loadList = async () => {
    const res = await api.get('/api/conversations');
    conversations = res.conversations || [];
    const itemsEl = container.querySelector('#conv-items');
    if (!conversations.length) {
      itemsEl.innerHTML = `<div class="text-secondary text-sm" style="padding:18px">No conversations yet. Join a travel group to start chatting!</div>`;
      return;
    }
    itemsEl.innerHTML = conversations.map((c) => `
      <div class="conv-item ${activeId === c.id ? 'active' : ''}" data-cid="${c.id}">
        ${avatarHtml(c.title, '', '')}
        <div style="flex:1;min-width:0">
          <div class="flex items-center justify-between gap-2">
            <strong style="font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(c.title)}</strong>
            ${c.unread_count > 0 ? `<span class="nav-badge">${c.unread_count}</span>` : `<span class="text-xs text-muted">${fmtRelative(c.updated_at)}</span>`}
          </div>
          <div class="flex items-center gap-2 mt-1">
            ${c.type === 'group' ? `<span class="badge badge-blue" style="padding:1px 6px;font-size:10px">Group</span>` : c.member_status === 'request_pending' ? `<span class="badge badge-warn" style="padding:1px 6px;font-size:10px">Request</span>` : `<span class="badge badge-muted" style="padding:1px 6px;font-size:10px">DM</span>`}
            <span class="text-xs text-secondary" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(c.last_message?.body || 'No messages yet')}</span>
          </div>
        </div>
      </div>
    `).join('');

    itemsEl.querySelectorAll('.conv-item').forEach((el) => {
      el.addEventListener('click', () => openConv(el.dataset.cid));
    });
  };

  const openConv = async (cid) => {
    activeId = cid;
    await loadList();
    const conv = conversations.find((c) => c.id === cid);
    const pane = container.querySelector('#chat-pane');
    if (!conv) return;
    if (conv.member_status === 'blocked') {
      pane.innerHTML = `<div class="empty-state" style="margin:auto"><h3>Conversation blocked</h3><p>You blocked messages from this traveller.</p></div>`;
      return;
    }

    let data;
    try {
      data = await api.get(`/api/conversations/${cid}/messages`);
    } catch (err) {
      pane.innerHTML = `<div class="empty-state" style="margin:auto"><h3>Unavailable</h3><p>${esc(err.message)}</p></div>`;
      return;
    }

    pane.innerHTML = `
      <div class="chat-header">
        <div class="flex items-center gap-3">
          ${avatarHtml(conv.title)}
          <div>
            <strong>${esc(conv.title)}</strong>
            <div class="text-xs text-secondary">${conv.type === 'group' ? `${conv.member_count} group members` : 'Private conversation • Contact info protected'}</div>
          </div>
        </div>
        <div class="flex gap-2">
          ${conv.group_id ? `<button class="btn btn-ghost btn-sm" id="go-grp-btn">Group Page</button>` : ''}
          ${conv.type === 'direct' ? `<button class="btn btn-ghost btn-sm" id="block-dm-btn">Block</button>` : ''}
          ${conv.type === 'direct' && conv.other_user ? `<button class="btn btn-danger btn-sm" id="rep-dm-btn">Report</button>` : ''}
        </div>
      </div>

      ${data.member_status === 'request_pending' ? `
        <div style="padding:12px 18px;background:rgba(251,191,36,0.1);border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
          <span class="text-sm">Message request from <strong>${esc(conv.title)}</strong>. Accept to reply.</span>
          <div class="flex gap-2">
            <button class="btn btn-lime btn-sm" id="accept-req-btn">Accept</button>
            <button class="btn btn-danger btn-sm" id="decline-req-btn">Block</button>
          </div>
        </div>
      ` : ''}

      <div class="chat-messages" id="hub-msgs"></div>

      ${data.member_status === 'accepted' ? `
        <form class="chat-composer" id="hub-send-form">
          <input class="input" id="hub-send-input" placeholder="Type a message…" autocomplete="off" />
          <button type="submit" class="btn btn-lime btn-sm">${icons.send()} Send</button>
        </form>
      ` : ''}
    `;

    const msgBox = pane.querySelector('#hub-msgs');
    const appendMsg = (m) => {
      if (m.message_type === 'system' || m.message_type === 'poll_ref') {
        msgBox.innerHTML += `<div class="msg-bubble system">${esc(m.body)}</div>`;
      } else {
        const mine = m.sender_id === state.user?.id;
        msgBox.innerHTML += `
          <div class="msg-bubble-wrap ${mine ? 'mine' : ''}">
            ${mine ? '' : avatarHtml(m.sender_name || 'M', '', 'avatar-sm')}
            <div>
              <div class="msg-bubble ${m.message_type === 'announcement' ? 'announcement' : ''}">
                ${m.message_type === 'announcement' ? `<div class="text-xs text-lime fw-bold mb-1">ANNOUNCEMENT</div>` : ''}
                ${esc(m.body)}
              </div>
              <div class="msg-meta">${mine ? 'You' : esc(m.sender_name || 'Traveller')} • ${fmtTime(m.created_at)}</div>
            </div>
          </div>
        `;
      }
      msgBox.scrollTop = msgBox.scrollHeight;
    };
    data.messages.forEach(appendMsg);

    pane.querySelector('#go-grp-btn')?.addEventListener('click', () => navigate(`#/groups/${conv.group_id}`));
    pane.querySelector('#accept-req-btn')?.addEventListener('click', async () => {
      await api.post(`/api/conversations/${cid}/respond`, { action: 'accept' });
      toast('Message request accepted.', 'success');
      openConv(cid);
    });
    pane.querySelector('#decline-req-btn')?.addEventListener('click', async () => {
      await api.post(`/api/conversations/${cid}/respond`, { action: 'block' });
      toast('Traveller blocked.', 'info');
      activeId = null;
      await loadList();
      pane.innerHTML = `<div class="empty-state" style="margin:auto"><h3>Blocked</h3></div>`;
    });
    pane.querySelector('#block-dm-btn')?.addEventListener('click', async () => {
      await api.post(`/api/conversations/${cid}/respond`, { action: 'block' });
      toast('Conversation blocked.', 'info');
      activeId = null;
      await loadList();
    });
    pane.querySelector('#rep-dm-btn')?.addEventListener('click', () => {
      openModal('Report Traveller', `
        <form id="dm-rep-form" class="flex-col gap-3">
          <div class="field"><label>Reason</label><textarea class="textarea" name="reason" required placeholder="Describe what happened…"></textarea></div>
          <button type="submit" class="btn btn-danger btn-block">Submit Report</button>
        </form>
      `, (mb, close) => {
        mb.querySelector('#dm-rep-form').addEventListener('submit', async (e) => {
          e.preventDefault();
          await api.post('/api/safety/report', { target_user_id: conv.other_user.id, reason: new FormData(e.target).get('reason'), context: 'direct_message' });
          close();
          toast('Report submitted for safety review.', 'info');
        });
      });
    });

    realtime.subscribe(cid);
    destroyMessages();
    unsubMsg = realtime.onEvent((ev) => {
      if (ev.type === 'new_message' && ev.message?.conversation_id === cid && ev.message.sender_id !== state.user?.id) {
        appendMsg(ev.message);
      }
    });

    pane.querySelector('#hub-send-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const inp = pane.querySelector('#hub-send-input');
      const txt = inp.value.trim();
      if (!txt) return;
      inp.value = '';
      try {
        const r = await api.post(`/api/conversations/${cid}/messages`, { body: txt });
        appendMsg(r.message);
      } catch (err) { toast(err.message, 'error'); }
    });
  };

  await loadList();
  if (conversations.length) {
    await openConv(conversations[0].id);
  }
}
