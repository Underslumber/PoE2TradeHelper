from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "app" / "web" / "static" / "app.js"
I18N_JS = ROOT / "app" / "web" / "static" / "i18n.js"


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    for candidate in [
        Path(sys.prefix) / "Lib" / "site-packages" / "playwright" / "driver" / "node.exe",
        ROOT / ".venv" / "Lib" / "site-packages" / "playwright" / "driver" / "node.exe",
    ]:
        if candidate.exists():
            return str(candidate)
    return None


NODE_BIN = _find_node()


@pytest.mark.skipif(NODE_BIN is None, reason="Node.js is required for UI runtime tests")
def test_ops_and_cross_ui_runtime_behavior() -> None:
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const appSource = fs.readFileSync(process.argv[1], 'utf8');
const i18nSource = fs.readFileSync(process.argv[2], 'utf8');

function extract(name) {
  const start = appSource.search(new RegExp(`^(?:async )?function ${name}\\(`, 'm'));
  assert(start >= 0, `missing function ${name}`);
  const rest = appSource.slice(start);
  const close = rest.match(/\r?\n}\r?\n/);
  assert(close, `could not find closing brace for ${name}`);
  return rest.slice(0, close.index + close[0].length);
}

const i18nCtx = { window: {} };
vm.createContext(i18nCtx);
vm.runInContext(i18nSource, i18nCtx);
const I18N = i18nCtx.window.POE2_I18N;
assert(I18N && I18N.ru && I18N.en);

function makeElement(id = '') {
  const listeners = {};
  return {
    id,
    innerHTML: '',
    value: '',
    className: '',
    children: [],
    dataset: {},
    listeners,
    classList: {
      set: new Set(),
      toggle(cls, force) {
        if (force === undefined) {
          if (this.set.has(cls)) this.set.delete(cls);
          else this.set.add(cls);
        } else if (force) this.set.add(cls);
        else this.set.delete(cls);
      },
      contains(cls) { return this.set.has(cls); },
    },
    appendChild(child) {
      this.children.push(child);
      this.innerHTML += child.innerHTML || '';
      return child;
    },
    querySelectorAll(selector) {
      const attrMatch = selector.match(/^\[([a-z0-9-]+)\]$/i);
      if (!attrMatch) return [];
      const attr = attrMatch[1];
      const camel = attr.replace(/^data-/, '').replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      const re = new RegExp(`${attr}="([^"]+)"`, 'g');
      const matched = [];
      let m;
      while ((m = re.exec(this.innerHTML)) !== null) {
        const btn = makeElement('');
        btn.dataset[camel] = m[1];
        matched.push(btn);
      }
      this._queried = this._queried || {};
      this._queried[selector] = matched;
      return matched;
    },
    addEventListener(type, fn) {
      listeners[type] = listeners[type] || [];
      listeners[type].push(fn);
    },
    click() {
      (listeners.click || []).forEach(fn => fn({ target: this }));
    },
  };
}

const elements = {
  'live-league': Object.assign(makeElement('live-league'), { value: 'Forbidden Rites' }),
  'live-status': Object.assign(makeElement('live-status'), { value: 'any' }),
  'chain-max-steps': Object.assign(makeElement('chain-max-steps'), { value: '5' }),
  'chain-depth-control': makeElement('chain-depth-control'),
  'advice-list-ops': makeElement('advice-list-ops'),
  'advice-list-cross': makeElement('advice-list-cross'),
  'ops-cards-host': makeElement('ops-cards-host'),
  'cross-cycles-host': makeElement('cross-cycles-host'),
  'cross-near-host': makeElement('cross-near-host'),
  'cross-rates-host': makeElement('cross-rates-host'),
  'cross-near-list': makeElement('cross-near-list'),
};

