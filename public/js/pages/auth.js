import { api, realtime } from '../api.js';
import { icons } from '../icons.js';
import { CrowdTripRealMap } from '../map_real.js';
import { state, navigate, notifyState } from '../state.js';
import { esc, toast } from '../utils.js';

let authMap = null;

export function destroyAuth() {
  if (authMap) {
    authMap.destroy();
    authMap = null;
  }
}

export function renderAuth(container, initialMode = 'login') {
  destroyAuth();
  let mode = initialMode; // 'login' | 'signup' | 'forgot'
  let uploadedAvatar = '';

  const render = () => {
    destroyAuth();
    container.innerHTML = `
      <div class="auth-screen">
        <div class="auth-visual">
          <div class="auth-visual-map" id="auth-map-bg"></div>
          <div class="auth-visual-overlay flex items-center gap-3">
            <div class="brand-logo">${icons.logo()}</div>
            <div>
              <div class="brand-name" style="font-size:20px">CrowdTrip <span>AI</span></div>
              <div class="brand-sub">Travel Together. Save Together.</div>
            </div>
          </div>
          <div class="auth-visual-overlay" style="max-width:520px;margin-top:auto">
            <span class="badge badge-lime mb-3">${icons.sparkles()} AI Group Travel Platform</span>
            <h1 class="auth-hero-title">Form cohorts. Unlock <span>group fares</span>. Share airport rides.</h1>
            <p class="text-secondary mt-3" style="font-size:15px;line-height:1.55">
              Connect with verified travellers flying to the same destination on similar dates—powered by hybrid AI matching, real-time group coordination, and smart cab sharing.
            </p>
            <div class="flex gap-3 wrap mt-4">
              <div class="glass" style="padding:10px 14px;border-radius:14px">
                <div class="fw-bold text-lime" style="font-size:16px">16 / 20</div>
                <div class="text-xs text-secondary">BLR → GOI demo cohort</div>
              </div>
              <div class="glass" style="padding:10px 14px;border-radius:14px">
                <div class="fw-bold text-blue" style="font-size:16px">~₹700</div>
                <div class="text-xs text-secondary">Est. savings / traveller</div>
              </div>
              <div class="glass" style="padding:10px 14px;border-radius:14px">
                <div class="fw-bold text-purple" style="font-size:16px">4 → 1 SUV</div>
                <div class="text-xs text-secondary">Smart airport cab split</div>
              </div>
            </div>
          </div>
        </div>

        <div class="auth-panel">
          <div class="fade-in">
            <h2 style="font-size:26px;font-weight:800">
              ${mode === 'login' ? 'Welcome back' : mode === 'signup' ? 'Create your account' : 'Reset password'}
            </h2>
            <p class="text-secondary mt-2" style="font-size:13.5px">
              ${mode === 'login' ? 'Sign in to access your travel cohorts, group chats, and AI companion.'
                : mode === 'signup' ? 'Join CrowdTrip AI to match with travellers and share journeys.'
                : 'Enter your email address and we’ll walk you through reset instructions.'}
            </p>

            ${mode !== 'forgot' ? `
              <div class="auth-tabs">
                <button class="auth-tab ${mode === 'login' ? 'active' : ''}" id="tab-login">Log In</button>
                <button class="auth-tab ${mode === 'signup' ? 'active' : ''}" id="tab-signup">Sign Up</button>
              </div>
            ` : `<div style="height:18px"></div>`}

            <form id="auth-form" class="flex-col gap-3">
              ${mode === 'signup' ? `
                <div class="field">
                  <label>Full Name</label>
                  <input class="input" name="full_name" required placeholder="e.g. Arjun Mehta" />
                </div>
              ` : ''}

              <div class="field">
                <label>Email Address</label>
                <input class="input" type="email" name="email" required placeholder="you@example.com" id="auth-email" />
              </div>

              ${mode !== 'forgot' ? `
                <div class="field">
                  <label>Password ${mode === 'signup' ? '<span class="text-muted">(8+ chars, letter & number)</span>' : ''}</label>
                  <input class="input" type="password" name="password" required placeholder="••••••••" id="auth-password" />
                </div>
              ` : ''}

              ${mode === 'signup' ? `
                <div class="form-grid">
                  <div class="field">
                    <label>Phone Number</label>
                    <input class="input" name="phone" placeholder="+91 98450 00000" />
                  </div>
                  <div class="field">
                    <label>Home City</label>
                    <select class="select" name="home_city">
                      ${(state.config.cities.length ? state.config.cities : [{ city: 'Bengaluru' }, { city: 'Mumbai' }, { city: 'Delhi' }, { city: 'Hyderabad' }, { city: 'Chennai' }])
                        .map((c) => `<option value="${esc(c.city)}">${esc(c.city)}</option>`).join('')}
                    </select>
                  </div>
                </div>
                <div class="field">
                  <label>Profile Photo (optional)</label>
                  <input class="input" type="file" accept="image/*" id="avatar-file-input" style="padding:8px" />
                </div>
              ` : ''}

              <div id="auth-error" class="text-sm" style="color:var(--danger);display:none"></div>

              <button type="submit" class="btn btn-lime btn-block mt-2" id="auth-submit-btn">
                ${mode === 'login' ? 'Sign In to CrowdTrip AI' : mode === 'signup' ? 'Create Account' : 'Send Reset Instructions'}
              </button>
            </form>

            ${mode === 'login' ? `
              <div class="flex items-center justify-between mt-3">
                <button class="text-sm text-secondary" id="goto-forgot" style="background:none;border:none;cursor:pointer;padding:0">Forgot password?</button>
                <button class="btn btn-ghost btn-sm" id="demo-login-btn" type="button">
                  ${icons.sparkles()} Try Hackathon Demo Account
                </button>
              </div>
              <div class="disclaimer-note mt-4">
                ${icons.info()}
                <span>Demo login: <strong>arjun@crowdtrip.demo</strong> / <strong>CrowdTrip2027</strong>. Sample fares shown inside are illustrative estimates.</span>
              </div>
            ` : mode === 'forgot' ? `
              <button class="btn btn-ghost btn-sm mt-3" id="back-to-login" type="button">${icons.arrowLeft()} Back to Login</button>
            ` : ''}
          </div>
        </div>
      </div>
    `;

    // Real ambient 3D Bengaluru map behind welcome visual
    const mapBg = container.querySelector('#auth-map-bg');
    if (mapBg) {
      authMap = new CrowdTripRealMap(mapBg, { mode: 'ambient', interactive: false });
    }

    container.querySelector('#tab-login')?.addEventListener('click', () => { mode = 'login'; render(); });
    container.querySelector('#tab-signup')?.addEventListener('click', () => { mode = 'signup'; render(); });
    container.querySelector('#goto-forgot')?.addEventListener('click', () => { mode = 'forgot'; render(); });
    container.querySelector('#back-to-login')?.addEventListener('click', () => { mode = 'login'; render(); });

    container.querySelector('#avatar-file-input')?.addEventListener('change', (e) => {
      const file = e.target.files?.[0];
      if (!file || file.size > 140 * 1024) {
        if (file) toast('Please pick an image smaller than 140 KB.', 'error');
        return;
      }
      const reader = new FileReader();
      reader.onload = () => { uploadedAvatar = String(reader.result || ''); };
      reader.readAsDataURL(file);
    });

    container.querySelector('#demo-login-btn')?.addEventListener('click', async () => {
      const emailEl = container.querySelector('#auth-email');
      const pwEl = container.querySelector('#auth-password');
      emailEl.value = 'arjun@crowdtrip.demo';
      pwEl.value = 'CrowdTrip2027';
      await submitAuth(container.querySelector('#auth-form'));
    });

    const submitAuth = async (form) => {
      const errEl = container.querySelector('#auth-error');
      const btn = container.querySelector('#auth-submit-btn');
      errEl.style.display = 'none';
      btn.disabled = true;
      const fd = new FormData(form);
      try {
        if (mode === 'login') {
          const res = await api.post('/api/auth/login', {
            email: fd.get('email'),
            password: fd.get('password'),
          });
          state.user = res.user;
          realtime.connect();
          destroyAuth();
          toast(`Welcome back, ${res.user.full_name.split(' ')[0]}!`, 'success');
          navigate(res.user.onboarding_completed ? '#/dashboard' : '#/onboarding');
          notifyState();
        } else if (mode === 'signup') {
          const res = await api.post('/api/auth/register', {
            full_name: fd.get('full_name'),
            email: fd.get('email'),
            password: fd.get('password'),
            phone: fd.get('phone'),
            home_city: fd.get('home_city'),
            avatar_url: uploadedAvatar,
          });
          state.user = res.user;
          realtime.connect();
          destroyAuth();
          toast('Account created! Let’s personalise your matches.', 'success');
          navigate('#/onboarding');
          notifyState();
        } else {
          const res = await api.post('/api/auth/forgot-password', { email: fd.get('email') });
          toast(res.message, 'info');
        }
      } catch (err) {
        errEl.textContent = err.message;
        errEl.style.display = 'block';
      } finally {
        btn.disabled = false;
      }
    };

    container.querySelector('#auth-form')?.addEventListener('submit', (e) => {
      e.preventDefault();
      submitAuth(e.target);
    });
  };

  render();
}

