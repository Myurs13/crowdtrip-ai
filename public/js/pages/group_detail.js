import { api, realtime } from '../api.js';
import { icons } from '../icons.js';
import { navigate, state } from '../state.js';
import { avatarHtml, esc, fmtDate, fmtTime, formatAiText, inr, openModal, statusBadge, toast } from '../utils.js';

let unsubWs = null;
export function destroyGroupDetail() {
  if (unsubWs) { unsubWs(); unsubWs = null; }
}

export async function renderGroupDetail(container, groupId) {
  destroyGroupDetail();
  let activeTab = 'overview'; // overview | flights | chat | polls | members
  container.innerHTML = `<div class="text-secondary">Loading travel group…</div>`;

  let detail;
  const loadDetail = async () => {
    detail = await api.get(`/api/groups/${groupId}`);
  };
  try {
    await loadDetail();
  } catch (err) {
    container.innerHTML = `<div class="card empty-state"><h3>Group not found</h3><p>${esc(err.message)}</p><button class="btn btn-primary mt-3" onclick="location.hash='#/explore'">Back to Explore</button></div>`;
    return;
  }

  const renderPage = async () => {
    const { group: g, members, flights, quotes, polls, my_booking, intelligence: intel } = detail;
    const isOrg = g.member_role === 'organiser';

    const wfSteps = [
      { n: 1, label: 'Join Group', state: g.is_member ? 'done' : 'active' },
      { n: 2, label: 'Hit Target', state: g.member_count >= g.required_members ? 'done' : (g.is_member ? 'active' : '') },
      { n: 3, label: 'Quote Req.', state: quotes.length ? 'done' : (g.member_count >= g.required_members ? 'active' : '') },
      { n: 4, label: 'Review Quote', state: quotes.length ? (my_booking?.booking_status === 'confirmed_demo' ? 'done' : 'active') : '' },
      { n: 5, label: 'Confirm Seat', state: my_booking?.booking_status === 'confirmed_demo' ? 'done' : '' },
      { n: 6, label: 'Booked (Demo)', state: my_booking?.booking_status === 'confirmed_demo' ? 'done' : '' },
    ];

    container.innerHTML = `
      <div class="flex items-center gap-2 mb-3">
        <button class="btn btn-ghost btn-sm" onclick="location.hash='#/explore'">${icons.arrowLeft()} Explore</button>
        ${statusBadge(g.status)}
        ${g.is_demo ? `<span class="badge badge-muted">Sample Demo Cohort</span>` : ''}
      </div>

      <div class="card mb-3" style="background:linear-gradient(135deg, rgba(52,120,246,0.14), rgba(152,117,255,0.08) 55%, #171E2B)">
        <div class="flex items-start justify-between wrap gap-4">
          <div style="flex:1;min-width:260px">
            <h1 style="font-size:26px;font-weight:800">${esc(g.origin_city)} → ${esc(g.destination_city)}</h1>
            <p class="text-secondary mt-1">${esc(g.title)} • Organised by <strong>${esc(g.organiser_name)}</strong></p>
            <div class="flex wrap gap-3 mt-3 text-sm text-secondary">
              <span>${fmtDate(g.departure_date)}${g.return_date ? ' – ' + fmtDate(g.return_date) : ''}</span>
              <span>• ${esc(g.preferred_airline || 'Any Airline')}</span>
              <span>• ${esc(g.preferred_time_window.replace('_', ' '))}</span>
            </div>
          </div>
          <div class="flex items-center gap-3 wrap">
            <div style="text-align:right">
              <div class="text-xs text-muted" style="text-decoration:line-through">${inr(g.individual_fare_estimate)} solo est.</div>
              <div class="fw-bold" style="font-size:26px">${inr(g.group_fare_estimate)}</div>
              <div class="text-xs text-lime fw-bold">Save ~${inr(g.estimated_savings_pp)}/person (${esc(g.price_status)})</div>
            </div>
            <div class="flex-col gap-2">
              ${!g.is_member
                ? `<button class="btn btn-lime" id="gd-join-btn">Join Group</button>`
                : isOrg
                  ? `<button class="btn btn-ghost btn-sm" id="gd-manage-btn">Manage Group</button>`
                  : `<button class="btn btn-ghost btn-sm" id="gd-leave-btn">Leave Group</button>`}
              ${g.is_member ? `<button class="btn btn-purple btn-sm" id="gd-coord-btn">${icons.sparkles()} AI Coordinator</button>` : ''}
            </div>
          </div>
        </div>
        <div class="mt-4">
          <div class="flex justify-between text-xs mb-1">
            <span><strong>${g.member_count}</strong> of <strong>${g.required_members}</strong> travellers joined</span>
            <span class="text-lime fw-bold">${g.remaining_needed ? `${g.remaining_needed} more needed` : 'Target reached!'}</span>
          </div>
          <div class="progress"><div class="progress-fill" style="width:${g.progress_pct}%"></div></div>
        </div>
      </div>

      <div class="stepper">
        ${wfSteps.map((s) => `<div class="step-item ${s.state}"><b>Step ${s.n}</b>${s.label}</div>`).join('')}
      </div>

      <div class="tabs">
        <button class="tab-btn ${activeTab === 'overview' ? 'active' : ''}" data-tab="overview">Overview & AI Intel</button>
        <button class="tab-btn ${activeTab === 'flights' ? 'active' : ''}" data-tab="flights">Flights & Quotations (${flights.length})</button>
        <button class="tab-btn ${activeTab === 'chat' ? 'active' : ''}" data-tab="chat">Group Chat ${g.is_member ? '' : '🔒'}</button>
        <button class="tab-btn ${activeTab === 'polls' ? 'active' : ''}" data-tab="polls">Polls (${polls.length})</button>
        <button class="tab-btn ${activeTab === 'members' ? 'active' : ''}" data-tab="members">Members (${members.length})</button>
      </div>

      <div id="gd-tab-body"></div>
      <div id="gd-ai-summary-slot" class="mt-3"></div>
    `;

    container.querySelectorAll('.tab-btn').forEach((b) => b.addEventListener('click', () => {
      activeTab = b.dataset.tab;
      renderTab();
    }));

    container.querySelector('#gd-join-btn')?.addEventListener('click', async () => {
      try {
        const res = await api.post(`/api/groups/${g.id}/join`);
        toast(res.message, 'success');
        await loadDetail();
        renderPage();
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelector('#gd-leave-btn')?.addEventListener('click', async () => {
      try {
        await api.post(`/api/groups/${g.id}/leave`);
        toast('Left group.', 'info');
        await loadDetail();
        renderPage();
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelector('#gd-manage-btn')?.addEventListener('click', () => {
      openModal('Manage Travel Group', `
        <form id="mg-form" class="flex-col gap-3">
          <div class="field"><label>Title</label><input class="input" name="title" value="${esc(g.title)}" /></div>
          <div class="field"><label>Required Members</label><input class="input" type="number" name="required_members" value="${g.required_members}" min="2" max="60" /></div>
          <div class="field"><label>Preferred Airline</label><input class="input" name="preferred_airline" value="${esc(g.preferred_airline)}" /></div>
          <div class="field"><label>Description</label><textarea class="textarea" name="description">${esc(g.description)}</textarea></div>
          <button type="submit" class="btn btn-lime btn-block">Save Changes</button>
        </form>
      `, (body, close) => {
        body.querySelector('#mg-form').addEventListener('submit', async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target);
          try {
            await api.patch(`/api/groups/${g.id}`, {
              title: fd.get('title'),
              required_members: Number(fd.get('required_members')),
              preferred_airline: fd.get('preferred_airline'),
              description: fd.get('description'),
            });
            toast('Group updated.', 'success');
            close();
            await loadDetail();
            renderPage();
          } catch (err) { toast(err.message, 'error'); }
        });
      });
    });

    container.querySelector('#gd-coord-btn')?.addEventListener('click', async () => {
      const slot = container.querySelector('#gd-ai-summary-slot');
      slot.innerHTML = `<div class="ai-insight-box text-sm text-secondary">Analysing authorised group chat & polls…</div>`;
      try {
        const res = await api.post(`/api/groups/${g.id}/coordinator`);
        slot.innerHTML = `
          <div class="ai-insight-box fade-in">
            <div class="flex items-center justify-between mb-2">
              <span class="badge badge-purple">${icons.sparkles()} AI Travel Coordinator</span>
              <span class="text-xs text-secondary">${esc(res.mode_label)}</span>
            </div>
            <p style="font-size:13.5px;line-height:1.5">${formatAiText(res.summary)}</p>
            <div class="form-grid mt-3" style="gap:10px">
              <div class="glass" style="padding:10px 12px;border-radius:12px">
                <div class="text-xs text-muted">Cab-sharing interested</div>
                <div class="text-sm fw-bold mt-1">${res.cab_interested.length ? esc(res.cab_interested.join(', ')) : 'No mentions yet'}</div>
              </div>
              <div class="glass" style="padding:10px 12px;border-radius:12px">
                <div class="text-xs text-muted">Pickup mentions</div>
                <div class="text-sm mt-1">${esc(res.pickup_details)}</div>
              </div>
            </div>
            <div class="text-xs text-secondary mt-2">Tip: ${esc(res.itinerary_tip)}</div>
          </div>
        `;
      } catch (err) {
        slot.innerHTML = '';
        toast(err.message, 'error');
      }
    });

    await renderTab();
  };

  const renderTab = async () => {
    const { group: g, members, flights, quotes, polls, my_booking, intelligence: intel } = detail;
    const isOrg = g.member_role === 'organiser';
    const body = container.querySelector('#gd-tab-body');

    if (activeTab === 'overview') {
      body.innerHTML = `
        <div class="group-detail-grid">
          <div class="flex-col gap-3">
            <div class="card">
              <h3 style="font-size:16px;font-weight:700">About This Cohort</h3>
              <p class="text-secondary mt-2" style="line-height:1.6">${esc(g.description || 'Coordinate flights, airport pickup, and shared cabs with fellow travellers.')}</p>
              <div class="flex wrap gap-2 mt-3">
                ${(g.preferences || []).map((t) => `<span class="badge badge-muted">#${esc(t)}</span>`).join('')}
              </div>
            </div>
            <div class="ai-insight-box">
              <div class="flex items-center justify-between mb-2">
                <span class="badge badge-purple">${icons.sparkles()} AI Group Booking Intelligence</span>
                <span class="badge badge-lime">${intel.target_likelihood_pct}% fill likelihood</span>
              </div>
              <p style="font-size:13.5px;line-height:1.5">${esc(intel.headline_recommendation)}</p>
              <div class="form-grid mt-3" style="gap:10px">
                <div class="glass" style="padding:10px;border-radius:12px">
                  <div class="text-xs text-muted">Est. Group Savings</div>
                  <div class="fw-bold text-lime" style="font-size:18px">${inr(intel.estimated_group_savings_total)}</div>
                  <div class="text-xs text-secondary">${inr(intel.estimated_savings_per_person)} / person</div>
                </div>
                <div class="glass" style="padding:10px;border-radius:12px">
                  <div class="text-xs text-muted">Recommended Cohort Size</div>
                  <div class="fw-bold" style="font-size:18px">${intel.recommended_group_size} travellers</div>
                  <div class="text-xs text-secondary">${intel.days_until_departure} days to departure</div>
                </div>
              </div>
              <p class="text-xs text-muted mt-3">${esc(intel.disclaimer)}</p>
            </div>
          </div>
          <div class="card">
            <h3 style="font-size:16px;font-weight:700">Price Transparency</h3>
            <div class="flex-col gap-2 mt-3 text-sm">
              <div class="flex justify-between"><span class="text-secondary">Estimated group fare</span><span class="fw-bold">${inr(g.group_fare_estimate)}</span></div>
              <div class="flex justify-between"><span class="text-secondary">Individual reference</span><span>${inr(g.individual_fare_estimate)}</span></div>
              <div class="flex justify-between"><span class="text-secondary">Quote status</span><span>${statusBadge(quotes.length ? 'quoted' : g.price_status)}</span></div>
              <div class="flex justify-between"><span class="text-secondary">Your booking</span><span>${my_booking ? statusBadge(my_booking.booking_status) : '<span class="text-muted">Not confirmed</span>'}</span></div>
            </div>
            <div class="disclaimer-note mt-3">${icons.info()}<span>No airline discount is claimed as approved unless a confirmed provider quote is returned.</span></div>
          </div>
        </div>
      `;
    } else if (activeTab === 'flights') {
      body.innerHTML = `
        <div class="flex-col gap-3">
          ${g.is_member && quotes.length ? quotes.map((q) => `
            <div class="card" style="border-color:rgba(152,117,255,0.45);background:linear-gradient(135deg, rgba(152,117,255,0.12), #171E2B)">
              <div class="flex items-center justify-between wrap gap-2">
                <div>
                  <span class="badge badge-purple">Demo Group Quotation</span>
                  <h3 class="mt-2" style="font-size:18px;font-weight:800">${esc(q.airline)}</h3>
                  <div class="text-xs text-secondary mt-1">Ref: ${esc(q.provider_reference)} • Valid until ${fmtDate(q.valid_until)}</div>
                </div>
                <div style="text-align:right">
                  <div class="fare-strike">${inr(q.individual_reference_fare)} individual est.</div>
                  <div class="fw-bold text-lime" style="font-size:24px">${inr(q.quoted_fare_per_person)}</div>
                  ${my_booking?.booking_status === 'confirmed_demo'
                    ? `<span class="badge badge-success mt-2">✓ Confirmed (Demo PNR: ${esc(my_booking.pnr_reference)})</span>`
                    : `<button class="btn btn-lime btn-sm mt-2" data-confirm-quote="${q.id}">Confirm Demo Participation</button>`}
                </div>
              </div>
              <p class="text-xs text-secondary mt-2">${esc(q.notes)}</p>
            </div>
          `).join('') : ''}

          <div class="card">
            <div class="flex items-center justify-between wrap gap-2 mb-3">
              <div>
                <h3 style="font-size:16px;font-weight:700">Sample Flight Options (${esc(g.origin_code)} → ${esc(g.destination_code)})</h3>
                <p class="text-xs text-secondary">Clearly labeled demo flight inventory for hackathon coordination.</p>
              </div>
              ${isOrg ? `<button class="btn btn-purple btn-sm" id="req-quote-btn">Request Demo Group Quote</button>` : ''}
            </div>
            ${flights.length ? flights.map((f) => `
              <div class="fare-row wrap gap-3" style="align-items:center">
                <div>
                  <div class="fw-bold">${esc(f.airline)} <span class="text-xs text-muted">${esc(f.flight_number)}</span></div>
                  <div class="text-sm text-secondary mt-1">${esc(f.departure_time)} → ${esc(f.arrival_time)} • ${Math.floor(f.duration_minutes / 60)}h ${f.duration_minutes % 60}m • Non-stop</div>
                  <span class="badge badge-muted mt-1">Sample Demo Data • ${f.baggage_kg}kg bag</span>
                </div>
                <div style="text-align:right">
                  <div class="fare-strike">${inr(f.individual_fare)}</div>
                  <div class="fare-main">${inr(f.estimated_group_fare)} <span class="text-xs text-lime">est. group</span></div>
                  ${isOrg ? `<button class="btn btn-ghost btn-sm mt-2" data-req-flight="${f.id}">Request Quote</button>` : ''}
                </div>
              </div>
            `).join('') : `<p class="text-secondary text-sm">No sample flights seeded for this route yet — organisers can still request a demo quote above.</p>`}
          </div>
        </div>
      `;

      const doReqQuote = async (flightId = '') => {
        try {
          const res = await api.post(`/api/groups/${g.id}/quotes/request`, { flight_id: flightId });
          toast(res.message, 'success');
          await loadDetail();
          renderPage();
        } catch (err) { toast(err.message, 'error'); }
      };
      body.querySelector('#req-quote-btn')?.addEventListener('click', () => doReqQuote(''));
      body.querySelectorAll('[data-req-flight]').forEach((b) => b.addEventListener('click', () => doReqQuote(b.dataset.reqFlight)));
      body.querySelectorAll('[data-confirm-quote]').forEach((b) => {
        b.addEventListener('click', async () => {
          try {
            const res = await api.post(`/api/groups/${g.id}/quotes/${b.dataset.confirmQuote}/confirm`);
            toast(res.message, 'success');
            await loadDetail();
            renderPage();
          } catch (err) { toast(err.message, 'error'); }
        });
      });
    } else if (activeTab === 'chat') {
      if (!g.is_member) {
        body.innerHTML = `<div class="card empty-state"><h3>Members-only group chat</h3><p>Join this travel group to read messages, vote in polls, and coordinate airport cabs securely.</p><button class="btn btn-lime mt-3" id="chat-join-btn">Join Group</button></div>`;
        body.querySelector('#chat-join-btn')?.addEventListener('click', async () => {
          await api.post(`/api/groups/${g.id}/join`);
          await loadDetail();
          renderPage();
        });
        return;
      }
      const res = await api.get(`/api/conversations/${g.conversation_id}/messages`);
      body.innerHTML = `
        <div class="card" style="padding:0;overflow:hidden">
          <div class="chat-header">
            <div>
              <strong>${esc(g.title)}</strong>
              <div class="text-xs text-secondary">${members.length} members • Real-time room</div>
            </div>
            <button class="btn btn-ghost btn-sm" onclick="location.hash='#/messages'">Open Full Hub</button>
          </div>
          <div class="chat-messages" id="gd-chat-msgs"></div>
          <form class="chat-composer" id="gd-chat-form">
            <input class="input" id="gd-chat-input" placeholder="Message your travel group…" autocomplete="off" />
            <button type="submit" class="btn btn-lime btn-sm">${icons.send()} Send</button>
          </form>
        </div>
      `;
      const box = body.querySelector('#gd-chat-msgs');
      const appendMsg = (m) => {
        if (m.message_type === 'system' || m.message_type === 'poll_ref') {
          box.innerHTML += `<div class="msg-bubble system">${esc(m.body)}</div>`;
        } else {
          const mine = m.sender_id === state.user?.id;
          box.innerHTML += `
            <div class="msg-bubble-wrap ${mine ? 'mine' : ''}">
              ${mine ? '' : avatarHtml(m.sender_name || 'M', '', 'avatar-sm')}
              <div>
                <div class="msg-bubble ${m.message_type === 'announcement' ? 'announcement' : ''}">
                  ${m.message_type === 'announcement' ? `<div class="text-xs text-lime fw-bold mb-1">ANNOUNCEMENT</div>` : ''}
                  ${esc(m.body)}
                </div>
                <div class="msg-meta">${mine ? 'You' : esc(m.sender_name || 'Member')} • ${fmtTime(m.created_at)}</div>
              </div>
            </div>
          `;
        }
        box.scrollTop = box.scrollHeight;
      };
      res.messages.forEach(appendMsg);

      realtime.subscribe(g.conversation_id);
      destroyGroupDetail();
      unsubWs = realtime.onEvent((ev) => {
        if (ev.type === 'new_message' && ev.message?.conversation_id === g.conversation_id && ev.message.sender_id !== state.user?.id) {
          appendMsg(ev.message);
        }
      });

      body.querySelector('#gd-chat-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const inp = body.querySelector('#gd-chat-input');
        const txt = inp.value.trim();
        if (!txt) return;
        inp.value = '';
        try {
          const r = await api.post(`/api/conversations/${g.conversation_id}/messages`, { body: txt });
          appendMsg(r.message);
        } catch (err) { toast(err.message, 'error'); }
      });
    } else if (activeTab === 'polls') {
      if (!g.is_member) {
        body.innerHTML = `<div class="card empty-state"><h3>Join to participate in polls</h3><p>Group polls help coordinate cab pickup points and departure times.</p></div>`;
        return;
      }
      body.innerHTML = `
        <div class="flex justify-between items-center mb-3">
          <h3 style="font-size:16px;font-weight:700">Group Polls</h3>
          <button class="btn btn-lime btn-sm" id="new-poll-btn">${icons.plus()} Create Poll</button>
        </div>
        <div class="flex-col gap-3">
          ${polls.length ? polls.map((p) => `
            <div class="card">
              <div class="flex justify-between items-center">
                <strong>${esc(p.question)}</strong>
                <span class="text-xs text-secondary">${p.total_votes} vote${p.total_votes === 1 ? '' : 's'}</span>
              </div>
              <div class="text-xs text-muted mt-1">Created by ${esc(p.creator_name)}</div>
              ${p.options.map((o) => `
                <button class="poll-opt ${p.my_vote === o.id ? 'voted' : ''}" data-poll="${p.id}" data-opt="${o.id}">
                  <div class="poll-bar" style="width:${o.pct}%"></div>
                  <span>${esc(o.option_text)} ${p.my_vote === o.id ? '✓' : ''}</span>
                  <span class="fw-bold">${o.pct}% (${o.votes})</span>
                </button>
              `).join('')}
            </div>
          `).join('') : `<div class="card empty-state"><h3>No polls yet</h3><p>Create a poll to decide pickup points or cab times together.</p></div>`}
        </div>
      `;
      body.querySelectorAll('.poll-opt').forEach((btn) => {
        btn.addEventListener('click', async () => {
          try {
            const res = await api.post(`/api/polls/${btn.dataset.poll}/vote`, { option_id: btn.dataset.opt });
            detail.polls = res.polls;
            toast('Vote recorded!', 'success');
            renderTab();
          } catch (err) { toast(err.message, 'error'); }
        });
      });
      body.querySelector('#new-poll-btn')?.addEventListener('click', () => {
        openModal('Create Group Poll', `
          <form id="np-form" class="flex-col gap-3">
            <div class="field"><label>Question</label><input class="input" name="question" placeholder="e.g. Which cab pickup time is better?" required /></div>
            <div class="field"><label>Option 1</label><input class="input" name="o1" placeholder="e.g. 05:00 AM" required /></div>
            <div class="field"><label>Option 2</label><input class="input" name="o2" placeholder="e.g. 05:30 AM" required /></div>
            <div class="field"><label>Option 3 (optional)</label><input class="input" name="o3" placeholder="e.g. 06:00 AM" /></div>
            <button type="submit" class="btn btn-lime btn-block">Launch Poll</button>
          </form>
        `, (mb, close) => {
          mb.querySelector('#np-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            const opts = [fd.get('o1'), fd.get('o2'), fd.get('o3')].filter((x) => x && x.trim());
            try {
              const res = await api.post(`/api/groups/${g.id}/polls`, { question: fd.get('question'), options: opts });
              detail.polls = res.polls;
              close();
              toast('Poll launched!', 'success');
              renderTab();
            } catch (err) { toast(err.message, 'error'); }
          });
        });
      });
    } else if (activeTab === 'members') {
      body.innerHTML = `
        <div class="groups-grid">
          ${members.map((m) => `
            <div class="card">
              <div class="flex items-center gap-3">
                ${avatarHtml(m.full_name, m.avatar_url, 'avatar-lg')}
                <div style="flex:1;min-width:0">
                  <div class="flex items-center gap-2 wrap">
                    <strong>${esc(m.full_name)}</strong>
                    ${m.role === 'organiser' ? `<span class="badge badge-lime">Organiser</span>` : ''}
                    ${m.verification_status === 'verified' ? `<span class="badge badge-success">${icons.shield()} Verified</span>` : ''}
                  </div>
                  <div class="text-xs text-secondary mt-1">${esc(m.home_city)} • ${m.groups_joined} groups joined</div>
                </div>
              </div>
              <p class="text-sm text-secondary mt-3">${esc(m.bio || 'CrowdTrip traveller.')}</p>
              <div class="flex wrap gap-1 mt-2">
                ${(m.travel_interests || []).slice(0, 4).map((t) => `<span class="badge badge-muted">${esc(t)}</span>`).join('')}
              </div>
              ${state.user && m.id !== state.user.id ? `
                <div class="flex gap-2 mt-3">
                  <button class="btn btn-primary btn-sm" style="flex:1" data-dm="${m.id}">Message Privately</button>
                  <button class="btn btn-ghost btn-sm" data-report="${m.id}" data-rname="${esc(m.full_name)}">Report</button>
                </div>
              ` : ''}
            </div>
          `).join('')}
        </div>
        <div class="disclaimer-note mt-3">${icons.shield()}<span>Phone numbers and emails are never exposed automatically to other travellers.</span></div>
      `;
      body.querySelectorAll('[data-dm]').forEach((b) => {
        b.addEventListener('click', async () => {
          try {
            await api.post('/api/conversations/direct', { target_user_id: b.dataset.dm });
            navigate('#/messages');
          } catch (err) { toast(err.message, 'error'); }
        });
      });
      body.querySelectorAll('[data-report]').forEach((b) => {
        b.addEventListener('click', () => {
          openModal(`Report ${b.dataset.rname}`, `
            <form id="rep-form" class="flex-col gap-3">
              <div class="field"><label>Reason</label><textarea class="textarea" name="reason" required placeholder="Describe the safety or conduct concern…"></textarea></div>
              <button type="submit" class="btn btn-danger btn-block">Submit Safety Report</button>
            </form>
          `, (mb, close) => {
            mb.querySelector('#rep-form').addEventListener('submit', async (e) => {
              e.preventDefault();
              await api.post('/api/safety/report', { target_user_id: b.dataset.report, reason: new FormData(e.target).get('reason'), context: 'group_member' });
              close();
              toast('Report submitted for review.', 'info');
            });
          });
        });
      });
    }
  };

  await renderPage();
}
