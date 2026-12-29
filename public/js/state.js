// Minimal reactive store for CrowdTrip AI

export const state = {
  user: null,
  config: {
    ai_mode_label: 'Demo AI Mode',
    gemini_configured: false,
    cities: [],
    bengaluru_areas: [],
    mapbox_token: '',
    maptiler_key: '',
  },
  preferences: null,
  unreadNotifications: 0,
  unreadMessages: 0,
  route: '#/dashboard',
  dashboardCache: null,
  searchQuery: '',
};

const listeners = new Set();

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function notifyState() {
  listeners.forEach((fn) => fn(state));
}

export function navigate(hash) {
  if (location.hash === hash) {
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  } else {
    location.hash = hash;
  }
}
