// ============================================================================
// CrowdTrip AI — Interactive Cinematic 3D Map Engine
// Ref 1 inspired: Dark satellite-style aerial feel, 3D extruded city blocks,
// glowing neon-lime (#D7FF45) route arcs, animated beacons, pan/zoom/tilt/rotate,
// smooth flyTo interpolation, and interactive marker hit-testing.
// Works 100% interactively even with NO API key / offline.
// ============================================================================

const INDIA_OUTLINE = [
  [35.2, 74.0], [34.5, 76.2], [32.3, 77.5], [30.2, 79.8], [28.4, 81.2],
  [27.5, 84.5], [27.2, 88.2], [28.1, 91.5], [27.8, 95.8], [25.6, 94.8],
  [22.5, 92.5], [21.9, 89.2], [20.5, 86.8], [17.7, 83.3], [15.5, 80.3],
  [13.0, 80.3], [10.3, 79.9], [8.1, 77.5], [9.9, 76.2], [12.8, 74.8],
  [15.4, 73.8], [19.0, 72.8], [21.7, 72.1], [22.8, 69.0], [24.2, 68.5],
  [26.8, 70.2], [29.6, 73.4], [32.6, 74.5], [35.2, 74.0],
];

// Deterministic pseudo-random helper for consistent 3D city blocks
function seededRand(seed) {
  let x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

export class CrowdTripMap3D {
  constructor(container, options = {}) {
    this.container = container;
    this.mode = options.mode || 'flights'; // 'flights' | 'city'
    this.onMarkerClick = options.onMarkerClick || (() => {});
    this.layerFilter = options.layerFilter || 'all';
    this.interactive = options.interactive !== false;

    this.markers = [];
    this.routes = [];
    this.selectedId = null;
    this.hoveredId = null;

    // Camera state
    if (this.mode === 'city') {
      this.center = { lat: 13.01, lng: 77.67 };
      this.zoom = 1.15;
      this.pitch = 0.72; // 3D isometric tilt
      this.bearing = -0.28;
    } else {
      this.center = { lat: 18.8, lng: 77.2 };
      this.zoom = 1.05;
      this.pitch = 0.42;
      this.bearing = -0.08;
    }
    this.targetCam = { ...this.center, zoom: this.zoom, pitch: this.pitch, bearing: this.bearing };

    // Pre-generate realistic extruded 3D city buildings for 'city' mode
    this.buildings = [];
    for (let i = 0; i < 160; i++) {
      const rx = (seededRand(i * 3 + 1) - 0.5) * 0.42;
      const ry = (seededRand(i * 3 + 2) - 0.5) * 0.46;
      const distHub = Math.hypot(rx, ry);
      const h = (distHub < 0.14 ? 26 + seededRand(i + 7) * 52 : 10 + seededRand(i + 9) * 24);
      const w = 0.009 + seededRand(i * 5) * 0.013;
      const d = 0.008 + seededRand(i * 7) * 0.012;
      this.buildings.push({ lat: 12.97 + ry, lng: 77.65 + rx, w, d, h, lit: seededRand(i * 11) > 0.55 });
    }

    this.canvas = document.createElement('canvas');
    this.ctx = this.canvas.getContext('2d');
    this.container.appendChild(this.canvas);
    this.projectedMarkers = [];

    this._bindEvents();
    this._resize();
    this._raf = null;
    this._time = 0;
    this._destroyed = false;
    this._loop();
  }

  setData({ groups = [], cabs = [], destinations = [] }) {
    this.markers = [];
    this.routes = [];

    if (this.mode === 'city') {
      // Kempegowda Airport hub beacon
      this.markers.push({
        id: 'hub-blr',
        kind: 'airport',
        label: 'BLR Airport',
        sub: 'Kempegowda Intl',
        lat: 13.1986,
        lng: 77.7066,
        color: '#D7FF45',
      });
      cabs.forEach((c) => {
        this.routes.push({
          id: `cab-route-${c.id}`,
          kind: 'cab',
          from: { lat: c.origin_lat, lng: c.origin_lng },
          to: { lat: c.dest_lat, lng: c.dest_lng },
          color: c.is_member ? '#D7FF45' : '#3478F6',
          label: `${c.destination_area} • ₹${c.per_person_estimate}`,
        });
        this.markers.push({
          id: c.id,
          kind: 'cab',
          label: c.destination_area,
          sub: `${c.seats_taken}/${c.max_seats} riders • ₹${c.per_person_estimate} est.`,
          lat: c.dest_lat,
          lng: c.dest_lng,
          color: c.seats_available > 0 ? '#3478F6' : '#9CA3AF',
          data: c,
        });
      });
    } else {
      // Flight corridor origin hub
      this.markers.push({
        id: 'hub-origin',
        kind: 'airport',
        label: 'BLR Hub',
        sub: 'Bengaluru',
        lat: 13.1986,
        lng: 77.7066,
        color: '#FFFFFF',
      });

      groups.forEach((g) => {
        this.routes.push({
          id: `flt-${g.id}`,
          kind: 'flight',
          from: { lat: g.origin_lat, lng: g.origin_lng },
          to: { lat: g.dest_lat, lng: g.dest_lng },
          color: g.status === 'quoted' || g.status === 'target_reached' ? '#D7FF45' : '#c6f432',
          highlight: this.selectedId === g.id,
          group: g,
        });
        this.markers.push({
          id: g.id,
          kind: 'flight',
          label: g.destination_city,
          sub: `${g.member_count}/${g.required_members} • ₹${g.group_fare_estimate.toLocaleString('en-IN')}`,
          lat: g.dest_lat,
          lng: g.dest_lng,
          color: '#D7FF45',
          data: g,
        });
      });

      // Cab-sharing opportunity beacon around Bengaluru
      cabs.slice(0, 2).forEach((c, idx) => {
        this.markers.push({
          id: `cab-${c.id}`,
          kind: 'cab',
          label: `Cab: ${c.destination_area}`,
          sub: `${c.seats_available} open • ₹${c.per_person_if_joined}`,
          lat: 12.6 + idx * 0.48,
          lng: 77.85 + idx * 0.35,
          color: '#3478F6',
          data: c,
        });
      });

      // Popular destination AI beacons
      destinations
        .filter((d) => !['BLR'].includes(d.code))
        .forEach((d) => {
          const already = groups.some((g) => g.destination_code === d.code);
          if (!already) {
            this.markers.push({
              id: `dest-${d.code}`,
              kind: 'destination',
              label: d.city,
              sub: 'Popular AI Destination',
              lat: d.lat,
              lng: d.lng,
              color: '#9875FF',
              data: d,
            });
          } else {
            // Offset subtle purple halo marker for popular spots
            this.markers.push({
              id: `dest-${d.code}`,
              kind: 'destination',
              label: `${d.city} (${d.code})`,
              sub: 'AI Hotspot',
              lat: d.lat - 0.55,
              lng: d.lng + 0.55,
              color: '#9875FF',
              data: d,
            });
          }
        });
    }
  }

  setFilter(filter) {
    this.layerFilter = filter;
  }

  flyTo(lat, lng, zoom = null) {
    this.targetCam.lat = lat;
    this.targetCam.lng = lng;
    if (zoom !== null) this.targetCam.zoom = zoom;
  }

  zoomBy(factor) {
    this.targetCam.zoom = Math.max(0.65, Math.min(3.2, this.targetCam.zoom * factor));
  }

  toggleTilt() {
    this.targetCam.pitch = this.targetCam.pitch > 0.5 ? 0.14 : (this.mode === 'city' ? 0.78 : 0.58);
  }

  resetCamera() {
    if (this.mode === 'city') {
      this.targetCam = { lat: 13.01, lng: 77.67, zoom: 1.15, pitch: 0.72, bearing: -0.28 };
    } else {
      this.targetCam = { lat: 18.8, lng: 77.2, zoom: 1.05, pitch: 0.42, bearing: -0.08 };
    }
  }

  selectMarker(id) {
    this.selectedId = id;
  }

  _resize() {
    const rect = this.container.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = Math.max(100, rect.width);
    this.height = Math.max(100, rect.height);
    this.canvas.width = Math.round(this.width * dpr);
    this.canvas.height = Math.round(this.height * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  _project(lat, lng, alt = 0) {
    const scaleBase = this.mode === 'city' ? 1480 : 25.5;
    const scale = scaleBase * this.zoom * (Math.min(this.width, this.height) / 560);
    const dx = (lng - this.center.lng) * scale;
    const dy = (this.center.lat - lat) * scale * 1.08;

    const cosB = Math.cos(this.bearing);
    const sinB = Math.sin(this.bearing);
    const rx = dx * cosB - dy * sinB;
    const ry = dx * sinB + dy * cosB;

    const tiltY = Math.cos(this.pitch);
    const depth = ry * Math.sin(this.pitch);
    const persp = 900 / Math.max(240, 900 - depth * 0.65);

    const sx = this.width / 2 + rx * persp;
    const sy = this.height / 2 + ry * tiltY * persp - alt * persp;
    return { x: sx, y: sy, p: persp, depth };
  }

  _bindEvents() {
    this._onResize = () => this._resize();
    window.addEventListener('resize', this._onResize);
    if (!this.interactive) return;

    let dragging = false;
    let moved = false;
    let lastX = 0;
    let lastY = 0;
    let rotating = false;

    const pointerDown = (e) => {
      dragging = true;
      moved = false;
      rotating = e.button === 2 || e.shiftKey;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const pointerMove = (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;

      if (dragging) {
        const dx = e.clientX - lastX;
        const dy = e.clientY - lastY;
        if (Math.hypot(dx, dy) > 3) moved = true;
        lastX = e.clientX;
        lastY = e.clientY;
        if (rotating) {
          this.targetCam.bearing += dx * 0.006;
          this.targetCam.pitch = Math.max(0.05, Math.min(0.92, this.targetCam.pitch + dy * 0.005));
        } else {
          const factor = this.mode === 'city' ? 0.00058 / this.zoom : 0.036 / this.zoom;
          const cosB = Math.cos(-this.bearing);
          const sinB = Math.sin(-this.bearing);
          const wx = dx * cosB - dy * sinB;
          const wy = dx * sinB + dy * cosB;
          this.targetCam.lng -= wx * factor;
          this.targetCam.lat += wy * factor;
        }
        return;
      }

      // Hover hit-test
      let hit = null;
      for (let i = this.projectedMarkers.length - 1; i >= 0; i--) {
        const pm = this.projectedMarkers[i];
        if (Math.hypot(mx - pm.x, my - pm.y) < 18) {
          hit = pm.marker;
          break;
        }
      }
      this.hoveredId = hit ? hit.id : null;
      this.canvas.style.cursor = hit ? 'pointer' : 'grab';
    };
    const pointerUp = (e) => {
      if (dragging && !moved) {
        const rect = this.canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        for (let i = this.projectedMarkers.length - 1; i >= 0; i--) {
          const pm = this.projectedMarkers[i];
          if (Math.hypot(mx - pm.x, my - pm.y) < 22) {
            this.selectedId = pm.marker.id;
            this.flyTo(pm.marker.lat, pm.marker.lng);
            this.onMarkerClick(pm.marker);
            break;
          }
        }
      }
      dragging = false;
    };
    const onWheel = (e) => {
      e.preventDefault();
      this.zoomBy(e.deltaY < 0 ? 1.12 : 0.89);
    };

    this.canvas.addEventListener('pointerdown', pointerDown);
    window.addEventListener('pointermove', pointerMove);
    window.addEventListener('pointerup', pointerUp);
    this.canvas.addEventListener('wheel', onWheel, { passive: false });
    this.canvas.addEventListener('contextmenu', (e) => e.preventDefault());

    this._cleanupListeners = () => {
      window.removeEventListener('resize', this._onResize);
      window.removeEventListener('pointermove', pointerMove);
      window.removeEventListener('pointerup', pointerUp);
    };
  }

  _drawBackground(ctx) {
    const w = this.width;
    const h = this.height;
    const grad = ctx.createRadialGradient(w * 0.5, h * 0.42, 40, w * 0.5, h * 0.5, Math.max(w, h) * 0.78);
    if (this.mode === 'city') {
      grad.addColorStop(0, '#121B2E');
      grad.addColorStop(0.55, '#0B101B');
      grad.addColorStop(1, '#05080F');
    } else {
      grad.addColorStop(0, '#101A2E');
      grad.addColorStop(0.55, '#090D16');
      grad.addColorStop(1, '#05070C');
    }
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    // Subtle lat/lng tactical grid
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.065)';
    ctx.lineWidth = 1;
    const step = this.mode === 'city' ? 0.04 : 3;
    const latMin = this.mode === 'city' ? 12.6 : 4;
    const latMax = this.mode === 'city' ? 13.4 : 38;
    const lngMin = this.mode === 'city' ? 77.3 : 64;
    const lngMax = this.mode === 'city' ? 78.1 : 98;

    ctx.beginPath();
    for (let lat = latMin; lat <= latMax; lat += step) {
      const a = this._project(lat, lngMin);
      const b = this._project(lat, lngMax);
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
    }
    for (let lng = lngMin; lng <= lngMax; lng += step) {
      const a = this._project(latMin, lng);
      const b = this._project(latMax, lng);
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
    }
    ctx.stroke();

    // Subtle expanding radar rings around Bengaluru hub
    const hub = this._project(13.1986, 77.7066);
    const pulse = (this._time * 0.45) % 1;
    for (let i = 0; i < 3; i++) {
      const r = (i * 0.33 + pulse) * (this.mode === 'city' ? 160 : 120);
      const alpha = Math.max(0, 0.16 * (1 - (i * 0.33 + pulse)));
      ctx.strokeStyle = `rgba(215, 255, 69, ${alpha.toFixed(3)})`;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.ellipse(hub.x, hub.y, r, r * Math.cos(this.pitch), 0, 0, Math.PI * 2);
      ctx.stroke();
    }
  }

  _drawIndiaContinent(ctx) {
    ctx.save();
    ctx.beginPath();
    INDIA_OUTLINE.forEach(([lat, lng], i) => {
      const p = this._project(lat, lng);
      if (i === 0) ctx.moveTo(p.x, p.y);
      else ctx.lineTo(p.x, p.y);
    });
    ctx.closePath();

    // Dark satellite landmass fill with slight 3D depth glow
    ctx.fillStyle = 'rgba(20, 30, 48, 0.85)';
    ctx.fill();
    ctx.shadowColor = 'rgba(52, 120, 246, 0.45)';
    ctx.shadowBlur = 18;
    ctx.strokeStyle = 'rgba(96, 165, 250, 0.36)';
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.restore();
  }

  _draw3DCityBlocks(ctx) {
    // Draw arterial expressway lines from BLR airport
    const blr = { lat: 13.1986, lng: 77.7066 };
    const roads = [
      { lat: 12.97, lng: 77.59 },
      { lat: 12.84, lng: 77.66 },
      { lat: 12.97, lng: 77.75 },
      { lat: 12.93, lng: 77.62 },
    ];
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
    ctx.lineWidth = 2;
    roads.forEach((rd) => {
      const a = this._project(blr.lat, blr.lng);
      const b = this._project(rd.lat, rd.lng);
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    });

    // Painter's sort buildings back-to-front
    const sorted = this.buildings
      .map((b) => ({ b, c: this._project(b.lat, b.lng) }))
      .sort((a, b) => a.c.depth - b.c.depth);

    for (const { b } of sorted) {
      const b0 = this._project(b.lat - b.d / 2, b.lng - b.w / 2, 0);
      const b1 = this._project(b.lat - b.d / 2, b.lng + b.w / 2, 0);
      const b2 = this._project(b.lat + b.d / 2, b.lng + b.w / 2, 0);
      const b3 = this._project(b.lat + b.d / 2, b.lng - b.w / 2, 0);

      const h = b.h * this.zoom * 0.72;
      const t0 = this._project(b.lat - b.d / 2, b.lng - b.w / 2, h);
      const t1 = this._project(b.lat - b.d / 2, b.lng + b.w / 2, h);
      const t2 = this._project(b.lat + b.d / 2, b.lng + b.w / 2, h);
      const t3 = this._project(b.lat + b.d / 2, b.lng - b.w / 2, h);

      // Left face
      ctx.fillStyle = b.lit ? 'rgba(28, 40, 62, 0.92)' : 'rgba(19, 27, 42, 0.9)';
      ctx.beginPath();
      ctx.moveTo(b0.x, b0.y); ctx.lineTo(b3.x, b3.y);
      ctx.lineTo(t3.x, t3.y); ctx.lineTo(t0.x, t0.y);
      ctx.closePath(); ctx.fill();

      // Right face
      ctx.fillStyle = b.lit ? 'rgba(20, 30, 48, 0.94)' : 'rgba(13, 19, 32, 0.94)';
      ctx.beginPath();
      ctx.moveTo(b0.x, b0.y); ctx.lineTo(b1.x, b1.y);
      ctx.lineTo(t1.x, t1.y); ctx.lineTo(t0.x, t0.y);
      ctx.closePath(); ctx.fill();

      // Roof face
      ctx.fillStyle = b.lit ? 'rgba(42, 58, 86, 0.88)' : 'rgba(26, 36, 54, 0.88)';
      ctx.beginPath();
      ctx.moveTo(t0.x, t0.y); ctx.lineTo(t1.x, t1.y);
      ctx.lineTo(t2.x, t2.y); ctx.lineTo(t3.x, t3.y);
      ctx.closePath(); ctx.fill();
      ctx.strokeStyle = b.lit ? 'rgba(120, 165, 255, 0.22)' : 'rgba(255, 255, 255, 0.05)';
      ctx.lineWidth = 0.7;
      ctx.stroke();
    }
  }

  _drawRoutes(ctx) {
    for (const r of this.routes) {
      if (this.layerFilter !== 'all' && r.kind !== this.layerFilter && this.layerFilter !== 'destination') continue;
      if (this.layerFilter === 'destination') continue;

      const a = this._project(r.from.lat, r.from.lng, 2);
      const b = this._project(r.to.lat, r.to.lng, 2);
      const dist = Math.hypot(b.x - a.x, b.y - a.y);
      const archH = this.mode === 'city' ? Math.min(34, dist * 0.16) : Math.min(110, dist * 0.34);
      const midLat = (r.from.lat + r.to.lat) / 2;
      const midLng = (r.from.lng + r.to.lng) / 2;
      const ctrl = this._project(midLat, midLng, archH + (this.mode === 'city' ? 14 : 26));

      ctx.save();
      // Soft outer glow
      ctx.strokeStyle = r.color === '#3478F6' ? 'rgba(52,120,246,0.32)' : 'rgba(215,255,69,0.28)';
      ctx.lineWidth = r.highlight ? 7 : 4.5;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.quadraticCurveTo(ctrl.x, ctrl.y, b.x, b.y);
      ctx.stroke();

      // Core neon line
      ctx.strokeStyle = r.color;
      ctx.lineWidth = r.highlight ? 2.8 : 1.9;
      ctx.setLineDash(this.mode === 'city' ? [6, 5] : []);
      ctx.lineDashOffset = -this._time * 24;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.quadraticCurveTo(ctrl.x, ctrl.y, b.x, b.y);
      ctx.stroke();
      ctx.setLineDash([]);

      // Moving light particle along arc
      const t = (this._time * 0.32 + (r.id.charCodeAt(4) || 1) * 0.17) % 1;
      const px = (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * ctrl.x + t * t * b.x;
      const py = (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * ctrl.y + t * t * b.y;
      ctx.fillStyle = '#FFFFFF';
      ctx.shadowColor = r.color;
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.arc(px, py, r.highlight ? 3.8 : 2.8, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }

  _drawMarkers(ctx) {
    this.projectedMarkers = [];
    for (const m of this.markers) {
      if (this.layerFilter !== 'all' && m.kind !== 'airport' && m.kind !== this.layerFilter) continue;
      const p = this._project(m.lat, m.lng, m.kind === 'airport' ? 6 : 10);
      this.projectedMarkers.push({ marker: m, x: p.x, y: p.y });

      const isSel = m.id === this.selectedId;
      const isHov = m.id === this.hoveredId;
      const r = isSel || isHov ? 8.5 : (m.kind === 'airport' ? 7 : 6);

      ctx.save();
      // Pulsing aura
      const glowR = r + 6 + Math.sin(this._time * 3 + p.x) * 3;
      const grad = ctx.createRadialGradient(p.x, p.y, 1, p.x, p.y, glowR * 1.9);
      grad.addColorStop(0, m.color + 'AA');
      grad.addColorStop(1, m.color + '00');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(p.x, p.y, glowR * 1.9, 0, Math.PI * 2);
      ctx.fill();

      // Core beacon
      ctx.fillStyle = m.color;
      ctx.strokeStyle = '#080B12';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Crisp floating label pill
      if (this.zoom > 0.78 || isSel || isHov || m.kind === 'airport') {
        const text = m.label;
        ctx.font = `${isSel || m.kind === 'airport' ? '700' : '600'} 11.5px Inter, sans-serif`;
        const tw = ctx.measureText(text).width;
        const bx = p.x + 12;
        const by = p.y - 10;
        ctx.fillStyle = isSel ? 'rgba(215, 255, 69, 0.94)' : 'rgba(11, 15, 24, 0.84)';
        ctx.strokeStyle = isSel ? '#D7FF45' : 'rgba(255,255,255,0.16)';
        ctx.lineWidth = 1;
        this._roundRect(ctx, bx, by, tw + 14, 21, 10);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = isSel ? '#080B12' : '#FFFFFF';
        ctx.fillText(text, bx + 7, by + 14.5);
      }
      ctx.restore();
    }
  }

  _roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  _loop() {
    if (this._destroyed) return;
    this._time += 0.016;

    // Smooth camera interpolation (flyTo)
    this.center.lat += (this.targetCam.lat - this.center.lat) * 0.1;
    this.center.lng += (this.targetCam.lng - this.center.lng) * 0.1;
    this.zoom += (this.targetCam.zoom - this.zoom) * 0.1;
    this.pitch += (this.targetCam.pitch - this.pitch) * 0.1;
    this.bearing += (this.targetCam.bearing - this.bearing) * 0.1;

    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.width, this.height);
    this._drawBackground(ctx);
    if (this.mode === 'city') {
      this._draw3DCityBlocks(ctx);
    } else {
      this._drawIndiaContinent(ctx);
    }
    this._drawRoutes(ctx);
    this._drawMarkers(ctx);

    this._raf = requestAnimationFrame(() => this._loop());
  }

  destroy() {
    this._destroyed = true;
    cancelAnimationFrame(this._raf);
    if (this._cleanupListeners) this._cleanupListeners();
    this.canvas.remove();
  }
}