const requests = [];
const context = {
  URLSearchParams,
  AbortController,
  Date,
  Intl,
  Number,
  Math,
  Array,
  Set,
  Map,
  JSON,
  CROSS_LIQUID_CANDIDATES: ['exalted', 'divine', 'chaos', 'annul', 'vaal', 'chance'],
  CROSS_MAX_TARGETS: 8,
  OPS_RECIPE_CATEGORIES: ['Delirium', 'Breach', 'Fragments', 'Ritual'],
  state: {
    lang: 'ru',
    selectedCategory: 'Breach',
    activeAdviceTab: 'ops',
    advice: [],
    categories: {
      Currency: [
        { id: 'exalted', text: 'Exalted Orb', text_ru: 'Сфера возвышения', image: '/ex.png' },
        { id: 'divine', text: 'Divine Orb', text_ru: 'Божественная сфера', image: '/div.png' },
        { id: 'chaos', text: 'Chaos Orb', text_ru: 'Сфера хаоса', image: '/chaos.png' },
      ],
      Breach: [
        { id: 'breach-splinter', text: 'Breach Splinter', text_ru: 'Осколок Разлома', image: '/bs.png' },
        { id: 'breachstone', text: 'Breachstone', text_ru: 'Камень Разлома', image: '/stone.png' },
      ],
      Fragments: [
        { id: 'cowardly-fate', text: 'Cowardly Fate', text_ru: 'Трусливый конец', image: '/cf.png' },
      ],
    },
    categoryMeta: [
      { id: 'Breach', label: 'Breach', label_ru: 'Разлом' },
      { id: 'Fragments', label: 'Fragments', label_ru: 'Фрагменты' },
    ],
    rates: {
      Breach: {
        created_ts: Date.now() / 1000 - 120,
        recipes: {
          known_recipes: 1,
          known_sets: 0,
          opportunities: [
            {
              kind: 'recipe',
              category: 'Breach',
              source: 'breach-splinter',
              result: 'breachstone',
              input_count: 300,
              unit_cost: 0.1,
              path_steps: 1,
              source_name_ru: 'Осколок Разлома',
              source_name_en: 'Breach Splinter',
              result_name_ru: 'Камень Разлома',
              result_name_en: 'Breachstone',
              target: 'exalted',
              craft_cost: 30,
              result_value: 45,
              result_change: null,
              profit: 15,
              margin: 0.5,
              result_sparkline: [36, 40, 45],
              min_volume: 80,
              execution: { quality: 'good', score: 90, executable: true, volume: 80, risk_flags: [] },
              risk_flags: [],
              severity: 'signal',
              rank_score: 75,
            },
          ],
          set_costs: [
            {
              kind: 'entry_set',
              category: 'Fragments',
              set_id: 'ultimatum-fate-set',
              label_ru: 'Комплект ключей Испытаний',
              label_en: 'Ultimatum fate set',
              target: 'exalted',
              set_cost: 30,
              components: [{ source: 'cowardly-fate', input_count: 1, cost: 30, source_name_ru: 'Трусливый конец', source_name_en: 'Cowardly Fate' }],
              execution: { quality: 'good', volume: 50, risk_flags: [] },
            },
          ],
        },
      },
    },
    opsControls: {
      scope: 'auto',
      filter: 'profitable',
      sort: 'rank',
      allData: null,
      allKey: '',
      loadingKey: '',
      isLoadingAll: false,
      allError: '',
      requestId: 0,
      abortController: null,
    },
    crossDeals: [],
    crossNearDeals: [],
    crossDealsMeta: null,
    crossDealsKey: '',
    crossDealsLoadingKey: '',
    crossDealsError: '',
    isLoadingCrossDeals: false,
    crossDealsRequestId: 0,
    crossDealsAbortController: null,
    crossControls: { targets: null, feePct: 0.3, status: 'online', preset: 'core' },
  },
  document: {
    createElement: () => makeElement('article'),
  },
  byId: id => elements[id] || null,
  t: key => (I18N[context.state.lang] && I18N[context.state.lang][key]) || key,
  escapeHtml: value => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'),
  selectedTarget: () => 'exalted',
  availableTargetIds: () => ['exalted', 'divine', 'chaos'],
  currencyLabel: id => {
    const entry = context.state.categories.Currency.find(item => item.id === id);
    if (!entry) return id;
    return context.state.lang === 'ru' ? entry.text_ru : entry.text;
  },
  currencyIcon: id => (context.state.categories.Currency.find(item => item.id === id)?.image || ''),
  categoryName: cat => context.state.lang === 'ru' ? (cat.label_ru || cat.label) : cat.label,
  findAnyEntry: id => Object.values(context.state.categories).flat().find(e => e.id === id) || null,
  entryName: entry => context.state.lang === 'ru' ? (entry.text_ru || entry.text || entry.id) : (entry.text || entry.id),
  entryIcon: entry => entry?.image || '',
  itemTitleMarkup: (name) => `<span>${name}</span>`,
  loadingMarkup: text => `<div class="loading">${text}</div>`,
  scheduleMiniCanvasHydrate: () => {},
  chartValuesForCurrent: values => values.map(Number).filter(Number.isFinite),
  normalizedTimedSeries: () => [],
  chartAmountFormatter: () => v => String(v),
  formatChange: v => {
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return '-';
    const n = Number(v);
    return `${n > 0 ? '+' : ''}${n.toFixed(1).replace(/\.0$/, '')}%`;
  },
  fetch: (url, opts) => new Promise((resolve, reject) => requests.push({ url, signal: opts?.signal, resolve, reject })),
};

