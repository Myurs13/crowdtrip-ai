import { api, realtime } from './api.js';
import { icons } from './icons.js';
import { state, navigate, subscribe } from './state.js';
import { avatarHtml, esc, toast } from './utils.js';

import { renderAuth, renderOnboarding, destroyAuth } from './pages/auth.js';
import { renderDashboard, destroyDashboard } from './pages/dashboard.js';
import { renderExplore } from './pages/explore.js';
import { renderCreateGroup } from './pages/create_group.js';
import { renderGroupDetail, destroyGroupDetail } from './pages/group_detail.js';
import { renderAssistant, destroyAssistant } from './pages/assistant.js';
import { renderCabs, destroyCabs } from './pages/cabs.js';
import { renderMessages, destroyMessages } from './pages/messages.js';
import { renderTrips } from './pages/trips.js';
import { renderNotifications } from './pages/notifications.js';
import { renderProfile } from './pages/profile.js';

const appRoot = document.getElementById('app');
let shellMounted = false;
let currentRouteKey = '';

function cleanupActivePage() {
  destroyAuth();
  destroyDashboard();
  destroyCabs();
  destroyGroupDetail();
  destroyAssistant();
  destroyMessages();
}

const NAV_ITEMS = [
  { hash: '#/dashboard', label: 'Home', icon: 'home' },
  { hash: '#/explore', label: 'Explore Groups', icon: 'compass' },
  { hash: '#/create', label: 'Create Group', icon: 'plusCircle' },
  { hash: '#/assistant', label: 'AI Assistant', icon: 'sparkles' },
  { hash: '#/cabs', label: 'Cab Sharing', icon: 'car' },
  { hash: '#/messages', label: 'Messages', icon: 'message', badgeKey: 'unreadMessages' },
  { hash: '#/trips', label: 'My Trips', icon: 'briefcase' },
  { hash: '#/notifications', label: 'Notifications', icon: 'bell', badgeKey: 'unreadNotifications' },
  { hash: '#/profile', label: 'Profile', icon: 'user' },
  { hash: '#/settings', label: 'Settings', icon: 'settings' },
];

function renderShell() {
  const u = state.user;
  appRoot.innerHTML = `
    <div class="app-shell">
      <div class="sidebar-scrim" id="sidebar-scrim"></div>
      <aside class="sidebar" id="app-sidebar">
        <a href="#/dashboard" class="brand">
          <div class="brand-logo">${icons.logo()}</div>
          <div>
            <div class="brand-name">CrowdTrip <span>AI</span></div>
            <div class="brand-sub">Travel Together</div>
          </div>
        </a>
        <div class="nav-section-label">Platform</div>
        <nav class="nav-list" id="sidebar-nav"></nav>
        <div class="sidebar-footer">
          <div class="mode-pill">
            <span class="mode-dot ${state.config.gemini_configured ? 'live' : ''}"></span>
            <span>${esc(state.config.ai_mode_label)}</span>
          </div>
          <button class="nav-item" id="sidebar-logout">
            ${icons.logout()}<span>Log Out</span>
          </button>
        </div>
      </aside>

      <div class="main-col">
        <header class="topbar">
          <button class="icon-btn menu-btn" id="menu-toggle" aria-label="Menu">${icons.menu()}</button>
          <form class="topbar-search" id="global-search-form">
            ${icons.search()}
            <input id="global-search-input" placeholder="Search destinations, groups, airlines (e.g. Goa, Delhi)…" value="${esc(state.searchQuery)}" />
          </form>
          <div class="topbar-actions">
            <button class="icon-btn" id="tb-ai-btn" title="AI Travel Assistant">${icons.sparkles()}</button>
            <button class="icon-btn" id="tb-notif-btn" title="Notifications">
              ${icons.bell()}
              <span class="dot" id="tb-notif-dot" style="display:${state.unreadNotifications ? 'block' : 'none'}"></span>
            </button>
            <div class="user-chip" id="tb-user-chip">
              ${avatarHtml(u.full_name, u.avatar_url, 'avatar-sm')}
              <div class="user-chip-text">
                <div class="user-chip-name">${esc(u.full_name.split(' ')[0])}</div>
                <div class="user-chip-sub">Hi, traveller</div>
              </div>
            </div>
          </div>
        </header>

        <main class="page-body" id="page-mount"></main>
      </div>

      <nav class="bottom-nav" id="mobile-bottom-nav">
        <button class="bottom-nav-item" data-h="#/dashboard">${icons.home()}<span>Map</span></button>
        <button class="bottom-nav-item" data-h="#/explore">${icons.compass()}<span>Groups</span></button>
        <button class="bottom-nav-item" data-h="#/assistant">${icons.sparkles()}<span>AI</span></button>
        <button class="bottom-nav-item" data-h="#/cabs">${icons.car()}<span>Cabs</span></button>
        <button class="bottom-nav-item" data-h="#/messages">${icons.message()}<span>Chat</span></button>
      </nav>
    </div>
  `;

  shellMounted = true;
  const sidebar = document.getElementById('app-sidebar');
  const scrim = document.getElementById('sidebar-scrim');
  const toggleMenu = (open) => {
    sidebar.classList.toggle('open', open);
    scrim.classList.toggle('open', open);
  };
  document.getElementById('menu-toggle')?.addEventListener('click', () => toggleMenu(true));
  scrim?.addEventListener('click', () => toggleMenu(false));
  document.getElementById('tb-ai-btn')?.addEventListener('click', () => navigate('#/assistant'));
  document.getElementById('tb-notif-btn')?.addEventListener('click', () => navigate('#/notifications'));
  document.getElementById('tb-user-chip')?.addEventListener('click', () => navigate('#/profile'));
  document.getElementById('sidebar-logout')?.addEventListener('click', async () => {
    await api.post('/api/auth/logout');
    realtime.disconnect();
    state.user = null;
    shellMounted = false;
    navigate('#/login');
  });
  document.getElementById('global-search-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    state.searchQuery = document.getElementById('global-search-input').value.trim();
    navigate('#/explore');
  });
  document.querySelectorAll('#mobile-bottom-nav .bottom-nav-item').forEach((b) => {
    b.addEventListener('click', () => navigate(b.dataset.h));
  });
  updateNavChrome();
}

