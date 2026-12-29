import { api } from '../api.js';
import { icons } from '../icons.js';
import { navigate, state } from '../state.js';
import { esc, formatAiText, toast } from '../utils.js';

const chatHistory = [
  {
    role: 'ai',
    mode_label: null,
    text: "Hi! I’m your **CrowdTrip AI Travel Companion**. Type or tap the microphone to match travel groups, compare estimated bulk flight fares, plan a budget itinerary, or find shared airport cabs.",
    spokenText: "Hi! I am your CrowdTrip AI Travel Companion. Ask me to match travel groups, compare estimated fares, plan a budget itinerary, or find shared airport cabs.",
    cards: [],
  },
];

let activeRecognition = null;
let voiceState = 'idle'; // 'idle' | 'listening' | 'thinking' | 'speaking'
let voiceModeOpen = false;
let isMuted = false;
let speechLang = 'en-IN';
let recognizedDraft = '';

export function destroyAssistant() {
  if (activeRecognition) {
    try { activeRecognition.abort(); } catch { /* ignore */ }
    activeRecognition = null;
  }
  if ('speechSynthesis' in window) {
    try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
  }
  voiceState = 'idle';
}

export function renderAssistant(container) {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  const sttSupported = Boolean(SpeechRecognition);
  const ttsSupported = 'speechSynthesis' in window;

  const prompts = [
    'Find a cheap flight from Bengaluru to Goa.',
    'Assign the best available driver after my flight lands.',
    'My flight is delayed by one hour. Update my pickup.',
    'Find a shared cab from Bengaluru airport to Electronic City.',
    'Show me budget trips under ₹5,000.',
  ];

  const modeBadge = state.config.gemini_configured
    ? `<span class="badge badge-success">${icons.sparkles()} Live Gemini AI Connected</span>`
    : `<span class="badge badge-purple">${icons.info()} Demo AI Mode (configure GEMINI_API_KEY for live Gemini)</span>`;

  container.innerHTML = `
    <div class="ai-hero">
      <div class="flex items-center justify-between wrap gap-3">
        <div>
          <div class="flex items-center gap-2 wrap">
            ${modeBadge}
            <span class="badge badge-blue">${icons.mic()} Voice: STT + TTS</span>
            <span class="badge badge-lime">MCP: 9 Tools Connected</span>
          </div>
          <h1 style="font-size:28px;font-weight:800;margin-top:10px">Your intelligent travel companion.</h1>
          <p class="text-secondary mt-1">Structured group matching, fare comparisons, cab splits, and itinerary planning — by text or voice.</p>
        </div>
        <button class="btn ${voiceModeOpen ? 'btn-lime' : 'btn-purple'}" id="toggle-voice-mode">
          ${icons.mic()} ${voiceModeOpen ? 'Return to Text Chat' : 'Voice Assistant'}
        </button>
      </div>
      <div class="flex wrap gap-2 mt-4">
        ${prompts.map((p) => `<button class="prompt-chip" data-prompt="${esc(p)}">${esc(p)}</button>`).join('')}
      </div>
    </div>

    <div class="card" style="padding:0;overflow:hidden;border-color:rgba(152,117,255,0.25)">
      <div class="chat-messages" id="ai-chat-stream" style="max-height:48vh;min-height:320px"></div>

      <div id="voice-panel-slot" style="display:${voiceModeOpen ? 'block' : 'none'}"></div>

      <form class="chat-composer" id="ai-form" style="display:${voiceModeOpen ? 'none' : 'flex'}">
        <button type="button" class="mic-inline-btn" id="inline-mic-btn" title="Speak with Voice Assistant" aria-label="Start Voice Input">
          ${icons.mic()}
        </button>
        <input class="input" id="ai-input" placeholder="Ask about groups, savings, itineraries, or shared airport cabs…" autocomplete="off" />
        <button type="submit" class="btn btn-purple" id="ai-send-btn">${icons.send()} Ask AI</button>
      </form>
    </div>
  `;

  const stream = container.querySelector('#ai-chat-stream');
  const voiceSlot = container.querySelector('#voice-panel-slot');
  const textForm = container.querySelector('#ai-form');
  const toggleBtn = container.querySelector('#toggle-voice-mode');

  const stopSpeaking = () => {
    if (ttsSupported) {
      try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
    }
    if (voiceState === 'speaking') {
      voiceState = 'idle';
      renderVoicePanel();
    }
  };

  const speakText = (rawText) => {
    if (!ttsSupported || isMuted || !rawText) return;
    stopSpeaking();
    try {
      const utter = new SpeechSynthesisUtterance(rawText);
      utter.lang = speechLang;
      utter.rate = 1.02;
      utter.pitch = 1.0;
      utter.onstart = () => {
        voiceState = 'speaking';
        renderVoicePanel();
      };
      utter.onend = () => {
        if (voiceState === 'speaking') voiceState = 'idle';
        renderVoicePanel();
      };
      utter.onerror = () => {
        if (voiceState === 'speaking') voiceState = 'idle';
        renderVoicePanel();
      };
      window.speechSynthesis.speak(utter);
    } catch {
      toast('Text-to-speech playback could not start in this browser.', 'error');
    }
  };

  const renderVoicePanel = () => {
    if (!voiceModeOpen) {
      voiceSlot.style.display = 'none';
      textForm.style.display = 'flex';
      toggleBtn.className = 'btn btn-purple';
      toggleBtn.innerHTML = `${icons.mic()} Voice Assistant`;
      return;
    }

    voiceSlot.style.display = 'block';
    textForm.style.display = 'none';
    toggleBtn.className = 'btn btn-lime';
    toggleBtn.innerHTML = `${icons.arrowLeft()} Return to Text Chat`;

    const statusBadge = {
      idle: `<span class="badge badge-muted">Tap microphone to speak</span>`,
      listening: `<span class="badge badge-lime">Listening… speak your travel question</span>`,
      thinking: `<span class="badge badge-purple">${icons.sparkles()} AI Thinking…</span>`,
      speaking: `<span class="badge badge-blue">${icons.volume()} AI Speaking…</span>`,
    }[voiceState];

    const bars = Array.from({ length: 18 }, () => '<span class="voice-bar"></span>').join('');

    voiceSlot.innerHTML = `
      <div class="voice-panel">
        <div class="flex items-center justify-between wrap gap-2">
          <div class="flex items-center gap-2 wrap">
            ${statusBadge}
            ${!sttSupported ? `<span class="badge badge-warn">Speech recognition unavailable — use text input below</span>` : ''}
          </div>
          <div class="flex items-center gap-2 wrap">
            <select class="select" id="voice-lang-sel" style="width:auto;padding:5px 10px;font-size:12px" aria-label="Speech language">
              <option value="en-IN" ${speechLang === 'en-IN' ? 'selected' : ''}>English (India)</option>
              <option value="en-US" ${speechLang === 'en-US' ? 'selected' : ''}>English (US)</option>
              <option value="en-GB" ${speechLang === 'en-GB' ? 'selected' : ''}>English (UK)</option>
              <option value="hi-IN" ${speechLang === 'hi-IN' ? 'selected' : ''}>Hindi (India)</option>
            </select>
            <button type="button" class="btn btn-ghost btn-sm" id="voice-mute-btn" title="${isMuted ? 'Unmute voice' : 'Mute voice'}">
              ${isMuted ? icons.volumeOff() : icons.volume()} ${isMuted ? 'Muted' : 'Audio On'}
            </button>
            ${voiceState === 'speaking' ? `
              <button type="button" class="btn btn-danger btn-sm" id="voice-stop-tts">
                ${icons.stopSquare()} Stop Speaking
              </button>
            ` : ''}
            <button type="button" class="btn btn-ghost btn-sm" id="voice-back-text">Text Chat</button>
          </div>
        </div>

        <div class="voice-stage">
          <button type="button" class="voice-mic-btn ${voiceState}" id="voice-mic-main" aria-label="Toggle microphone" ${!sttSupported ? 'disabled' : ''}>
            ${voiceState === 'listening' ? icons.stopSquare() : icons.mic()}
          </button>

          <div class="voice-wave ${voiceState}" aria-hidden="true">${bars}</div>

          <div class="text-xs text-secondary" style="max-width:210px">
            Uses browser Speech-to-Text + Text-to-Speech. Mic listens only while active.
          </div>
        </div>

        <form class="voice-transcript-box" id="voice-confirm-form">
          <input id="voice-draft-input" value="${esc(recognizedDraft)}" placeholder="${sttSupported ? 'Recognised speech appears here — review or edit before sending…' : 'Type your travel question here…'}" />
          ${recognizedDraft ? `<button type="button" class="btn btn-ghost btn-sm" id="voice-clear-draft">Clear</button>` : ''}
          <button type="submit" class="btn btn-lime btn-sm" id="voice-send-draft">${icons.send()} Send</button>
        </form>
      </div>
    `;

    voiceSlot.querySelector('#voice-lang-sel')?.addEventListener('change', (e) => {
      speechLang = e.target.value;
    });
    voiceSlot.querySelector('#voice-mute-btn')?.addEventListener('click', () => {
      isMuted = !isMuted;
      if (isMuted) stopSpeaking();
      else renderVoicePanel();
    });
    voiceSlot.querySelector('#voice-stop-tts')?.addEventListener('click', stopSpeaking);
    voiceSlot.querySelector('#voice-back-text')?.addEventListener('click', () => {
      stopListening();
      voiceModeOpen = false;
      renderVoicePanel();
    });
    voiceSlot.querySelector('#voice-mic-main')?.addEventListener('click', () => {
      if (voiceState === 'listening') stopListening();
      else startListening();
    });
    voiceSlot.querySelector('#voice-draft-input')?.addEventListener('input', (e) => {
      recognizedDraft = e.target.value;
    });
    voiceSlot.querySelector('#voice-clear-draft')?.addEventListener('click', () => {
      recognizedDraft = '';
      renderVoicePanel();
    });
    voiceSlot.querySelector('#voice-confirm-form')?.addEventListener('submit', (e) => {
      e.preventDefault();
      const txt = voiceSlot.querySelector('#voice-draft-input').value.trim();
      if (!txt) return;
      recognizedDraft = '';
      sendPrompt(txt, true);
    });
  };

  const stopListening = () => {
    if (activeRecognition) {
      try { activeRecognition.stop(); } catch { /* ignore */ }
      activeRecognition = null;
    }
    if (voiceState === 'listening') {
      voiceState = 'idle';
      renderVoicePanel();
    }
  };

  const startListening = () => {
    if (!sttSupported) {
      toast('Speech recognition is not supported in this browser. Falling back to text input.', 'info');
      return;
    }
    stopSpeaking();
    if (activeRecognition) {
      try { activeRecognition.abort(); } catch { /* ignore */ }
    }

    try {
      const rec = new SpeechRecognition();
      rec.lang = speechLang;
      rec.continuous = false; // Never keep mic open continuously without user action
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      activeRecognition = rec;

      rec.onstart = () => {
        voiceState = 'listening';
        renderVoicePanel();
      };

      rec.onresult = (event) => {
        let transcript = '';
        let isFinal = false;
        for (let i = event.resultIndex; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
          if (event.results[i].isFinal) isFinal = true;
        }
        recognizedDraft = transcript.trim();
        const inp = voiceSlot.querySelector('#voice-draft-input');
        if (inp) inp.value = recognizedDraft;
        if (isFinal && recognizedDraft) {
          toast('Speech recognised — click Send or edit below.', 'success');
        }
      };

      rec.onerror = (event) => {
        const errCode = event.error || 'unknown';
        if (errCode === 'not-allowed' || errCode === 'service-not-allowed') {
          toast('Microphone permission denied. Enable mic access in your browser or use text chat.', 'error');
        } else if (errCode === 'no-speech') {
          toast('No speech detected. Tap the microphone and try again.', 'info');
        } else if (errCode === 'audio-capture') {
          toast('No microphone found on this device. Use text chat instead.', 'error');
        } else if (errCode !== 'aborted') {
          toast(`Voice input error (${errCode}). You can type your question below.`, 'error');
        }
        voiceState = 'idle';
        activeRecognition = null;
        renderVoicePanel();
      };

      rec.onend = () => {
        if (voiceState === 'listening') voiceState = 'idle';
        activeRecognition = null;
        renderVoicePanel();
      };

      rec.start();
    } catch {
      voiceState = 'idle';
      toast('Unable to start microphone. Please use text chat.', 'error');
      renderVoicePanel();
    }
  };

  const inrSafe = (n) => '₹' + Math.round(Number(n || 0)).toLocaleString('en-IN');

  const renderMessages = () => {
    stream.innerHTML = chatHistory.map((m, idx) => {
      if (m.role === 'user') {
        return `
          <div class="msg-bubble-wrap mine">
            <div>
              <div class="msg-bubble" style="background:linear-gradient(135deg,#9875FF,#6D4AFF)">${esc(m.text)}</div>
              <div class="msg-meta">${m.viaVoice ? 'You (Voice)' : 'You'}</div>
            </div>
          </div>
        `;
      }
      const spoken = m.spokenText || m.text;
      return `
        <div class="msg-bubble-wrap" style="max-width:88%">
          <span class="avatar avatar-sm" style="background:linear-gradient(135deg,#9875FF,#3478F6)">AI</span>
          <div style="flex:1">
            <div class="msg-bubble" style="background:linear-gradient(145deg,rgba(152,117,255,0.12),#171E2B);border-color:rgba(152,117,255,0.26)">
              <div class="flex items-center justify-between gap-2 mb-2 wrap">
                ${m.mode_label ? `<span class="badge badge-purple">${esc(m.mode_label)}</span>` : '<span></span>'}
                ${ttsSupported ? `
                  <div class="flex gap-1">
                    <button type="button" class="btn btn-ghost btn-sm" style="padding:3px 9px;font-size:11px" data-speak-idx="${idx}" title="Read aloud">
                      ${icons.volume()} Listen
                    </button>
                    <button type="button" class="btn btn-ghost btn-sm" style="padding:3px 9px;font-size:11px" data-stop-idx="${idx}" title="Stop audio">
                      ${icons.stopSquare()} Stop
                    </button>
                  </div>
                ` : ''}
              </div>
              <div>${formatAiText(m.text)}</div>
              ${m.tool_calls?.length ? `
                <div class="flex wrap gap-1 mt-2">
                  ${m.tool_calls.map((t) => `<span class="badge badge-muted" style="font-size:10.5px">MCP: ${esc(t)}</span>`).join('')}
                </div>
              ` : ''}
              ${m.pending_action?.type === 'confirm_driver_assignment' ? `
                <div class="card mt-3" style="background:#0B101D;border-color:rgba(215,255,69,0.38);padding:13px">
                  <div class="flex items-center justify-between wrap gap-2">
                    <span class="badge badge-lime">Automatic Driver Assignment (Demo)</span>
                    <span class="text-xs text-secondary">${m.pending_action.confirmed ? '✓ Confirmed' : 'Awaiting Confirmation'}</span>
                  </div>
                  <div class="fw-bold mt-2">${esc(m.pending_action.flight_label)}</div>
                  <div class="text-xs text-secondary mt-1">
                    Driver: <strong>${esc(m.pending_action.driver_name)}</strong> (${esc(m.pending_action.vehicle_model)}) • Pickup: <strong>${esc(m.pending_action.pickup_time)}</strong> • Est. ${inrSafe(m.pending_action.estimated_fare)}
                  </div>
                  <div class="flex gap-2 mt-3 wrap">
                    ${m.pending_action.confirmed
                      ? `<button type="button" class="btn btn-ghost btn-sm" data-route="#/trips">View Flight → Cab Itinerary</button>`
                      : `<button type="button" class="btn btn-lime btn-sm" data-confirm-idx="${idx}">Confirm Driver Assignment</button>`}
                  </div>
                </div>
              ` : ''}
              ${m.navigate_to ? `
                <button type="button" class="btn btn-lime btn-sm mt-3" data-route="${esc(m.navigate_to)}">
                  Open ${esc(m.navigate_to.replace('#/', '').toUpperCase())} ${icons.arrowRight()}
                </button>
              ` : ''}
            </div>
            ${m.cards?.length ? `
              <div class="groups-grid mt-2" style="grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px">
                ${m.cards.map((c) => `
                  <div class="card card-interactive" style="padding:13px;background:#0F1524" data-route="${esc(c.action_route || '#/explore')}">
                    <span class="badge ${c.type === 'cab' ? 'badge-blue' : c.type === 'itinerary' ? 'badge-purple' : 'badge-lime'}">${esc(c.badge)}</span>
                    <div class="fw-bold mt-2" style="font-size:14.5px">${esc(c.title)}</div>
                    <div class="text-xs text-secondary mt-1">${esc(c.subtitle || '')}</div>
                    ${c.metric ? `<div class="text-lime fw-bold mt-2" style="font-size:15px">${esc(c.metric)}</div>` : ''}
                    ${c.days ? `<ul class="text-xs text-secondary mt-2" style="padding-left:14px;display:flex;flex-direction:column;gap:4px">${c.days.map((d) => `<li><strong>${esc(d.day)}:</strong> ${esc(d.plan)}</li>`).join('')}</ul>` : ''}
                    <div class="text-xs text-muted mt-2">${esc(c.meta || '')}</div>
                  </div>
                `).join('')}
              </div>
            ` : ''}
          </div>
        </div>
      `;
    }).join('');
    stream.querySelectorAll('[data-route]').forEach((el) => el.addEventListener('click', () => navigate(el.dataset.route)));
    stream.querySelectorAll('[data-speak-idx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const msg = chatHistory[Number(btn.dataset.speakIdx)];
        if (msg) speakText(msg.spokenText || msg.text);
      });
    });
    stream.querySelectorAll('[data-stop-idx]').forEach((btn) => {
      btn.addEventListener('click', stopSpeaking);
    });
    stream.querySelectorAll('[data-confirm-idx]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const msg = chatHistory[Number(btn.dataset.confirmIdx)];
        if (!msg || !msg.pending_action) return;
        btn.disabled = true;
        try {
          const pa = msg.pending_action;
          const res = await api.post('/api/itineraries/confirm', {
            driver_id: pa.driver_id,
            flight_id: pa.flight_id,
            destination_area: pa.destination_area,
            passengers: pa.passengers,
            luggage: pa.luggage,
            pickup_time: pa.pickup_time,
            distance_km: pa.distance_km,
            confirmed: true,
          });
          pa.confirmed = true;
          toast(res.message || 'Driver assigned and itinerary saved!', 'success');
          renderMessages();
        } catch (err) {
          toast(err.message, 'error');
          btn.disabled = false;
        }
      });
    });
    stream.scrollTop = stream.scrollHeight;
  };

  renderMessages();
  renderVoicePanel();

  const sendPrompt = async (txt, viaVoice = false) => {
    const clean = txt.trim();
    if (!clean) return;
    chatHistory.push({ role: 'user', text: clean, viaVoice });
    renderMessages();
    const btn = container.querySelector('#ai-send-btn');
    if (btn) btn.disabled = true;
    if (voiceModeOpen) {
      voiceState = 'thinking';
      renderVoicePanel();
    }
    try {
      const res = await api.post('/api/ai/assistant', { prompt: clean });
      chatHistory.push({
        role: 'ai',
        mode_label: res.mode_label,
        text: res.reply,
        spokenText: res.spoken_text || res.reply,
        navigate_to: res.navigate_to || null,
        tool_calls: res.tool_calls || [],
        pending_action: res.pending_action || null,
        cards: res.cards,
      });
      if (voiceState === 'thinking') voiceState = 'idle';
      renderMessages();
      if (voiceModeOpen && !isMuted) {
        speakText(res.spoken_text || res.reply);
      } else {
        renderVoicePanel();
      }
      if (res.navigate_to) {
        setTimeout(() => {
          if (location.hash === '#/assistant') navigate(res.navigate_to);
        }, viaVoice ? 1600 : 700);
      }
    } catch (err) {
      if (voiceState === 'thinking') voiceState = 'idle';
      renderVoicePanel();
      toast(err.message, 'error');
    } finally {
      if (btn) btn.disabled = false;
    }
  };

  toggleBtn?.addEventListener('click', () => {
    voiceModeOpen = !voiceModeOpen;
    if (!voiceModeOpen) {
      stopListening();
      stopSpeaking();
    }
    renderVoicePanel();
  });

  container.querySelector('#inline-mic-btn')?.addEventListener('click', () => {
    voiceModeOpen = true;
    renderVoicePanel();
    if (sttSupported) startListening();
  });

  container.querySelectorAll('.prompt-chip').forEach((chip) => {
    chip.addEventListener('click', () => sendPrompt(chip.dataset.prompt, false));
  });

  textForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    const inp = container.querySelector('#ai-input');
    const txt = inp.value;
    inp.value = '';
    sendPrompt(txt, false);
  });
}
