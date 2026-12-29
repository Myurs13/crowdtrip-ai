// CrowdTrip AI REST + WebSocket API client

async function req(method, url, body = null) {
  const opts = {
    method,
    credentials: 'same-origin',
    headers: {},
  };
  if (body !== null) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  let data = {};
  try {
    data = await res.json();
  } catch {
    data = {};
  }
  if (!res.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  get: (url) => req('GET', url),
  post: (url, body = {}) => req('POST', url, body),
  patch: (url, body = {}) => req('PATCH', url, body),
  del: (url) => req('DELETE', url),
};

class RealtimeClient {
  constructor() {
    this.ws = null;
    this.handlers = new Set();
    this.subscribed = new Set();
    this.retryTimer = null;
    this.active = false;
  }

  connect() {
    if (this.active && this.ws && this.ws.readyState <= 1) return;
    this.active = true;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    try {
      this.ws = new WebSocket(`${proto}//${location.host}/ws`);
    } catch {
      return;
    }
    this.ws.onopen = () => {
      for (const cid of this.subscribed) {
        this.ws.send(JSON.stringify({ action: 'subscribe', conversation_id: cid }));
      }
    };
    this.ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data);
        this.handlers.forEach((fn) => fn(data));
      } catch {
        /* ignore malformed event */
      }
    };
    this.ws.onclose = () => {
      if (!this.active) return;
      clearTimeout(this.retryTimer);
      this.retryTimer = setTimeout(() => this.connect(), 3500);
    };
  }

  disconnect() {
    this.active = false;
    clearTimeout(this.retryTimer);
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  subscribe(conversationId) {
    this.subscribed.add(conversationId);
    if (this.ws && this.ws.readyState === 1) {
      this.ws.send(JSON.stringify({ action: 'subscribe', conversation_id: conversationId }));
    }
  }

  onEvent(fn) {
    this.handlers.add(fn);
    return () => this.handlers.delete(fn);
  }
}

export const realtime = new RealtimeClient();
