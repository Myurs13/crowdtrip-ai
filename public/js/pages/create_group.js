import { api } from '../api.js';
import { icons } from '../icons.js';
import { navigate, state } from '../state.js';
import { esc, inr, toast } from '../utils.js';

export function renderCreateGroup(container) {
  const cities = state.config.cities || [];
  const tagsPool = ['beaches', 'cafes', 'budget', 'heritage', 'adventure', 'food', 'photography', 'wellness', 'nightlife', 'culture', 'business'];
  const selectedTags = new Set(['budget']);

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Create a Travel Group</h1>
        <p>Start a cohort, become the organiser, unlock group chat, and appear live on the CrowdTrip 3D map.</p>
      </div>
    </div>

    <div class="group-detail-grid">
      <form class="card flex-col gap-4" id="create-group-form">
        <div class="field">
          <label>Group Title</label>
          <input class="input" name="title" placeholder="e.g. Bengaluru → Goa Republic Day Weekend" required />
        </div>

        <div class="form-grid">
          <div class="field">
            <label>Departure City</label>
            <select class="select" name="origin_code" id="cg-origin">
              ${cities.map((c) => `<option value="${esc(c.code)}" ${c.code === 'BLR' ? 'selected' : ''}>${esc(c.city)} (${esc(c.code)})</option>`).join('')}
            </select>
          </div>
          <div class="field">
            <label>Destination</label>
            <select class="select" name="destination_code" id="cg-dest">
              ${cities.map((c) => `<option value="${esc(c.code)}" ${c.code === 'GOI' ? 'selected' : ''}>${esc(c.city)} (${esc(c.code)})</option>`).join('')}
            </select>
          </div>
        </div>

        <div class="form-grid">
          <div class="field">
            <label>Departure Date</label>
            <input class="input" type="date" name="departure_date" value="2027-01-25" required />
          </div>
          <div class="field">
            <label>Return Date (optional)</label>
            <input class="input" type="date" name="return_date" value="2027-01-28" />
          </div>
        </div>

        <div class="form-grid">
          <div class="field">
            <label>Target Travellers Required</label>
            <input class="input" type="number" name="required_members" id="cg-members" min="2" max="60" value="16" required />
          </div>
          <div class="field">
            <label>Budget Per Person (₹)</label>
            <input class="input" type="number" name="budget_per_person" id="cg-budget" min="1500" max="100000" value="5000" required />
          </div>
        </div>

        <div class="form-grid">
          <div class="field">
            <label>Preferred Airline (optional)</label>
            <select class="select" name="preferred_airline">
              <option value="">Any Airline</option>
              <option value="IndiGo">IndiGo</option>
              <option value="Air India">Air India</option>
              <option value="Air India Express">Air India Express</option>
              <option value="Akasa Air">Akasa Air</option>
              <option value="Vistara">Vistara</option>
            </select>
          </div>
          <div class="field">
            <label>Preferred Departure Window</label>
            <select class="select" name="preferred_time_window">
              <option value="early_morning">Early Morning (4–7 AM)</option>
              <option value="morning" selected>Morning (7–11 AM)</option>
              <option value="afternoon">Afternoon (12–4 PM)</option>
              <option value="evening">Evening (5–9 PM)</option>
              <option value="night">Night (9 PM+)</option>
            </select>
          </div>
        </div>

        <div class="field">
          <label>Travel Preferences</label>
          <div class="flex wrap gap-2">
            ${tagsPool.map((t) => `<button type="button" class="tag-chip ${selectedTags.has(t) ? 'selected' : ''}" data-tag="${t}">${t}</button>`).join('')}
          </div>
        </div>

        <div class="field">
          <label>Additional Information</label>
          <textarea class="textarea" name="description" placeholder="Share itinerary hints, airport pickup preference, or cab-sharing plan…"></textarea>
        </div>

        <div class="flex gap-2 justify-between">
          <button type="button" class="btn btn-ghost" onclick="location.hash='#/explore'">Cancel</button>
          <button type="submit" class="btn btn-lime" id="cg-submit">${icons.plusCircle()} Publish Group</button>
        </div>
      </form>

      <div class="flex-col gap-3">
        <div class="ai-insight-box">
          <span class="badge badge-purple mb-2">${icons.sparkles()} Live Estimate Preview</span>
          <h3 style="font-size:18px;font-weight:800;margin-top:6px" id="pv-route">BLR → GOI</h3>
          <div class="fare-row mt-3">
            <div>
              <div class="fare-strike" id="pv-indiv">₹5,200</div>
              <div class="fare-main" id="pv-grp">₹4,450</div>
              <div class="text-xs text-secondary">estimated group fare / person</div>
            </div>
            <div style="text-align:right">
              <div class="fare-save" id="pv-save">~₹750 saved/person</div>
              <div class="text-xs text-muted" id="pv-total">₹12,000 cohort est.</div>
            </div>
          </div>
          <p class="text-xs text-secondary mt-2">
            Illustrative projection only — actual group quotations are issued by supported airlines/providers once your target size is met.
          </p>
        </div>

        <div class="card">
          <h4 style="font-size:14px;font-weight:700">What happens after publishing?</h4>
          <ul class="text-sm text-secondary mt-2" style="padding-left:18px;display:flex;flex-direction:column;gap:6px">
            <li>A dedicated group page & real-time chat room are created automatically.</li>
            <li>You become the <strong>group organiser</strong> with quote & management tools.</li>
            <li>Your route arc appears live on the CrowdTrip 3D map.</li>
            <li>Matching travellers see your group ranked by AI match score.</li>
          </ul>
        </div>
      </div>
    </div>
  `;

  const updatePreview = () => {
    const orig = container.querySelector('#cg-origin').value;
    const dest = container.querySelector('#cg-dest').value;
    const mem = Math.max(2, Number(container.querySelector('#cg-members').value) || 12);
    const budget = Math.max(1500, Number(container.querySelector('#cg-budget').value) || 5000);
    const indiv = Math.round((budget * 1.04) / 50) * 50;
    const grp = Math.round((indiv * (mem >= 15 ? 0.86 : 0.89)) / 50) * 50;
    const save = Math.max(0, indiv - grp);
    container.querySelector('#pv-route').textContent = `${orig} → ${dest}`;
    container.querySelector('#pv-indiv').textContent = inr(indiv);
    container.querySelector('#pv-grp').textContent = inr(grp);
    container.querySelector('#pv-save').textContent = `~${inr(save)} saved/person`;
    container.querySelector('#pv-total').textContent = `${inr(save * mem)} cohort est.`;
  };

  ['#cg-origin', '#cg-dest', '#cg-members', '#cg-budget'].forEach((s) => container.querySelector(s)?.addEventListener('input', updatePreview));
  updatePreview();

  container.querySelectorAll('.tag-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      const t = chip.dataset.tag;
      selectedTags.has(t) ? selectedTags.delete(t) : selectedTags.add(t);
      chip.classList.toggle('selected');
    });
  });

  container.querySelector('#create-group-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = container.querySelector('#cg-submit');
    btn.disabled = true;
    const fd = new FormData(e.target);
    try {
      const res = await api.post('/api/groups', {
        title: fd.get('title'),
        origin_code: fd.get('origin_code'),
        destination_code: fd.get('destination_code'),
        departure_date: fd.get('departure_date'),
        return_date: fd.get('return_date') || null,
        required_members: Number(fd.get('required_members')),
        budget_per_person: Number(fd.get('budget_per_person')),
        preferred_airline: fd.get('preferred_airline'),
        preferred_time_window: fd.get('preferred_time_window'),
        preferences: [...selectedTags],
        description: fd.get('description'),
      });
      toast('Travel group published and live on the 3D map!', 'success');
      navigate(`#/groups/${res.group.id}`);
    } catch (err) {
      toast(err.message, 'error');
      btn.disabled = false;
    }
  });
}
