// ============================================================================
// CrowdTrip AI — Real Interactive 3D Map Engine
// Uses official Mapbox GL JS v3 when MAPBOX_TOKEN is configured in .env,
// or official MapLibre GL JS v4 with real OpenFreeMap Dark 3D vector tiles
// (real OpenStreetMap 3D building extrusions) + Esri World Imagery satellite.
// Zero fake screenshots, zero CSS 3D maps, zero straight-line fake cab routes.
// ============================================================================

import { api } from './api.js';
import { state } from './state.js';

const MAPLIBRE_JS = 'https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js';
const MAPLIBRE_CSS = 'https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css';
const MAPBOX_JS = 'https://api.mapbox.com/mapbox-gl-js/v3.7.0/mapbox-gl.js';
const MAPBOX_CSS = 'https://api.mapbox.com/mapbox-gl-js/v3.7.0/mapbox-gl.css';

export const INDIA_CENTER = [78.9629, 20.8];
export const BENGALURU_CENTER = [77.5946, 12.9716];
export const BLR_AIRPORT = [77.7066, 13.1986];

const OPENFREEMAP_DARK_STYLE = 'https://tiles.openfreemap.org/styles/dark';

function satelliteStyleDef() {
  return {
    version: 8,
    name: 'CrowdTrip Satellite (Esri World Imagery)',
    sources: {
      esri_sat: {
        type: 'raster',
        tiles: [
          'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        ],
        tileSize: 256,
        attribution: 'Imagery © Esri, Maxar, Earthstar Geographics',
        maxzoom: 19,
      },
      esri_labels: {
        type: 'raster',
        tiles: [
          'https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
        ],
        tileSize: 256,
        maxzoom: 19,
      },
    },
    layers: [
      { id: 'sat-base', type: 'raster', source: 'esri_sat' },
      { id: 'sat-labels', type: 'raster', source: 'esri_labels', paint: { 'raster-opacity': 0.85 } },
    ],
  };
}

function loadCssOnce(href) {
  if (document.querySelector(`link[href="${href}"]`)) return;
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = href;
  document.head.appendChild(link);
}

const scriptPromises = new Map();
function loadScriptOnce(src) {
  if (scriptPromises.has(src)) return scriptPromises.get(src);
  const p = new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) {
      if (existing.dataset.loaded === '1') return resolve();
      existing.addEventListener('load', () => resolve());
      existing.addEventListener('error', () => reject(new Error(`Failed to load ${src}`)));
      return;
    }
    const s = document.createElement('script');
    s.src = src;
    s.async = true;
    s.crossOrigin = 'anonymous';
    s.onload = () => { s.dataset.loaded = '1'; resolve(); };
    s.onerror = () => reject(new Error(`Failed to load mapping SDK from ${src}`));
    document.head.appendChild(s);
  });
  scriptPromises.set(src, p);
  return p;
}

