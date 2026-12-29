// Safe escaping, formatting, avatar helpers, markdown-lite, toasts & modals

export function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function inr(amount) {
  const n = Number(amount || 0);
  return '₹' + Math.round(n).toLocaleString('en-IN');
}

export function fmtDate(iso) {
  if (!iso) return 'TBD';
  const d = new Date(iso.length === 10 ? iso + 'T00:00:00' : iso);
  if (Number.isNaN(d.getTime())) return esc(iso);
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function fmtTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
}

export function fmtRelative(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (Number.isNaN(diff)) return '';
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

export function initials(name) {
  return String(name || 'CT')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('');
}

const AVATAR_GRADIENTS = [
  'linear-gradient(135deg,#3478F6,#1E40AF)',
  'linear-gradient(135deg,#9875FF,#5B21B6)',
  'linear-gradient(135deg,#0EA5E9,#2563EB)',
  'linear-gradient(135deg,#10B981,#047857)',
  'linear-gradient(135deg,#6366F1,#9875FF)',
  'linear-gradient(135deg,#EC4899,#8B5CF6)',
];

export function avatarColor(seed) {
  const s = String(seed || 'x');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return AVATAR_GRADIENTS[h % AVATAR_GRADIENTS.length];
}

export function avatarHtml(name, avatarUrl = '', sizeClass = '') {
  if (avatarUrl && (avatarUrl.startsWith('data:image/') || avatarUrl.startsWith('https://'))) {
    return `<img class="avatar ${sizeClass}" src="${esc(avatarUrl)}" alt="${esc(name)}" />`;
  }
  return `<span class="avatar ${sizeClass}" style="background:${avatarColor(name)}">${esc(initials(name))}</span>`;
}

export function statusBadge(status) {
  const map = {
    forming: ['badge-blue', 'Forming'],
    target_reached: ['badge-lime', 'Target Reached'],
    quote_requested: ['badge-purple', 'Quote Requested'],
    quoted: ['badge-purple', 'Quote Ready (Demo)'],
    confirming: ['badge-warn', 'Confirming'],
    booked: ['badge-success', 'Booked (Demo)'],
    completed: ['badge-muted', 'Completed'],
    open: ['badge-lime', 'Open'],
    confirmed_demo: ['badge-success', 'Confirmed (Demo)'],
    pending_confirmation: ['badge-warn', 'Pending Review'],
  };
  const [cls, label] = map[status] || ['badge-muted', status || 'Active'];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

// Safe markdown-lite formatter for AI replies (**bold**, _italic_, line breaks, bullets)
export function formatAiText(text) {
  let s = esc(text || '');
  s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/_(.+?)_/g, '<em class="text-secondary">$1</em>');
  s = s.replace(/`([^`]+)`/g, '<code style="background:rgba(255,255,255,0.08);padding:1px 5px;border-radius:4px;font-size:12px;">$1</code>');
  s = s.replace(/\n/g, '<br/>');
  return s;
}

export function toast(message, type = 'info') {
  const root = document.getElementById('toast-root');
  if (!root) return;
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const dotColor = type === 'success' ? '#34D399' : type === 'error' ? '#F87171' : '#D7FF45';
  el.innerHTML = `<span style="width:8px;height:8px;border-radius:50%;background:${dotColor};flex-shrink:0"></span><span>${esc(message)}</span>`;
  root.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.25s';
    setTimeout(() => el.remove(), 260);
  }, 3400);
}

export function openModal(title, bodyHtml, onMount = null) {
  const root = document.getElementById('modal-root');
  if (!root) return;
  root.innerHTML = `
    <div class="modal-backdrop" id="active-modal-bg">
      <div class="modal-card" role="dialog" aria-modal="true">
        <div class="flex items-center justify-between mb-3">
          <h3 style="font-size:18px;font-weight:800">${esc(title)}</h3>
          <button class="icon-btn" id="modal-close-btn" aria-label="Close">✕</button>
        </div>
        <div id="modal-body">${bodyHtml}</div>
      </div>
    </div>
  `;
  const close = () => { root.innerHTML = ''; };
  root.querySelector('#modal-close-btn')?.addEventListener('click', close);
  root.querySelector('#active-modal-bg')?.addEventListener('click', (e) => {
    if (e.target.id === 'active-modal-bg') close();
  });
  if (onMount) onMount(root.querySelector('#modal-body'), close);
  return close;
}

export function closeModal() {
  const root = document.getElementById('modal-root');
  if (root) root.innerHTML = '';
}