function updateNavChrome() {
  if (!shellMounted) return;
  const h = location.hash || '#/dashboard';
  const nav = document.getElementById('sidebar-nav');
  if (nav) {
    nav.innerHTML = NAV_ITEMS.map((item) => {
      const active = h === item.hash || (item.hash === '#/explore' && h.startsWith('#/groups/'));
      const badge = item.badgeKey ? state[item.badgeKey] : 0;
      return `
        <a href="${item.hash}" class="nav-item ${active ? 'active' : ''}">
          ${icons[item.icon]()}
          <span>${item.label}</span>
          ${badge > 0 ? `<span class="nav-badge ${item.badgeKey === 'unreadMessages' ? 'purple' : ''}">${badge}</span>` : ''}
        </a>
      `;
    }).join('');
    nav.querySelectorAll('a').forEach((a) => a.addEventListener('click', () => {
      document.getElementById('app-sidebar')?.classList.remove('open');
      document.getElementById('sidebar-scrim')?.classList.remove('open');
    }));
  }
  const dot = document.getElementById('tb-notif-dot');
  if (dot) dot.style.display = state.unreadNotifications > 0 ? 'block' : 'none';
  document.querySelectorAll('#mobile-bottom-nav .bottom-nav-item').forEach((b) => {
    b.classList.toggle('active', h === b.dataset.h);
  });
}

async function route() {
  const hash = location.hash || (state.user ? '#/dashboard' : '#/login');
  state.route = hash;

  if (!state.user) {
    shellMounted = false;
    cleanupActivePage();
    if (hash === '#/signup') renderAuth(appRoot, 'signup');
    else if (hash === '#/forgot') renderAuth(appRoot, 'forgot');
    else renderAuth(appRoot, 'login');
    return;
  }

  if (hash === '#/onboarding') {
    shellMounted = false;
    cleanupActivePage();
    renderOnboarding(appRoot);
    return;
  }

  if (!shellMounted) renderShell();
  updateNavChrome();
  cleanupActivePage();

  const mount = document.getElementById('page-mount');
  mount.className = 'page-body';
  currentRouteKey = hash;

  if (hash === '#/dashboard' || hash === '#/' || hash === '#/login' || hash === '#/signup') {
    mount.className = 'page-body full-bleed';
    await renderDashboard(mount);
  } else if (hash === '#/explore') {
    await renderExplore(mount);
  } else if (hash === '#/create') {
    renderCreateGroup(mount);
  } else if (hash.startsWith('#/groups/')) {
    const gid = hash.replace('#/groups/', '').split('?')[0];
    await renderGroupDetail(mount, gid);
  } else if (hash === '#/assistant') {
    renderAssistant(mount);
  } else if (hash === '#/cabs') {
    await renderCabs(mount);
  } else if (hash === '#/messages') {
    await renderMessages(mount);
  } else if (hash === '#/trips') {
    await renderTrips(mount);
  } else if (hash === '#/notifications') {
    await renderNotifications(mount);
  } else if (hash === '#/profile') {
    await renderProfile(mount, 'profile');
  } else if (hash === '#/settings') {
    await renderProfile(mount, 'settings');
  } else {
    mount.className = 'page-body full-bleed';
    await renderDashboard(mount);
  }
}

async function boot() {
  try {
    const cfg = await api.get('/api/config/public');
    state.config = cfg;
  } catch { /* defaults remain */ }

  try {
    const me = await api.get('/api/auth/me');
    if (me.user) {
      state.user = me.user;
      state.unreadNotifications = me.unread_notifications || 0;
      state.unreadMessages = me.unread_messages || 0;
      state.preferences = me.preferences || null;
      realtime.connect();
    }
  } catch { /* not logged in */ }

  realtime.onEvent((ev) => {
    if (ev.type === 'notification') {
      state.unreadNotifications += 1;
      updateNavChrome();
      if (ev.notification?.title) toast(ev.notification.title, 'info');
    }
  });

  subscribe(updateNavChrome);
  window.addEventListener('hashchange', route);
  await route();
}

boot();