// Compute geodesic great-circle points between two airports (clearly NOT live aircraft tracking)
function geodesicArc(fromLngLat, toLngLat, segments = 48) {
  const toRad = (d) => (d * Math.PI) / 180;
  const toDeg = (r) => (r * 180) / Math.PI;
  const [lon1, lat1] = fromLngLat.map(toRad);
  const [lon2, lat2] = toLngLat.map(toRad);
  const d = 2 * Math.asin(Math.sqrt(
    Math.sin((lat2 - lat1) / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin((lon2 - lon1) / 2) ** 2
  ));
  if (d < 1e-6) return [fromLngLat, toLngLat];
  const pts = [];
  for (let i = 0; i <= segments; i++) {
    const f = i / segments;
    const A = Math.sin((1 - f) * d) / Math.sin(d);
    const B = Math.sin(f * d) / Math.sin(d);
    const x = A * Math.cos(lat1) * Math.cos(lon1) + B * Math.cos(lat2) * Math.cos(lon2);
    const y = A * Math.cos(lat1) * Math.sin(lon1) + B * Math.cos(lat2) * Math.sin(lon2);
    const z = A * Math.sin(lat1) + B * Math.sin(lat2);
    pts.push([toDeg(Math.atan2(y, x)), toDeg(Math.atan2(z, Math.hypot(x, y)))]);
  }
  return pts;
}

export class CrowdTripRealMap {
  constructor(container, options = {}) {
    this.container = container;
    this.mode = options.mode || 'dashboard'; // 'dashboard' | 'cabs' | 'ambient'
    this.onMarkerClick = options.onMarkerClick || (() => {});
    this.onRouteInfo = options.onRouteInfo || (() => {});
    this.onMapClick = options.onMapClick || null;
    this.interactive = options.interactive !== false;
    this.styleMode = options.styleMode || 'dark'; // 'dark' | 'satellite'

    this.layers = {
      flights: options.layers?.flights ?? (this.mode !== 'cabs'),
      cabs: options.layers?.cabs ?? true,
      groups: options.layers?.groups ?? (this.mode !== 'cabs'),
      destinations: options.layers?.destinations ?? (this.mode !== 'cabs'),
      recommendations: options.layers?.recommendations ?? false,
      heatmap: options.layers?.heatmap ?? false,
      ...(options.layers || {}),
    };

    this.data = { groups: [], cabs: [], flights: [], destinations: [], landmarks: [] };
    this.cabRouteCache = new Map(); // cabId -> { geometry, distance_km, duration_mins, source }
    this.activeCabRouteId = null;
    this.highlightedGroupIds = new Set();
    this.highlightedCabIds = new Set();
    this.highlightedFlightCodes = new Set();
    this.domMarkers = [];
    this.planMarkers = [];
    this.planData = null; // { origin, dest, waypoints, primaryGeo, altGeos }
    this.userMarker = null;
    this.searchMarker = null;
    this.destroyed = false;
    this.map = null;
    this.lib = null;
    this.engine = 'maplibre'; // 'mapbox' | 'maplibre'
    this._ready = false;

    this._initPromise = this._init();
  }

  async _init() {
    const mapboxToken = (state.config?.mapbox_token || '').trim();
    this._showStatus('Loading real 3D Bengaluru map tiles…');

    try {
      if (mapboxToken) {
        this.engine = 'mapbox';
        loadCssOnce(MAPBOX_CSS);
        await loadScriptOnce(MAPBOX_JS);
        if (this.destroyed) return;
        window.mapboxgl.accessToken = mapboxToken;
        this.lib = window.mapboxgl;
      } else {
        this.engine = 'maplibre';
        loadCssOnce(MAPLIBRE_CSS);
        await loadScriptOnce(MAPLIBRE_JS);
        if (this.destroyed) return;
        this.lib = window.maplibregl;
      }

      const initialCam = this.mode === 'cabs'
        ? { center: [77.665, 13.02], zoom: 10.8, pitch: 54, bearing: -16 }
        : this.mode === 'ambient'
          ? { center: BENGALURU_CENTER, zoom: 13.1, pitch: 62, bearing: -24 }
          : { center: INDIA_CENTER, zoom: 4.45, pitch: 26, bearing: 0 };

      this.map = new this.lib.Map({
        container: this.container,
        style: this._resolveStyle(),
        center: initialCam.center,
        zoom: initialCam.zoom,
        pitch: initialCam.pitch,
        bearing: initialCam.bearing,
        maxPitch: 75,
        antialias: true,
        interactive: this.interactive,
        attributionControl: true,
      });

      this.map.on('error', (ev) => {
        if (!this._ready && ev?.error?.message) {
          this._showError(`Map tile error: ${ev.error.message}. Verify network access or configure MAPBOX_TOKEN in .env.`);
        }
      });

      this.map.on('style.load', () => {
        if (this.destroyed) return;
        this._clearStatus();
        this._configure3DAndAtmosphere();
        this._addCustomLayers();
        this._syncGeoJSONData();
        this._applyLayerVisibility();
        this._renderDomMarkers();
        this._ready = true;
        if (this.mode === 'cabs' && this.data.cabs.length) {
          this.loadCabRoadRoutes(this.data.cabs.slice(0, 4));
        }
      });

      if (this.mode === 'ambient') {
        this._startAmbientSpin();
      }
    } catch (err) {
      this._showError(
        `Unable to load real mapping SDK (${err.message}). ` +
        `No static image or fake 3D canvas is substituted. Check internet connectivity or configure MAPBOX_TOKEN.`
      );
    }
  }

  _resolveStyle() {
    if (this.engine === 'mapbox') {
      return this.styleMode === 'satellite'
        ? 'mapbox://styles/mapbox/standard-satellite'
        : 'mapbox://styles/mapbox/standard';
    }
    return this.styleMode === 'satellite'
      ? satelliteStyleDef()
      : OPENFREEMAP_DARK_STYLE;
  }

  _configure3DAndAtmosphere() {
    const map = this.map;
    if (!map) return;

    if (this.engine === 'mapbox') {
      try {
        map.setConfigProperty('basemap', 'lightPreset', this.styleMode === 'satellite' ? 'dusk' : 'night');
        map.setConfigProperty('basemap', 'show3dObjects', true);
      } catch { /* ignore if style differs */ }
      try {
        map.setFog({
          color: 'rgb(10, 15, 28)',
          'high-color': 'rgb(24, 38, 72)',
          'horizon-blend': 0.14,
          'space-color': 'rgb(6, 9, 16)',
          'star-intensity': 0.4,
        });
      } catch { /* ignore */ }
      return;
    }

    // MapLibre + OpenFreeMap real 3D OSM building extrusion layer!
    if (this.styleMode === 'dark') {
      try {
        const sources = map.getStyle()?.sources || {};
        const vecSourceName = Object.keys(sources).find((k) => sources[k]?.type === 'vector');
        if (vecSourceName && !map.getLayer('ct-3d-buildings')) {
          const styleLayers = map.getStyle()?.layers || [];
          const labelLayer = styleLayers.find((l) => l.type === 'symbol' && l.layout && l.layout['text-field']);
          map.addLayer(
            {
              id: 'ct-3d-buildings',
              type: 'fill-extrusion',
              source: vecSourceName,
              'source-layer': 'building',
              minzoom: 12.2,
              paint: {
                'fill-extrusion-color': [
                  'interpolate', ['linear'], ['coalesce', ['get', 'render_height'], ['get', 'height'], 12],
                  0, '#131d31',
                  30, '#1e2f4f',
                  80, '#2a436e',
                ],
                'fill-extrusion-height': [
                  'interpolate', ['linear'], ['zoom'],
                  12.2, 0,
                  13.2, ['coalesce', ['get', 'render_height'], ['get', 'height'], 12],
                ],
                'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
                'fill-extrusion-opacity': 0.86,
              },
            },
            labelLayer ? labelLayer.id : undefined
          );
        }
      } catch { /* source may not expose building layer */ }
    }
  }

  _addCustomLayers() {
    const map = this.map;
    if (!map) return;

    const addSource = (id, def) => {
      if (!map.getSource(id)) map.addSource(id, def);
    };

    // 1. Flight airport-to-airport geodesic connections (purple #9875FF)
    addSource('ct-flights', { type: 'geojson', data: emptyFC() });
    if (!map.getLayer('ct-flight-glow')) {
      map.addLayer({
        id: 'ct-flight-glow',
        type: 'line',
        source: 'ct-flights',
        paint: {
          'line-color': '#9875FF',
          'line-width': ['case', ['get', 'highlighted'], 8, 5],
          'line-opacity': ['case', ['get', 'highlighted'], 0.48, 0.22],
          'line-blur': 3,
        },
      });
    }
    if (!map.getLayer('ct-flight-lines')) {
      map.addLayer({
        id: 'ct-flight-lines',
        type: 'line',
        source: 'ct-flights',
        paint: {
          'line-color': ['case', ['get', 'highlighted'], '#D7FF45', '#9875FF'],
          'line-width': ['case', ['get', 'highlighted'], 3.0, 2.0],
          'line-dasharray': [2, 1.5],
          'line-opacity': 0.92,
        },
      });
    }

    // 2. Real OSRM cab road routes (electric blue #3478F6)
    addSource('ct-cabs', { type: 'geojson', data: emptyFC() });
    if (!map.getLayer('ct-cab-glow')) {
      map.addLayer({
        id: 'ct-cab-glow',
        type: 'line',
        source: 'ct-cabs',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': '#3478F6',
          'line-width': ['case', ['get', 'active'], 10, 6],
          'line-opacity': ['case', ['get', 'active'], 0.5, 0.28],
          'line-blur': 3,
        },
      });
    }
    if (!map.getLayer('ct-cab-lines')) {
      map.addLayer({
        id: 'ct-cab-lines',
        type: 'line',
        source: 'ct-cabs',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': ['case', ['get', 'active'], '#D7FF45', '#3478F6'],
          'line-width': ['case', ['get', 'active'], 4.2, 3.0],
          'line-opacity': 0.96,
        },
      });
    }

    // 3. Demand Heatmap (weighted by actual DB member_count)
    addSource('ct-heat', { type: 'geojson', data: emptyFC() });
    if (!map.getLayer('ct-heatmap')) {
      map.addLayer({
        id: 'ct-heatmap',
        type: 'heatmap',
        source: 'ct-heat',
        paint: {
          'heatmap-weight': ['interpolate', ['linear'], ['get', 'weight'], 0, 0, 20, 1],
          'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 4, 1.2, 13, 2.2],
          'heatmap-color': [
            'interpolate', ['linear'], ['heatmap-density'],
            0, 'rgba(52,120,246,0)',
            0.25, 'rgba(52,120,246,0.45)',
            0.55, 'rgba(152,117,255,0.68)',
            0.85, 'rgba(215,255,69,0.85)',
            1, '#D7FF45',
          ],
          'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 4, 28, 12, 52],
          'heatmap-opacity': 0.72,
        },
      });
    }

    // 4. Clustered Traveller Group Points
    addSource('ct-groups', {
      type: 'geojson',
      data: emptyFC(),
      cluster: true,
      clusterMaxZoom: 10,
      clusterRadius: 48,
    });
    if (!map.getLayer('ct-group-clusters')) {
      map.addLayer({
        id: 'ct-group-clusters',
        type: 'circle',
        source: 'ct-groups',
        filter: ['has', 'point_count'],
        paint: {
          'circle-color': ['step', ['get', 'point_count'], '#3478F6', 4, '#9875FF', 8, '#D7FF45'],
          'circle-radius': ['step', ['get', 'point_count'], 18, 4, 23, 8, 28],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#080B12',
          'circle-opacity': 0.92,
        },
      });
    }
    if (!map.getLayer('ct-group-cluster-count')) {
      map.addLayer({
        id: 'ct-group-cluster-count',
        type: 'symbol',
        source: 'ct-groups',
        filter: ['has', 'point_count'],
        layout: {
          'text-field': '{point_count_abbreviated}',
          'text-size': 12,
        },
        paint: { 'text-color': '#FFFFFF' },
      });
    }
    if (!map.getLayer('ct-group-points')) {
      map.addLayer({
        id: 'ct-group-points',
        type: 'circle',
        source: 'ct-groups',
        filter: ['!', ['has', 'point_count']],
        paint: {
          'circle-radius': ['case', ['get', 'highlighted'], 10.5, 8],
          'circle-color': ['case', ['get', 'recommended'], '#9875FF', '#D7FF45'],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#080B12',
        },
      });
    }

    // 5. Planned Cab Route & Alternative OSRM Routes
    addSource('ct-plan-alts', { type: 'geojson', data: emptyFC() });
    if (!map.getLayer('ct-plan-alts-line')) {
      map.addLayer({
        id: 'ct-plan-alts-line',
        type: 'line',
        source: 'ct-plan-alts',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': '#60a5fa',
          'line-width': 3,
          'line-dasharray': [2, 2],
          'line-opacity': 0.72,
        },
      });
    }
    addSource('ct-plan-main', { type: 'geojson', data: emptyFC() });
    if (!map.getLayer('ct-plan-main-glow')) {
      map.addLayer({
        id: 'ct-plan-main-glow',
        type: 'line',
        source: 'ct-plan-main',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#D7FF45', 'line-width': 10, 'line-opacity': 0.35, 'line-blur': 3 },
      });
    }
    if (!map.getLayer('ct-plan-main-line')) {
      map.addLayer({
        id: 'ct-plan-main-line',
        type: 'line',
        source: 'ct-plan-main',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#D7FF45', 'line-width': 4.2, 'line-opacity': 0.98 },
      });
    }

    // 6. Clustered Cab Drop-off Points (for high-density Bengaluru view)
    addSource('ct-cab-pts', {
      type: 'geojson',
      data: emptyFC(),
      cluster: true,
      clusterMaxZoom: 12,
      clusterRadius: 42,
    });
    if (!map.getLayer('ct-cab-clusters')) {
      map.addLayer({
        id: 'ct-cab-clusters',
        type: 'circle',
        source: 'ct-cab-pts',
        filter: ['has', 'point_count'],
        paint: {
          'circle-color': '#3478F6',
          'circle-radius': ['step', ['get', 'point_count'], 16, 4, 21, 8, 26],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#080B12',
        },
      });
    }
    if (!map.getLayer('ct-cab-cluster-count')) {
      map.addLayer({
        id: 'ct-cab-cluster-count',
        type: 'symbol',
        source: 'ct-cab-pts',
        filter: ['has', 'point_count'],
        layout: { 'text-field': '{point_count_abbreviated}', 'text-size': 12 },
        paint: { 'text-color': '#FFFFFF' },
      });
    }
    if (!map.getLayer('ct-cab-pt')) {
      map.addLayer({
        id: 'ct-cab-pt',
        type: 'circle',
        source: 'ct-cab-pts',
        filter: ['!', ['has', 'point_count']],
        paint: {
          'circle-radius': ['case', ['get', 'active'], 10, 7.5],
          'circle-color': ['case', ['get', 'active'], '#D7FF45', '#3478F6'],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#080B12',
        },
      });
    }

    map.on('click', 'ct-cab-clusters', (e) => {
      const features = map.queryRenderedFeatures(e.point, { layers: ['ct-cab-clusters'] });
      if (!features.length) return;
      map.getSource('ct-cab-pts').getClusterExpansionZoom(features[0].properties.cluster_id, (err, zoom) => {
        if (!err) map.easeTo({ center: features[0].geometry.coordinates, zoom: Math.min(zoom + 0.8, 14.5) });
      });
    });

    map.on('click', 'ct-cab-pt', (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const cab = this.data.cabs.find((c) => c.id === f.properties.id);
      if (cab) {
        this.selectCabRoute(cab.id);
        this.onMarkerClick({ kind: 'cab', data: cab });
      }
    });

    if (this.onMapClick) {
      map.on('click', (e) => {
        const hit = map.queryRenderedFeatures(e.point, {
          layers: ['ct-cab-clusters', 'ct-cab-pt', 'ct-cab-lines'].filter((id) => map.getLayer(id)),
        });
        if (hit && hit.length) return;
        this.onMapClick({ lat: e.lngLat.lat, lng: e.lngLat.lng });
      });
    }

    // Click handlers for clustered circles & unclustered group dots
    map.on('click', 'ct-group-clusters', (e) => {
      const features = map.queryRenderedFeatures(e.point, { layers: ['ct-group-clusters'] });
      if (!features.length) return;
      const cid = features[0].properties.cluster_id;
      map.getSource('ct-groups').getClusterExpansionZoom(cid, (err, zoom) => {
        if (!err) map.easeTo({ center: features[0].geometry.coordinates, zoom: Math.min(zoom + 0.5, 13) });
      });
    });

    map.on('click', 'ct-group-points', (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const gid = f.properties.id;
      const g = this.data.groups.find((x) => x.id === gid);
      if (g) {
        map.flyTo({ center: [g.dest_lng, g.dest_lat], zoom: Math.max(map.getZoom(), 6.8), pitch: 45, duration: 900 });
        this.onMarkerClick({ kind: 'flight', data: g });
      }
    });

    map.on('click', 'ct-cab-lines', (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const cab = this.data.cabs.find((c) => c.id === f.properties.id);
      if (cab) {
        this.selectCabRoute(cab.id);
        this.onMarkerClick({ kind: 'cab', data: cab });
      }
    });

    map.on('click', 'ct-flight-lines', (e) => {
      const f = e.features?.[0];
      if (!f) return;
      const orig = f.properties.origin_code;
      const dest = f.properties.destination_code;
      const sampleFlight = (this.data.flights || []).find((fl) => fl.origin_code === orig && fl.destination_code === dest);
      const groupMatch = (this.data.groups || []).find((g) => g.origin_code === orig && g.destination_code === dest);
      if (sampleFlight) {
        this.highlightFlightSearch([sampleFlight], orig, dest);
        this.onMarkerClick({ kind: 'flight_info', data: sampleFlight, group: groupMatch || null });
      } else if (groupMatch) {
        this.onMarkerClick({ kind: 'flight', data: groupMatch });
      }
    });

    ['ct-group-points', 'ct-group-clusters', 'ct-cab-lines', 'ct-flight-lines'].forEach((lid) => {
      map.on('mouseenter', lid, () => { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', lid, () => { map.getCanvas().style.cursor = ''; });
    });

    // Smooth animated dash sequence for active flight connections
    if (this._dashTimer) clearInterval(this._dashTimer);
    const dashSeq = [
      [0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1],
      [2.5, 4, 0.5], [3, 4, 0], [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5],
    ];
    let step = 0;
    this._dashTimer = setInterval(() => {
      if (this.destroyed || !this.map || !this._ready || !this.layers.flights) return;
      if (!this.map.getLayer('ct-flight-lines')) return;
      try {
        this.map.setPaintProperty('ct-flight-lines', 'line-dasharray', dashSeq[step]);
        step = (step + 1) % dashSeq.length;
      } catch { /* style switching */ }
    }, 140);
  }

  _syncGeoJSONData() {
    const map = this.map;
    if (!map) return;

    // Flights (great-circle airport-to-airport connections across all of India)
    const flightFeatures = [];
    const seenRoutes = new Set();
    const cityMap = new Map((this.data.destinations || []).map((c) => [c.code, c]));

    for (const f of this.data.flights || []) {
      const orig = cityMap.get(f.origin_code);
      const dest = cityMap.get(f.destination_code);
      if (!orig || !dest) continue;
      const key = `${f.origin_code}-${f.destination_code}`;
      if (seenRoutes.has(key)) continue;
      seenRoutes.add(key);
      const isHl =
        (this.highlightedFlightCodes.has(f.origin_code) && this.highlightedFlightCodes.has(f.destination_code)) ||
        (this.highlightedFlightCodes.size === 1 && this.highlightedFlightCodes.has(f.destination_code));
      flightFeatures.push({
        type: 'Feature',
        properties: {
          kind: 'flight_sample',
          flight_id: f.id,
          origin_code: f.origin_code,
          destination_code: f.destination_code,
          route: `${f.origin_code} → ${f.destination_code}`,
          highlighted: isHl,
        },
        geometry: {
          type: 'LineString',
          coordinates: geodesicArc([orig.airport_lng, orig.airport_lat], [dest.airport_lng, dest.airport_lat]),
        },
      });
    }
    for (const g of this.data.groups || []) {
      const key = `${g.origin_code}-${g.destination_code}`;
      if (seenRoutes.has(key)) continue;
      seenRoutes.add(key);
      flightFeatures.push({
        type: 'Feature',
        properties: {
          kind: 'group_route',
          id: g.id,
          origin_code: g.origin_code,
          destination_code: g.destination_code,
          route: `${g.origin_code} → ${g.destination_code}`,
          highlighted: this.highlightedFlightCodes.has(g.destination_code) || this.highlightedGroupIds.has(g.id),
        },
        geometry: {
          type: 'LineString',
          coordinates: geodesicArc([g.origin_lng, g.origin_lat], [g.dest_lng, g.dest_lat]),
        },
      });
    }
    map.getSource('ct-flights')?.setData({ type: 'FeatureCollection', features: flightFeatures });

    // Cab road routes (ONLY real OSRM GeoJSON geometries — never fake straight lines!)
    const cabFeatures = [];
    for (const c of this.data.cabs || []) {
      const cached = this.cabRouteCache.get(c.id);
      if (cached?.geometry) {
        cabFeatures.push({
          type: 'Feature',
          properties: {
            id: c.id,
            area: c.destination_area,
            active: this.activeCabRouteId === c.id || this.highlightedCabIds.has(c.id),
            distance_km: cached.distance_km,
            duration_mins: cached.duration_mins,
          },
          geometry: cached.geometry,
        });
      }
    }
    map.getSource('ct-cabs')?.setData({ type: 'FeatureCollection', features: cabFeatures });

    // Group points (clustered)
    const groupFeatures = (this.data.groups || []).map((g) => ({
      type: 'Feature',
      properties: {
        id: g.id,
        title: g.title,
        members: g.member_count,
        recommended: this.layers.recommendations && (g.match_score || 0) >= 75,
        highlighted: this.highlightedGroupIds.has(g.id),
      },
      geometry: { type: 'Point', coordinates: [g.dest_lng, g.dest_lat] },
    }));
    map.getSource('ct-groups')?.setData({ type: 'FeatureCollection', features: groupFeatures });

    // Heatmap weighted by actual DB member counts + cab demand
    const heatFeatures = [
      ...(this.data.groups || []).map((g) => ({
        type: 'Feature',
        properties: { weight: Number(g.member_count || 1) },
        geometry: { type: 'Point', coordinates: [g.dest_lng, g.dest_lat] },
      })),
      ...(this.data.cabs || []).map((c) => ({
        type: 'Feature',
        properties: { weight: Number(c.seats_taken || 1) * 4 },
        geometry: { type: 'Point', coordinates: [c.dest_lng, c.dest_lat] },
      })),
      { type: 'Feature', properties: { weight: 18 }, geometry: { type: 'Point', coordinates: BLR_AIRPORT } },
    ];
    map.getSource('ct-heat')?.setData({ type: 'FeatureCollection', features: heatFeatures });

    // Clustered cab points
    const cabPts = (this.data.cabs || []).map((c) => ({
      type: 'Feature',
      properties: {
        id: c.id,
        area: c.destination_area,
        active: this.activeCabRouteId === c.id || this.highlightedCabIds.has(c.id),
      },
      geometry: { type: 'Point', coordinates: [c.dest_lng, c.dest_lat] },
    }));
    map.getSource('ct-cab-pts')?.setData({ type: 'FeatureCollection', features: cabPts });

    // Planned route & alternative routes
    if (this.planData?.primaryGeo) {
      map.getSource('ct-plan-main')?.setData({
        type: 'FeatureCollection',
        features: [{ type: 'Feature', properties: {}, geometry: this.planData.primaryGeo }],
      });
      map.getSource('ct-plan-alts')?.setData({
        type: 'FeatureCollection',
        features: (this.planData.altGeos || []).map((g) => ({ type: 'Feature', properties: {}, geometry: g })),
      });
    } else {
      map.getSource('ct-plan-main')?.setData(emptyFC());
      map.getSource('ct-plan-alts')?.setData(emptyFC());
    }
  }

  _applyLayerVisibility() {
    const map = this.map;
    if (!map) return;
    const setVis = (ids, on) => {
      ids.forEach((id) => {
        if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
      });
    };
    setVis(['ct-flight-glow', 'ct-flight-lines'], this.layers.flights);
    setVis(['ct-cab-glow', 'ct-cab-lines', 'ct-cab-clusters', 'ct-cab-cluster-count', 'ct-cab-pt'], this.layers.cabs);
    setVis(['ct-group-clusters', 'ct-group-cluster-count', 'ct-group-points'], this.layers.groups || this.layers.recommendations);
    setVis(['ct-heatmap'], this.layers.heatmap);
    this._renderDomMarkers();
  }

  _clearDomMarkers() {
    this.domMarkers.forEach((m) => m.remove());
    this.domMarkers = [];
  }

  _renderDomMarkers() {
    this._clearDomMarkers();
    if (!this.map || !this.lib || this.mode === 'ambient') return;

    // Kempegowda International Airport hub beacon
    this._addPin(BLR_AIRPORT, 'BLR', 'ct-pin-airport', 'Kempegowda International Airport (BLR)', () => {
      this.map.flyTo({ center: BLR_AIRPORT, zoom: 13.5, pitch: 58, duration: 900 });
      this.onMarkerClick({ kind: 'airport', data: { code: 'BLR', city: 'Bengaluru', airport: 'Kempegowda International Airport (BLR)' } });
    });

    // Bengaluru landmark pins when in dashboard or cabs view
    if (this.mode === 'dashboard' || this.mode === 'cabs') {
      for (const lm of this.data.landmarks || []) {
        if (lm.category === 'airport') continue;
        this._addPin([lm.lng, lm.lat], lm.short, 'ct-pin-landmark', lm.name, () => {
          this.map.flyTo({ center: [lm.lng, lm.lat], zoom: 14.1, pitch: 60, duration: 900 });
          this.onMarkerClick({ kind: 'landmark', data: lm });
        });
      }
    }

    // Interactive cab-sharing pins (labelled with area + seats + fare, not plain dots!)
    if (this.layers.cabs && (this.mode === 'dashboard' || this.mode === 'cabs')) {
      for (const c of this.data.cabs || []) {
        const active = this.activeCabRouteId === c.id || this.highlightedCabIds.has(c.id);
        const label = this.mode === 'cabs'
          ? `${c.destination_area.split(' ')[0]} • ${c.seats_available} open • ₹${c.per_person_if_joined}`
          : `${c.destination_area}`;
        this._addPin(
          [c.dest_lng, c.dest_lat],
          label,
          `ct-pin-cab ${active ? 'active' : ''}`,
          `${c.pickup_point} → ${c.destination_area} • ${c.seats_available} seat(s) open • ₹${c.per_person_if_joined} est.`,
          () => {
            this.selectCabRoute(c.id);
            this.onMarkerClick({ kind: 'cab', data: c });
          }
        );
        // When selected, also pinpoint the exact Pickup origin on the map
        if (active && this.mode === 'cabs') {
          this._addPin(
            [c.origin_lng, c.origin_lat],
            `Pickup: ${c.pickup_point}`,
            'ct-pin-airport active',
            `Pickup Point: ${c.pickup_point}`,
            () => {
              this.map.flyTo({ center: [c.origin_lng, c.origin_lat], zoom: 14.2, pitch: 58, duration: 850 });
            }
          );
        }
      }
    }

    // Popular destination / Indian Airport markers across all of India
    if (this.layers.destinations && this.mode === 'dashboard') {
      for (const d of this.data.destinations || []) {
        if (d.code === 'BLR') continue;
        this._addPin(
          [d.airport_lng, d.airport_lat],
          `${d.code}`,
          `ct-pin-dest ${this.highlightedFlightCodes.has(d.code) ? 'active' : ''}`,
          `${d.city} (${d.code}) — ${d.airport}`,
          () => {
            this.map.flyTo({ center: [d.airport_lng, d.airport_lat], zoom: 9.5, pitch: 45, duration: 1100 });
            const matched = this.data.groups.find((g) => g.destination_code === d.code);
            const fl = (this.data.flights || []).find((f) => f.destination_code === d.code || f.origin_code === d.code);
            if (fl) this.onMarkerClick({ kind: 'flight_info', data: fl, group: matched || null, airport: d });
            else if (matched) this.onMarkerClick({ kind: 'flight', data: matched });
            else this.onMarkerClick({ kind: 'destination', data: d });
          }
        );
      }
    }
  }

  _addPin(lngLat, text, cls, title, onClick) {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = `ct-map-pin ${cls}`;
    el.title = title;
    el.innerHTML = `<span class="ct-pin-dot"></span><span class="ct-pin-label">${text}</span>`;
    el.addEventListener('click', (e) => {
      e.stopPropagation();
      onClick();
    });
    const marker = new this.lib.Marker({ element: el, anchor: 'center' }).setLngLat(lngLat).addTo(this.map);
    this.domMarkers.push(marker);
  }

  async loadCabRoadRoutes(cabs) {
    await Promise.allSettled(
      cabs.map(async (c) => {
        if (this.cabRouteCache.has(c.id)) return;
        try {
          const url = `/api/map/route?from_lat=${c.origin_lat}&from_lng=${c.origin_lng}&to_lat=${c.dest_lat}&to_lng=${c.dest_lng}`;
          const res = await api.get(url);
          if (res.available && res.geometry) {
            this.cabRouteCache.set(c.id, res);
          }
        } catch {
          // Leave uncached rather than drawing fake straight-line road route
        }
      })
    );
    if (!this.destroyed) {
      this._syncGeoJSONData();
    }
  }

  async selectCabRoute(cabId) {
    const cab = this.data.cabs.find((c) => c.id === cabId);
    if (!cab || !this.map) return;
    this.activeCabRouteId = cabId;
    if (!this.cabRouteCache.has(cabId)) {
      try {
        const res = await api.get(
          `/api/map/route?from_lat=${cab.origin_lat}&from_lng=${cab.origin_lng}&to_lat=${cab.dest_lat}&to_lng=${cab.dest_lng}`
        );
        if (res.available && res.geometry) {
          this.cabRouteCache.set(cabId, res);
        } else {
          this.onRouteInfo({ cab, available: false, error: res.error || 'Live routing unavailable.' });
        }
      } catch (err) {
        this.onRouteInfo({ cab, available: false, error: err.message });
      }
    }
    const route = this.cabRouteCache.get(cabId);
    if (route) {
      this.onRouteInfo({ cab, available: true, ...route });
    }
    this._syncGeoJSONData();
    this._renderDomMarkers();

    // Smooth camera fit to the real cab route bounds
    const bounds = new this.lib.LngLatBounds([cab.origin_lng, cab.origin_lat], [cab.origin_lng, cab.origin_lat]);
    bounds.extend([cab.dest_lng, cab.dest_lat]);
    if (route?.geometry?.coordinates) {
      route.geometry.coordinates.forEach((pt) => bounds.extend(pt));
    }
    this.map.fitBounds(bounds, { padding: 70, pitch: 52, duration: 950, maxZoom: 13.5 });
  }

  setData({ groups = [], cabs = [], flights = [], destinations = [], landmarks = [] }) {
    this.data = { groups, cabs, flights, destinations, landmarks };
    if (this._ready) {
      this._syncGeoJSONData();
      this._renderDomMarkers();
      if (this.mode === 'cabs' && cabs.length) {
        this.loadCabRoadRoutes(cabs.slice(0, 6));
      }
    }
  }

  setLayers(nextLayers) {
    this.layers = { ...this.layers, ...nextLayers };
    this._applyLayerVisibility();
    this._syncGeoJSONData();
  }

  applyAiDirective({ layers, camera, highlight_group_ids = [], highlight_cab_ids = [], highlight_flight_codes = [] }) {
    this.highlightedGroupIds = new Set(highlight_group_ids);
    this.highlightedCabIds = new Set(highlight_cab_ids);
    this.highlightedFlightCodes = new Set(highlight_flight_codes);
    if (layers) this.layers = { ...this.layers, ...layers };
    this._applyLayerVisibility();
    this._syncGeoJSONData();
    this._renderDomMarkers();
    if (this.layers.cabs && this.data.cabs.length) {
      this.loadCabRoadRoutes(this.data.cabs.slice(0, 4));
    }
    if (camera && this.map) {
      this.map.flyTo({
        center: [camera.lng, camera.lat],
        zoom: camera.zoom ?? 11.8,
        pitch: camera.pitch ?? 55,
        bearing: camera.bearing ?? -18,
        duration: 1200,
      });
    }
  }

  setStyleMode(nextMode) {
    if (this.styleMode === nextMode || !this.map) return;
    this.styleMode = nextMode;
    this._ready = false;
    this.map.setStyle(this._resolveStyle());
  }

  flyTo(lat, lng, zoom = 13.5, pitch = 58) {
    if (!this.map) return;
    this.map.flyTo({ center: [lng, lat], zoom, pitch, duration: 1000 });
  }

  flyToSearchResult(item) {
    if (!this.map || !this.lib) return;
    if (this.searchMarker) this.searchMarker.remove();
    const el = document.createElement('div');
    el.className = 'ct-search-pin';
    el.innerHTML = `<span>${item.short || item.name}</span>`;
    this.searchMarker = new this.lib.Marker({ element: el, anchor: 'bottom' }).setLngLat([item.lng, item.lat]).addTo(this.map);
    this.flyTo(item.lat, item.lng, item.category === 'airport' ? 12.6 : 14.4, 58);
  }

  zoomIn() { this.map?.zoomIn({ duration: 300 }); }
  zoomOut() { this.map?.zoomOut({ duration: 300 }); }

  togglePitch() {
    if (!this.map) return;
    const p = this.map.getPitch();
    this.map.easeTo({ pitch: p > 25 ? 0 : 58, bearing: p > 25 ? 0 : -18, duration: 600 });
  }

  resetCamera() {
    if (!this.map) return;
    this.highlightedGroupIds.clear();
    this.highlightedCabIds.clear();
    this.highlightedFlightCodes.clear();
    this.activeCabRouteId = null;
    this._syncGeoJSONData();
    this._renderDomMarkers();
    if (this.mode === 'cabs') {
      this.map.flyTo({ center: [77.665, 13.02], zoom: 10.8, pitch: 54, bearing: -16, duration: 950 });
    } else {
      this.map.flyTo({ center: INDIA_CENTER, zoom: 4.45, pitch: 26, bearing: 0, duration: 950 });
    }
  }

  switchExperience(exp, cityCode = 'BLR') {
    if (!this.map) return;
    if (exp === 'cab_city') {
      const city = (this.data.destinations || []).find((c) => c.code === cityCode);
      const center = city ? [city.lng, city.lat] : BENGALURU_CENTER;
      this.setLayers({ flights: false, cabs: true, groups: false, destinations: false });
      this.map.flyTo({ center, zoom: 12.2, pitch: 58, bearing: -18, duration: 1100 });
      if (this.data.cabs.length) this.loadCabRoadRoutes(this.data.cabs.slice(0, 4));
    } else {
      this.setLayers({ flights: true, cabs: false, groups: true, destinations: true });
      this.map.flyTo({ center: INDIA_CENTER, zoom: 4.45, pitch: 26, bearing: 0, duration: 1100 });
    }
  }

  highlightFlightSearch(flights, originCode, destCode) {
    this.highlightedFlightCodes = new Set([originCode, destCode].filter(Boolean));
    if (flights && flights.length) {
      // Merge into data.flights if not present
      const existingIds = new Set((this.data.flights || []).map((f) => f.id));
      flights.forEach((f) => { if (!existingIds.has(f.id)) this.data.flights.push(f); });
    }
    this._syncGeoJSONData();
    this._renderDomMarkers();
    const cityMap = new Map((this.data.destinations || []).map((c) => [c.code, c]));
    const orig = cityMap.get(originCode);
    const dest = cityMap.get(destCode);
    if (orig && dest && this.map && this.lib) {
      const bounds = new this.lib.LngLatBounds([orig.airport_lng, orig.airport_lat], [orig.airport_lng, orig.airport_lat]);
      bounds.extend([dest.airport_lng, dest.airport_lat]);
      this.map.fitBounds(bounds, { padding: 90, pitch: 34, duration: 1000, maxZoom: 6.8 });
    }
  }

  fitIndiaFlights() {
    if (!this.map) return;
    this.map.flyTo({ center: INDIA_CENTER, zoom: 4.45, pitch: 26, bearing: 0, duration: 1100 });
  }

  locateUser(onDone = () => {}) {
    if (!navigator.geolocation) {
      onDone({ ok: false, error: 'Geolocation is not supported by this browser.' });
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lngLat = [pos.coords.longitude, pos.coords.latitude];
        if (this.userMarker) this.userMarker.remove();
        const el = document.createElement('div');
        el.className = 'ct-user-loc';
        this.userMarker = new this.lib.Marker({ element: el }).setLngLat(lngLat).addTo(this.map);
        this.map.flyTo({ center: lngLat, zoom: 14, pitch: 50, duration: 900 });
        onDone({ ok: true, lngLat });
      },
      (err) => {
        onDone({ ok: false, error: err.message || 'Location permission denied.' });
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  setPlannedRoute(plan) {
    this.planData = plan;
    this.planMarkers.forEach((m) => m.remove());
    this.planMarkers = [];
    if (this._ready) {
      this._syncGeoJSONData();
    }
    if (!plan || !this.map || !this.lib) return;

    const addPlanPin = (lngLat, label, bg, fg = '#080B12') => {
      const el = document.createElement('div');
      el.className = 'ct-search-pin';
      el.style.background = bg;
      el.style.color = fg;
      el.textContent = label;
      const m = new this.lib.Marker({ element: el, anchor: 'bottom' }).setLngLat(lngLat).addTo(this.map);
      this.planMarkers.push(m);
    };

    if (plan.origin) addPlanPin([plan.origin.lng, plan.origin.lat], `Pickup: ${plan.origin.short || plan.origin.name}`, '#D7FF45', '#080B12');
    if (plan.dest) addPlanPin([plan.dest.lng, plan.dest.lat], `Drop: ${plan.dest.short || plan.dest.name}`, '#3478F6', '#FFFFFF');
    (plan.waypoints || []).forEach((wp, i) => {
      addPlanPin([wp.lng, wp.lat], `Stop ${i + 1}: ${wp.name}`, '#9875FF', '#FFFFFF');
    });

    if (plan.origin && plan.dest) {
      const bounds = new this.lib.LngLatBounds([plan.origin.lng, plan.origin.lat], [plan.origin.lng, plan.origin.lat]);
      bounds.extend([plan.dest.lng, plan.dest.lat]);
      (plan.primaryGeo?.coordinates || []).forEach((pt) => bounds.extend(pt));
      this.map.fitBounds(bounds, { padding: 72, pitch: 54, duration: 950, maxZoom: 14 });
    }
  }

  toggleFullscreen(targetEl) {
    const el = targetEl || this.container;
    if (!document.fullscreenElement) {
      el.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  }

  _startAmbientSpin() {
    const spin = () => {
      if (this.destroyed || !this.map) return;
      this.map.setBearing((this.map.getBearing() + 0.08) % 360);
      this._spinRaf = requestAnimationFrame(spin);
    };
    this._spinRaf = requestAnimationFrame(spin);
  }

  _showStatus(msg) {
    let el = this.container.querySelector('.ct-map-status');
    if (!el) {
      el = document.createElement('div');
      el.className = 'ct-map-status glass';
      this.container.appendChild(el);
    }
    el.innerHTML = `<span class="boot-ring" style="width:18px;height:18px;position:relative;display:inline-block"></span><span>${msg}</span>`;
  }

  _showError(msg) {
    let el = this.container.querySelector('.ct-map-status');
    if (!el) {
      el = document.createElement('div');
      el.className = 'ct-map-status glass error';
      this.container.appendChild(el);
    }
    el.textContent = msg;
  }

  _clearStatus() {
    this.container.querySelector('.ct-map-status')?.remove();
  }

  destroy() {
    this.destroyed = true;
    if (this._spinRaf) cancelAnimationFrame(this._spinRaf);
    if (this._dashTimer) {
      clearInterval(this._dashTimer);
      this._dashTimer = null;
    }
    this._clearDomMarkers();
    this.planMarkers.forEach((m) => m.remove());
    this.planMarkers = [];
    if (this.userMarker) this.userMarker.remove();
    if (this.searchMarker) this.searchMarker.remove();
    if (this.map) {
      try { this.map.remove(); } catch { /* ignore */ }
      this.map = null;
    }
  }
}

function emptyFC() {
  return { type: 'FeatureCollection', features: [] };
}