const extractedNames = [
  'formatAmount',
  'roundedPriceValue',
  'formatPriceAmount',
  'formatAgeSeconds',
  'currencyMarkup',
  'adviceEntryName',
  'miniSignalChart',
  'renderAdviceCard',
  'severityBadgeLabel',
  'categoryLabelById',
  'snapshotAgeText',
  'formatExchangeRatePair',
  'opsAllKey',
  'currentCategoryHasModeledRecipes',
  'opsEffectiveScope',
  'loadAllRecipeOperations',
  'renderOperationLadder',
  'renderOperationCard',
  'renderOpsEntrySetCard',
  'renderOperationSignals',
  'adviceTitleMarkup',
  'executionQualityLabel',
  'riskFlagLabel',
  'crossSelectableCurrencies',
  'crossPresetTargets',
  'crossSelectedTargets',
  'syncChainDepthControl',
  'renderCrossCycleCard',
  'renderCrossRatesTable',
  'renderCrossDeals',
  'crossDealsKey',
  'loadCrossCurrencyDeals',
];

vm.createContext(context);
vm.runInContext(
  'const RECIPE_CATEGORY_LABELS_RU = { Delirium: "Делириум", Breach: "Разлом", Fragments: "Фрагменты", Ritual: "Ритуал" };\n'
  + extractedNames.map(extract).join('\n')
  + '\nglobalThis.api = { currencyMarkup, miniSignalChart, formatExchangeRatePair, renderOperationSignals, renderCrossDeals, loadCrossCurrencyDeals, syncChainDepthControl };',
  context,
);

