/* LIA architecture plan: views, diagram engine, inspector, search.
   The page carries its own data (scripts/audit/architecture_plan.py): the living
   maps, the inventories and counts measured in the repository, and the plans,
   whose every path and symbol was checked and whose every unit is claimed. */
(() => {
  'use strict';
  const PAYLOAD = JSON.parse(document.getElementById('plan-data').textContent);
  const D = PAYLOAD.data;
  const P = PAYLOAD.plans;
  // Exposed for the two checks of the page (scripts/audit/architecture_plan_smoke.mjs and
  // architecture_plan_layout.mjs), which compare what is drawn with what the data holds.
  window.LIA_DATA = D;
  window.LIA_PLANS = P;
  const SVGNS = 'http://www.w3.org/2000/svg';
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const r1 = v => Math.round(v * 10) / 10;
  const pad = n => String(n).padStart(3, '0');
  // What a reader types meets what the page writes: no accent, one apostrophe, one space.
  const norm = text =>
    String(text)
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[\u2018\u2019]/g, "'")
      .replace(/[\u00a0\u202f]/g, ' ')
      .toLowerCase();
  const frDate = iso => (iso ? iso.split('-').reverse().join('/') : '');
  const reducedMotion = window.matchMedia
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false;

  // ------------------------------------------------------------ DOM helpers
  function append(el, kids) {
    for (const kid of kids) {
      if (kid == null || kid === false || kid === '') continue;
      if (Array.isArray(kid)) append(el, kid);
      else el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
  }
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value == null || value === false) continue;
      if (key === 'class') el.className = value;
      else if (key === 'text') el.textContent = value;
      else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
      else el.setAttribute(key, value);
    }
    append(el, kids);
    return el;
  }
  function s(tag, attrs) {
    const el = document.createElementNS(SVGNS, tag);
    for (const [key, value] of Object.entries(attrs || {})) el.setAttribute(key, value);
    return el;
  }
  function icon(name, size = 16) {
    const el = s('svg', {
      class: 'ic',
      width: size,
      height: size,
      viewBox: '0 0 24 24',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': 2,
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
      'aria-hidden': 'true',
    });
    for (const [tag, attrs] of D.icons[name] || D.icons['circle-dot'] || [])
      el.append(s(tag, attrs));
    return el;
  }
  const tone = name => '--tone:var(--tone-' + name + ')';

  // ---------------------------------------------------------------- indexes
  const layerById = new Map(D.layers.map(l => [l.id, l]));
  const groupById = new Map(D.groups.map(g => [g.id, g]));
  const bricks = new Map();
  for (const b of D.bricks) bricks.set(b.id, { ...b, kind: 't', band: b.layer });
  for (const b of D.fbricks)
    bricks.set(b.id, { ...b, kind: 'f', band: b.group, stack: [], paths: [], gone: [], infra: [] });
  const bandOf = b => (b.kind === 't' ? layerById.get(b.band) : groupById.get(b.band));
  const users = new Map();
  for (const b of bricks.values())
    for (const dep of b.deps) {
      if (!users.has(dep)) users.set(dep, []);
      users.get(dep).push(b.id);
    }
  const adrByNum = new Map(D.adrs.map(a => [a.n, a]));
  const adrsOf = new Map();
  for (const a of D.adrs)
    for (const id of [...a.t, ...a.f]) {
      if (!adrsOf.has(id)) adrsOf.set(id, []);
      adrsOf.get(id).push(a);
    }
  for (const list of adrsOf.values()) list.sort((x, y) => y.n - x.n);
  const themeById = new Map(D.themes.map(t => [t.id, t]));
  const planById = new Map(P.plans.map(p => [p.id, p]));
  const views = new Map();
  for (const v of P.staticViews) views.set(v.id, { ...v, type: v.id });
  for (const p of P.plans) views.set(p.id, { ...p, type: 'plan' });
  views.set(P.doctrine.id, { ...P.doctrine, type: 'doctrine' });
  const nodeBricks = node => [...(node.brick ? [node.brick] : []), ...(node.bricks || [])];
  const plansOf = new Map(); // brick -> plans that claim or draw it
  const claim = (brickId, planId) => {
    if (!plansOf.has(brickId)) plansOf.set(brickId, []);
    if (!plansOf.get(brickId).includes(planId)) plansOf.get(brickId).push(planId);
  };
  for (const p of P.plans) {
    for (const id of p.bricks) claim(id, p.id);
    for (const dg of p.diagrams)
      for (const node of dg.nodes) for (const id of nodeBricks(node)) claim(id, p.id);
  }
  const claimedBy = new Map();
  for (const b of bricks.values())
    for (const d of b.domains || []) {
      if (!claimedBy.has(d)) claimedBy.set(d, []);
      claimedBy.get(d).push(b.id);
    }
  const carriedBy = new Map();
  for (const b of D.bricks)
    for (const m of b.infra || []) {
      if (!carriedBy.has(m)) carriedBy.set(m, []);
      carriedBy.get(m).push(b.id);
    }
  const domainByName = new Map(D.domains.map(d => [d.n, d]));
  const infraByName = new Map(D.infra.map(m => [m.n, m]));
  const tableByName = new Map(D.tables.map(t => [t.n, t]));
  const referencedBy = new Map();
  for (const t of D.tables)
    for (const fk of t.fk) {
      if (!referencedBy.has(fk)) referencedBy.set(fk, []);
      referencedBy.get(fk).push(t.n);
    }
  const slugOf = id => 'b-' + id.replace(/[._]/g, '-');
  const brickBySlug = new Map([...bricks.keys()].map(id => [slugOf(id), id]));
  const mapKind = view => (view === 'briques' ? 't' : view === 'fonctions' ? 'f' : null);
  const mapViewOf = b => (b.kind === 't' ? 'briques' : 'fonctions');
  const HOME = P.master;

  // ------------------------------------------------------------------ state
  const state = {
    view: null,
    sel: null,
    journey: { t: '', f: '' },
    step: 0,
    playing: false,
    scenario: {},
    filters: {},
    look: 'light',
  };
  let pending = null;
  let timer = null;
  let diagrams = [];
  let player = null;

  const app = $('#app');
  const main = $('#main');
  const insp = $('#insp');
  const rail = $('#rail');
  const scrim = $('#scrim');
  const q = $('#q');
  const results = $('#results');
  const narrowInsp = window.matchMedia
    ? window.matchMedia('(max-width: 1240px)')
    : { matches: false };

  function setHash(name) {
    if (decodeURIComponent(location.hash.slice(1)) === name) route();
    else location.hash = name;
  }
  function openInspector() {
    if (narrowInsp.matches || app.classList.contains('wide')) app.classList.add('insp-open');
    if (narrowInsp.matches) scrim.hidden = false;
  }
  function closeDrawers() {
    app.classList.remove('insp-open', 'rail-open');
    scrim.hidden = true;
  }
  function pick(sel) {
    state.sel = sel;
    applySelection();
    openInspector();
  }
  function pickBrick(id) {
    const b = bricks.get(id);
    state.sel = { kind: 'brick', id };
    if (mapKind(state.view) === b.kind) setHash(slugOf(id));
    else applySelection();
    openInspector();
  }
  function toggleBrick(id) {
    const same = state.sel && state.sel.kind === 'brick' && state.sel.id === id;
    if (!same) return pickBrick(id);
    state.sel = null;
    if (mapKind(state.view) === bricks.get(id).kind) setHash(state.view);
    else applySelection();
  }
  function showAdr(n) {
    if (state.view === 'decisions') setHash('adr-' + n);
    else pick({ kind: 'adr', n });
  }
  function jump(view, sel) {
    if (state.view === view) pick(sel);
    else {
      pending = sel;
      setHash(view);
      openInspector();
    }
  }

  // ----------------------------------------------------------------- router
  function route() {
    let raw = decodeURIComponent((location.hash || '').replace(/^#/, ''));
    if (P.aliases[raw]) raw = P.aliases[raw];
    let view = HOME;
    let sel = null;
    if (brickBySlug.has(raw)) {
      const b = bricks.get(brickBySlug.get(raw));
      view = mapViewOf(b);
      sel = { kind: 'brick', id: b.id };
    } else if (/^adr-\d+$/.test(raw) && adrByNum.has(Number(raw.slice(4)))) {
      view = 'decisions';
      sel = { kind: 'adr', n: Number(raw.slice(4)) };
    } else if (views.has(raw)) {
      view = raw;
    }
    const changed = view !== state.view;
    state.view = view;
    if (changed) {
      stopPlay();
      state.sel = sel || pending;
      pending = null;
      renderView();
    } else if (sel) {
      state.sel = sel;
    } else if (
      raw === view &&
      state.sel &&
      (state.sel.kind === 'adr' || (state.sel.kind === 'brick' && mapKind(view)))
    ) {
      state.sel = null;
    }
    applySelection();
    updateNav();
    if (changed && state.sel) revealSelection();
  }
  function updateNav() {
    $$('.rail-i', rail).forEach(a => {
      if (a.dataset.view === state.view) {
        a.setAttribute('aria-current', 'page');
        if (a.scrollIntoView) a.scrollIntoView({ block: 'nearest' });
      } else a.removeAttribute('aria-current');
    });
  }
  const selKey = sel =>
    !sel
      ? null
      : sel.kind === 'adr'
        ? 'adr:' + sel.n
        : sel.kind === 'domain'
          ? 'dom:' + sel.name
          : sel.kind === 'module'
            ? 'mod:' + sel.name
            : sel.kind === 'table'
              ? 'tbl:' + sel.name
              : sel.kind === 'package'
                ? 'pkg:' + sel.name
                : sel.kind === 'core'
                  ? 'core:' + sel.name
                  : null;
  function revealSelection() {
    const sel = state.sel;
    let el = null;
    if (sel.kind === 'brick') el = tile(sel.id);
    else if (sel.kind === 'node') el = $('.dn[data-key="' + sel.key + '"]', main);
    else if (selKey(sel)) el = $('.row[data-key="' + selKey(sel) + '"]', main);
    if (el && el.scrollIntoView) el.scrollIntoView({ block: 'center' });
  }
  const tile = id =>
    $('#map-canvas .tile[data-id="' + id + '"]') || $('.tile[data-id="' + id + '"]', main);

  function renderView() {
    const v = views.get(state.view);
    diagrams = [];
    player = null;
    main.replaceChildren();
    main.scrollTop = 0;
    app.classList.toggle('wide', !!v.wide);
    if (!v.wide && !narrowInsp.matches) app.classList.remove('insp-open');
    const render = {
      briques: () => renderMap('t', v),
      fonctions: () => renderMap('f', v),
      plan: () => renderPlan(v),
      doctrine: () => renderDoctrine(v),
      domaines: () => renderDomains(v),
      paquets: () => renderPackages(v),
      modules: () => renderModules(v),
      socle: () => renderCore(v),
      tables: () => renderTables(v),
      services: () => renderServices(v),
      taches: () => renderJobs(v),
      decisions: () => renderDecisions(v),
      couverture: () => renderCoverage(v),
    };
    render[v.type]();
  }

  // ----------------------------------------------------------- shared parts
  function viewHead(v) {
    return h(
      'header',
      { class: 'view-head' },
      h('span', { class: 'tone-ic' }, icon(v.icon, 18)),
      h('div', null, h('h1', { text: v.title }), h('p', { text: v.lede }))
    );
  }
  function factsBar(pairs) {
    if (!pairs || !pairs.length) return null;
    return h(
      'div',
      { class: 'facts' },
      pairs.map(f => h('div', { class: 'fact' }, h('b', { text: f.v }), h('span', { text: f.l })))
    );
  }
  function secHead(iconName, title, count) {
    return h(
      'h2',
      { class: 'sec-h' },
      icon(iconName, 16),
      title,
      count != null && h('span', { class: 'sec-n', text: String(count) })
    );
  }
  function copyBtn(text, label) {
    const btn = h(
      'button',
      { class: 'icon-btn is-sm', type: 'button', 'aria-label': label, title: label },
      icon('copy', 14)
    );
    btn.addEventListener('click', event => {
      event.stopPropagation();
      const done = ok => {
        btn.replaceChildren(icon(ok ? 'check' : 'x', 14));
        setTimeout(() => btn.replaceChildren(icon('copy', 14)), 1400);
      };
      try {
        navigator.clipboard.writeText(text).then(
          () => done(true),
          () => done(false)
        );
      } catch (err) {
        done(false);
      }
    });
    return btn;
  }
  function repoLink(path) {
    return h(
      'a',
      {
        class: 'icon-btn is-sm',
        href: D.meta.repo + path,
        'aria-label': 'Ouvrir ' + path + ' sur GitHub',
        title: 'Ouvrir sur GitHub',
      },
      icon('external-link', 14)
    );
  }
  function doorEl(text, file) {
    return h(
      'span',
      { class: 'door' },
      h('code', { text }),
      copyBtn(file || text, file ? 'Copier le chemin' : 'Copier le nom'),
      file && repoLink(file)
    );
  }
  function pathEl(path) {
    return h(
      'div',
      { class: 'path' },
      h('code', { text: path }),
      copyBtn(path, 'Copier le chemin'),
      repoLink(path)
    );
  }
  function adrChip(n) {
    const a = adrByNum.get(n);
    return h(
      'button',
      { class: 'adr', type: 'button', title: a ? a.title : '', onclick: () => showAdr(n) },
      'ADR-' + pad(n)
    );
  }
  function brickChip(id) {
    const b = bricks.get(id);
    if (!b) return null;
    return h(
      'button',
      { class: 'chip', type: 'button', style: tone(bandOf(b).tone), onclick: () => pickBrick(id) },
      icon(b.icon, 12),
      b.name
    );
  }
  function planChip(id) {
    const v = views.get(id);
    if (!v) return null;
    return h('a', { class: 'chip', href: '#' + id }, icon(v.icon, 12), v.nav);
  }
  function tileEl(b) {
    return h(
      'button',
      {
        class: 'tile',
        type: 'button',
        'data-id': b.id,
        'aria-pressed': 'false',
        style: tone(bandOf(b).tone),
        onclick: () => toggleBrick(b.id),
      },
      icon(b.icon, 16),
      h('span', { text: b.name })
    );
  }

  // -------------------------------------------------------------- brick maps
  const LAYOUT = {
    t: {
      rows: [
        ['l.clients'],
        ['l.edge'],
        ['l.api', 'l.background'],
        ['l.agents'],
        ['l.models', 'l.integrations'],
        ['l.data'],
      ],
      side: ['l.observability', 'l.delivery'],
    },
    f: {
      rows: [['g.converse'], ['g.remember', 'g.know'], ['g.act'], ['g.initiative'], ['g.voice']],
      side: ['g.trust'],
    },
  };
  function bandEl(band, list) {
    const plan = P.layerPlan[band.id];
    return h(
      'section',
      { class: 'band', style: tone(band.tone), 'aria-labelledby': 'bh-' + band.id },
      h(
        'header',
        { class: 'band-h' },
        h('span', { class: 'tone-ic' }, icon(band.icon, 18)),
        h(
          'div',
          { class: 'band-tt' },
          h(
            'h2',
            { id: 'bh-' + band.id },
            band.name,
            h('span', { class: 'band-n', text: String(list.length) })
          ),
          h('p', { text: band.summary })
        ),
        plan &&
          h(
            'a',
            {
              class: 'link-btn',
              href: '#' + plan,
              'aria-label': 'Sous-architecture : ' + views.get(plan).title,
            },
            'Sous-architecture',
            icon('chevron-right', 14)
          )
      ),
      h('div', { class: 'tiles' }, list.map(tileEl))
    );
  }
  function renderMap(kind, v) {
    const isT = kind === 't';
    const bands = isT ? layerById : groupById;
    const items = [...bricks.values()].filter(b => b.kind === kind);
    const of = id => items.filter(b => b.band === id);
    const flows = isT ? D.flows : D.fflows;
    const C = D.meta.counts;
    const facts = isT
      ? [
          { v: C.layers, l: 'couches' },
          { v: C.tech_bricks, l: 'briques techniques' },
          { v: C.flows, l: 'parcours' },
        ]
      : [
          { v: C.groups, l: 'familles' },
          { v: C.func_bricks, l: 'briques fonctionnelles' },
          { v: C.fflows, l: 'parcours' },
        ];
    const select = h(
      'select',
      { id: 'journey-' + kind, onchange: event => setJourney(kind, event.target.value) },
      h('option', { value: '', text: 'Aucun parcours' }),
      flows.map(f => h('option', { value: f.id, text: f.name }))
    );
    select.value = state.journey[kind] || '';
    const bar = h(
      'div',
      { class: 'bar' },
      h(
        'div',
        { class: 'field' },
        h('label', { for: 'journey-' + kind }, icon('route', 14), 'Parcours'),
        select
      ),
      h(
        'div',
        { class: 'legend' },
        h('span', null, h('i'), 's\u2019appuie sur'),
        h('span', null, h('i', { class: 'dash' }), 'en d\u00e9pend')
      )
    );
    const layout = LAYOUT[kind];
    const mainCol = h('div', { class: 'map-main' });
    layout.rows.forEach((row, i) => {
      const cols = row.map(id => 'minmax(0,' + Math.max(4, of(id).length) + 'fr)').join(' ');
      mainCol.append(
        h(
          'div',
          { class: 'map-row', style: '--cols:' + cols },
          row.map(id => bandEl(bands.get(id), of(id)))
        )
      );
      if (i < layout.rows.length - 1) {
        const label = row.map(id => P.connectors[id]).find(Boolean);
        mainCol.append(
          h(
            'div',
            { class: 'flowlink' },
            icon('arrow-down', 14),
            label && h('span', { text: label })
          )
        );
      }
    });
    const side = h(
      'div',
      { class: 'map-side' },
      layout.side.map(id => bandEl(bands.get(id), of(id)))
    );
    const canvas = h(
      'div',
      { class: 'map-canvas', id: 'map-canvas' },
      h('div', { class: 'map-grid' }, mainCol, side)
    );
    append(main, [viewHead(v), factsBar(facts), bar, canvas]);
    if (state.journey[kind]) renderJourney();
  }
  const center = b => ({ x: b.x + b.w / 2, y: b.y + b.h / 2 });
  function edgePoint(box, toward) {
    const c = center(box);
    const dx = toward.x - c.x;
    const dy = toward.y - c.y;
    if (!dx && !dy) return c;
    const k = Math.min(
      dx ? (box.w / 2 + 3) / Math.abs(dx) : Infinity,
      dy ? (box.h / 2 + 3) / Math.abs(dy) : Infinity
    );
    return { x: c.x + dx * k, y: c.y + dy * k };
  }
  function arrow(tip, dir, cls, len = 8, half = 4) {
    const d = Math.hypot(dir.x, dir.y) || 1;
    const ux = dir.x / d;
    const uy = dir.y / d;
    const bx = tip.x - ux * len;
    const by = tip.y - uy * len;
    return s('polygon', {
      class: cls,
      points:
        r1(tip.x) +
        ',' +
        r1(tip.y) +
        ' ' +
        r1(bx - uy * half) +
        ',' +
        r1(by + ux * half) +
        ' ' +
        r1(bx + uy * half) +
        ',' +
        r1(by - ux * half),
    });
  }
  function currentFlow() {
    const kind = mapKind(state.view);
    if (!kind || !state.journey[kind]) return null;
    return (kind === 't' ? D.flows : D.fflows).find(f => f.id === state.journey[kind]) || null;
  }
  function drawOverlay() {
    const canvas = $('#map-canvas');
    if (!canvas) return;
    let ov = $('.map-ov', canvas);
    if (!ov) {
      ov = s('svg', { class: 'map-ov', 'aria-hidden': 'true' });
      canvas.append(ov);
    }
    ov.replaceChildren();
    const base = canvas.getBoundingClientRect();
    const box = id => {
      const el = tile(id);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height };
    };
    const flow = currentFlow();
    if (flow) {
      for (let i = 1; i < flow.steps.length; i++) {
        if (flow.steps[i].b === flow.steps[i - 1].b) continue;
        const A = box(flow.steps[i - 1].b);
        const B = box(flow.steps[i].b);
        if (!A || !B) continue;
        const p0 = edgePoint(A, center(B));
        const p1 = edgePoint(B, center(A));
        const done = i <= state.step;
        ov.append(
          s('path', {
            class: 'trail' + (done ? '' : ' ahead'),
            d: 'M' + r1(p0.x) + ',' + r1(p0.y) + ' L' + r1(p1.x) + ',' + r1(p1.y),
          })
        );
        if (done) ov.append(arrow(p1, { x: p1.x - p0.x, y: p1.y - p0.y }, 'tip', 10, 5));
      }
      return;
    }
    const sel = state.sel;
    if (!sel || sel.kind !== 'brick') return;
    const b = bricks.get(sel.id);
    if (b.kind !== mapKind(state.view)) return;
    const A = box(b.id);
    if (!A) return;
    const link = (from, to, incoming) => {
      const p0 = edgePoint(from, center(to));
      const p1 = edgePoint(to, center(from));
      const dx = p1.x - p0.x;
      const dy = p1.y - p0.y;
      const len = Math.hypot(dx, dy) || 1;
      const bend = Math.min(34, len * 0.12);
      const cx = (p0.x + p1.x) / 2 - (dy / len) * bend;
      const cy = (p0.y + p1.y) / 2 + (dx / len) * bend;
      ov.append(
        s('path', {
          class: 'dep' + (incoming ? ' in' : ''),
          d:
            'M' +
            r1(p0.x) +
            ',' +
            r1(p0.y) +
            ' Q' +
            r1(cx) +
            ',' +
            r1(cy) +
            ' ' +
            r1(p1.x) +
            ',' +
            r1(p1.y),
        })
      );
      ov.append(arrow(p1, { x: p1.x - cx, y: p1.y - cy }, 'tip' + (incoming ? ' in' : '')));
    };
    for (const dep of b.deps) {
      const B = box(dep);
      if (B) link(A, B, false);
    }
    for (const user of users.get(b.id) || []) {
      const U = box(user);
      if (U) link(U, A, true);
    }
  }

  // ------------------------------------------------- journeys on a brick map
  function setJourney(kind, id) {
    stopPlay();
    state.journey[kind] = id;
    state.step = 0;
    renderJourney();
  }
  function stopPlay() {
    state.playing = false;
    if (timer) clearInterval(timer);
    timer = null;
    diagrams.forEach(ctl => ctl.stop && ctl.stop());
  }
  function setStep(i) {
    const flow = currentFlow();
    if (!flow) return;
    state.step = Math.max(0, Math.min(flow.steps.length - 1, i));
    if (state.step === flow.steps.length - 1) stopPlay();
    renderJourney();
  }
  function togglePlay() {
    const flow = currentFlow();
    if (!flow) return;
    if (state.playing) stopPlay();
    else {
      if (state.step >= flow.steps.length - 1) state.step = 0;
      state.playing = true;
      timer = setInterval(() => setStep(state.step + 1), 2600);
    }
    renderJourney();
  }
  function playerEl(handlers) {
    const play = h('button', { class: 'btn-primary', type: 'button', onclick: handlers.toggle });
    const count = h('span', { class: 'player-n' });
    const name = h('b');
    const text = h('span');
    const root = h(
      'div',
      { class: 'player', role: 'region', 'aria-label': 'Parcours' },
      h(
        'div',
        { class: 'player-b' },
        h(
          'button',
          {
            class: 'icon-btn',
            type: 'button',
            'aria-label': '\u00c9tape pr\u00e9c\u00e9dente',
            onclick: handlers.prev,
          },
          icon('skip-back', 16)
        ),
        play,
        h(
          'button',
          {
            class: 'icon-btn',
            type: 'button',
            'aria-label': '\u00c9tape suivante',
            onclick: handlers.next,
          },
          icon('skip-forward', 16)
        )
      ),
      count,
      h('div', { class: 'player-t', 'aria-live': 'polite' }, name, text),
      h(
        'button',
        {
          class: 'icon-btn is-sm',
          type: 'button',
          style: 'margin-left:auto',
          'aria-label': 'Fermer le parcours',
          onclick: handlers.close,
        },
        icon('x', 16)
      )
    );
    return {
      root,
      set(playing, i, total, title, body) {
        play.replaceChildren(icon(playing ? 'pause' : 'play', 16));
        play.setAttribute('aria-label', playing ? 'Mettre en pause' : 'Lire le parcours');
        count.textContent = i + 1 + ' / ' + total;
        name.textContent = title;
        text.textContent = body;
      },
    };
  }
  function renderJourney() {
    const kind = mapKind(state.view);
    const canvas = $('#map-canvas');
    if (!kind || !canvas) return;
    const flow = currentFlow();
    $$('.steps', canvas).forEach(el => el.remove());
    $$('.tile', canvas).forEach(el => el.classList.remove('in-flow', 'is-step'));
    canvas.classList.toggle('has-flow', !!flow);
    if (!flow) {
      if (player) player.root.remove();
      player = null;
      applySelection();
      return;
    }
    const at = new Map();
    flow.steps.forEach((step, i) => {
      if (!at.has(step.b)) at.set(step.b, []);
      at.get(step.b).push(i);
    });
    for (const [id, idxs] of at) {
      const el = tile(id);
      if (!el) continue;
      el.classList.add('in-flow');
      el.append(
        h(
          'span',
          { class: 'steps', 'aria-hidden': 'true' },
          idxs.map(i => h('b', { class: i <= state.step ? 'done' : null, text: String(i + 1) }))
        )
      );
    }
    const cur = flow.steps[state.step];
    const curTile = tile(cur.b);
    if (curTile) curTile.classList.add('is-step');
    if (!player) {
      player = playerEl({
        toggle: togglePlay,
        prev: () => {
          stopPlay();
          setStep(state.step - 1);
        },
        next: () => {
          stopPlay();
          setStep(state.step + 1);
        },
        close: () => {
          const sel = $('#journey-' + kind);
          if (sel) sel.value = '';
          setJourney(kind, '');
        },
      });
      main.append(player.root);
    }
    player.set(state.playing, state.step, flow.steps.length, bricks.get(cur.b).name, cur.t);
    state.sel = { kind: 'brick', id: cur.b };
    applySelection();
    if (curTile && curTile.scrollIntoView)
      curTile.scrollIntoView({ block: 'nearest', behavior: reducedMotion ? 'auto' : 'smooth' });
  }

  // ---------------------------------------------------------------- selection
  function applySelection() {
    const sel = state.sel;
    const brickId = sel && sel.kind === 'brick' ? sel.id : null;
    $$('.tile', main).forEach(el => {
      el.setAttribute('aria-pressed', el.dataset.id === brickId ? 'true' : 'false');
      el.classList.remove('is-dep', 'is-user');
    });
    const canvas = $('#map-canvas');
    if (canvas) {
      const kind = mapKind(state.view);
      const b = brickId ? bricks.get(brickId) : null;
      const on = !!b && b.kind === kind && !state.journey[kind];
      canvas.classList.toggle('has-sel', on);
      if (on) {
        for (const dep of b.deps) {
          const el = tile(dep);
          if (el) el.classList.add('is-dep');
        }
        for (const user of users.get(b.id) || []) {
          const el = tile(user);
          if (el) el.classList.add('is-user');
        }
      }
      drawOverlay();
    }
    const nodeKey = sel && sel.kind === 'node' ? sel.key : null;
    $$('.dn', main).forEach(el =>
      el.setAttribute('aria-pressed', el.dataset.key === nodeKey ? 'true' : 'false')
    );
    diagrams.forEach(ctl => ctl.paint());
    const rowKey = selKey(sel);
    $$('.row[data-key]', main).forEach(el => {
      const on = el.dataset.key === rowKey;
      if (el.tagName === 'BUTTON') el.setAttribute('aria-pressed', on ? 'true' : 'false');
      else el.classList.toggle('is-sel', on);
    });
    renderInspector();
  }

  // ---------------------------------------------------------------- diagrams
  function geometry(A, B, e, pair) {
    let frm = e.frm;
    let to = e.to;
    const ca = center(A);
    const cb = center(B);
    if (!frm || !to) {
      const overlap = Math.min(A.x + A.w, B.x + B.w) - Math.max(A.x, B.x);
      if (overlap > Math.min(A.w, B.w) * 0.5) {
        frm = cb.y > ca.y ? 'b' : 't';
        to = cb.y > ca.y ? 't' : 'b';
      } else {
        frm = cb.x > ca.x ? 'r' : 'l';
        to = cb.x > ca.x ? 'l' : 'r';
      }
    }
    const anchor = (R, side, f) =>
      side === 't'
        ? { x: R.x + R.w * f, y: R.y }
        : side === 'b'
          ? { x: R.x + R.w * f, y: R.y + R.h }
          : side === 'l'
            ? { x: R.x, y: R.y + R.h * f }
            : { x: R.x + R.w, y: R.y + R.h * f };
    const p0 = anchor(A, frm, e.fx == null ? 0.5 : e.fx);
    const p3 = anchor(B, to, e.tx == null ? 0.5 : e.tx);
    const horizontal = frm === 'l' || frm === 'r';
    if (pair) {
      if (horizontal) {
        p0.y += pair;
        p3.y += pair;
      } else {
        p0.x += pair;
        p3.x += pair;
      }
    }
    let c1;
    let c2;
    const vert = side => side === 't' || side === 'b';
    if (e.arc) {
      // Both control points sit on one level, beyond the farther anchor, so the arc clears what lies between.
      const lift = e.arc * 1.34;
      const level = frm === 't' ? Math.min(p0.y, p3.y) - lift : Math.max(p0.y, p3.y) + lift;
      c1 = { x: p0.x, y: level };
      c2 = { x: p3.x, y: level };
    } else if (vert(frm) !== vert(to)) {
      // A corner: leave along one axis, arrive along the other.
      const dy = Math.max(18, Math.abs(p3.y - p0.y) * 0.6);
      const dx = Math.max(18, Math.abs(p3.x - p0.x) * 0.6);
      const out = (side, p, d1, d2) =>
        side === 't'
          ? { x: p.x, y: p.y - d1 }
          : side === 'b'
            ? { x: p.x, y: p.y + d1 }
            : side === 'l'
              ? { x: p.x - d2, y: p.y }
              : { x: p.x + d2, y: p.y };
      c1 = out(frm, p0, dy, dx);
      c2 = out(to, p3, dy, dx);
    } else if (horizontal) {
      const d = Math.max(22, Math.abs(p3.x - p0.x) * 0.5);
      const sgn = frm === 'r' ? 1 : -1;
      c1 = { x: p0.x + sgn * d, y: p0.y };
      c2 = { x: p3.x - sgn * d, y: p3.y };
    } else {
      const d = Math.max(16, Math.abs(p3.y - p0.y) * 0.5);
      const sgn = frm === 'b' ? 1 : -1;
      c1 = { x: p0.x, y: p0.y + sgn * d };
      c2 = { x: p3.x, y: p3.y - sgn * d };
    }
    return { p0, c1, c2, p3, horizontal };
  }
  function bezier(g, t) {
    const u = 1 - t;
    const k0 = u * u * u;
    const k1 = 3 * u * u * t;
    const k2 = 3 * u * t * t;
    const k3 = t * t * t;
    return {
      x: k0 * g.p0.x + k1 * g.c1.x + k2 * g.c2.x + k3 * g.p3.x,
      y: k0 * g.p0.y + k1 * g.c1.y + k2 * g.c2.y + k3 * g.p3.y,
    };
  }
  function journeysOf(dg) {
    if (!dg.journeys) return [];
    const where = new Map();
    for (const node of dg.nodes)
      for (const id of nodeBricks(node)) if (!where.has(id)) where.set(id, node.id);
    return (dg.journeys === 't' ? D.flows : D.fflows).map(f => ({
      id: f.id,
      t: f.name,
      note: f.summary,
      steps: f.steps
        .filter(st => where.has(st.b))
        .map(st => ({ node: where.get(st.b), brick: st.b, t: st.t })),
    }));
  }
  function figureEl(plan, dg, di) {
    const key = plan.id + ':' + di;
    const NW = dg.nw || 174;
    const GX = dg.gx || 88;
    const GY = dg.gy || 96;
    const TOP = dg.top || 46;
    const outer = dg.zones.some(zn => zn.outer);
    const PX = outer ? 34 : 18;
    const PB = outer ? 40 : 22;
    const COL = NW + GX;
    const W = r1(PX * 2 + Math.max(...dg.nodes.map(n => n.c)) * COL + NW);
    const stage = h('div', { class: 'stage', style: 'width:' + W + 'px' });
    const edgesSvg = s('svg', { class: 'edges', width: W, height: 10, 'aria-hidden': 'true' });
    const labelsSvg = s('svg', { class: 'labels', width: W, height: 10, 'aria-hidden': 'true' });
    const zoned = new Set(dg.zones.filter(zn => !zn.outer).flatMap(zn => zn.nodes));
    const nodeEls = new Map();
    const scenarios = [...dg.scenarios, ...journeysOf(dg)];
    const ctl = {
      key,
      scn: state.scenario[key] || '',
      step: 0,
      playing: false,
      timer: null,
      zoom: 1,
      edgeEls: [],
      height: 0,
    };

    const hover = (id, on) => {
      for (const item of ctl.edgeEls) {
        if (item.e.a !== id && item.e.b !== id) continue;
        item.grp.classList.toggle('hov', on);
        if (item.lab) item.lab.classList.toggle('hov', on);
      }
    };
    for (const n of dg.nodes) {
      const nodeKey = key + ':' + n.id;
      const el = h(
        'button',
        {
          class: 'dn' + (n.kind ? ' dn--' + n.kind : '') + (zoned.has(n.id) ? ' in-zone' : ''),
          type: 'button',
          'data-id': n.id,
          'data-key': nodeKey,
          'aria-pressed': 'false',
          style:
            'left:' + r1(PX + n.c * COL) + 'px;top:' + r1(TOP + n.r * GY) + 'px;width:' + NW + 'px',
          onclick: () => {
            const same = state.sel && state.sel.kind === 'node' && state.sel.key === nodeKey;
            if (same) {
              state.sel = null;
              applySelection();
            } else pick({ kind: 'node', key: nodeKey, plan: plan.id, di, id: n.id });
          },
          onmouseenter: () => hover(n.id, true),
          onmouseleave: () => hover(n.id, false),
          onfocus: () => hover(n.id, true),
          onblur: () => hover(n.id, false),
        },
        icon(n.icon || 'circle-dot', 16),
        h(
          'span',
          { class: 'dn-tx' },
          h('span', { class: 'dn-t', text: n.t }),
          n.s && h('span', { class: 'dn-s', text: n.s }),
          n.lst &&
            h(
              'span',
              { class: 'dn-l' },
              n.lst.map(x => h('span', { text: x }))
            )
        )
      );
      nodeEls.set(n.id, el);
    }
    const zoneEls = dg.zones.map((zn, zi) => {
      const label = zn.plan
        ? h(
            'a',
            { class: 'zone-l', href: '#' + zn.plan, title: 'Ouvrir la sous-architecture' },
            zn.t,
            icon('chevron-right', 12)
          )
        : h('span', { class: 'zone-l', text: zn.t });
      return h('div', { class: 'zone' + (zn.outer ? ' zone--outer' : ''), 'data-z': zi }, label);
    });
    const order = dg.zones
      .map((zn, i) => i)
      .sort((a, b) => (dg.zones[b].outer ? 1 : 0) - (dg.zones[a].outer ? 1 : 0));
    stage.append(...order.map(i => zoneEls[i]), edgesSvg, ...nodeEls.values(), labelsSvg);
    const size = h('div', { class: 'stage-size' }, stage);
    const wrap = h('div', { class: 'stage-wrap' }, size);
    const zoneOf = new Map();
    dg.zones.forEach((zn, zi) => {
      if (!zn.outer) for (const id of zn.nodes) zoneOf.set(id, zi);
    });
    const ROWS = [...new Set(dg.nodes.map(n => n.r))].sort((a, b) => a - b);
    const ZPAD = 14;
    const ZHEAD = 32;
    const LABEL_ROOM = 26;
    const area = (a, b) =>
      Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) *
      Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

    ctl.layout = () => {
      const boxes = new Map();
      // A row starts where what stands above it ends: a node's height is its own, measured, so a
      // longer text or another font spreads the rows instead of stacking two boxes.
      const placed = [];
      let bottom = 0;
      let prevR = null;
      let prevY = 0;
      for (const r of ROWS) {
        const members = dg.nodes.filter(n => n.r === r);
        let y = prevR == null ? TOP + r * GY : prevY + (r - prevR) * GY;
        for (const n of members) {
          const zi = zoneOf.get(n.id);
          const pad = zi == null ? 0 : ZPAD;
          const x0 = PX + n.c * COL - pad;
          const x1 = PX + n.c * COL + NW + pad;
          for (const p of placed) {
            if (p.x0 >= x1 || p.x1 <= x0) continue;
            // Between two boxes of one zone, the gap must still hold an arrow's label.
            const gap =
              p.zone === zi
                ? LABEL_ROOM
                : (p.zone == null ? 0 : ZPAD) + (zi == null ? 0 : ZHEAD) + 10;
            y = Math.max(y, p.y + p.h + gap);
          }
        }
        for (const n of members) {
          const el = nodeEls.get(n.id);
          const zi = zoneOf.get(n.id);
          const pad = zi == null ? 0 : ZPAD;
          const box = { x: PX + n.c * COL, y, w: NW, h: el.offsetHeight || 54 };
          el.style.top = r1(y) + 'px';
          boxes.set(n.id, box);
          placed.push({ x0: box.x - pad, x1: box.x + NW + pad, y, h: box.h, zone: zi });
          bottom = Math.max(bottom, y + box.h);
        }
        prevR = r;
        prevY = y;
      }
      const nodeBoxes = [...boxes.values()];
      const rects = [];
      const zoneLabels = [];
      dg.zones.forEach((zn, zi) => {
        const members = zn.nodes.map(id => boxes.get(id)).filter(Boolean);
        const side = zn.outer ? 26 : ZPAD;
        const up = zn.outer ? 60 : ZHEAD;
        const x0 = Math.min(...members.map(b => b.x)) - side;
        const y0 = Math.min(...members.map(b => b.y)) - up;
        const x1 = Math.max(...members.map(b => b.x + b.w)) + side;
        const y1 = Math.max(...members.map(b => b.y + b.h)) + side;
        zoneEls[zi].setAttribute(
          'style',
          'left:' +
            r1(x0) +
            'px;top:' +
            r1(y0) +
            'px;width:' +
            r1(x1 - x0) +
            'px;height:' +
            r1(y1 - y0) +
            'px'
        );
        if (zn.id) boxes.set('z:' + zn.id, { x: x0, y: y0, w: x1 - x0, h: y1 - y0 });
        if (!zn.outer) rects.push({ x0, y0, x1, y1 });
        const labelEl = zoneEls[zi].firstElementChild;
        zoneLabels.push({
          x: x0 + (zn.outer ? 18 : 14) - 3,
          y: y0 + (zn.outer ? 12 : 9) - 2,
          w: (labelEl.offsetWidth || zn.t.length * 7.6) + 6,
          h: 20,
        });
        bottom = Math.max(bottom, y1);
      });
      const inZone = pt =>
        rects.some(r => pt.x > r.x0 && pt.x < r.x1 && pt.y > r.y0 && pt.y < r.y1);
      const has = new Set(dg.edges.map(e => e.a + '>' + e.b));
      edgesSvg.replaceChildren();
      labelsSvg.replaceChildren();
      ctl.edgeEls = [];
      const taken = [];
      const cost = box => {
        let c = 0;
        for (const o of nodeBoxes) c += 3 * area(box, o);
        for (const o of zoneLabels) c += 2 * area(box, o);
        for (const o of taken) c += 2 * area(box, o);
        return c;
      };
      for (const e of dg.edges) {
        const A = boxes.get(e.a);
        const B = boxes.get(e.b);
        if (!A || !B) continue;
        const pair = has.has(e.b + '>' + e.a) ? (e.a < e.b ? -8 : 8) : 0;
        const g = geometry(A, B, e, pair);
        const dir = { x: g.p3.x - g.c2.x, y: g.p3.y - g.c2.y };
        const len = Math.hypot(dir.x, dir.y) || 1;
        const end = { x: g.p3.x - (dir.x / len) * 5, y: g.p3.y - (dir.y / len) * 5 };
        // An arc that dips under the last row is part of the drawing: the stage grows to hold it.
        for (let t = 0.1; t < 1; t += 0.1) bottom = Math.max(bottom, bezier(g, t).y + 4);
        const grp = s('g', {
          class: 'e' + (e.k === 'dash' ? ' dash' : ''),
          'data-a': e.a,
          'data-b': e.b,
        });
        grp.append(
          s('path', {
            class: 'ed',
            d:
              'M' +
              r1(g.p0.x) +
              ',' +
              r1(g.p0.y) +
              ' C' +
              r1(g.c1.x) +
              ',' +
              r1(g.c1.y) +
              ' ' +
              r1(g.c2.x) +
              ',' +
              r1(g.c2.y) +
              ' ' +
              r1(end.x) +
              ',' +
              r1(end.y),
          }),
          arrow(g.p3, dir, 'ah', 7.5, 3.6)
        );
        edgesSvg.append(grp);
        let lab = null;
        if (e.l) {
          let anchor = 'middle';
          let dx = 0;
          let dy = 4;
          if (pair && g.horizontal) dy = pair < 0 ? -5 : 13;
          else if (pair) {
            anchor = pair < 0 ? 'end' : 'start';
            dx = pair < 0 ? -6 : 6;
          }
          lab = s('text', { class: 'el', 'text-anchor': anchor });
          lab.textContent = e.l;
          labelsSvg.append(lab);
          const measured =
            typeof lab.getComputedTextLength === 'function' ? lab.getComputedTextLength() : 0;
          const wide = measured > 0 ? measured : e.l.length * 5.9;
          // The label slides along its edge to the first spot that covers no box and no other label:
          // near the middle first, where it reads best, then the spots in between, which a font
          // with other metrics may need.
          const spots = [
            0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74, 0.18, 0.82, 0.46, 0.54, 0.38, 0.62, 0.3, 0.7,
            0.22, 0.78, 0.14, 0.86,
          ];
          if (e.lt != null) spots.unshift(e.lt);
          let best = null;
          for (const t of spots) {
            const pt = bezier(g, t);
            const left =
              anchor === 'middle'
                ? pt.x + dx - wide / 2
                : anchor === 'start'
                  ? pt.x + dx
                  : pt.x + dx - wide;
            const box = { x: left - 3, y: pt.y + dy - 12, w: wide + 6, h: 17 };
            const c = cost(box);
            if (!best || c < best.c) best = { c, pt, box };
            if (c === 0) break;
          }
          taken.push(best.box);
          bottom = Math.max(bottom, best.box.y + best.box.h);
          lab.setAttribute('x', r1(best.pt.x + dx));
          lab.setAttribute('y', r1(best.pt.y + dy));
          if (inZone(best.pt)) lab.classList.add('in-zone');
        }
        ctl.edgeEls.push({ e, grp, lab });
      }
      const H = Math.ceil(bottom + PB);
      ctl.height = H;
      stage.style.height = H + 'px';
      edgesSvg.setAttribute('height', H);
      labelsSvg.setAttribute('height', H);
    };
    ctl.fit = () => {
      const avail = wrap.clientWidth;
      const big = fig.classList.contains('is-max');
      // Never below the size at which a box still reads: a wider diagram scrolls instead.
      let scale = avail > 0 ? Math.min(big ? 1.6 : 1, Math.max(0.72, (avail - 2) / W)) : 1;
      // Enlarged, the whole diagram stays on screen: the height bounds the scale too.
      if (big && wrap.clientHeight > 0 && ctl.height > 0)
        scale = Math.max(0.5, Math.min(scale, (wrap.clientHeight - 2) / ctl.height));
      scale *= ctl.zoom;
      stage.style.transform = 'scale(' + r1(scale * 100) / 100 + ')';
      size.style.width = Math.ceil(W * scale) + 'px';
      size.style.height = Math.ceil(ctl.height * scale) + 'px';
    };
    let note = null;
    let bar = null;
    let stepper = null;
    const current = () => scenarios.find(x => x.id === ctl.scn);
    ctl.stop = () => {
      ctl.playing = false;
      if (ctl.timer) clearInterval(ctl.timer);
      ctl.timer = null;
    };
    ctl.setStep = i => {
      const sc = current();
      if (!sc || !sc.steps) return;
      ctl.step = Math.max(0, Math.min(sc.steps.length - 1, i));
      if (ctl.step === sc.steps.length - 1) ctl.stop();
      ctl.paint();
      const node = nodeEls.get(sc.steps[ctl.step].node);
      if (node && node.scrollIntoView && ctl.zoom > 1)
        node.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    };
    ctl.journey = () => {
      const sc = current();
      return sc && sc.steps ? sc : null;
    };
    ctl.paint = () => {
      const sc = current();
      const steps = sc && sc.steps ? sc.steps : null;
      const set = sc ? new Set(steps ? steps.map(st => st.node) : sc.nodes) : null;
      stage.classList.toggle('has-scn', !!set);
      $$('.steps', stage).forEach(el => el.remove());
      for (const [id, el] of nodeEls) {
        el.classList.toggle('is-on', !!set && set.has(id));
        el.classList.remove('is-step');
      }
      const sel = state.sel;
      const selId =
        sel && sel.kind === 'node' && sel.plan === plan.id && sel.di === di ? sel.id : null;
      let stepPairs = null;
      if (steps) {
        const at = new Map();
        steps.forEach((st, i) => {
          if (!at.has(st.node)) at.set(st.node, []);
          at.get(st.node).push(i);
        });
        for (const [id, idxs] of at)
          nodeEls.get(id).append(
            h(
              'span',
              { class: 'steps', 'aria-hidden': 'true' },
              idxs.map(i => h('b', { class: i <= ctl.step ? 'done' : null, text: String(i + 1) }))
            )
          );
        nodeEls.get(steps[ctl.step].node).classList.add('is-step');
        stepPairs = new Set();
        for (let i = 1; i <= ctl.step; i++) {
          stepPairs.add(steps[i - 1].node + '>' + steps[i].node);
          stepPairs.add(steps[i].node + '>' + steps[i - 1].node);
        }
      }
      for (const item of ctl.edgeEls) {
        let on;
        if (stepPairs) on = stepPairs.has(item.e.a + '>' + item.e.b);
        else if (set) on = set.has(item.e.a) && set.has(item.e.b);
        else on = !!selId && (item.e.a === selId || item.e.b === selId);
        item.grp.classList.toggle('is-on', on);
        if (item.lab) item.lab.classList.toggle('is-on', on);
      }
      if (note)
        note.textContent = sc
          ? sc.note
          : 'Choisis un sc\u00e9nario pour suivre un chemin dans le sch\u00e9ma.';
      if (bar)
        $$('.chipbtn', bar).forEach(b =>
          b.setAttribute('aria-pressed', b.dataset.s === ctl.scn ? 'true' : 'false')
        );
      if (stepper) {
        stepper.root.hidden = !steps;
        if (steps)
          stepper.set(
            ctl.playing,
            ctl.step,
            steps.length,
            bricks.get(steps[ctl.step].brick).name,
            steps[ctl.step].t
          );
      }
    };
    const choose = id => {
      ctl.stop();
      ctl.scn = id;
      ctl.step = 0;
      state.scenario[key] = id;
      ctl.paint();
    };
    if (scenarios.length) {
      note = h('p', { class: 'scn-note', 'aria-live': 'polite' });
      bar = h(
        'div',
        { class: 'scn', role: 'group', 'aria-label': 'Sc\u00e9narios' },
        h(
          'span',
          { class: 'scn-l' },
          icon('route', 14),
          dg.journeys ? 'Parcours' : 'Sc\u00e9nario'
        ),
        [{ id: '', t: 'Tout le sch\u00e9ma' }, ...scenarios].map(sc =>
          h('button', {
            class: 'chipbtn',
            type: 'button',
            'data-s': sc.id,
            'aria-pressed': 'false',
            text: sc.t,
            onclick: () => choose(sc.id),
          })
        )
      );
    }
    if (scenarios.some(sc => sc.steps)) {
      stepper = playerEl({
        toggle: () => {
          const sc = ctl.journey();
          if (!sc) return;
          if (ctl.playing) ctl.stop();
          else {
            if (ctl.step >= sc.steps.length - 1) ctl.step = 0;
            ctl.playing = true;
            ctl.timer = setInterval(() => ctl.setStep(ctl.step + 1), 2600);
          }
          ctl.paint();
        },
        prev: () => {
          ctl.stop();
          ctl.setStep(ctl.step - 1);
        },
        next: () => {
          ctl.stop();
          ctl.setStep(ctl.step + 1);
        },
        close: () => choose(''),
      });
      stepper.root.classList.add('player--inline');
      stepper.root.hidden = true;
    }
    const zoomBy = factor => {
      ctl.zoom = factor === 0 ? 1 : Math.max(0.6, Math.min(2.6, ctl.zoom * factor));
      ctl.fit();
    };
    const maxBtn = h(
      'button',
      {
        class: 'icon-btn is-sm',
        type: 'button',
        'aria-pressed': 'false',
        'aria-label': 'Agrandir le sch\u00e9ma',
        title: 'Agrandir le sch\u00e9ma',
      },
      icon('maximize-2', 16)
    );
    const toolsEl = h(
      'div',
      { class: 'fig-tools' },
      h(
        'button',
        {
          class: 'icon-btn is-sm',
          type: 'button',
          'aria-label': 'R\u00e9duire le zoom',
          title: 'R\u00e9duire le zoom',
          onclick: () => zoomBy(1 / 1.2),
        },
        icon('zoom-out', 16)
      ),
      h(
        'button',
        {
          class: 'icon-btn is-sm',
          type: 'button',
          'aria-label': 'Ajuster \u00e0 la largeur',
          title: 'Ajuster \u00e0 la largeur',
          onclick: () => zoomBy(0),
        },
        icon('scan', 16)
      ),
      h(
        'button',
        {
          class: 'icon-btn is-sm',
          type: 'button',
          'aria-label': 'Augmenter le zoom',
          title: 'Augmenter le zoom',
          onclick: () => zoomBy(1.2),
        },
        icon('zoom-in', 16)
      ),
      maxBtn
    );
    const fig = h(
      'figure',
      { class: 'fig' },
      h(
        'div',
        { class: 'fig-h' },
        dg.title && h('h2', { class: 'fig-t', text: dg.title }),
        bar,
        toolsEl
      ),
      note,
      stepper && stepper.root,
      wrap,
      h('figcaption', { text: dg.caption })
    );
    wrap.addEventListener(
      'wheel',
      event => {
        if (!event.ctrlKey && !event.metaKey) return;
        event.preventDefault();
        zoomBy(event.deltaY < 0 ? 1.1 : 1 / 1.1);
      },
      { passive: false }
    );
    // A diagram larger than its frame is moved by dragging its background.
    let drag = null;
    wrap.addEventListener('pointerdown', event => {
      if (event.button !== 0 || event.target.closest('.dn, a')) return;
      if (wrap.scrollWidth <= wrap.clientWidth + 1 && wrap.scrollHeight <= wrap.clientHeight + 1)
        return;
      drag = { x: event.clientX, y: event.clientY, left: wrap.scrollLeft, top: wrap.scrollTop };
      wrap.setPointerCapture(event.pointerId);
      wrap.classList.add('is-drag');
    });
    wrap.addEventListener('pointermove', event => {
      if (!drag) return;
      wrap.scrollLeft = drag.left - (event.clientX - drag.x);
      wrap.scrollTop = drag.top - (event.clientY - drag.y);
    });
    const drop = () => {
      drag = null;
      wrap.classList.remove('is-drag');
    };
    wrap.addEventListener('pointerup', drop);
    wrap.addEventListener('pointercancel', drop);
    ctl.enlarge = on => {
      fig.classList.toggle('is-max', on);
      const label = on ? 'R\u00e9duire le sch\u00e9ma' : 'Agrandir le sch\u00e9ma';
      maxBtn.replaceChildren(icon(on ? 'minimize-2' : 'maximize-2', 16));
      maxBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
      maxBtn.setAttribute('aria-label', label);
      maxBtn.setAttribute('title', label);
      ctl.zoom = 1;
      ctl.fit();
    };
    ctl.isLarge = () => fig.classList.contains('is-max');
    maxBtn.addEventListener('click', () => ctl.enlarge(!ctl.isLarge()));
    diagrams.push(ctl);
    return fig;
  }
  function layoutDiagrams() {
    diagrams.forEach(ctl => {
      ctl.layout();
      ctl.fit();
      ctl.paint();
    });
  }

  // -------------------------------------------------------------- focus plans
  function rulesEl(rules) {
    if (!rules.length) return null;
    return h(
      'section',
      { class: 'sec' },
      secHead('scale', 'Ce qu\u2019il faut savoir', rules.length),
      h(
        'div',
        { class: 'rules' },
        rules.map(r =>
          h(
            'article',
            { class: 'rule' },
            h('h3', { text: r.t }),
            h('p', { text: r.d }),
            h('div', { class: 'rule-f' }, r.door && doorEl(r.door, r.file), r.adr.map(adrChip))
          )
        )
      )
    );
  }
  function genTableEl(t) {
    const head = h(
      'h3',
      { class: 'gen-h' },
      t.title,
      h('span', { class: 'sec-n', text: String(t.count) })
    );
    const note = t.note && h('p', { class: 'note', text: t.note });
    if (t.chips)
      return h(
        'article',
        { class: 'gen' },
        head,
        note,
        h(
          'div',
          { class: 'chips' },
          t.chips.map(c => h('span', { class: 'chip mono', text: c }))
        )
      );
    // A real table: its columns line up across rows, and the viewer's export reads it as one.
    const cellClass = i => (t.mono.includes(i) ? 'mono' : i > 0 ? 'cell-muted' : null);
    const table = h(
      'table',
      { class: 'gt' },
      h(
        'thead',
        {},
        h(
          'tr',
          {},
          t.cols.map(c => h('th', { scope: 'col', text: c }))
        )
      ),
      h(
        'tbody',
        {},
        t.rows.map(row =>
          h(
            'tr',
            {},
            row.map((cell, i) => h('td', { class: cellClass(i), text: cell }))
          )
        )
      )
    );
    return h(
      'article',
      { class: 'gen' },
      head,
      note,
      h('div', { class: 'gt-wrap', tabindex: '0', role: 'group', 'aria-label': t.title }, table)
    );
  }
  function renderPlan(plan) {
    append(main, [viewHead(plan), factsBar(plan.facts)]);
    plan.diagrams.forEach((dg, di) => main.append(figureEl(plan, dg, di)));
    append(main, [rulesEl(plan.rules)]);
    if (plan.tables.length)
      main.append(
        h(
          'section',
          { class: 'sec' },
          secHead('file-code', 'Relev\u00e9 dans le code', plan.tables.length),
          h('div', { class: 'gens' }, plan.tables.map(genTableEl))
        )
      );
    if (plan.bricks.length)
      main.append(
        h(
          'section',
          { class: 'sec' },
          secHead('boxes', 'Briques du p\u00e9rim\u00e8tre', plan.bricks.length),
          h(
            'div',
            { class: 'tiles' },
            plan.bricks.map(id => tileEl(bricks.get(id)))
          )
        )
      );
    layoutDiagrams();
  }

  // ----------------------------------------------------------------- doctrine
  function filterInput(id, placeholder, key, oninput) {
    const input = h('input', {
      class: 'text-in',
      id,
      type: 'search',
      placeholder,
      'aria-label': placeholder,
      autocomplete: 'off',
    });
    input.value = state.filters[key] || '';
    input.addEventListener('input', () => {
      state.filters[key] = input.value;
      oninput();
    });
    return input;
  }
  function renderDoctrine(v) {
    const cols = '132px minmax(0,1fr) minmax(0,1.5fr) minmax(64px,auto)';
    const areas = [...new Set(v.doors.map(d => d.area))];
    const count = h('span', { class: 'count' });
    const empty = h('p', {
      class: 'empty',
      text: 'Aucune porte ne correspond. Efface le filtre pour toutes les revoir.',
    });
    const rows = v.doors.map(d =>
      h(
        'div',
        {
          class: 'row',
          'data-area': d.area,
          'data-hay': norm(d.area + ' ' + d.s + ' ' + d.door),
          style: '--cols:' + cols,
        },
        h('span', { class: 'cell cell-muted', text: d.area }),
        h('span', { class: 'cell', text: d.s }),
        h('span', { class: 'cell' }, doorEl(d.door, d.file)),
        h('span', { class: 'chips' }, d.adr.map(adrChip))
      )
    );
    const list = h(
      'div',
      { class: 'list', id: 'door-list' },
      h(
        'div',
        { class: 'row row-h', style: '--cols:' + cols },
        h('span', { text: 'Domaine' }),
        h('span', { text: 'Ce qui est lu' }),
        h('span', { text: 'La porte' }),
        h('span', { text: 'D\u00e9cision' })
      ),
      rows,
      empty
    );
    const chips = h(
      'div',
      { class: 'scn', role: 'group', 'aria-label': 'Domaine' },
      ['', ...areas].map(a =>
        h('button', {
          class: 'chipbtn',
          type: 'button',
          'data-a': a,
          'aria-pressed': 'false',
          text: a || 'Tous',
          onclick: () => {
            state.filters.area = a;
            apply();
          },
        })
      )
    );
    function apply() {
      const text = norm(state.filters.door || '');
      const area = state.filters.area || '';
      let shown = 0;
      for (const row of rows) {
        const ok =
          (!area || row.dataset.area === area) && (!text || row.dataset.hay.includes(text));
        row.hidden = !ok;
        if (ok) shown++;
      }
      empty.hidden = shown > 0;
      count.textContent = shown + ' sur ' + rows.length;
      $$('.chipbtn', chips).forEach(b =>
        b.setAttribute('aria-pressed', b.dataset.a === area ? 'true' : 'false')
      );
    }
    main.append(
      viewHead(v),
      h(
        'section',
        { class: 'sec' },
        secHead('scale', 'Les principes', v.principles.length),
        h(
          'div',
          { class: 'principles' },
          v.principles.map(pr =>
            h(
              'article',
              { class: 'principle' },
              h('h3', null, h('span', { text: pr.t })),
              h('p', { text: pr.d }),
              pr.adr.length > 0 && h('div', { class: 'rule-f' }, pr.adr.map(adrChip))
            )
          )
        )
      ),
      h(
        'section',
        { class: 'sec' },
        secHead('key-round', 'Les portes', v.doors.length),
        h(
          'div',
          { class: 'tools' },
          filterInput('f-door', 'Filtrer les portes', 'door', apply),
          count
        ),
        chips,
        list
      )
    );
    apply();
  }

  // ---------------------------------------------------------------- inventory
  function inventory(v, opts) {
    const count = h('span', { class: 'count' });
    const empty = h('p', {
      class: 'empty',
      text: 'Rien ne correspond. Efface le filtre pour tout revoir.',
    });
    const list = h(
      'div',
      { class: 'list', id: opts.id },
      h(
        'div',
        { class: 'row row-h', style: '--cols:' + opts.cols },
        opts.head.map(t => h('span', { text: t }))
      ),
      opts.rows,
      empty
    );
    function apply() {
      const text = norm(state.filters[opts.key] || '');
      let shown = 0;
      for (const row of opts.rows) {
        const ok = (!text || row.dataset.hay.includes(text)) && (!opts.extra || opts.extra(row));
        row.hidden = !ok;
        if (ok) shown++;
      }
      empty.hidden = shown > 0;
      count.textContent = shown + ' sur ' + opts.rows.length;
    }
    const tools = h(
      'div',
      { class: 'tools' },
      filterInput('f-' + opts.key, opts.placeholder, opts.key, apply),
      opts.more ? opts.more(apply) : null,
      count
    );
    append(main, [viewHead(v), factsBar(opts.facts), tools, list]);
    apply();
  }
  const nameCell = (label, sel) =>
    h(
      'button',
      { class: 'rowbtn', type: 'button', onclick: () => pick(sel) },
      h('code', { text: label })
    );
  const numCell = value => h('span', { class: 'cell num-cell', text: String(value) });
  const plansCell = ids => h('span', { class: 'chips' }, ids.map(planChip));
  const C = D.meta.counts;
  function renderDomains(v) {
    const cols = 'minmax(0,190px) 64px 56px 60px minmax(0,1.3fr) minmax(0,1fr)';
    inventory(v, {
      id: 'dom-list',
      key: 'dom',
      placeholder: 'Filtrer les domaines',
      cols,
      head: [
        'Domaine',
        'Fichiers',
        'Tables',
        'Routes',
        'Briques qui le revendiquent',
        'Sous-architecture',
      ],
      facts: [
        { v: C.domains, l: 'contextes m\u00e9tier' },
        { v: '1', l: 'noyau partag\u00e9 (shared)' },
        { v: C.routes, l: 'points d\u2019acc\u00e8s' },
        { v: C.tables, l: 'tables' },
      ],
      rows: D.domains.map(d => {
        const by = claimedBy.get(d.n) || [];
        return h(
          'div',
          {
            class: 'row',
            'data-key': 'dom:' + d.n,
            'data-hay': norm(d.n + ' ' + by.map(id => bricks.get(id).name).join(' ')),
            style: '--cols:' + cols,
          },
          nameCell(d.n, { kind: 'domain', name: d.n }),
          numCell(d.files),
          numCell(d.tables),
          numCell(d.routes),
          h('span', { class: 'chips' }, by.map(brickChip)),
          plansCell(d.plans)
        );
      }),
    });
  }
  function renderPackages(v) {
    const cols = 'minmax(0,230px) 80px minmax(0,1fr)';
    inventory(v, {
      id: 'pkg-list',
      key: 'pkg',
      placeholder: 'Filtrer les paquets',
      cols,
      head: ['Paquet', 'Fichiers', 'Sous-architecture'],
      facts: [
        { v: C.agents_packages, l: 'paquets' },
        { v: C.agents_files, l: 'fichiers Python' },
        { v: C.tool_families, l: 'familles d\u2019outils' },
      ],
      rows: D.packages.map(p =>
        h(
          'div',
          {
            class: 'row',
            'data-key': 'pkg:' + p.n,
            'data-hay': norm(p.n + ' ' + (views.get(p.plan) || {}).nav),
            style: '--cols:' + cols,
          },
          nameCell(p.n, { kind: 'package', name: p.n }),
          numCell(p.files),
          plansCell([p.plan])
        )
      ),
    });
  }
  function renderModules(v) {
    const cols = 'minmax(0,230px) minmax(0,1.5fr) minmax(0,1fr) minmax(0,1fr)';
    inventory(v, {
      id: 'mod-list',
      key: 'mod',
      placeholder: 'Filtrer les modules',
      cols,
      head: ['Module', 'Ce qu\u2019il dit de lui-m\u00eame', 'Brique', 'Sous-architecture'],
      facts: [{ v: C.infra, l: 'modules d\u2019infrastructure' }],
      rows: D.infra.map(m => {
        const by = carriedBy.get(m.n) || [];
        return h(
          'div',
          {
            class: 'row',
            'data-key': 'mod:' + m.n,
            'data-hay': norm(m.n + ' ' + m.doc + ' ' + by.map(id => bricks.get(id).name).join(' ')),
            style: '--cols:' + cols,
          },
          nameCell(m.n, { kind: 'module', name: m.n }),
          h('span', { class: 'cell cell-muted', lang: 'en', text: m.doc }),
          h('span', { class: 'chips' }, by.map(brickChip)),
          plansCell(m.plans)
        );
      }),
    });
  }
  function renderCore(v) {
    const cols = 'minmax(0,250px) minmax(0,1.8fr) minmax(0,1fr)';
    inventory(v, {
      id: 'core-list',
      key: 'core',
      placeholder: 'Filtrer le socle',
      cols,
      head: ['Entr\u00e9e', 'Ce qu\u2019elle dit d\u2019elle-m\u00eame', 'Sous-architecture'],
      facts: [
        { v: C.core_entries, l: 'entr\u00e9es du socle' },
        { v: C.config_modules, l: 'modules de r\u00e9glages' },
        { v: C.i18n_modules, l: 'catalogues de langue' },
      ],
      rows: D.core.map(c =>
        h(
          'div',
          {
            class: 'row',
            'data-key': 'core:' + c.n,
            'data-hay': norm(c.n + ' ' + c.doc),
            style: '--cols:' + cols,
          },
          nameCell(c.n, { kind: 'core', name: c.n }),
          h('span', { class: 'cell cell-muted', lang: 'en', text: c.doc }),
          plansCell([c.plan])
        )
      ),
    });
  }
  function renderTables(v) {
    const cols = 'minmax(0,250px) minmax(0,170px) minmax(0,1.6fr) 96px';
    const owners = [...new Set(D.tables.map(t => t.d))].sort();
    const ownerSel = h(
      'select',
      { id: 'f-owner', 'aria-label': 'Domaine' },
      h('option', { value: '', text: 'Tous les domaines' }),
      owners.map(o => h('option', { value: o, text: o }))
    );
    ownerSel.value = state.filters.owner || '';
    inventory(v, {
      id: 'tbl-list',
      key: 'tbl',
      placeholder: 'Filtrer les tables',
      cols,
      head: [
        'Table',
        'Domaine',
        'Tables r\u00e9f\u00e9renc\u00e9es',
        'R\u00e9f\u00e9renc\u00e9e par',
      ],
      facts: [
        { v: C.tables, l: 'tables d\u00e9clar\u00e9es' },
        { v: C.migrations, l: 'migrations Alembic' },
        { v: String(owners.length), l: 'domaines propri\u00e9taires' },
      ],
      extra: row => !state.filters.owner || row.dataset.owner === state.filters.owner,
      more: apply => {
        ownerSel.addEventListener('change', () => {
          state.filters.owner = ownerSel.value;
          apply();
        });
        return ownerSel;
      },
      rows: D.tables.map(t =>
        h(
          'div',
          {
            class: 'row',
            'data-key': 'tbl:' + t.n,
            'data-owner': t.d,
            'data-hay': norm(t.n + ' ' + t.d + ' ' + t.fk.join(' ')),
            style: '--cols:' + cols,
          },
          nameCell(t.n, { kind: 'table', name: t.n }),
          h('span', { class: 'cell cell-muted mono', text: t.d }),
          h(
            'span',
            { class: 'chips' },
            t.fk.map(fk =>
              h('button', {
                class: 'chip mono',
                type: 'button',
                text: fk,
                onclick: () => pick({ kind: 'table', name: fk }),
              })
            )
          ),
          numCell((referencedBy.get(t.n) || []).length)
        )
      ),
    });
  }
  function renderServices(v) {
    const cols = 'minmax(0,170px) minmax(0,1.6fr) 110px minmax(0,1fr) minmax(0,1.2fr)';
    inventory(v, {
      id: 'svc-list',
      key: 'svc',
      placeholder: 'Filtrer les services',
      cols,
      head: ['Service', 'Image', 'Profil', 'R\u00e9seaux', 'Ports locaux'],
      facts: [
        { v: C.core_services, l: 'services du socle' },
        { v: C.optional_services, l: 'services optionnels' },
      ],
      rows: D.services.map(sv =>
        h(
          'div',
          {
            class: 'row',
            'data-hay': norm(sv.n + ' ' + sv.image + ' ' + sv.profile + ' ' + sv.nets.join(' ')),
            style: '--cols:' + cols,
          },
          h('code', { class: 'cell', text: sv.n }),
          h('span', { class: 'cell cell-muted mono', text: sv.image }),
          h('span', { class: 'cell', text: sv.profile || 'socle' }),
          h('span', { class: 'cell cell-muted mono', text: sv.nets.join(', ') }),
          h('span', { class: 'cell cell-muted mono', text: sv.ports.join(', ') })
        )
      ),
    });
  }
  function renderJobs(v) {
    const cols = 'minmax(0,300px) minmax(0,1fr)';
    inventory(v, {
      id: 'job-list',
      key: 'job',
      placeholder: 'Filtrer les t\u00e2ches',
      cols,
      head: ['T\u00e2che', 'Ce qu\u2019elle fait'],
      facts: [{ v: C.jobs, l: 't\u00e2ches planifi\u00e9es' }],
      rows: D.jobs.map(j =>
        h(
          'div',
          { class: 'row', 'data-hay': norm(j.id + ' ' + j.label), style: '--cols:' + cols },
          h('code', { class: 'cell', text: j.id }),
          h('span', { class: 'cell', text: j.label })
        )
      ),
    });
  }
  function renderDecisions(v) {
    const cols = '78px minmax(0,1fr) minmax(0,170px) 88px';
    const themeSel = h(
      'select',
      { id: 'f-theme', 'aria-label': 'Th\u00e8me' },
      h('option', { value: '', text: 'Tous les th\u00e8mes' }),
      D.themes.map(t => h('option', { value: t.id, text: t.name }))
    );
    themeSel.value = state.filters.theme || '';
    inventory(v, {
      id: 'adr-list',
      key: 'adr',
      placeholder: 'Filtrer par num\u00e9ro ou par mot',
      cols,
      head: ['N\u00b0', 'D\u00e9cision', 'Th\u00e8me', 'Date'],
      facts: [
        { v: C.adr, l: 'fichiers de d\u00e9cision' },
        { v: String(D.themes.length), l: 'th\u00e8mes' },
      ],
      extra: row => !state.filters.theme || row.dataset.theme === state.filters.theme,
      more: apply => {
        themeSel.addEventListener('change', () => {
          state.filters.theme = themeSel.value;
          apply();
        });
        return themeSel;
      },
      rows: [...D.adrs]
        .sort((a, b) => b.n - a.n)
        .map(a =>
          h(
            'button',
            {
              class: 'row',
              type: 'button',
              'data-key': 'adr:' + a.n,
              'data-theme': a.theme,
              'data-hay': norm('adr-' + pad(a.n) + ' adr-' + a.n + ' ' + a.title + ' ' + a.sum),
              'aria-pressed': 'false',
              style: '--cols:' + cols,
              onclick: () => {
                setHash('adr-' + a.n);
                openInspector();
              },
            },
            h('span', { class: 'num', text: 'ADR-' + pad(a.n) }),
            h('span', { class: 'cell', text: a.title }),
            h('span', {
              class: 'cell cell-muted',
              text: (themeById.get(a.theme) || {}).name || '',
            }),
            h('span', { class: 'date', text: frDate(a.date) })
          )
        ),
    });
  }
  function renderCoverage(v) {
    const cols = 'minmax(0,1fr) 150px';
    const checks = h(
      'div',
      { class: 'list' },
      h(
        'div',
        { class: 'row row-h', style: '--cols:' + cols },
        h('span', { text: 'Ce qui est v\u00e9rifi\u00e9 \u00e0 la g\u00e9n\u00e9ration' }),
        h('span', { text: 'Couverts' })
      ),
      D.coverage.map(c =>
        h(
          'div',
          { class: 'row', style: '--cols:' + cols },
          h('span', { class: 'cell' }, c.l),
          h('span', { class: 'cover' }, icon('check', 14), c.n + ' sur ' + c.of)
        )
      )
    );
    const areaCols = 'minmax(0,300px) 110px minmax(0,1fr)';
    const areas = h(
      'div',
      { class: 'list' },
      h(
        'div',
        { class: 'row row-h', style: '--cols:' + areaCols },
        h('span', { text: 'Zone du d\u00e9p\u00f4t' }),
        h('span', { text: 'Fichiers suivis' }),
        h('span', { text: 'Sous-architecture' })
      ),
      D.areas.map(a =>
        h(
          'div',
          { class: 'row', style: '--cols:' + areaCols },
          h('code', { class: 'cell', text: a.p }),
          numCell(a.files.toLocaleString('fr-FR')),
          a.plan ? plansCell([a.plan]) : h('span', { class: 'cell cell-muted', text: a.note })
        )
      )
    );
    const planCols = 'minmax(0,260px) 90px 80px 80px minmax(0,1fr)';
    const plansList = h(
      'div',
      { class: 'list' },
      h(
        'div',
        { class: 'row row-h', style: '--cols:' + planCols },
        h('span', { text: 'Plan' }),
        h('span', { text: 'Sch\u00e9mas' }),
        h('span', { text: 'N\u0153uds' }),
        h('span', { text: 'R\u00e8gles' }),
        h('span', { text: 'Briques dessin\u00e9es' })
      ),
      P.plans.map(p => {
        const drawn = new Set();
        for (const dg of p.diagrams)
          for (const node of dg.nodes) for (const id of nodeBricks(node)) drawn.add(id);
        return h(
          'div',
          { class: 'row', style: '--cols:' + planCols },
          plansCell([p.id]),
          numCell(p.diagrams.length),
          numCell(p.diagrams.reduce((n, dg) => n + dg.nodes.length, 0)),
          numCell(p.rules.length),
          numCell(drawn.size)
        );
      })
    );
    append(main, [
      viewHead(v),
      h(
        'section',
        { class: 'sec' },
        secHead('badge-check', 'Contr\u00f4les de couverture', D.coverage.length),
        checks,
        h('p', {
          class: 'note',
          style: 'margin-top:8px',
          text: 'Chaque ligne est une condition d\u2019arr\u00eat : une brique que personne ne dessine, un domaine, un module ou un paquet qu\u2019aucun plan ne revendique fait \u00e9chouer la g\u00e9n\u00e9ration. S\u2019y ajoutent les chemins et les symboles cit\u00e9s, tous v\u00e9rifi\u00e9s contre le d\u00e9p\u00f4t.',
        })
      ),
      h(
        'section',
        { class: 'sec' },
        secHead('list-tree', 'Ce que chaque plan dessine', P.plans.length),
        plansList
      ),
      h(
        'section',
        { class: 'sec' },
        secHead('folder-tree', 'Zones du d\u00e9p\u00f4t', D.areas.length),
        areas
      ),
    ]);
  }

  // ---------------------------------------------------------------- inspector
  function inspTop(iconName, kicker, title, toneName, mono) {
    return h(
      'div',
      { class: 'insp-top', style: toneName ? tone(toneName) : null },
      h('span', { class: 'tone-ic' }, icon(iconName, 18)),
      h(
        'div',
        { class: 'grow' },
        h('div', { class: 'insp-k', text: kicker }),
        h('h2', { class: mono ? 'mono' : null, text: title })
      ),
      h(
        'button',
        {
          class: 'icon-btn is-sm insp-close',
          type: 'button',
          'aria-label': 'Fermer le d\u00e9tail',
          onclick: closeDrawers,
        },
        icon('x', 16)
      )
    );
  }
  function sec(iconName, title, count, ...content) {
    const kids = content.filter(c => c != null && c !== false);
    if (!kids.length) return null;
    return h(
      'section',
      { class: 'insp-s' },
      h(
        'h3',
        null,
        icon(iconName, 14),
        title,
        count != null && h('span', { class: 'sec-n', text: String(count) })
      ),
      kids
    );
  }
  const chipList = (items, mono) =>
    h(
      'div',
      { class: 'chips' },
      items.map(x => h('span', { class: 'chip' + (mono ? ' mono' : ''), text: x }))
    );
  const plansSec = ids =>
    ids.length > 0 &&
    sec('list-tree', 'Sous-architectures', null, h('div', { class: 'chips' }, ids.map(planChip)));
  function adrList(list) {
    if (!list.length) return null;
    const LIMIT = 6;
    const row = a =>
      h(
        'button',
        { class: 'adr-row', type: 'button', onclick: () => showAdr(a.n) },
        h('b', { text: 'ADR-' + pad(a.n) }),
        h('span', { text: a.title })
      );
    const box = h('div', { class: 'adrs' }, list.slice(0, LIMIT).map(row));
    if (list.length <= LIMIT) return [box];
    const more = h('button', {
      class: 'more',
      type: 'button',
      text: 'Afficher les ' + list.length + ' d\u00e9cisions',
    });
    more.addEventListener('click', () => {
      box.replaceChildren(...list.map(row));
      more.remove();
    });
    return [box, more];
  }
  function inspBrick(b) {
    const band = bandOf(b);
    const deps = b.deps.filter(id => bricks.has(id));
    const dependents = users.get(b.id) || [];
    const planIds = [
      ...new Set([P.layerPlan[b.band], ...(plansOf.get(b.id) || [])].filter(Boolean)),
    ];
    const adrs = adrsOf.get(b.id) || [];
    const onMap = mapKind(state.view) === b.kind;
    return [
      inspTop(
        b.icon,
        (b.kind === 't' ? 'Brique technique' : 'Brique fonctionnelle') + ' \u00b7 ' + band.name,
        b.name,
        band.tone
      ),
      h('p', { class: 'insp-p', text: b.role }),
      b.goal && h('p', { class: 'insp-goal' }, h('b', { text: 'But\u00a0: ' }), b.goal),
      b.stack.length > 0 && sec('layers', 'Pile technique', null, chipList(b.stack)),
      b.paths.length > 0 &&
        sec(
          'folder-tree',
          'Dans le d\u00e9p\u00f4t',
          b.paths.length,
          h('div', { class: 'paths' }, b.paths.map(pathEl))
        ),
      b.gone.length > 0 &&
        sec(
          'info',
          'Retir\u00e9 du d\u00e9p\u00f4t',
          b.gone.length,
          h('p', {
            class: 'note',
            text: 'La carte vivante nomme encore ce chemin, que le d\u00e9p\u00f4t ne contient plus.',
          }),
          chipList(b.gone, true)
        ),
      b.surfaces &&
        b.surfaces.length > 0 &&
        sec('monitor', '\u00c9crans', null, chipList(b.surfaces, true)),
      b.domains.length > 0 &&
        sec(
          'boxes',
          'Domaines du serveur',
          b.domains.length,
          h(
            'div',
            { class: 'chips' },
            b.domains.map(d =>
              h('button', {
                class: 'chip mono',
                type: 'button',
                text: d,
                onclick: () => pick({ kind: 'domain', name: d }),
              })
            )
          )
        ),
      b.infra.length > 0 &&
        sec(
          'boxes',
          'Modules d\u2019infrastructure',
          b.infra.length,
          h(
            'div',
            { class: 'chips' },
            b.infra.map(m =>
              h('button', {
                class: 'chip mono',
                type: 'button',
                text: m,
                onclick: () => pick({ kind: 'module', name: m }),
              })
            )
          )
        ),
      deps.length > 0 &&
        sec(
          'arrow-right',
          'S\u2019appuie sur',
          deps.length,
          h('div', { class: 'chips' }, deps.map(brickChip))
        ),
      dependents.length > 0 &&
        sec(
          'corner-down-right',
          'Ce qui en d\u00e9pend',
          dependents.length,
          h('div', { class: 'chips' }, dependents.map(brickChip))
        ),
      plansSec(planIds),
      adrs.length > 0 &&
        sec(
          'milestone',
          'D\u00e9cisions qui l\u2019ont fa\u00e7onn\u00e9e',
          adrs.length,
          adrList(adrs)
        ),
      !onMap &&
        h(
          'div',
          { class: 'btn-row' },
          h(
            'a',
            { class: 'btn', href: '#' + slugOf(b.id) },
            icon('layers', 14),
            b.kind === 't' ? 'Voir sur la carte des briques' : 'Voir sur la carte fonctionnelle'
          )
        ),
    ];
  }
  function inspNode(sel) {
    const plan = planById.get(sel.plan);
    const dg = plan.diagrams[sel.di];
    const node = dg.nodes.find(n => n.id === sel.id);
    const zoneOf = id => (id.startsWith('z:') ? dg.zones.find(zn => 'z:' + zn.id === id) : null);
    const name = id => (zoneOf(id) ? zoneOf(id).t : dg.nodes.find(n => n.id === id).t);
    const line = (e, other) => h('li', null, name(other), e.l ? ' (' + e.l + ')' : '');
    const outs = dg.edges.filter(e => e.a === node.id);
    const ins = dg.edges.filter(e => e.b === node.id);
    const ids = nodeBricks(node).filter(id => bricks.has(id));
    return [
      inspTop(node.icon || 'circle-dot', 'N\u0153ud du sch\u00e9ma \u00b7 ' + plan.title, node.t),
      node.s && h('p', { class: 'insp-p', text: node.s + '.' }),
      node.d && h('p', { class: 'insp-p', text: node.d }),
      node.lst &&
        sec(
          'layers',
          'Dans l\u2019ordre d\u2019ex\u00e9cution',
          node.lst.length,
          chipList(node.lst, true)
        ),
      node.out &&
        sec(
          'git-branch',
          'Sorties relev\u00e9es dans le code',
          node.out.length,
          h(
            'ul',
            { class: 'bullets' },
            node.out.map(x => h('li', { text: x }))
          )
        ),
      !node.out &&
        outs.length > 0 &&
        sec(
          'arrow-right',
          'M\u00e8ne \u00e0',
          outs.length,
          h(
            'ul',
            { class: 'bullets' },
            outs.map(e => line(e, e.b))
          )
        ),
      ins.length > 0 &&
        sec(
          'corner-down-right',
          'Re\u00e7oit de',
          ins.length,
          h(
            'ul',
            { class: 'bullets' },
            ins.map(e => line(e, e.a))
          )
        ),
      node.path &&
        sec(
          'folder-tree',
          'Dans le d\u00e9p\u00f4t',
          node.path.length,
          h('div', { class: 'paths' }, node.path.map(pathEl))
        ),
      node.adr &&
        sec(
          'milestone',
          'D\u00e9cisions',
          null,
          h('div', { class: 'chips' }, node.adr.map(adrChip))
        ),
      ids.length > 0 &&
        sec(
          'boxes',
          ids.length > 1 ? 'Briques contenues' : 'Brique',
          ids.length > 1 ? ids.length : null,
          h('div', { class: 'chips' }, ids.map(brickChip))
        ),
      plansSec(
        [...new Set(ids.flatMap(id => plansOf.get(id) || []))].filter(
          id => id !== plan.id && id !== P.master
        )
      ),
    ];
  }
  function inspAdr(a) {
    const theme = themeById.get(a.theme);
    const shaped = [...a.t, ...a.f].filter(id => bricks.has(id));
    return [
      inspTop(
        theme ? theme.icon : 'milestone',
        'ADR-' +
          pad(a.n) +
          (theme ? ' \u00b7 ' + theme.name : '') +
          (a.date ? ' \u00b7 ' + frDate(a.date) : ''),
        a.title || 'D\u00e9cision ' + a.n,
        theme ? theme.tone : null
      ),
      a.sum && h('p', { class: 'insp-p', text: a.sum }),
      shaped.length > 0 &&
        sec(
          'boxes',
          'Briques fa\u00e7onn\u00e9es',
          shaped.length,
          h('div', { class: 'chips' }, shaped.map(brickChip))
        ),
      h(
        'div',
        { class: 'btn-row' },
        a.file
          ? h(
              'a',
              { class: 'btn', href: D.meta.repo + 'docs/architecture/' + a.file },
              icon('external-link', 14),
              'Lire la d\u00e9cision sur GitHub'
            )
          : h('p', {
              class: 'note',
              text: 'Cette d\u00e9cision n\u2019a pas de fichier s\u00e9par\u00e9.',
            }),
        state.view !== 'decisions' &&
          h('a', { class: 'btn', href: '#adr-' + a.n }, icon('milestone', 14), 'Voir dans la liste')
      ),
    ];
  }
  const listBtn = (view, sel, label) =>
    state.view !== view &&
    h(
      'div',
      { class: 'btn-row' },
      h(
        'button',
        { class: 'btn', type: 'button', onclick: () => jump(view, sel) },
        icon('list-tree', 14),
        label
      )
    );
  function inspDomain(name) {
    const by = claimedBy.get(name) || [];
    const d = domainByName.get(name);
    const own = D.tables.filter(t => t.d === name);
    return [
      inspTop('folder-tree', 'Domaine du serveur', name, null, true),
      name === 'shared' &&
        h('p', {
          class: 'insp-p',
          text: 'Le noyau que les domaines se partagent. Il n\u2019est pas compt\u00e9 parmi les contextes m\u00e9tier.',
        }),
      d &&
        sec(
          'hash',
          'Mesur\u00e9 dans l\u2019arbre',
          null,
          h(
            'dl',
            { class: 'kv' },
            [
              ['Fichiers Python', d.files],
              ['Tables', d.tables],
              ['Points d\u2019acc\u00e8s', d.routes],
            ].map(([k, val]) => [h('dt', { text: k }), h('dd', { text: String(val) })])
          )
        ),
      sec(
        'folder-tree',
        'Dans le d\u00e9p\u00f4t',
        null,
        h('div', { class: 'paths' }, pathEl('apps/api/src/domains/' + name))
      ),
      by.length > 0 &&
        sec(
          'boxes',
          'Revendiqu\u00e9 par',
          by.length,
          h('div', { class: 'chips' }, by.map(brickChip))
        ),
      d && plansSec(d.plans),
      own.length > 0 &&
        sec(
          'database',
          'Tables',
          own.length,
          h(
            'div',
            { class: 'chips' },
            own.map(t =>
              h('button', {
                class: 'chip mono',
                type: 'button',
                text: t.n,
                onclick: () => pick({ kind: 'table', name: t.n }),
              })
            )
          )
        ),
      listBtn('domaines', { kind: 'domain', name }, 'Voir dans la liste'),
    ];
  }
  function inspModule(name) {
    const mod = infraByName.get(name);
    const by = carriedBy.get(name) || [];
    return [
      inspTop('boxes', 'Module d\u2019infrastructure', name, null, true),
      mod && mod.doc && h('p', { class: 'insp-p', lang: 'en', text: mod.doc }),
      mod &&
        sec(
          'folder-tree',
          'Dans le d\u00e9p\u00f4t',
          null,
          h('div', { class: 'paths' }, pathEl(mod.p))
        ),
      by.length > 0 &&
        sec('boxes', 'Port\u00e9 par', by.length, h('div', { class: 'chips' }, by.map(brickChip))),
      mod && plansSec(mod.plans),
      listBtn('modules', { kind: 'module', name }, 'Voir dans la liste'),
    ];
  }
  function inspTable(name) {
    const t = tableByName.get(name);
    const inbound = referencedBy.get(name) || [];
    const tchip = n =>
      h('button', {
        class: 'chip mono',
        type: 'button',
        text: n,
        onclick: () => pick({ kind: 'table', name: n }),
      });
    if (!t)
      return [
        inspTop('database', 'Table', name, null, true),
        h('p', {
          class: 'insp-p',
          text: 'Cette table est r\u00e9f\u00e9renc\u00e9e par une cl\u00e9 \u00e9trang\u00e8re, mais aucun mod\u00e8le du serveur ne la d\u00e9clare sous ce nom.',
        }),
      ];
    return [
      inspTop('database', 'Table \u00b7 ' + t.d, name, null, true),
      sec(
        'folder-tree',
        'D\u00e9clar\u00e9e dans',
        null,
        h('div', { class: 'paths' }, pathEl(t.f))
      ),
      t.fk.length > 0 &&
        sec(
          'arrow-right',
          'R\u00e9f\u00e9rence',
          t.fk.length,
          h('div', { class: 'chips' }, t.fk.map(tchip))
        ),
      inbound.length > 0 &&
        sec(
          'corner-down-right',
          'R\u00e9f\u00e9renc\u00e9e par',
          inbound.length,
          h('div', { class: 'chips' }, inbound.map(tchip))
        ),
      domainByName.has(t.d) &&
        sec(
          'boxes',
          'Domaine',
          null,
          h(
            'div',
            { class: 'chips' },
            h('button', {
              class: 'chip mono',
              type: 'button',
              text: t.d,
              onclick: () => pick({ kind: 'domain', name: t.d }),
            })
          )
        ),
      listBtn('tables', { kind: 'table', name }, 'Voir dans la liste'),
    ];
  }
  function inspPackage(name) {
    const p = D.packages.find(x => x.n === name);
    return [
      inspTop('boxes', 'Paquet du domaine agents', name, null, true),
      sec(
        'hash',
        'Mesur\u00e9 dans l\u2019arbre',
        null,
        h('dl', { class: 'kv' }, [
          h('dt', { text: 'Fichiers Python' }),
          h('dd', { text: String(p.files) }),
        ])
      ),
      sec(
        'folder-tree',
        'Dans le d\u00e9p\u00f4t',
        null,
        h('div', { class: 'paths' }, pathEl('apps/api/src/domains/agents/' + name))
      ),
      plansSec([p.plan]),
    ];
  }
  function inspCore(name) {
    const c = D.core.find(x => x.n === name);
    return [
      inspTop('cog', 'Socle commun', name, null, true),
      c.doc && h('p', { class: 'insp-p', lang: 'en', text: c.doc }),
      sec(
        'folder-tree',
        'Dans le d\u00e9p\u00f4t',
        null,
        h('div', { class: 'paths' }, pathEl(c.p))
      ),
      plansSec([c.plan]),
    ];
  }
  function inspDefault() {
    const v = views.get(state.view);
    const kind = mapKind(state.view);
    let tips;
    if (v.id === P.master)
      tips = [
        'Clique une bo\u00eete : ses briques, ses fichiers et ses sous-architectures s\u2019affichent ici.',
        'Le titre d\u2019une zone ouvre sa sous-architecture.',
        'Choisis un parcours pour suivre une demande \u00e9tape par \u00e9tape.',
        'Les boutons de zoom, ou Ctrl et la molette, agrandissent le plan.',
      ];
    else if (kind)
      tips = [
        'Clique une brique : son r\u00f4le, ses chemins dans le d\u00e9p\u00f4t et les d\u00e9cisions qui l\u2019ont fa\u00e7onn\u00e9e s\u2019affichent ici.',
        'Un trait plein va vers ce sur quoi elle s\u2019appuie. Un trait pointill\u00e9 vient de ce qui en d\u00e9pend.',
        'Choisis un parcours pour suivre une demande d\u2019une brique \u00e0 l\u2019autre.',
      ];
    else if (v.type === 'plan')
      tips = [
        'Clique un n\u0153ud du sch\u00e9ma : ses sorties, ses fichiers et sa brique s\u2019affichent ici.',
        'Un sc\u00e9nario met en avant un chemin et att\u00e9nue le reste.',
        'Chaque r\u00e8gle nomme sa porte dans le code et la d\u00e9cision qui la fonde.',
      ];
    else if (v.type === 'doctrine')
      tips = [
        'Filtre les portes par domaine ou par mot.',
        'Chaque porte se copie, ou s\u2019ouvre sur GitHub.',
        'Une pastille ADR affiche la d\u00e9cision ici.',
      ];
    else
      tips = [
        'Filtre la liste par mot.',
        'Clique un nom pour en voir le d\u00e9tail ici.',
        'Une pastille ouvre la brique ou la sous-architecture.',
      ];
    const pairs = [
      ['Version publi\u00e9e', D.meta.version],
      ['Plans et sous-architectures', P.plans.length],
      ['Sch\u00e9mas', P.plans.reduce((n, p) => n + p.diagrams.length, 0)],
      ['Briques techniques', C.tech_bricks],
      ['Briques fonctionnelles', C.func_bricks],
      ['Domaines du serveur', C.domains],
      ['Modules d\u2019infrastructure', C.infra],
      ['Tables', C.tables],
      ['D\u00e9cisions enregistr\u00e9es', C.adr],
    ];
    return [
      inspTop('info', v.title, 'Lire ce plan'),
      h(
        'ul',
        { class: 'bullets insp-p' },
        tips.map(t => h('li', { text: t }))
      ),
      sec(
        'hash',
        'Rep\u00e8res',
        null,
        h(
          'dl',
          { class: 'kv' },
          pairs.map(([k, val]) => [h('dt', { text: k }), h('dd', { text: String(val) })])
        )
      ),
      sec(
        'file-code',
        'Sources',
        null,
        h('p', {
          class: 'note',
          text: 'Briques, couches, parcours et d\u00e9cisions viennent des cartes vivantes du d\u00e9p\u00f4t. Inventaires et comptes sont mesur\u00e9s dans le d\u00e9p\u00f4t quand la page est g\u00e9n\u00e9r\u00e9e, \u00e0 chaque version publi\u00e9e. Chaque chemin et chaque symbole cit\u00e9 est v\u00e9rifi\u00e9 contre le d\u00e9p\u00f4t \u00e0 ce moment-l\u00e0.',
        }),
        h(
          'div',
          { class: 'btn-row' },
          h(
            'a',
            { class: 'btn', href: '#couverture' },
            icon('badge-check', 14),
            'Voir la couverture'
          )
        )
      ),
    ];
  }
  function renderInspector() {
    const sel = state.sel;
    const builders = {
      brick: () => inspBrick(bricks.get(sel.id)),
      node: () => inspNode(sel),
      adr: () => inspAdr(adrByNum.get(sel.n)),
      domain: () => inspDomain(sel.name),
      module: () => inspModule(sel.name),
      table: () => inspTable(sel.name),
      package: () => inspPackage(sel.name),
      core: () => inspCore(sel.name),
    };
    insp.replaceChildren();
    append(insp, sel ? builders[sel.kind]() : inspDefault());
    insp.scrollTop = 0;
  }

  // ------------------------------------------------------------------- search
  const index = [];
  function buildIndex() {
    const add = (g, ic, t, sub, hay, go) =>
      index.push({ g, icon: ic, t, s: sub, hay: norm(hay), key: norm(t), go });
    for (const v of views.values())
      add('Plans', v.icon, v.title, '', v.title + ' ' + v.nav + ' ' + v.lede, () => setHash(v.id));
    for (const b of bricks.values())
      add(
        b.kind === 't' ? 'Briques techniques' : 'Briques fonctionnelles',
        b.icon,
        b.name,
        bandOf(b).name,
        [
          b.name,
          b.role,
          b.goal || '',
          ...b.stack,
          ...b.paths,
          ...b.domains,
          ...b.infra,
          ...(b.surfaces || []),
        ].join(' '),
        () => {
          setHash(slugOf(b.id));
          openInspector();
        }
      );
    for (const p of P.plans) {
      p.diagrams.forEach((dg, di) =>
        dg.nodes.forEach(n =>
          add(
            'N\u0153uds de sch\u00e9ma',
            n.icon || 'circle-dot',
            n.t,
            p.title,
            [n.t, n.s, n.d || '', ...(n.path || []), ...(n.lst || [])].join(' '),
            () =>
              jump(p.id, {
                kind: 'node',
                key: p.id + ':' + di + ':' + n.id,
                plan: p.id,
                di,
                id: n.id,
              })
          )
        )
      );
      for (const r of p.rules)
        add('R\u00e8gles', 'scale', r.t, p.title, r.t + ' ' + r.d + ' ' + (r.door || ''), () =>
          setHash(p.id)
        );
    }
    for (const d of P.doctrine.doors)
      add('Portes', 'key-round', d.s, d.door, d.s + ' ' + d.door + ' ' + d.area, () => {
        state.filters.door = d.s;
        state.filters.area = '';
        if (state.view === 'principes') renderView();
        setHash('principes');
      });
    for (const d of D.domains)
      add('Domaines du serveur', 'folder-tree', d.n, '', d.n, () =>
        jump('domaines', { kind: 'domain', name: d.n })
      );
    for (const p of D.packages)
      add('Paquets du domaine agents', 'boxes', p.n, '', p.n, () =>
        jump('paquets', { kind: 'package', name: p.n })
      );
    for (const m of D.infra)
      add('Modules d\u2019infrastructure', 'boxes', m.n, '', m.n + ' ' + m.doc, () =>
        jump('modules', { kind: 'module', name: m.n })
      );
    for (const c of D.core)
      add('Socle commun', 'cog', c.n, '', c.n + ' ' + c.doc, () =>
        jump('socle', { kind: 'core', name: c.n })
      );
    for (const t of D.tables)
      add('Tables', 'database', t.n, t.d, t.n + ' ' + t.d, () =>
        jump('tables', { kind: 'table', name: t.n })
      );
    for (const j of D.jobs)
      add('T\u00e2ches planifi\u00e9es', 'clock', j.label, j.id, j.id + ' ' + j.label, () => {
        state.filters.job = j.id;
        if (state.view === 'taches') renderView();
        setHash('taches');
      });
    for (const a of D.adrs)
      add(
        'D\u00e9cisions',
        'milestone',
        'ADR-' + pad(a.n) + ' \u00b7 ' + a.title,
        frDate(a.date),
        'adr-' + pad(a.n) + ' adr-' + a.n + ' adr ' + a.n + ' ' + a.title,
        () => {
          setHash('adr-' + a.n);
          openInspector();
        }
      );
  }
  let hits = [];
  let cursor = -1;
  function search(text) {
    const words = norm(text).split(/\s+/).filter(Boolean);
    if (!words.length) return closeResults();
    const whole = words.join(' ');
    const found = [];
    for (const item of index) {
      if (!words.every(w => item.hay.includes(w))) continue;
      found.push({
        item,
        score: item.key.startsWith(whole) ? 0 : item.key.includes(whole) ? 1 : 2,
      });
    }
    found.sort((a, b) => a.score - b.score);
    const perGroup = new Map();
    hits = [];
    for (const f of found) {
      const n = perGroup.get(f.item.g) || 0;
      if (n >= 5) continue;
      perGroup.set(f.item.g, n + 1);
      hits.push(f.item);
    }
    const order = [...new Set(hits.map(x => x.g))];
    hits.sort((a, b) => order.indexOf(a.g) - order.indexOf(b.g));
    cursor = hits.length ? 0 : -1;
    results.replaceChildren();
    if (!hits.length)
      results.append(
        h('p', {
          class: 'res-empty',
          text:
            'Rien ne correspond \u00e0 \u00ab\u00a0' +
            text +
            '\u00a0\u00bb. Essaie un nom de domaine, un chemin, une table ou un num\u00e9ro de d\u00e9cision.',
        })
      );
    else {
      let group = null;
      hits.forEach((item, i) => {
        if (item.g !== group) {
          group = item.g;
          results.append(h('div', { class: 'res-g', text: group }));
        }
        results.append(
          h(
            'button',
            {
              class: 'res' + (i === cursor ? ' is-cur' : ''),
              type: 'button',
              'data-i': i,
              onclick: () => choose(i),
            },
            icon(item.icon, 16),
            h('span', { class: 'res-t', text: item.t }),
            item.s && h('span', { class: 'res-s', text: item.s })
          )
        );
      });
    }
    results.hidden = false;
  }
  function closeResults() {
    results.hidden = true;
    hits = [];
    cursor = -1;
  }
  function choose(i) {
    const item = hits[i];
    if (!item) return;
    closeResults();
    q.value = '';
    q.blur();
    item.go();
  }
  function moveCursor(delta) {
    if (!hits.length) return;
    cursor = (cursor + delta + hits.length) % hits.length;
    $$('.res', results).forEach(el => {
      const on = Number(el.dataset.i) === cursor;
      el.classList.toggle('is-cur', on);
      if (on && el.scrollIntoView) el.scrollIntoView({ block: 'nearest' });
    });
  }

  // --------------------------------------------------------------------- boot
  // ------------------------------------------------------------------- theme
  // Light unless the reader picks dark; « auto » follows the viewer, which says its theme
  // on the root element (data-theme) or, failing that, through the system preference.
  const LOOKS = [
    { id: 'light', icon: 'sun', label: 'Th\u00e8me clair' },
    { id: 'dark', icon: 'moon', label: 'Th\u00e8me sombre' },
    { id: 'auto', icon: 'monitor', label: 'Suivre le th\u00e8me de l\u2019affichage' },
  ];
  const systemDark = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function viewerLook() {
    const told = document.documentElement.getAttribute('data-theme');
    if (told === 'dark' || told === 'light') return told;
    return systemDark && systemDark.matches ? 'dark' : 'light';
  }
  function applyLook() {
    document.documentElement.setAttribute(
      'data-plan-theme',
      state.look === 'auto' ? viewerLook() : state.look
    );
    for (const button of document.querySelectorAll('#looks .icon-btn'))
      button.setAttribute('aria-pressed', button.dataset.look === state.look ? 'true' : 'false');
  }
  function buildLooks() {
    const group = document.getElementById('looks');
    for (const look of LOOKS) {
      const pick = () => {
        state.look = look.id;
        applyLook();
      };
      group.append(
        h(
          'button',
          {
            class: 'icon-btn is-sm',
            type: 'button',
            'data-look': look.id,
            'aria-pressed': 'false',
            'aria-label': look.label,
            title: look.label,
            onclick: pick,
          },
          icon(look.icon, 16)
        )
      );
    }
    if (systemDark && systemDark.addEventListener) systemDark.addEventListener('change', applyLook);
    if (window.MutationObserver)
      new MutationObserver(applyLook).observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['data-theme'],
      });
    applyLook();
  }

  function buildShell() {
    buildLooks();
    $('#navToggle').append(icon('menu', 18));
    $('.search').prepend(icon('search', 16));
    $('#stamp').textContent = 'Version ' + D.meta.version + ' du ' + frDate(D.meta.releaseDate);
    for (const group of P.nav) {
      rail.append(
        h(
          'div',
          { class: 'rail-g' },
          h('div', { class: 'rail-h', text: group.t }),
          group.items.map(id => {
            const v = views.get(id);
            return h(
              'a',
              { class: 'rail-i', href: '#' + id, 'data-view': id, onclick: closeDrawers },
              icon(v.icon, 16),
              h('span', { text: v.nav })
            );
          })
        )
      );
    }
    $('#navToggle').addEventListener('click', () => {
      app.classList.add('rail-open');
      scrim.hidden = false;
    });
    scrim.addEventListener('click', closeDrawers);
    q.addEventListener('input', () => search(q.value));
    q.addEventListener('focus', () => {
      if (q.value) search(q.value);
    });
    q.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        moveCursor(1);
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        moveCursor(-1);
      } else if (event.key === 'Enter') {
        event.preventDefault();
        choose(cursor);
      } else if (event.key === 'Escape') {
        closeResults();
        q.blur();
      }
    });
    document.addEventListener('click', event => {
      if (!event.target.closest || !event.target.closest('.search')) closeResults();
    });
    document.addEventListener('keydown', event => {
      const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(
        document.activeElement ? document.activeElement.tagName : ''
      );
      const arrows = event.key === 'ArrowRight' || event.key === 'ArrowLeft';
      if (
        (event.key === 'k' && (event.ctrlKey || event.metaKey)) ||
        (event.key === '/' && !typing)
      ) {
        event.preventDefault();
        q.focus();
        q.select();
      } else if (event.key === 'Escape' && !typing) {
        const large = diagrams.find(ctl => ctl.isLarge());
        if (large) large.enlarge(false);
        else closeDrawers();
      } else if (!typing && arrows && currentFlow()) {
        stopPlay();
        setStep(state.step + (event.key === 'ArrowRight' ? 1 : -1));
      } else if (!typing && arrows) {
        const ctl = diagrams.find(c => c.journey());
        if (ctl) {
          ctl.stop();
          ctl.setStep(ctl.step + (event.key === 'ArrowRight' ? 1 : -1));
        }
      }
    });
  }
  function relayout() {
    layoutDiagrams();
    drawOverlay();
  }
  function start(saved) {
    if (saved && saved.filters) Object.assign(state.filters, saved.filters);
    if (saved && saved.journey) Object.assign(state.journey, saved.journey);
    if (saved && saved.scenario) Object.assign(state.scenario, saved.scenario);
    if (saved && ['light', 'dark', 'auto'].includes(saved.look)) state.look = saved.look;
    buildShell();
    buildIndex();
    window.addEventListener('hashchange', route);
    route();
    let frame = 0;
    const onResize = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        diagrams.forEach(ctl => ctl.fit());
        drawOverlay();
      });
    };
    window.addEventListener('resize', onResize);
    if (window.ResizeObserver) new ResizeObserver(onResize).observe(main);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(relayout);
    const hot = window.claude && window.claude.hot;
    if (hot && hot.snapshot)
      hot.snapshot(() => ({
        filters: state.filters,
        journey: state.journey,
        scenario: state.scenario,
        look: state.look,
      }));
  }
  // The viewer's Markdown export copies the DOM: hand it every row, filtered or not.
  window.addEventListener('claude:export', event => {
    const setRows = event.detail && event.detail.setRows;
    if (!setRows) return;
    const names = ids => ids.map(id => (bricks.get(id) || {}).name || id).join(', ');
    const navs = ids => ids.map(id => (views.get(id) || {}).nav || id).join(', ');
    if ($('#adr-list'))
      setRows(
        '#adr-list',
        [...D.adrs]
          .sort((a, b) => b.n - a.n)
          .map(a => ({
            'N\u00b0': 'ADR-' + pad(a.n),
            'D\u00e9cision': a.title,
            'Th\u00e8me': (themeById.get(a.theme) || {}).name || '',
            Date: frDate(a.date),
            'R\u00e9sum\u00e9': a.sum,
          }))
      );
    if ($('#door-list'))
      setRows(
        '#door-list',
        P.doctrine.doors.map(d => ({
          Domaine: d.area,
          'Ce qui est lu': d.s,
          'La porte': d.door,
          Fichier: d.file || '',
          'D\u00e9cision': d.adr.map(n => 'ADR-' + pad(n)).join(', '),
        }))
      );
    if ($('#dom-list'))
      setRows(
        '#dom-list',
        D.domains.map(d => ({
          Domaine: d.n,
          Fichiers: d.files,
          Tables: d.tables,
          Routes: d.routes,
          Briques: names(claimedBy.get(d.n) || []),
          'Sous-architecture': navs(d.plans),
        }))
      );
    if ($('#mod-list'))
      setRows(
        '#mod-list',
        D.infra.map(m => ({
          Module: m.n,
          Chemin: m.p,
          Description: m.doc,
          Brique: names(carriedBy.get(m.n) || []),
          'Sous-architecture': navs(m.plans),
        }))
      );
    if ($('#pkg-list'))
      setRows(
        '#pkg-list',
        D.packages.map(p => ({
          Paquet: p.n,
          Fichiers: p.files,
          'Sous-architecture': navs([p.plan]),
        }))
      );
    if ($('#core-list'))
      setRows(
        '#core-list',
        D.core.map(c => ({
          'Entr\u00e9e': c.n,
          Chemin: c.p,
          Description: c.doc,
          'Sous-architecture': navs([c.plan]),
        }))
      );
    if ($('#tbl-list'))
      setRows(
        '#tbl-list',
        D.tables.map(t => ({
          Table: t.n,
          Domaine: t.d,
          Fichier: t.f,
          'R\u00e9f\u00e9rence': t.fk.join(', '),
          'R\u00e9f\u00e9renc\u00e9e par': (referencedBy.get(t.n) || []).join(', '),
        }))
      );
    if ($('#svc-list'))
      setRows(
        '#svc-list',
        D.services.map(sv => ({
          Service: sv.n,
          Image: sv.image,
          Profil: sv.profile || 'socle',
          'R\u00e9seaux': sv.nets.join(', '),
          Ports: sv.ports.join(', '),
        }))
      );
    if ($('#job-list'))
      setRows(
        '#job-list',
        D.jobs.map(j => ({ 'T\u00e2che': j.id, 'Ce qu\u2019elle fait': j.label }))
      );
  });
  const hot = window.claude && window.claude.hot;
  if (hot && hot.ready) hot.ready(start);
  else start((hot && hot.data) || {});
})();