export function renderOnboarding(container) {
  const interestsPool = ['beaches', 'cafes', 'budget', 'heritage', 'adventure', 'food', 'photography', 'wellness', 'nightlife', 'culture', 'mountains', 'tech'];
  const selected = new Set(['beaches', 'budget', 'cafes']);

  container.innerHTML = `
    <div style="min-height:100vh;display:grid;place-items:center;padding:24px;background:radial-gradient(circle at 30% 20%, rgba(52,120,246,0.16), transparent 50%), var(--bg)">
      <div class="card fade-in" style="max-width:580px;width:100%;padding:32px;border-radius:24px">
        <span class="badge badge-purple mb-3">${icons.sparkles()} Quick Onboarding</span>
        <h1 style="font-size:26px;font-weight:800">Personalise your AI traveller matches</h1>
        <p class="text-secondary mt-2">Choose your travel style so our hybrid matching engine ranks the best groups and cab splits for you.</p>

        <form id="onboard-form" class="flex-col gap-4 mt-4">
          <div class="form-grid">
            <div class="field">
              <label>Home Departure City</label>
              <select class="select" name="home_city">
                ${(state.config.cities.length ? state.config.cities : [{ city: 'Bengaluru' }]).map((c) => `<option value="${esc(c.city)}" ${state.user?.home_city === c.city ? 'selected' : ''}>${esc(c.city)}</option>`).join('')}
              </select>
            </div>
            <div class="field">
              <label>Preferred Travel Style</label>
              <select class="select" name="travel_style">
                <option value="budget">Budget Saver</option>
                <option value="balanced" selected>Balanced</option>
                <option value="comfort">Comfort</option>
                <option value="adventure">Adventure</option>
                <option value="business">Business</option>
              </select>
            </div>
          </div>

          <div class="form-grid">
            <div class="field">
              <label>Min Budget / Flight (₹)</label>
              <input class="input" type="number" name="preferred_budget_min" value="3000" min="1500" />
            </div>
            <div class="field">
              <label>Max Budget / Flight (₹)</label>
              <input class="input" type="number" name="preferred_budget_max" value="9500" min="2000" />
            </div>
          </div>

          <div class="field">
            <label>Travel Interests (pick a few)</label>
            <div class="flex wrap gap-2" id="interest-chips">
              ${interestsPool.map((t) => `<button type="button" class="tag-chip ${selected.has(t) ? 'selected' : ''}" data-tag="${t}">${esc(t)}</button>`).join('')}
            </div>
          </div>

          <div class="flex gap-2 justify-between mt-2">
            <button type="button" class="btn btn-ghost" id="skip-onboard">Skip for now</button>
            <button type="submit" class="btn btn-lime">Launch Dashboard ${icons.arrowRight()}</button>
          </div>
        </form>
      </div>
    </div>
  `;

  container.querySelectorAll('.tag-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      const t = chip.dataset.tag;
      if (selected.has(t)) selected.delete(t);
      else selected.add(t);
      chip.classList.toggle('selected');
    });
  });

  container.querySelector('#skip-onboard')?.addEventListener('click', () => navigate('#/dashboard'));
  container.querySelector('#onboard-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const res = await api.post('/api/auth/onboarding', {
        home_city: fd.get('home_city'),
        travel_style: fd.get('travel_style'),
        preferred_budget_min: Number(fd.get('preferred_budget_min')),
        preferred_budget_max: Number(fd.get('preferred_budget_max')),
        travel_interests: [...selected],
      });
      state.user = res.user;
      toast('Preferences saved! Welcome aboard.', 'success');
      navigate('#/dashboard');
      notifyState();
    } catch (err) {
      toast(err.message, 'error');
    }
  });
}