(async () => {
  // 0. currencyMarkup must escape HTML in currency labels/codes.
  const xssHtml = context.api.currencyMarkup('bad"<script>');
  assert(!xssHtml.includes('<script>'), 'currencyMarkup must escape raw HTML');

  // 1. miniSignalChart must compute change from series when changeValue is null (not 0%!), and keep explicit 0.
  const chartNull = context.api.miniSignalChart([10, 12], 'basis', 12, null);
  assert.match(chartNull, /\+20%/, 'null changeValue must compute +20% from series');
  const chartZero = context.api.miniSignalChart([10, 12], 'basis', 12, 0);
  assert.match(chartZero, /7д: 0%/, 'explicit 0 changeValue must remain 0%');

  // 2. formatExchangeRatePair must show readable inverse rate instead of <0.01 for exalted -> divine.
  const rateText = context.api.formatExchangeRatePair(0.0025, 'exalted', 'divine');
  assert(!rateText.includes('<0.01'), `rate must not degrade to <0.01: ${rateText}`);
  assert.match(rateText, /400 Сфера возвышения = 1 Божественная сфера/);

  // 3. renderOperationSignals must show Breach recipe even when state.advice is empty, plus entry set cost.
  context.api.renderOperationSignals();
  const opsHtml = elements['ops-cards-host'].innerHTML;
  assert(opsHtml.includes('Камень Разлома'), 'Breach recipe must render in ops tab when advice is empty');
  assert(!opsHtml.includes('undefined'), 'ops card must not contain undefined');
  assert(opsHtml.includes('+25%'), 'operation result sparkline 36->45 must display +25%');
  assert(elements['advice-list-ops'].innerHTML.includes('Комплект ключей Испытаний'), 'entry sets must render in ops tab');

  // Clicking scope button "all" must trigger a single /api/trade/recipes?category=all request.
  const allBtn = elements['advice-list-ops']._queried['[data-ops-scope]'].find(b => b.dataset.opsScope === 'all');
  assert(allBtn, 'scope button for all recipes must exist');
  allBtn.click();
  assert.equal(requests.length, 1);
  assert.match(requests[0].url, /category=all/);
  requests[0].resolve({ ok: true, json: async () => ({ stored: true, category: 'all', categories: [], opportunities: [], set_costs: [] }) });
  await new Promise(resolve => setTimeout(resolve, 0));

  // English localization check on same data.
  context.state.opsControls.scope = 'current';
  context.state.lang = 'en';
  elements['ops-cards-host'].innerHTML = '';
  context.api.renderOperationSignals();
  assert(elements['ops-cards-host'].innerHTML.includes('Breachstone'), 'EN ops card must render English names');
  assert(!elements['ops-cards-host'].innerHTML.includes('Камень Разлома'), 'EN ops card must not leak Russian names');
  context.state.lang = 'ru';

  // 4. syncChainDepthControl bounds cross depth to 2..selectedTargets.length.
  context.api.syncChainDepthControl('cross');
  assert(!elements['chain-max-steps'].innerHTML.includes('value="1"'), 'cross depth must not offer 1');
  assert(!elements['chain-max-steps'].innerHTML.includes('value="4"'), '3 currencies cannot form a 4-step simple cycle');

  // 5. loadCrossCurrencyDeals deduplicates same-key in-flight requests and aborts on league switch.
  const reqStartCount = requests.length;
  const req1 = context.api.loadCrossCurrencyDeals(false);
  const req1Dup = context.api.loadCrossCurrencyDeals(false);
  assert.equal(requests.length, reqStartCount + 1, 'same-key in-flight cross request must NOT restart or abort');
  assert.equal(requests[reqStartCount].signal.aborted, false);
  await req1Dup;

  elements['live-league'].value = 'Fate of the Vaal';
  const req2 = context.api.loadCrossCurrencyDeals(false);
  assert.equal(requests.length, reqStartCount + 2);
  assert.equal(requests[reqStartCount].signal.aborted, true, 'old cross request must be aborted on league switch');

  requests[reqStartCount + 1].resolve({
    ok: true,
    json: async () => ({
      created_ts: Date.now() / 1000,
      league: 'Fate of the Vaal',
      base: 'exalted',
      edge_count: 6,
      pair_count: 6,
      failed_pairs: 0,
      fee_pct: 0.003,
      cached: false,
      cycles: [],
      near_cycles: [
        {
          route: ['exalted', 'divine', 'exalted'],
          step_count: 2,
          margin: -0.006,
          raw_margin: 0.0,
          max_start_amount: 500,
          min_start_amount: 100,
          max_profit: 0,
          sample_start_amount: 500,
          sample_profit: -3,
          executable: true,
          risk_flags: [],
          severity: 'watch',
          min_offers: 4,
          steps: [
            { from: 'exalted', to: 'divine', rate: 0.0025, effective_rate: 0.00249, available_from: 500, stock_known: true, offer_count: 4, sample_amount_in: 500, sample_amount_out: 1.245 },
          ],
        },
      ],
      edges: [
        { from: 'exalted', to: 'divine', raw_rate: 0.0025, effective_rate: 0.00249, available_from: 500, stock_known: true, offer_count: 4 },
      ],
    }),
  });
  await req2;
  // Resolve stale req1 late — must NOT overwrite Fate of the Vaal result.
  requests[reqStartCount].resolve({ ok: true, json: async () => ({ league: 'Forbidden Rites', cycles: [{ route: ['exalted', 'chaos', 'exalted'] }] }) });
  await req1;
  assert.equal(context.state.crossDealsMeta.league, 'Fate of the Vaal');
  assert.equal(context.state.crossNearDeals.length, 1);
  assert(elements['cross-near-host'].innerHTML.includes('Ближайшие к безубыточности маршруты'));
  assert(elements['cross-near-list'].innerHTML.includes('-3 Сфера возвышения'), 'losing near_cycle must show negative sample_profit (-3), not max_profit (0)');
  assert(elements['cross-rates-host'].innerHTML.includes('Проверенные прямые курсы'));

  // 6. Total failure returned as HTTP 200 (failed_pairs >= pair_count, edge_count === 0) must show error and NOT cache key.
  const totalFailReq = context.api.loadCrossCurrencyDeals(true);
  requests[reqStartCount + 2].resolve({
    ok: true,
    json: async () => ({
      created_ts: Date.now() / 1000,
      league: 'Fate of the Vaal',
      base: 'exalted',
      edge_count: 0,
      pair_count: 6,
      failed_pairs: 6,
      rate_limited: true,
      retry_after: 30,
      fee_pct: 0.003,
      cycles: [],
      near_cycles: [],
      edges: [],
      errors: [{ have: 'exalted', want: 'divine', error: 'HTTP 429', rate_limited: true, retry_after: 30 }],
    }),
  });
  await totalFailReq;
  assert(context.state.crossDealsError.includes('30'), 'total 429 failure must surface retry-after error');
  assert.equal(context.state.crossDealsKey, '', 'total failure must NOT be cached as a successful key');
  assert(elements['advice-list-cross'].innerHTML.includes('Не удалось получить курсы обмена'));

  // HTTP error must also surface error and leave crossDealsKey empty.
  const failReq = context.api.loadCrossCurrencyDeals(true);
  requests[reqStartCount + 3].resolve({ ok: false, json: async () => ({ error: 'trade2 unavailable' }) });
  await failReq;
  assert.equal(context.state.crossDealsError, 'trade2 unavailable');
  assert.equal(context.state.crossDealsKey, '');
  assert(elements['advice-list-cross'].innerHTML.includes('trade2 unavailable'));
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
"""
    result = subprocess.run(
        [NODE_BIN or "node", "-e", script, str(APP_JS), str(I18N_JS)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, f"Ops/Cross UI runtime test failed:\n{result.stdout}\n{result.stderr}"
