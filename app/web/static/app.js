// Economy table page

const PUBLIC_CONFIG = window.POE2_PUBLIC_CONFIG || {};
const ACCOUNT_API_ORIGIN = String(PUBLIC_CONFIG.accountApiOrigin || '').replace(/\/+$/, '');
const CANONICAL_UI_ORIGIN = String(PUBLIC_CONFIG.canonicalOrigin || '').replace(/\/+$/, '');

function accountApiUrl(url) {
  const value = String(url || '');
  if (
    ACCOUNT_API_ORIGIN &&
    CANONICAL_UI_ORIGIN &&
    window.location.origin === CANONICAL_UI_ORIGIN &&
    value.startsWith('/api/')
  ) {
    return `${ACCOUNT_API_ORIGIN}${value}`;
  }
  return value;
}

function buildColumns(data) {
  const cols = [
    { data: 'name', title: t('item'), render: (data, type, row) => {
        const iconPath = row.icon_local ? `/icons/${row.icon_local}` : row.icon_url;
        const icon = iconPath ? `<img src="${iconPath}" alt="icon">` : '';
        return `<span class="icon-cell">${icon}<span>${data}</span></span>`;
      }
    }
  ];
  (data.columns || []).forEach(col => {
    cols.push({ data: `columns.${col}`, title: col, defaultContent: '' });
  });
  return cols;
}

function loadTable() {
  const league = byId('league').value;
  const category = byId('category').value;
  const search = byId('search').value;
  const params = new URLSearchParams();
  if (league) params.append('league', league);
  if (category) params.append('category', category);
  if (search) params.append('q', search);
  fetch(`/api/rows?${params.toString()}`)
    .then(r => r.json())
    .then(data => {
      const columns = buildColumns(data);
      if (window.economyTable) {
        window.economyTable.clear();
        window.economyTable.destroy();
      }
      const header = byId('columns-header');
      header.innerHTML = '';
      columns.forEach(col => {
        const th = document.createElement('th');
        th.textContent = col.title;
        header.appendChild(th);
      });
      window.economyTable = new DataTable('#economy-table', {
        data: data.rows,
        columns: columns,
        paging: true,
        searching: false,
        info: true,
        order: [],
        language: {
          lengthMenu: t('tableLengthMenu'),
          info: t('tableInfo'),
          infoEmpty: t('tableInfoEmpty'),
          infoFiltered: t('tableInfoFiltered'),
          emptyTable: t('tableInfoEmpty'),
          zeroRecords: t('tableZeroRecords'),
          loadingRecords: t('loading'),
          paginate: { first: t('tableFirst'), previous: t('tablePrevious'), next: t('tableNext'), last: t('tableLast') },
          aria: { orderable: t('tableSort'), orderableReverse: t('tableSortReverse'), orderableRemove: t('tableSortRemove') },
        },
      });
    });
}

function initEconomyTable() {
  applyLanguage();
  ['league', 'category', 'search'].forEach(id => {
    const el = byId(id);
    el.addEventListener('change', loadTable);
    if (id === 'search') {
      el.addEventListener('keyup', () => {
        clearTimeout(window._searchTimer);
        window._searchTimer = setTimeout(loadTable, 300);
      });
    }
  });
  loadTable();
}

window.initEconomyTable = initEconomyTable;

// Shared live page state

const i18n = window.POE2_I18N || { ru: {}, en: {} };
const HISTORY_SERIES_LIMIT = 1500;
const HISTORY_SERIES_CACHE_TTL_MS = 5 * 60 * 1000;
const HISTORY_SERIES_RETRY_MS = 30 * 1000;
const MAIN_VIEW_STORAGE_KEY = 'poe2-main-view';
const PUBLIC_MAIN_VIEWS = ['market', 'signals', 'lots', 'cabinet'];
const BASE_MARKET_LIMIT_STORAGE_KEY = 'poe2-base-market-limit';
const BASE_MARKET_MIN_ILVL_STORAGE_KEY = 'poe2-base-market-min-ilvl';
const BASE_MARKET_PRICE_TRIGGER_STORAGE_KEY = 'poe2-base-market-price-trigger';
const BASE_MARKET_PRICE_VALUE_STORAGE_KEY = 'poe2-base-market-price-value';
const BASE_MARKET_PRICE_CURRENCY_STORAGE_KEY = 'poe2-base-market-price-currency';
const BASE_MARKET_HIDE_WEAK_ACTIVITY_STORAGE_KEY = 'poe2-base-market-hide-weak-activity';
const BASE_MARKET_DEFAULT_LIMIT = '40';
const BASE_MARKET_LIMIT_VALUES = new Set(['0', '40', '10']);

function loadJsonState(key, fallback) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || '');
    return value && typeof value === 'object' ? value : fallback;
  } catch {
    return fallback;
  }
}

const state = {
  lang: localStorage.getItem('poe2-lang') || 'ru',
  leagues: [],
  categories: {},
  categoryMeta: [],
  selectedCategory: 'Currency',
  selectedItemId: null,
  detailTarget: 'auto',
  detailChartMetric: 'price',
  detailChartStyle: localStorage.getItem('poe2-detail-chart-style') === 'area' ? 'area' : 'candles',
  detailChartLayers: loadJsonState('poe2-detail-chart-layers', { ema: true, levels: true, volume: true }),
  detailChartEngine: null,
  toasts: [],
  toastSeq: 0,
  cmdkOpen: false,
  cmdkIndex: 0,
  cmdkReturnFocus: null,
  chartDays: Number(localStorage.getItem('poe2-chart-days') || 7),
  detailSeriesCache: {},
  detailSeriesLoading: {},
  detailSeriesRetryAt: {},
  accountChartSeriesCache: {},
  accountChartSeriesLoading: {},
  accountChartSeriesRetryAt: {},
  maxChartDaysAvailable: 7,
  rates: {},
  detailRates: {},
  advice: [],
  mainView: 'market',
  categorySidebarOpen: false,
  activeAdviceTab: 'market',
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
  crossControls: {
    targets: null,
    feePct: 0.3,
    status: 'online',
    preset: 'core',
  },
  activeTrades: [],
  activeTradesKey: '',
  isLoadingActiveTrades: false,
  historyTrends: [],
  historyTrendsKey: '',
  pendingHistoryTrendsData: null,
  isLoadingHistoryTrends: false,
  marketDiagnostics: null,
  marketDiagnosticsKey: '',
  marketDiagnosticsError: '',
  isLoadingMarketDiagnostics: false,
  aiAnalysis: {
    job: null,
    isRunning: false,
    pollTimer: null,
  },
  aiHistory: {
    items: [],
    isLoading: false,
    error: '',
    loaded: false,
  },
  itemParser: {
    result: null,
    isLoading: false,
    error: '',
    loadingKey: '',
  },
  currencyAnalysis: {
    context: null,
    error: '',
    isLoading: false,
    signals: null,
    signalsError: '',
    signalsLoading: false,
    signalsLoadingKey: '',
    signalsLoadedKey: '',
    aiJob: null,
    aiRunning: false,
    pollTimer: null,
  },
  positionAdvice: {
    data: null,
    error: '',
    isLoading: false,
    loadingKey: '',
    loadedKey: '',
    timer: null,
  },
  rubMarket: {
    context: null,
    error: '',
    isLoading: false,
    loadedKey: '',
    target: localStorage.getItem('poe2-rub-target') || 'divine',
    historyDays: Number(localStorage.getItem('poe2-rub-days') ?? 30),
  },
  accountActiveTab: localStorage.getItem('poe2-account-tab') || 'tracking',
  sellerLots: null,
  sellerLotsParams: null,
  sellerLotsCache: {},
  sellerLotMarketCache: {},
  sellerLotProfiles: loadJsonState('poe2-seller-lot-profiles', {}),
  focusedSellerLotId: '',
  isLoadingSellerLots: false,
  sellerLotsAbortController: null,
  sellerLotsRequestId: 0,
  lotSubtab: localStorage.getItem('poe2-lot-subtab') || 'seller',
  baseMarket: null,
  baseMarketParams: null,
  baseMarketHistoryCache: {},
  baseMarketHistoryLoading: {},
  baseMarketHistoryRetryAt: {},
  baseMarketError: '',
  focusedBaseMarketId: '',
  isLoadingBaseMarket: false,
  baseMarketAbortController: null,
  baseMarketRequestId: 0,
  baseMarketFilterTimer: null,
  baseMarketPollTimer: null,
  baseMarketSort: {
    key: localStorage.getItem('poe2-base-market-sort-key') || 'low',
    direction: localStorage.getItem('poe2-base-market-sort-direction') || 'asc',
  },
  account: {
    authenticated: false,
    user: null,
    pins: [],
    trades: [],
    tradeReport: null,
    notifications: [],
    adminUsers: [],
    adminMetrics: null,
    telegramConfigured: false,
    targetCurrency: localStorage.getItem('poe2-account-target') || 'exalted',
    benchmarkCurrency: localStorage.getItem('poe2-account-benchmark') || 'divine',
    benchmarkRates: {},
    defaultSeller: '',
  },
  isAccountLoading: false,
  autoRefreshMs: Number(localStorage.getItem('poe2-auto-refresh-ms') ?? 30000),
  autoRefreshTimer: null,
  isRefreshing: false,
  isCheckingLatest: false,
  sort: { key: 'name', direction: 'asc' },
};

const preferredTargets = ['exalted', 'divine', 'chaos'];
const CROSS_LIQUID_CANDIDATES = [
  'exalted',
  'divine',
  'chaos',
  'annul',
  'vaal',
  'chance',
  'regal',
  'alchemy',
  'greater-exalted-orb',
  'perfect-exalted-orb',
  'greater-chaos-orb',
  'perfect-chaos-orb',
];
const CROSS_MAX_TARGETS = 8;
const OPS_RECIPE_CATEGORIES = ['Delirium', 'Breach', 'Fragments', 'Ritual'];
const CROSS_MIN_VOLUME = 10;
const SELLER_LOT_AUTO_MARKET_LIMIT = 20;
const MARKET_SIGNAL_MIN_VOLUME = 10;
const MARKET_SIGNAL_MEDIUM_VOLUME = 50;
const MARKET_SIGNAL_NOTABLE_CHANGE = 8;
const MARKET_SIGNAL_STRONG_CHANGE = 25;
const MARKET_SIGNAL_TOP_CANDIDATES = 8;
const LEAGUES_REFERENCE_TIMEOUT_MS = 5000;
const STATIC_REFERENCE_TIMEOUT_MS = 5000;
const CURRENCY_SIGNAL_FRAGMENT_IDS = new Set(['deadly-fate', 'victorious-fate', 'cowardly-fate']);

function fallbackTradeLeagues() {
  return [
    { id: 'Conquerors of Wraeclast', text: 'Conquerors of Wraeclast', realm: 'poe2' },
    { id: 'HC Conquerors of Wraeclast', text: 'HC Conquerors of Wraeclast', realm: 'poe2' },
    { id: 'Standard', text: 'Standard', realm: 'poe2' },
    { id: 'Hardcore', text: 'Hardcore', realm: 'poe2' },
  ];
}

// DOM helpers

function byId(id) {
  return document.getElementById(id);
}

function setText(id, value) {
  const element = byId(id);
  if (element) element.textContent = value;
}

// Localization

function t(key) {
  const messages = i18n[state.lang] || {};
  return Object.prototype.hasOwnProperty.call(messages, key) ? messages[key] : key;
}

function applyLanguage() {
  document.documentElement.lang = state.lang;
  document.querySelectorAll('[data-i18n]').forEach(el => {
    el.textContent = t(el.dataset.i18n);
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    el.placeholder = t(el.dataset.i18nPlaceholder);
  });
  document.querySelector('.language-switch')?.setAttribute('aria-label', t('languageLabel'));
  document.querySelector('.detail-chart-style-tabs')?.setAttribute('aria-label', t('chartStyleGroup'));
  byId('cmdk-modal')?.setAttribute('aria-label', t('cmdkDialogLabel'));
  byId('cmdk-close-btn')?.setAttribute('aria-label', t('detailClose'));
  byId('detail-drawer-close')?.setAttribute('aria-label', t('detailClose'));
  if (state.cmdkOpen) renderCmdkList();
  state.detailChartEngine?.redraw();
  byId('lang-ru')?.classList.toggle('active', state.lang === 'ru');
  byId('lang-en')?.classList.toggle('active', state.lang === 'en');
  fillStatusSelect();
  fillTargetCurrencySelect();
  fillBaseMarketPriceCurrencySelect();
  updateBaseMarketPriceTriggerTitle();
  byId('base-market-price-value')?.setAttribute('aria-label', t('baseMarketPriceValue'));
  fillAccountTargetCurrencySelect();
  fillBenchmarkCurrencySelect();
  fillAutoRefreshSelect();
  fillChartDaysSelects();
  renderTargetCurrencyInfo();
  renderCategories();
  renderMarket();
  renderAdvice(state.advice);
  renderCurrencySignalsPanel();
  renderPositionAdvicePanel();
  renderSellerLots();
  renderCabinet();
  renderAdminNavigation();
  renderAdminPanel();
  renderAiNavigation();
  renderAiPanel();
  renderAiHistory();
  renderItemParser();
  renderRubMarketPanel();
  renderLotSubtabs();
  renderBaseMarket();
  renderDetailAccountStatus();
  switchMainView(state.mainView);
  renderCategorySidebar();
  fillDetailTargetSelect();
  renderSelectedItemDetail();
}

function entryName(entry) {
  return state.lang === 'ru' ? (entry.text_ru || entry.text) : entry.text;
}

function categoryName(category) {
  return state.lang === 'ru' ? (category.label_ru || category.label) : category.label;
}

// Page feedback

function setLiveError(message) {
  const error = byId('live-error');
  if (!error) return;
  if (!message) {
    error.classList.add('d-none');
    error.textContent = '';
    return;
  }
  error.textContent = message;
  error.classList.remove('d-none');
}

// Formatting

function formatAmount(value) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  if (Math.abs(number) >= 1000) return Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', { maximumFractionDigits: 1, notation: 'compact' }).format(number);
  return Number.isInteger(number) ? String(number) : number.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
}

function roundedPriceValue(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  const rounded = Math.round(number * 100) / 100;
  return Object.is(rounded, -0) ? 0 : rounded;
}

function formatPriceAmount(value) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  if (number > 0 && number < 0.01) return '<0.01';
  const rounded = roundedPriceValue(number);
  if (rounded === null) return String(value);
  if (Math.abs(rounded) >= 1000) {
    return Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', { maximumFractionDigits: 2, notation: 'compact' }).format(rounded);
  }
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
}

function priceInputValue(value) {
  const number = Number(value);
  const rounded = roundedPriceValue(value);
  if (rounded === null) return '';
  if (number > 0 && rounded === 0) return '0.01';
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
}

function formatChartAmount(value) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  if (number > 0 && number < 0.01) return '<0.01';
  if (Math.abs(number) >= 1000) {
    return Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', { maximumFractionDigits: 2, notation: 'compact' }).format(number);
  }
  if (Number.isInteger(number)) return String(number);
  const abs = Math.abs(number);
  const decimals = abs >= 0.01 ? 2 : 6;
  return number.toFixed(decimals).replace(/0+$/, '').replace(/\.$/, '');
}

function chartDecimalsForStep(step) {
  const normalizedStep = Math.abs(Number(step));
  if (!Number.isFinite(normalizedStep) || normalizedStep <= 0) return null;
  let decimals = 0;
  let scaled = normalizedStep;
  while (scaled < 1 && decimals < 6) {
    scaled *= 10;
    decimals += 1;
  }
  return Math.min(6, decimals + 1);
}

function formatChartAmountWithDecimals(value, decimals) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  if (number > 0 && number < 0.01) return '<0.01';
  if (Math.abs(number) >= 1000) {
    return Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', { maximumFractionDigits: 2, notation: 'compact' }).format(number);
  }
  if (decimals === null || decimals === undefined) return formatChartAmount(number);
  const cappedDecimals = Math.max(0, Math.min(2, decimals));
  if (Number.isInteger(number) && cappedDecimals <= 0) return String(number);
  return number.toFixed(cappedDecimals).replace(/0+$/, '').replace(/\.$/, '');
}

function chartAmountFormatter(minValue, maxValue, tickCount = 6) {
  const min = Number(minValue);
  const max = Number(maxValue);
  if (!Number.isFinite(min) || !Number.isFinite(max)) return formatChartAmount;
  const step = Math.abs(max - min) / Math.max(1, tickCount);
  const decimals = chartDecimalsForStep(step);
  return value => formatChartAmountWithDecimals(value, decimals);
}

function chartDayOptions() {
  const maxDays = Math.max(7, Number(state.maxChartDaysAvailable || 7));
  return [3, 7, 14, 30]
    .filter(days => days <= 7 || maxDays >= days)
    .map(days => ({ id: String(days), text: `${days}` }));
}

function selectedChartDays() {
  const allowed = chartDayOptions().map(option => Number(option.id));
  return allowed.includes(state.chartDays) ? state.chartDays : Math.max(...allowed.filter(days => days <= 7));
}

function chartBasisText(days) {
  return state.lang === 'ru' ? `цена за ${days} д.` : `${days}-day price`;
}

function chartPeriodLabel(days, available) {
  const visible = Math.min(days, available || days);
  if (state.lang === 'ru') {
    return visible === days ? `${days} д.` : `доступно ${visible} д.`;
  }
  return visible === days ? `${days}d` : `${visible}d available`;
}

function fillChartDaysSelects() {
  const selected = selectedChartDays();
  if (state.chartDays !== selected) {
    state.chartDays = selected;
    localStorage.setItem('poe2-chart-days', String(state.chartDays));
  }
  document.querySelectorAll('[data-chart-days-select]').forEach(select => {
    fillSelect(select, chartDayOptions(), String(selected));
  });
}

function updateChartDays(value) {
  const days = Number(value);
  const allowed = chartDayOptions().map(option => Number(option.id));
  state.chartDays = allowed.includes(days) ? days : selectedChartDays();
  localStorage.setItem('poe2-chart-days', String(state.chartDays));
  fillChartDaysSelects();
  renderCabinet();
  queueAccountChartSeriesLoad();
  renderSelectedItemDetail();
}

function limitedChartValues(values) {
  const days = selectedChartDays();
  return (values || []).slice(-days);
}

function formatChange(value) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return '-';
  const sign = number > 0 ? '+' : '';
  return `${sign}${number.toFixed(1).replace(/\.0$/, '')}%`;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function loadingMarkup(message, mode = 'block') {
  const className = mode === 'inline' ? 'loading-inline' : 'loading-block';
  return `<span class="${className}"><span class="loading-spinner" aria-hidden="true"></span><span>${escapeHtml(message)}</span></span>`;
}

function cleanPoeText(value) {
  if (value && typeof value === 'object') {
    value = value.description || value.text || value.name || '';
  }
  let text = String(value ?? '');
  if (!text) return '';
  const tags = new Set();
  text = text.replace(/<<set:([A-Z0-9_]+)>>/gi, (_, tag) => {
    tags.add(String(tag || '').toUpperCase());
    return '';
  });
  text = text.replace(
    /<if:([A-Z0-9_]+)>\{([^}]*)\}((?:<elif:[A-Z0-9_]+>\{[^}]*\})*)/gi,
    (_, firstTag, firstText, rest) => {
      const branches = [[String(firstTag).toUpperCase(), firstText]];
      const re = /<elif:([A-Z0-9_]+)>\{([^}]*)\}/gi;
      let match = re.exec(rest || '');
      while (match) {
        branches.push([String(match[1]).toUpperCase(), match[2]]);
        match = re.exec(rest || '');
      }
      const picked = branches.find(([tag]) => tags.has(tag)) || branches[0];
      return picked ? picked[1] : '';
    },
  );
  text = text.replace(/\[[^\]|]+\|([^\]]+)\]/g, '$1');
  text = text.replace(/\[([^\]]+)\]/g, '$1');
  return text.replace(/\s+/g, ' ').trim();
}

function rarityLabel(rarity) {
  const key = `rarity${String(rarity || '').toLowerCase().replace(/^\w/, char => char.toUpperCase())}`;
  return t(key) === key ? (rarity || '-') : t(key);
}

function setLoadingStatus(element, message) {
  if (!element) return;
  element.innerHTML = loadingMarkup(message, 'inline');
}

function formatDateTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '-';
  return date.toLocaleString(state.lang === 'ru' ? 'ru-RU' : 'en-US');
}

function listingAgeText(lot) {
  const days = Number(lot?.listed_age_days);
  if (!Number.isFinite(days) || days < 0) return '';
  if (days < 1) return t('listedAgeToday');
  if (days < 60) return `${formatAmount(Math.floor(days))} ${t('listedAgeDaysAgo')}`;
  const months = Math.floor(days / 30);
  if (months < 24) return `${formatAmount(months)} ${t('listedAgeMonthsAgo')}`;
  return `${formatAmount(Math.floor(months / 12))} ${t('listedAgeYearsAgo')}`;
}

function snapshotLabel(data = {}) {
  if (data.live_refresh_timeout && (data.stored || data.cached)) return t('liveRefreshFallbackLabel');
  if (data.live_refresh_timeout) return t('liveRefreshTimeoutLabel');
  if (data.stored) return t('savedSnapshotLabel');
  if (data.cached) return t('cacheLabel');
  return '';
}

function formatSnapshotStamp(data = {}) {
  const createdTs = Number(data.created_ts || 0);
  if (!createdTs) return '-';
  const stamp = new Date(createdTs * 1000).toLocaleTimeString(state.lang === 'ru' ? 'ru-RU' : 'en-US');
  const label = snapshotLabel(data);
  return label ? `${stamp} ${label}` : stamp;
}

function formatAgeSeconds(value) {
  const seconds = Number(value);
  if (!Number.isFinite(seconds) || seconds < 0) return '-';
  if (seconds < 90) return state.lang === 'ru' ? `${Math.round(seconds)} сек.` : `${Math.round(seconds)} sec`;
  const minutes = seconds / 60;
  if (minutes < 90) return state.lang === 'ru' ? `${Math.round(minutes)} мин.` : `${Math.round(minutes)} min`;
  const hours = minutes / 60;
  if (hours < 48) return state.lang === 'ru' ? `${hours.toFixed(1).replace('.0', '')} ч.` : `${hours.toFixed(1).replace('.0', '')} h`;
  const days = hours / 24;
  return state.lang === 'ru' ? `${days.toFixed(1).replace('.0', '')} д.` : `${days.toFixed(1).replace('.0', '')} d`;
}

// Account, pins, and trade journal

function setAccountStatus(message) {
  ['account-status', 'auth-status'].forEach(id => {
    const element = byId(id);
    if (element) element.textContent = message || '';
  });
}

function setAuthStatusHtml(html) {
  const element = byId('auth-status');
  if (element) element.innerHTML = html || '';
}

function setDetailAccountStatus(message) {
  const element = byId('detail-account-status');
  if (element) element.textContent = message || '';
}

function renderDetailAccountStatus() {
  if (!byId('detail-account-status')) return;
  setDetailAccountStatus(state.account.authenticated ? '' : t('loginToUseCabinet'));
}

function accountCanUseAi() {
  return Boolean(state.account.authenticated && state.account.user?.can_use_ai);
}

function accountFiatRubEnabled() {
  return Boolean(state.account.authenticated && state.account.user?.fiat_rub_enabled);
}

function accountDefaultSeller() {
  return state.account.user?.default_seller_account || state.account.defaultSeller || '';
}

function applyDefaultSellerToSearch({ force = false } = {}) {
  const input = byId('lot-seller');
  const seller = accountDefaultSeller();
  if (!input || !seller) return;
  if (force || !input.value.trim()) {
    input.value = seller;
  }
}

function applyAccountUserPreferences(user) {
  if (user?.account_target_currency) {
    state.account.targetCurrency = user.account_target_currency;
    localStorage.setItem('poe2-account-target', state.account.targetCurrency);
  }
  state.account.defaultSeller = user?.default_seller_account || '';
  applyDefaultSellerToSearch();
}

async function fetchAccountJson(url, options = {}) {
  const response = await fetch(accountApiUrl(url), {
    credentials: 'include',
    ...options,
    headers: {
      ...(options.headers || {}),
    },
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok || data.error) {
    const localized = data.error_key && t(data.error_key) !== data.error_key ? t(data.error_key) : '';
    throw new Error(localized || data.error || data.detail || t('accountRequestError'));
  }
  return data;
}

function sendAccountJson(url, body, method = 'POST') {
  return fetchAccountJson(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
}

async function sendJson(url, body, method = 'POST') {
  const response = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  const data = await response.json();
  if (!response.ok || data.error) throw new Error(data.error || data.detail || t('tradeError'));
  return data;
}

function accountItemName(item) {
  return state.lang === 'ru' ? (item.item_name_ru || item.item_name) : item.item_name;
}

async function selectedItemPayload(targetOverride = null) {
  if (!state.selectedItemId) return null;
  const entry = findEntry(state.selectedItemId);
  if (!entry) return null;
  const target = targetOverride || selectedTarget();
  let categoryRates = state.rates[state.selectedCategory] || {};
  if (target && categoryRates.target !== target) {
    categoryRates = await ensureRatesForTarget(target);
  }
  const row = rowsById(categoryRates).get(entry.id) || {};
  return {
    league: byId('live-league')?.value || '',
    category: state.selectedCategory,
    item_id: entry.id,
    item_name: entry.text || entryName(entry),
    item_name_ru: entry.text_ru || entry.text || entryName(entry),
    icon_url: entry.image || '',
    target_currency: categoryRates.target || target,
    last_price: rateValue(row),
    last_source: categoryRates.source || '',
  };
}

async function loadAccountCollections() {
  if (!state.account.authenticated) return;
  const accountRequests = Promise.all([
    fetchAccountJson('/api/account/pins'),
    fetchAccountJson('/api/account/trades'),
    fetchAccountJson('/api/account/notifications'),
  ]);
  const adminRequests = state.account.user?.is_admin
    ? Promise.all([fetchAccountJson('/api/admin/users'), fetchAccountJson('/api/admin/metrics')])
    : Promise.resolve([null, null]);
  const [[pinsData, tradesData, notificationsData], [adminData, metricsData]] = await Promise.all([accountRequests, adminRequests]);
  state.account.pins = pinsData.pins || [];
  state.account.trades = tradesData.trades || [];
  state.account.tradeReport = tradesData.report || null;
  state.account.notifications = notificationsData.notifications || [];
  state.account.telegramConfigured = Boolean(notificationsData.telegram_configured);
  if (adminData) {
    state.account.adminUsers = adminData.users || [];
    state.account.adminMetrics = metricsData || null;
  } else {
    state.account.adminUsers = [];
    state.account.adminMetrics = null;
  }
}

function renderAccountAccessState() {
  renderCabinet();
  renderAdminNavigation();
  renderAdminPanel();
  renderAiNavigation();
  renderAiPanel();
  renderDetailAccountStatus();
}

async function loadAccountState(options = {}) {
  state.isAccountLoading = true;
  try {
    const data = await fetchAccountJson('/api/auth/me');
    state.account.authenticated = Boolean(data.authenticated);
    state.account.user = data.user || null;
    applyAccountUserPreferences(state.account.user);
    state.account.pins = [];
    state.account.trades = [];
    state.account.tradeReport = null;
    state.account.notifications = [];
    state.account.adminUsers = [];
    state.account.adminMetrics = null;
    state.account.telegramConfigured = false;
    state.rubMarket.context = null;
    state.rubMarket.error = '';
    state.rubMarket.loadedKey = '';
    renderAccountAccessState();
    if (options.deferredMainView && allowedMainViews().includes(options.deferredMainView)) {
      switchMainView(options.deferredMainView);
    }
    if (state.account.authenticated) {
      try {
        await loadAccountCollections();
      } catch (error) {
        setAccountStatus(error.message || String(error));
      }
    }
  } catch (error) {
    state.account.authenticated = false;
    state.account.user = null;
    state.account.pins = [];
    state.account.trades = [];
    state.account.tradeReport = null;
    state.account.notifications = [];
    state.account.adminUsers = [];
    state.account.adminMetrics = null;
    state.account.telegramConfigured = false;
    state.rubMarket.context = null;
    state.rubMarket.error = '';
    state.rubMarket.loadedKey = '';
    setAccountStatus(error.message || String(error));
  } finally {
    state.isAccountLoading = false;
    renderAccountAccessState();
  }
}

async function refreshAccountData(message = '') {
  if (!state.account.authenticated) return;
  await loadAccountCollections();
  renderCabinet();
  renderAdminNavigation();
  renderAdminPanel();
  renderAiNavigation();
  renderAiPanel();
  renderDetailAccountStatus();
  if (message) setAccountStatus(message);
}

async function handleLogin(event) {
  event.preventDefault();
  setAccountStatus('');
  try {
    const data = await sendAccountJson('/api/auth/login', {
      username: byId('login-username')?.value || '',
      password: byId('login-password')?.value || '',
    });
    state.account.authenticated = Boolean(data.authenticated);
    state.account.user = data.user || null;
    applyAccountUserPreferences(state.account.user);
    await refreshAccountData(t('loginDone'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function handleRegister(event) {
  event.preventDefault();
  setAccountStatus('');
  try {
    const data = await sendAccountJson('/api/auth/register', {
      username: byId('register-username')?.value || '',
      email: byId('register-email')?.value || '',
      display_name: byId('register-display-name')?.value || '',
      password: byId('register-password')?.value || '',
    });
    state.account.authenticated = Boolean(data.authenticated);
    state.account.user = data.user || null;
    applyAccountUserPreferences(state.account.user);
    if (data.verification_required) {
      renderCabinet();
      renderVerificationStatus(data, t('registerCheckEmail'));
      return;
    }
    await refreshAccountData(t('registerDone'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function resendVerification() {
  setAccountStatus('');
  try {
    const data = await sendAccountJson('/api/auth/resend-verification', {
      username: byId('login-username')?.value || '',
      password: byId('login-password')?.value || '',
    });
    if (data.verification_required) {
      renderVerificationStatus(data, t('verificationResent'));
    } else {
      setAccountStatus(t('emailAlreadyVerified'));
    }
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

function renderVerificationStatus(data, message) {
  const email = escapeHtml(data.email || '');
  if (data.dev_verification_url) {
    setAuthStatusHtml(`${escapeHtml(message)} ${email}<br><a href="${escapeHtml(data.dev_verification_url)}">${t('devVerificationLink')}</a>`);
    return;
  }
  setAccountStatus(`${message} ${email}`);
}

function showVerificationQueryStatus() {
  const params = new URLSearchParams(window.location.search);
  let handled = false;
  if (params.get('verified') === '1') {
    switchMainView('cabinet');
    setAccountStatus(t('emailVerified'));
    handled = true;
  } else if (params.get('verify') === 'invalid') {
    switchMainView('cabinet');
    setAccountStatus(t('emailVerificationInvalid'));
    handled = true;
  }
  if (handled && window.location.pathname === '/') {
    params.delete('verified');
    params.delete('verify');
    params.delete('view');
    const query = params.toString();
    window.history.replaceState(null, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`);
  }
}

async function logoutAccount() {
  try {
    await fetchAccountJson('/api/auth/logout', { method: 'POST' });
  } finally {
    clearAiPollTimer();
    clearCurrencyAiPollTimer();
    state.account.authenticated = false;
    state.account.user = null;
    state.account.pins = [];
    state.account.trades = [];
    state.account.tradeReport = null;
    state.account.notifications = [];
    state.account.adminUsers = [];
    state.account.adminMetrics = null;
    state.account.telegramConfigured = false;
    state.currencyAnalysis.aiJob = null;
    state.currencyAnalysis.aiRunning = false;
    state.currencyAnalysis.error = '';
    state.rubMarket.context = null;
    state.rubMarket.error = '';
    state.rubMarket.loadedKey = '';
    state.rubMarket.isLoading = false;
    renderCabinet();
    renderAdminNavigation();
    renderAdminPanel();
    renderAiNavigation();
    renderAiPanel();
    renderDetailAccountStatus();
  }
}

function matchingPin(payload) {
  return state.account.pins.find(pin => (
    pin.league === payload.league
    && pin.category === payload.category
    && pin.item_id === payload.item_id
  ));
}

async function pinSelectedPosition() {
  if (!state.account.authenticated) {
    switchMainView('cabinet');
    setAccountStatus(t('loginRequiredForPin'));
    return;
  }
  try {
    const payload = await selectedItemPayload(accountTargetCurrency());
    if (!payload) {
      setDetailAccountStatus(t('selectItemFirst'));
      return;
    }
    await sendAccountJson('/api/account/pins', payload);
    await refreshAccountData(t('pinSaved'));
    setDetailAccountStatus(t('pinSaved'));
    showToast(t('pinSaved'), { description: payload.item_name_ru || payload.item_name || '', tone: 'ok' });
  } catch (error) {
    const message = error.message || String(error);
    setDetailAccountStatus(message);
    showToast(message, { tone: 'error' });
  }
}

async function accountBenchmarkPrice(targetCurrency, benchmarkCurrency, leagueOverride = '') {
  if (!targetCurrency || !benchmarkCurrency) return null;
  if (targetCurrency === benchmarkCurrency) return 1;
  const league = leagueOverride || byId('live-league')?.value || '';
  const status = byId('live-status')?.value || 'any';
  const key = `${league}|${targetCurrency}|${benchmarkCurrency}|${status}`;
  if (Object.prototype.hasOwnProperty.call(state.account.benchmarkRates, key)) {
    return state.account.benchmarkRates[key];
  }
  if (String(benchmarkCurrency).startsWith('basket:')) {
    try {
      const params = new URLSearchParams({ league, target: targetCurrency, benchmark: benchmarkCurrency, status });
      const response = await fetch(`/api/trade/benchmark?${params.toString()}`);
      const data = await response.json();
      if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
      const value = Number(data.value);
      state.account.benchmarkRates[key] = Number.isFinite(value) && value > 0 ? value : null;
      return state.account.benchmarkRates[key];
    } catch {
      state.account.benchmarkRates[key] = null;
      return null;
    }
  }
  const params = new URLSearchParams({ league, category: 'Currency', target: targetCurrency, status });
  try {
    let data = null;
    try {
      data = await fetchLatestStoredRates({ league, category: 'Currency', target: targetCurrency, status });
    } catch {
      data = null;
    }
    if (!data) {
      const response = await fetch(`/api/trade/category-rates?${params.toString()}`);
      data = await response.json();
      if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
    }
    const price = rateValue(rowsById(data).get(benchmarkCurrency));
    state.account.benchmarkRates[key] = price;
    return price;
  } catch {
    state.account.benchmarkRates[key] = null;
    return null;
  }
}

async function withEntryBenchmark(payload) {
  const benchmarkCurrency = payload.benchmark_currency || state.account.benchmarkCurrency || 'divine';
  const entryBenchmarkPrice = await accountBenchmarkPrice(payload.entry_currency, benchmarkCurrency, payload.league);
  return {
    ...payload,
    benchmark_currency: benchmarkCurrency,
    ...(entryBenchmarkPrice ? { entry_benchmark_price: entryBenchmarkPrice } : {}),
  };
}

async function createTradeFromPayload(payload, message) {
  if (!state.account.authenticated) {
    switchMainView('cabinet');
    setAccountStatus(t('loginRequiredForTrade'));
    return;
  }
  if (!payload.entry_price || payload.entry_price <= 0) {
    setAccountStatus(t('entryPriceRequired'));
    setDetailAccountStatus(t('entryPriceRequired'));
    return;
  }
  try {
    await sendAccountJson('/api/account/trades', await withEntryBenchmark(payload));
    await refreshAccountData(message);
    setDetailAccountStatus(message);
    showToast(message, { description: payload.item_name_ru || payload.item_name || '', tone: 'ok' });
    if (state.selectedItemId && state.selectedItemId === payload.item_id) {
      renderSelectedItemDetail();
    }
  } catch (error) {
    const errText = error.message || String(error);
    setAccountStatus(errText);
    setDetailAccountStatus(errText);
    showToast(errText, { tone: 'error' });
  }
}

async function markSelectedEntry() {
  let payload = null;
  try {
    payload = await selectedItemPayload(accountTargetCurrency());
  } catch (error) {
    setDetailAccountStatus(error.message || String(error));
    return;
  }
  if (!payload) {
    setDetailAccountStatus(t('selectItemFirst'));
    return;
  }
  const pin = matchingPin(payload);
  await createTradeFromPayload({
    ...payload,
    pin_id: pin?.id,
    quantity: 1,
    entry_price: payload.last_price,
    entry_currency: payload.target_currency,
    benchmark_currency: state.account.benchmarkCurrency || 'divine',
  }, t('tradeOpened'));
}

async function startTradeFromPin(pinId) {
  const pin = state.account.pins.find(item => item.id === pinId);
  if (!pin) return;
  const price = Number(document.querySelector(`[data-pin-entry-price="${pinId}"]`)?.value || pin.last_price || 0);
  const quantity = Number(document.querySelector(`[data-pin-quantity="${pinId}"]`)?.value || 1);
  await createTradeFromPayload({
    pin_id: pin.id,
    league: pin.league,
    category: pin.category,
    item_id: pin.item_id,
    item_name: pin.item_name,
    item_name_ru: pin.item_name_ru,
    icon_url: pin.icon_url,
    quantity,
    entry_price: price,
    entry_currency: pin.target_currency,
    benchmark_currency: state.account.benchmarkCurrency || 'divine',
    fee_amount: Number(document.querySelector(`[data-pin-fee-amount="${pinId}"]`)?.value || 0) || null,
    fee_currency: pin.target_currency,
    strategy_tag: document.querySelector(`[data-pin-strategy="${pinId}"]`)?.value || '',
    entry_reason: document.querySelector(`[data-pin-entry-reason="${pinId}"]`)?.value || '',
  }, t('tradeOpened'));
}

async function closeTrade(tradeId) {
  const trade = state.account.trades.find(item => item.id === tradeId);
  if (!trade) return;
  const exitPrice = Number(document.querySelector(`[data-trade-exit-price="${tradeId}"]`)?.value || 0);
  if (!exitPrice || exitPrice <= 0) {
    setAccountStatus(t('exitPriceRequired'));
    return;
  }
  try {
    const exitBenchmarkPrice = await accountBenchmarkPrice(trade.entry_currency, trade.benchmark_currency || state.account.benchmarkCurrency || 'divine', trade.league);
    await sendAccountJson(`/api/account/trades/${tradeId}`, {
      exit_price: exitPrice,
      exit_currency: trade.entry_currency,
      fee_amount: Number(document.querySelector(`[data-trade-fee-amount="${tradeId}"]`)?.value || trade.fee_amount || 0) || null,
      fee_currency: trade.entry_currency,
      exit_reason: document.querySelector(`[data-trade-exit-reason="${tradeId}"]`)?.value || '',
      ...(exitBenchmarkPrice ? { exit_benchmark_price: exitBenchmarkPrice } : {}),
    }, 'PATCH');
    await refreshAccountData(t('tradeClosed'));
    showToast(t('tradeClosed'), { description: trade.item_name_ru || trade.item_name || '', tone: 'ok' });
  } catch (error) {
    const message = error.message || String(error);
    setAccountStatus(message);
    showToast(message, { tone: 'error' });
  }
}

async function deletePin(pinId) {
  try {
    await fetchAccountJson(`/api/account/pins/${pinId}`, { method: 'DELETE' });
    await refreshAccountData(t('pinDeleted'));
    showToast(t('pinDeleted'), { tone: 'info' });
  } catch (error) {
    const message = error.message || String(error);
    setAccountStatus(message);
    showToast(message, { tone: 'error' });
  }
}

async function deleteTrade(tradeId) {
  try {
    await fetchAccountJson(`/api/account/trades/${tradeId}`, { method: 'DELETE' });
    await refreshAccountData(t('tradeDeleted'));
    showToast(t('tradeDeleted'), { tone: 'info' });
  } catch (error) {
    const message = error.message || String(error);
    setAccountStatus(message);
    showToast(message, { tone: 'error' });
  }
}

function notificationEventOptions() {
  return [
    { id: 'price_above', text: t('notificationPriceAbove') },
    { id: 'price_below', text: t('notificationPriceBelow') },
    { id: 'change_pct', text: t('notificationChangePct') },
    { id: 'high_demand', text: t('notificationHighDemand') },
    { id: 'any_update', text: t('notificationAnyUpdate') },
  ];
}

function notificationEventLabel(eventType) {
  return (notificationEventOptions().find(item => item.id === eventType) || {}).text || eventType;
}

function fillNotificationControls() {
  const pinSelect = byId('notification-pin');
  const eventSelect = byId('notification-event');
  if (pinSelect) {
    fillSelect(
      pinSelect,
      state.account.pins.map(pin => ({ id: String(pin.id), text: accountItemName(pin) })),
      pinSelect.value || String(state.account.pins[0]?.id || ''),
    );
  }
  if (eventSelect) {
    fillSelect(eventSelect, notificationEventOptions(), eventSelect.value || 'price_above');
  }
}

async function createNotification(event) {
  event.preventDefault();
  if (!state.account.authenticated) return;
  const eventType = byId('notification-event')?.value || 'price_above';
  try {
    await sendAccountJson('/api/account/notifications', {
      pin_id: byId('notification-pin')?.value || '',
      event_type: eventType,
      threshold_value: ['any_update', 'high_demand'].includes(eventType) ? null : byId('notification-threshold')?.value || '',
      chat_id: byId('notification-chat-id')?.value || '',
    });
    await refreshAccountData(t('notificationCreated'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function deleteNotification(ruleId) {
  try {
    await fetchAccountJson(`/api/account/notifications/${ruleId}`, { method: 'DELETE' });
    await refreshAccountData(t('notificationDeleted'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function toggleNotification(ruleId) {
  const rule = state.account.notifications.find(item => item.id === ruleId);
  if (!rule) return;
  try {
    await sendAccountJson(`/api/account/notifications/${ruleId}`, { enabled: !rule.enabled }, 'PATCH');
    await refreshAccountData(t('notificationUpdated'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function testNotification(ruleId) {
  try {
    await fetchAccountJson(`/api/account/notifications/${ruleId}/test`, { method: 'POST' });
    await refreshAccountData(t('notificationTestSent'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function saveAdminUserPermissions(userId) {
  const card = document.querySelector(`[data-admin-user-card="${userId}"]`);
  if (!card) return;
  try {
    await sendAccountJson(`/api/admin/users/${userId}/permissions`, {
      is_admin: Boolean(card.querySelector('[data-admin-permission="is_admin"]')?.checked),
      can_use_ai: Boolean(card.querySelector('[data-admin-permission="can_use_ai"]')?.checked),
    }, 'PATCH');
    await refreshAccountData(t('adminPermissionsSaved'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
  }
}

async function saveAccountPreferences(payload) {
  if (!state.account.authenticated) return;
  try {
    const data = await sendAccountJson('/api/account/preferences', payload, 'PATCH');
    state.account.user = data.user || state.account.user;
    applyAccountUserPreferences(state.account.user);
    if (Object.prototype.hasOwnProperty.call(payload, 'fiat_rub_enabled') && accountFiatRubEnabled()) {
      state.accountActiveTab = 'rub';
      localStorage.setItem('poe2-account-tab', state.accountActiveTab);
    }
    if (!accountFiatRubEnabled()) {
      state.rubMarket.context = null;
      state.rubMarket.error = '';
      state.rubMarket.loadedKey = '';
      if (state.accountActiveTab === 'rub') {
        state.accountActiveTab = 'tracking';
        localStorage.setItem('poe2-account-tab', state.accountActiveTab);
      }
    }
    renderCabinet();
    setAccountStatus(t('accountPreferencesSaved'));
  } catch (error) {
    setAccountStatus(error.message || String(error));
    renderCabinet();
  }
}

async function saveDefaultSellerFromProfile() {
  await saveAccountPreferences({ default_seller_account: byId('default-seller-account')?.value || '' });
  applyDefaultSellerToSearch({ force: true });
}

async function saveDefaultSellerFromSearch() {
  if (!state.account.authenticated) {
    const status = byId('lot-search-status');
    if (status) status.textContent = t('loginRequiredForSellerProfile');
    return;
  }
  const seller = byId('lot-seller')?.value || '';
  await saveAccountPreferences({ default_seller_account: seller });
  applyDefaultSellerToSearch({ force: true });
  const status = byId('lot-search-status');
  if (status) status.textContent = t('defaultSellerSaved');
  showToast(t('defaultSellerSaved'), { description: seller, tone: 'ok' });
}

function bindAccountEvents() {
  byId('login-form')?.addEventListener('submit', handleLogin);
  byId('register-form')?.addEventListener('submit', handleRegister);
  byId('resend-verification')?.addEventListener('click', resendVerification);
  byId('logout-button')?.addEventListener('click', logoutAccount);
  byId('pin-selected')?.addEventListener('click', pinSelectedPosition);
  byId('entry-selected')?.addEventListener('click', markSelectedEntry);
  byId('account-target-currency')?.addEventListener('change', event => {
    state.account.targetCurrency = event.target.value || defaultTarget();
    localStorage.setItem('poe2-account-target', state.account.targetCurrency);
    saveAccountPreferences({ account_target_currency: state.account.targetCurrency });
  });
  byId('benchmark-currency')?.addEventListener('change', event => {
    state.account.benchmarkCurrency = event.target.value || defaultTarget();
    localStorage.setItem('poe2-account-benchmark', state.account.benchmarkCurrency);
    renderCabinet();
  });
  byId('fiat-rub-enabled')?.addEventListener('change', event => {
    saveAccountPreferences({ fiat_rub_enabled: Boolean(event.target.checked) });
  });
  byId('save-default-seller')?.addEventListener('click', saveDefaultSellerFromProfile);
  byId('save-lot-default-seller')?.addEventListener('click', saveDefaultSellerFromSearch);
  byId('refresh-rub-market')?.addEventListener('click', () => loadRubMarket({ refresh: true }));
  byId('rub-currency-select')?.addEventListener('change', event => {
    const next = String(event.target.value || 'divine');
    state.rubMarket.target = next;
    localStorage.setItem('poe2-rub-target', next);
    loadRubMarket({ refresh: true });
  });
  byId('rub-history-days')?.addEventListener('change', event => {
    const next = Number(event.target.value);
    state.rubMarket.historyDays = Number.isFinite(next) ? next : 30;
    localStorage.setItem('poe2-rub-days', String(state.rubMarket.historyDays));
    loadRubMarket({ refresh: true });
  });
  byId('cabinet-panel')?.addEventListener('click', event => {
    const tab = event.target.closest('[data-account-tab]');
    if (!tab) return;
    event.preventDefault();
    setAccountTab(tab.dataset.accountTab || 'tracking');
  });
  byId('notification-form')?.addEventListener('submit', createNotification);
  byId('cabinet-panel')?.addEventListener('click', event => {
    const button = event.target.closest('[data-account-action]');
    if (!button) return;
    event.preventDefault();
    const action = button.dataset.accountAction;
    const pinId = Number(button.dataset.pinId || 0);
    const tradeId = Number(button.dataset.tradeId || 0);
    const ruleId = Number(button.dataset.ruleId || 0);
    const userId = Number(button.dataset.userId || 0);
    if (action === 'start-trade') startTradeFromPin(pinId);
    if (action === 'remove-pin') deletePin(pinId);
    if (action === 'close-trade') closeTrade(tradeId);
    if (action === 'remove-trade') deleteTrade(tradeId);
    if (action === 'remove-notification') deleteNotification(ruleId);
    if (action === 'toggle-notification') toggleNotification(ruleId);
    if (action === 'test-notification') testNotification(ruleId);
    if (action === 'save-user-permissions') saveAdminUserPermissions(userId);
  });
}

function normalizeAccountTab() {
  if (!state.account.authenticated || (state.accountActiveTab === 'rub' && !accountFiatRubEnabled())) {
    state.accountActiveTab = 'tracking';
  }
  if (!['tracking', 'bases', 'rub'].includes(state.accountActiveTab)) {
    state.accountActiveTab = 'tracking';
  }
}

function setAccountTab(tab) {
  if (tab === 'rub' && !accountFiatRubEnabled()) return;
  state.accountActiveTab = ['tracking', 'bases', 'rub'].includes(tab) ? tab : 'tracking';
  localStorage.setItem('poe2-account-tab', state.accountActiveTab);
  renderCabinet();
  if (state.accountActiveTab === 'rub') {
    loadRubMarket().catch(() => {});
  }
}

function renderAccountTabs() {
  normalizeAccountTab();
  document.querySelectorAll('[data-account-tab]').forEach(button => {
    const tab = button.dataset.accountTab || 'tracking';
    button.classList.toggle('active', tab === state.accountActiveTab);
    button.classList.toggle('is-hidden', tab === 'rub' && !accountFiatRubEnabled());
  });
  document.querySelectorAll('[data-account-tab-panel]').forEach(panel => {
    if (panel.id === 'rub-market-panel') return;
    panel.classList.toggle('d-none', (panel.dataset.accountTabPanel || 'tracking') !== state.accountActiveTab);
  });
}

function priceWithCurrency(value, currency) {
  return value === null || value === undefined || value === '' ? t('priceUnknown') : `${formatPriceAmount(value)} ${currencyLabel(currency)}`;
}

function accountMarketForItem(item) {
  const serverMarket = item.market || {};
  const serverPrice = Number(serverMarket.price);
  if (Number.isFinite(serverPrice) && serverPrice > 0) {
    return {
      ...serverMarket,
      price: serverPrice,
      target_currency: serverMarket.target_currency || item.target_currency || item.entry_currency,
    };
  }
  if (item.category === state.selectedCategory) {
    const categoryRates = state.rates[state.selectedCategory] || {};
    const row = rowsById(categoryRates).get(item.item_id);
    const price = rateValue(row);
    if (price) {
      return {
        price,
        target_currency: categoryRates.target || item.target_currency || item.entry_currency || selectedTarget(),
        source: categoryRates.source || '',
        created_ts: categoryRates.created_ts,
        change: row?.change,
        sparkline: row?.sparkline || [],
        sparkline_kind: row?.sparkline_kind,
        volume: row?.volume || 0,
      };
    }
  }
  const fallbackPrice = Number(item.last_price);
  return {
    price: Number.isFinite(fallbackPrice) && fallbackPrice > 0 ? fallbackPrice : null,
    target_currency: item.target_currency || item.entry_currency,
    source: item.last_source || '',
    created_ts: null,
    change: null,
    sparkline: [],
    volume: 0,
  };
}

function accountMarketTime(market) {
  if (!market?.created_ts) return '';
  return formatDateTime(Number(market.created_ts) * 1000);
}

function renderAccountMarketMeta(item) {
  const market = accountMarketForItem(item);
  const target = market.target_currency || item.target_currency || item.entry_currency;
  const timestamp = accountMarketTime(market);
  return `
    <span>${t('currentMarketPrice')}: ${priceWithCurrency(market.price, target)}</span>
    ${market.change !== null && market.change !== undefined ? `<span>${t('last7days')}: ${formatChange(market.change)}</span>` : ''}
    ${market.volume ? `<span>${t('volume')}: ${formatAmount(market.volume)}</span>` : ''}
    ${market.source ? `<span>${t('source')}: ${escapeHtml(market.source)}</span>` : ''}
    ${timestamp ? `<span>${t('marketSnapshot')}: ${escapeHtml(timestamp)}</span>` : ''}
    ${rubEquivalentMeta(market.price, target)}
  `;
}

function renderAccountChart(item) {
  const market = accountMarketForItem(item);
  const request = accountChartRequest(item);
  const cachedSeries = accountChartCachedSeries(item);
  const visibleCachedSeries = hourlyTimedSeries(visibleTimedSeries(cachedSeries));
  const cachedValues = visibleCachedSeries.map(point => point.value);
  const sparklineValues = limitedChartValues(chartValuesForCurrent(market.sparkline || [], market.price, market.change));
  const hasHistory = cachedValues.length >= 2;
  const historyCoversSelection = timedSeriesCoversDays(visibleCachedSeries, selectedChartDays());
  const usesHistory = hasHistory && (
    isBaseMarketPin(item)
    || historyCoversSelection
    || !sparklineValues.length
    || cachedValues.length > sparklineValues.length
  );
  const values = usesHistory ? cachedValues : sparklineValues;
  if (values.length < 2) {
    if (request.itemId && state.accountChartSeriesLoading[request.key]) {
      return `<div class="account-market-chart empty">${loadingMarkup(t('loading'), 'inline')}</div>`;
    }
    return `<div class="account-market-chart empty">${t('chartNoData')}</div>`;
  }
  const historyCurrent = usesHistory ? values[values.length - 1] : market.price;
  const historyDays = usesHistory ? Math.max(1, Math.ceil(timedSeriesSpanDays(visibleCachedSeries))) : values.length;
  return `<div class="account-market-chart">${miniSignalChart(values, usesHistory ? chartBasisText(historyDays) : chartBasisText(values.length), historyCurrent, market.change, {
    series: usesHistory ? visibleCachedSeries : [],
  })}</div>`;
}

function pnlClass(value) {
  const number = Number(value);
  if (number > 0) return 'positive';
  if (number < 0) return 'negative';
  return 'neutral';
}

function pnlBadge(available, amount, percent, currency, unavailableText) {
  if (!available) return `<span class="trade-pnl neutral">${unavailableText}</span>`;
  return `<span class="trade-pnl ${pnlClass(amount)}">${priceWithCurrency(amount, currency)} (${formatChange(percent)})</span>`;
}

function currencyBucketText(bucket, emptyText = '0') {
  const entries = Object.entries(bucket || {})
    .filter(([, value]) => Number.isFinite(Number(value)) && Number(value) !== 0)
    .sort((left, right) => Math.abs(Number(right[1])) - Math.abs(Number(left[1])));
  if (!entries.length) return emptyText;
  return entries.map(([currency, value]) => priceWithCurrency(value, currency)).join(' · ');
}

function renderStrategyReport(item) {
  return `
    <article>
      <strong>${escapeHtml(item.strategy_tag || t('tradeReportNoStrategy'))}</strong>
      <span>${t('closedTradesCount')}: ${formatAmount(item.closed || 0)} · ${t('tradeReportWinRate')}: ${item.win_rate === null || item.win_rate === undefined ? '-' : formatChange(item.win_rate)}</span>
      <small>${t('tradeReportNominal')}: ${currencyBucketText(item.nominal_by_currency, '-')}</small>
      <small>${t('tradeReportReal')}: ${currencyBucketText(item.real_by_currency, '-')}</small>
    </article>
  `;
}

function renderTradeReportSummary() {
  const container = byId('trade-report-summary');
  if (!container) return;
  const report = state.account.tradeReport;
  if (!report || !report.total) {
    container.innerHTML = '';
    return;
  }
  const strategies = (report.by_strategy || []).slice(0, 4);
  container.innerHTML = `
    <section class="trade-report-panel">
      <div class="cabinet-section-head">
        <div>
          <h3>${t('tradeReportTitle')}</h3>
          <p class="panel-hint">${t('tradeReportHint')}</p>
        </div>
      </div>
      <div class="trade-report-grid">
        <div>
          <span class="summary-label">${t('tradeReportNominal')}</span>
          <strong>${currencyBucketText(report.nominal_closed_by_currency)}</strong>
        </div>
        <div>
          <span class="summary-label">${t('tradeReportReal')}</span>
          <strong>${currencyBucketText(report.real_closed_by_currency)}</strong>
        </div>
        <div>
          <span class="summary-label">${t('tradeReportOpenNow')}</span>
          <strong>${currencyBucketText(report.open_current_by_currency)}</strong>
        </div>
        <div>
          <span class="summary-label">${t('tradeReportFees')}</span>
          <strong>${currencyBucketText(report.fees_by_currency)}</strong>
        </div>
        <div>
          <span class="summary-label">${t('tradeReportWinRate')}</span>
          <strong>${report.win_rate === null || report.win_rate === undefined ? '-' : formatChange(report.win_rate)}</strong>
        </div>
      </div>
      ${strategies.length ? `<div class="trade-report-strategies">${strategies.map(renderStrategyReport).join('')}</div>` : ''}
    </section>
  `;
}

function openTradeCurrentPnl(trade, market) {
  if (trade.current_pnl_available) {
    return {
      available: true,
      amount: trade.current_pnl_amount,
      percent: trade.current_pnl_percent,
      currency: trade.current_pnl_currency,
    };
  }
  const entryPrice = Number(trade.entry_price);
  const quantity = Number(trade.quantity);
  const currentPrice = Number(market?.price);
  const entryCurrency = trade.entry_currency;
  const currentCurrency = market?.target_currency || trade.entry_currency;
  if (!Number.isFinite(entryPrice) || entryPrice <= 0 || !Number.isFinite(quantity) || !Number.isFinite(currentPrice) || currentPrice <= 0 || !entryCurrency || currentCurrency !== entryCurrency) {
    return {
      available: false,
      amount: trade.current_pnl_amount,
      percent: trade.current_pnl_percent,
      currency: trade.current_pnl_currency || entryCurrency,
    };
  }
  return {
    available: true,
    amount: (currentPrice - entryPrice) * quantity,
    percent: ((currentPrice - entryPrice) / entryPrice) * 100,
    currency: entryCurrency,
  };
}

function openTradeRealCurrentPnl(trade, market) {
  if (trade.current_real_pnl_available) {
    return {
      available: true,
      amount: trade.current_real_pnl_amount,
      percent: trade.current_real_pnl_percent,
      currency: trade.current_real_pnl_currency,
    };
  }
  const entryPrice = Number(trade.entry_price);
  const quantity = Number(trade.quantity);
  const currentPrice = Number(market?.price);
  const benchmarkCurrency = trade.benchmark_currency || state.account.benchmarkCurrency || 'divine';
  const isBenchmarkItem = trade.item_id && trade.item_id === benchmarkCurrency;
  const entryBenchmark = isBenchmarkItem ? 1 : Number(trade.entry_benchmark_price);
  const currentBenchmark = isBenchmarkItem ? 1 : Number(trade.current_benchmark_price);
  const entryCurrency = trade.entry_currency;
  const currentCurrency = market?.target_currency || trade.entry_currency;
  if (
    !Number.isFinite(entryPrice) || entryPrice <= 0
    || !Number.isFinite(quantity)
    || !Number.isFinite(currentPrice) || currentPrice <= 0
    || !Number.isFinite(entryBenchmark) || entryBenchmark <= 0
    || !Number.isFinite(currentBenchmark) || currentBenchmark <= 0
    || !entryCurrency
    || currentCurrency !== entryCurrency
  ) {
    return {
      available: false,
      amount: trade.current_real_pnl_amount,
      percent: trade.current_real_pnl_percent,
      currency: trade.current_real_pnl_currency || entryCurrency,
    };
  }
  const nominalRatio = currentPrice / entryPrice;
  const benchmarkRatio = currentBenchmark / entryBenchmark;
  const entryTotal = entryPrice * quantity;
  const currentTotal = currentPrice * quantity;
  const realCurrentTotal = currentTotal / benchmarkRatio;
  return {
    available: true,
    amount: realCurrentTotal - entryTotal,
    percent: (nominalRatio / benchmarkRatio - 1) * 100,
    currency: entryCurrency,
  };
}

function benchmarkSummary(trade, mode) {
  const benchmark = trade.benchmark_currency || 'divine';
  const isBenchmarkItem = trade.item_id && trade.item_id === benchmark;
  const entryBenchmark = isBenchmarkItem ? 1 : trade.entry_benchmark_price;
  const currentBenchmark = isBenchmarkItem ? 1 : (mode === 'closed' ? trade.exit_benchmark_price : trade.current_benchmark_price);
  const change = mode === 'closed' ? trade.benchmark_change_percent : trade.current_benchmark_change_percent;
  const currentLabel = mode === 'closed' ? t('benchmarkExit') : t('benchmarkCurrent');
  if (!entryBenchmark || !currentBenchmark) {
    return `<span>${t('benchmarkBasis')}: ${currencyLabel(benchmark)} · ${t('benchmarkMissing')}</span>`;
  }
  return `
    <span>${t('benchmarkBasis')}: ${currencyLabel(benchmark)}</span>
    <span>${t('benchmarkEntry')}: ${priceWithCurrency(entryBenchmark, trade.entry_currency)}</span>
    <span>${currentLabel}: ${priceWithCurrency(currentBenchmark, trade.entry_currency)}</span>
    ${change !== null && change !== undefined ? `<span>${t('benchmarkChange')}: ${formatChange(change)}</span>` : ''}
  `;
}

function renderPinCard(pin) {
  const name = accountItemName(pin);
  const market = accountMarketForItem(pin);
  const target = market.target_currency || pin.target_currency;
  const priceValue = market.price ?? pin.last_price ?? '';
  return `
    <article class="pin-card">
      <div class="pin-market-layout">
        <div>
          <div class="pin-title">
            ${pin.icon_url ? `<img src="${escapeHtml(pin.icon_url)}" alt="">` : '<span class="category-placeholder"></span>'}
            <div>
              <strong>${escapeHtml(name)}</strong>
              <small>${escapeHtml(pin.league)} / ${escapeHtml(pin.category)} / ${escapeHtml(pin.item_id)}</small>
            </div>
          </div>
          <div class="pin-meta">
            ${renderAccountMarketMeta(pin)}
            ${pin.last_price ? `<span>${t('entryReference')}: ${priceWithCurrency(pin.last_price, pin.target_currency)}</span>` : ''}
          </div>
        </div>
        ${renderAccountChart(pin)}
      </div>
      <div class="pin-trade-row">
        <label class="compact-field">
          <span>${t('entryPrice')}</span>
          <input class="form-control form-control-sm" type="number" min="0" step="any" value="${escapeHtml(priceInputValue(priceValue))}" data-pin-entry-price="${pin.id}">
        </label>
        <label class="compact-field">
          <span>${t('quantity')}</span>
          <input class="form-control form-control-sm" type="number" min="0.0001" step="any" value="1" data-pin-quantity="${pin.id}">
        </label>
        <label class="compact-field">
          <span>${t('tradeFee')}</span>
          <input class="form-control form-control-sm" type="number" min="0" step="any" value="" data-pin-fee-amount="${pin.id}">
        </label>
        <label class="compact-field">
          <span>${t('strategyTag')}</span>
          <input class="form-control form-control-sm" value="" data-pin-strategy="${pin.id}" placeholder="${t('strategyTagPlaceholder')}">
        </label>
        <button class="btn btn-primary btn-sm" type="button" data-account-action="start-trade" data-pin-id="${pin.id}">${t('markEntry')}</button>
        <button class="btn btn-outline-light btn-sm" type="button" data-account-action="remove-pin" data-pin-id="${pin.id}">${t('unpinPosition')}</button>
      </div>
      <input class="form-control form-control-sm trade-note-input" value="" data-pin-entry-reason="${pin.id}" placeholder="${t('entryReasonPlaceholder')}">
      <div class="pin-meta"><span>${t('entryWillUseBenchmark')}: ${currencyLabel(state.account.benchmarkCurrency || 'divine')}</span><span>${t('entryCurrency')}: ${currencyLabel(target)}</span></div>
    </article>
  `;
}

function renderTradePnl(trade) {
  if (trade.status !== 'closed') return '';
  return `
    <div class="trade-pnl-row">
      <span>${t('finalMargin')}</span>
      ${pnlBadge(trade.pnl_available, trade.pnl_amount, trade.pnl_percent, trade.pnl_currency, t('pnlUnavailable'))}
    </div>
    <div class="trade-pnl-row">
      <span>${t('realFinalMargin')}</span>
      ${pnlBadge(trade.real_pnl_available, trade.real_pnl_amount, trade.real_pnl_percent, trade.real_pnl_currency, t('realPnlUnavailable'))}
    </div>
  `;
}

function renderOpenTradeSnapshot(trade) {
  const market = accountMarketForItem(trade);
  const currentPnl = openTradeCurrentPnl(trade, market);
  const realCurrentPnl = openTradeRealCurrentPnl(trade, market);
  return `
    <div class="trade-metric-grid">
      <div>
        <span class="summary-label">${t('currentMarketPrice')}</span>
        <strong>${priceWithCurrency(market.price, market.target_currency || trade.entry_currency)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('currentMargin')}</span>
        ${pnlBadge(currentPnl.available, currentPnl.amount, currentPnl.percent, currentPnl.currency, t('currentPnlUnavailable'))}
      </div>
      <div>
        <span class="summary-label">${t('realCurrentMargin')}</span>
        ${pnlBadge(realCurrentPnl.available, realCurrentPnl.amount, realCurrentPnl.percent, realCurrentPnl.currency, t('realPnlUnavailable'))}
      </div>
    </div>
    <div class="pin-meta">${benchmarkSummary(trade, 'open')}</div>
    ${renderAccountChart(trade)}
  `;
}

function renderTradeCard(trade) {
  const name = accountItemName(trade);
  const isOpen = trade.status !== 'closed';
  const market = accountMarketForItem(trade);
  const exitPriceValue = isOpen && market.price ? market.price : '';
  return `
    <article class="trade-card ${isOpen ? 'open' : 'closed'}">
      <div class="trade-card-head">
        <div class="pin-title">
          ${trade.icon_url ? `<img src="${escapeHtml(trade.icon_url)}" alt="">` : '<span class="category-placeholder"></span>'}
          <div>
            <strong>${escapeHtml(name)}</strong>
            <small>${escapeHtml(trade.league)} / ${escapeHtml(trade.category)} / ${escapeHtml(trade.item_id)}</small>
          </div>
        </div>
        <span class="trade-status-pill">${isOpen ? t('tradeStatusOpen') : t('tradeStatusClosed')}</span>
      </div>
      <div class="pin-meta">
        <span>${t('entryMoment')}: ${formatDateTime(trade.entry_at)}</span>
        <span>${t('entryPrice')}: ${priceWithCurrency(trade.entry_price, trade.entry_currency)}</span>
        <span>${t('quantity')}: ${formatAmount(trade.quantity)}</span>
        ${isOpen ? renderAccountMarketMeta(trade) : ''}
        ${trade.exit_at ? `<span>${t('exitMoment')}: ${formatDateTime(trade.exit_at)}</span>` : ''}
        ${trade.exit_price ? `<span>${t('exitPrice')}: ${priceWithCurrency(trade.exit_price, trade.exit_currency)}</span>` : ''}
        ${trade.fee_amount ? `<span>${t('tradeFee')}: ${priceWithCurrency(trade.fee_amount, trade.fee_currency || trade.entry_currency)}</span>` : ''}
        ${trade.strategy_tag ? `<span>${t('strategyTag')}: ${escapeHtml(trade.strategy_tag)}</span>` : ''}
        ${trade.entry_reason ? `<span>${t('entryReason')}: ${escapeHtml(trade.entry_reason)}</span>` : ''}
        ${trade.exit_reason ? `<span>${t('exitReason')}: ${escapeHtml(trade.exit_reason)}</span>` : ''}
      </div>
      ${isOpen ? renderOpenTradeSnapshot(trade) : `
        <div class="pin-meta">${benchmarkSummary(trade, 'closed')}</div>
        ${renderTradePnl(trade)}
        ${renderAccountChart(trade)}
      `}
      ${isOpen ? `
        <div class="pin-trade-row">
          <label class="compact-field">
            <span>${t('exitPrice')}</span>
            <input class="form-control form-control-sm" type="number" min="0" step="any" value="${escapeHtml(priceInputValue(exitPriceValue))}" data-trade-exit-price="${trade.id}">
          </label>
          <label class="compact-field">
            <span>${t('tradeFee')}</span>
            <input class="form-control form-control-sm" type="number" min="0" step="any" value="${escapeHtml(trade.fee_amount || '')}" data-trade-fee-amount="${trade.id}">
          </label>
          <button class="btn btn-primary btn-sm" type="button" data-account-action="close-trade" data-trade-id="${trade.id}">${t('markExit')}</button>
          <button class="btn btn-outline-light btn-sm" type="button" data-account-action="remove-trade" data-trade-id="${trade.id}">${t('deleteTrade')}</button>
        </div>
        <input class="form-control form-control-sm trade-note-input" value="" data-trade-exit-reason="${trade.id}" placeholder="${t('exitReasonPlaceholder')}">
      ` : `
        <div class="pin-trade-row">
          <button class="btn btn-outline-light btn-sm" type="button" data-account-action="remove-trade" data-trade-id="${trade.id}">${t('deleteTrade')}</button>
        </div>
      `}
    </article>
  `;
}

function renderNotificationCard(rule) {
  const pin = rule.pin || {};
  const name = accountItemName(pin);
  const threshold = rule.event_type === 'any_update' || rule.threshold_value === null || rule.threshold_value === undefined
    ? ''
    : `<span>${t('notificationThreshold')}: ${formatAmount(rule.threshold_value)}</span>`;
  return `
    <article class="notification-card ${rule.enabled ? 'enabled' : 'disabled'}">
      <div class="pin-title">
        ${pin.icon_url ? `<img src="${escapeHtml(pin.icon_url)}" alt="">` : '<span class="category-placeholder"></span>'}
        <div>
          <strong>${escapeHtml(name || '-')}</strong>
          <small>${escapeHtml(pin.league || '')} / ${escapeHtml(pin.category || '')} / ${escapeHtml(pin.item_id || '')}</small>
        </div>
      </div>
      <div class="pin-meta">
        <span>${t('notificationEvent')}: ${notificationEventLabel(rule.event_type)}</span>
        ${threshold}
        <span>${t('telegramChatId')}: ${escapeHtml(rule.chat_id)}</span>
        <span>${t('lastKnownPrice')}: ${priceWithCurrency(rule.last_price ?? pin.last_price, pin.target_currency)}</span>
        ${rule.last_triggered_at ? `<span>${t('lastNotification')}: ${formatDateTime(rule.last_triggered_at)}</span>` : ''}
      </div>
      <div class="pin-trade-row">
        <button class="btn btn-outline-light btn-sm" type="button" data-account-action="toggle-notification" data-rule-id="${rule.id}">${rule.enabled ? t('pauseNotification') : t('resumeNotification')}</button>
        <button class="btn btn-outline-light btn-sm" type="button" data-account-action="test-notification" data-rule-id="${rule.id}">${t('sendTestNotification')}</button>
        <button class="btn btn-outline-light btn-sm" type="button" data-account-action="remove-notification" data-rule-id="${rule.id}">${t('deleteNotification')}</button>
      </div>
    </article>
  `;
}

function adminFeatureLabel(feature) {
  if (feature === 'market_context') return t('aiFeatureMarketContext');
  if (feature === 'market_analysis') return t('aiTab');
  if (feature === 'currency_analysis') return t('aiFeatureCurrencyAnalysis');
  return feature;
}

function adminQuotaValue(value) {
  return value === null || value === undefined ? t('quotaUnlimited') : formatAmount(value);
}

function renderAdminMetric(label, value, hint = '') {
  return `
    <div>
      <span class="summary-label">${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
      ${hint ? `<small>${escapeHtml(hint)}</small>` : ''}
    </div>
  `;
}

function renderAdminMetrics(metrics) {
  const container = byId('admin-metrics');
  if (!container) return;
  if (!metrics) {
    container.innerHTML = `<p class="text-secondary">${t('adminMetricsEmpty')}</p>`;
    return;
  }
  const quota = metrics.ai_quota || {};
  const usage = metrics.ai_usage || {};
  const users = metrics.users || {};
  container.innerHTML = `
    <div class="admin-summary">
      ${renderAdminMetric(t('aiQuotaRemaining'), adminQuotaValue(quota.remaining), t('aiQuotaRemainingHint'))}
      ${renderAdminMetric(t('aiQuotaUsedToday'), formatAmount(quota.used_today || 0), t('aiQuotaUsedTodayHint'))}
      ${renderAdminMetric(t('aiQuotaDailyLimit'), adminQuotaValue(quota.daily_limit), t('aiQuotaDailyLimitHint'))}
      ${renderAdminMetric(t('aiFailuresToday'), formatAmount(usage.failures_today || 0), t('aiFailuresTodayHint'))}
      ${renderAdminMetric(t('adminUsersTotal'), formatAmount(users.total || 0), t('adminUsersTotalHint'))}
      ${renderAdminMetric(t('adminAiUsers'), formatAmount(users.ai_enabled || 0), t('adminAiUsersHint'))}
    </div>
    <div class="admin-metrics-grid">
      <section class="admin-metric-panel">
        <h3>${t('adminUsageByDay')}</h3>
        <div class="admin-usage-bars">
          ${(usage.daily || []).map(day => {
            const requests = Number(day.requests || 0);
            const max = Math.max(1, ...(usage.daily || []).map(item => Number(item.requests || 0)));
            const height = Math.max(4, Math.round((requests / max) * 56));
            return `
              <div class="admin-usage-day">
                <span class="admin-usage-bar" style="height:${height}px"></span>
                <strong>${formatAmount(requests)}</strong>
                <small>${escapeHtml(day.date || '')}</small>
              </div>
            `;
          }).join('')}
        </div>
      </section>
      <section class="admin-metric-panel">
        <h3>${t('adminTopAiUsers')}</h3>
        ${(usage.top_users_today || []).length
          ? `<div class="admin-activity-list">${usage.top_users_today.map(item => `
            <div class="admin-activity-row">
              <span>${escapeHtml(item.display_name || item.username || '-')}</span>
              <strong>${formatAmount(item.requests || 0)}</strong>
            </div>
          `).join('')}</div>`
          : `<p class="text-secondary">${t('adminNoAiActivity')}</p>`}
      </section>
      <section class="admin-metric-panel admin-recent-panel">
        <h3>${t('adminRecentAiActivity')}</h3>
        ${(usage.recent || []).length
          ? `<div class="admin-activity-list">${usage.recent.map(item => `
            <div class="admin-activity-row">
              <span>${escapeHtml(item.display_name || item.username || '-')} / ${escapeHtml(adminFeatureLabel(item.feature || ''))}</span>
              <strong>${item.success ? t('statusOk') : t('statusFailed')}</strong>
              <small>${formatDateTime(item.created_at)}${item.duration_ms !== null && item.duration_ms !== undefined ? ` / ${formatAmount(item.duration_ms)} ms` : ''}</small>
            </div>
          `).join('')}</div>`
          : `<p class="text-secondary">${t('adminNoAiActivity')}</p>`}
      </section>
    </div>
  `;
}

function renderAdminUserCard(user) {
  const isSelf = Number(user.id) === Number(state.account.user?.id);
  const adminDisabled = isSelf ? 'disabled' : '';
  const aiNote = user.effective_can_use_ai && !user.can_use_ai ? `<span>${t('adminAiImplicit')}</span>` : '';
  return `
    <article class="admin-user-card" data-admin-user-card="${user.id}">
      <div class="admin-user-main">
        <div>
          <strong>${escapeHtml(user.display_name || user.username || '-')}</strong>
          <small>${escapeHtml(user.username || '')}${user.email ? ` / ${escapeHtml(user.email)}` : ''}</small>
        </div>
        <div class="admin-user-badges">
          ${user.is_admin ? `<span>${t('adminBadge')}</span>` : ''}
          ${user.effective_can_use_ai ? `<span>${t('aiAccessBadge')}</span>` : ''}
          ${user.email_verified ? `<span>${t('emailVerifiedBadge')}</span>` : `<span>${t('emailNotVerifiedBadge')}</span>`}
        </div>
      </div>
      <div class="admin-permissions-row">
        <label class="permission-toggle">
          <input type="checkbox" data-admin-permission="is_admin" ${user.is_admin ? 'checked' : ''} ${adminDisabled}>
          <span>${t('adminPermission')}</span>
        </label>
        <label class="permission-toggle">
          <input type="checkbox" data-admin-permission="can_use_ai" ${user.can_use_ai ? 'checked' : ''}>
          <span>${t('aiPermission')}</span>
        </label>
        ${aiNote}
        <button class="btn btn-outline-light btn-sm" type="button" data-account-action="save-user-permissions" data-user-id="${user.id}">${t('savePermissions')}</button>
      </div>
    </article>
  `;
}

function renderAdminPanel() {
  const panel = byId('admin-panel');
  if (!panel) return;
  const isAdmin = Boolean(state.account.user?.is_admin);
  panel.classList.toggle('d-none', !isAdmin);
  renderAdminMetrics(isAdmin ? state.account.adminMetrics : null);
  const list = byId('admin-users-list');
  if (!list) return;
  if (!isAdmin) {
    list.innerHTML = '';
    return;
  }
  list.innerHTML = state.account.adminUsers.length
    ? state.account.adminUsers.map(renderAdminUserCard).join('')
    : `<p class="text-secondary">${t('adminUsersEmpty')}</p>`;
}

function renderAdminNavigation() {
  const isAdmin = Boolean(state.account.user?.is_admin);
  byId('admin-nav-tab')?.classList.toggle('d-none', !isAdmin);
  if (!isAdmin && state.mainView === 'admin') {
    switchMainView('market');
  }
}

function aiActionLabel(action) {
  const key = {
    buy_candidate: 'aiActionBuyCandidate',
    sell_candidate: 'aiActionSellCandidate',
    hold: 'aiActionHold',
    watch: 'aiActionWatch',
    avoid: 'aiActionAvoid',
    insufficient_data: 'aiActionInsufficientData',
  }[action];
  return key ? t(key) : action;
}

function riskLevelLabel(value) {
  const key = {
    low: 'riskLow',
    medium: 'riskMedium',
    high: 'riskHigh',
  }[value || ''];
  return key ? t(key) : (value || '-');
}

function phaseLabel(value) {
  const key = {
    day_0_1: 'phaseDay01',
    day_2_7: 'phaseDay27',
    day_8_21: 'phaseDay821',
    late_league: 'phaseLateLeague',
    unknown: 'phaseUnknown',
  }[value || 'unknown'];
  return t(key || 'phaseUnknown');
}

function renderAiNavigation() {
  const canUseAi = accountCanUseAi();
  byId('ai-nav-tab')?.classList.toggle('d-none', !canUseAi);
  if (!canUseAi && state.mainView === 'ai') {
    switchMainView('market');
  }
}

function renderMainViewHeader() {
  const mapping = {
    market: ['market', 'marketHint'],
    signals: ['detailedSignals', 'marketSignalsHint'],
    ai: ['aiPanelTitle', 'aiPanelHint'],
    lots: ['sellerLotsTitle', 'sellerLotsHint'],
    cabinet: ['cabinetTitle', 'cabinetHint'],
    admin: ['adminPanelTitle', 'adminPanelHint'],
  };
  const [titleKey, hintKey] = mapping[state.mainView] || mapping.market;
  setText('main-view-title', t(titleKey));
  setText('main-view-hint', t(hintKey));
}

function renderAiContextStrip() {
  setText('ai-context-league', byId('live-league')?.value || '-');
  setText('ai-context-category', categoryName(state.categoryMeta.find(item => item.id === state.selectedCategory) || { label: state.selectedCategory }));
  setText('ai-context-target', currencyLabel(selectedTarget()));
  setText('ai-context-status', t(byId('live-status')?.value === 'online' ? 'statusOnline' : 'statusAny'));
}

function renderAiListPanel(title, items, emptyText) {
  const list = Array.isArray(items) ? items.filter(Boolean) : [];
  return `
    <section class="ai-list-panel">
      <h3>${escapeHtml(title)}</h3>
      ${list.length
        ? `<div class="ai-list-tags">${list.map(item => `<span>${escapeHtml(riskFlagLabel(item))}</span>`).join('')}</div>`
        : `<p class="text-secondary">${escapeHtml(emptyText)}</p>`}
    </section>
  `;
}

function renderAiSummary(assessment) {
  const summary = assessment?.summary || {};
  return `
    <section class="ai-summary-card">
      <h3>${t('aiSummary')}</h3>
      <div class="ai-summary-grid">
        <div><span class="summary-label">${t('aiMarketRead')}</span><strong>${escapeHtml(summary.market_read || '-')}</strong></div>
        <div><span class="summary-label">${t('aiOverallRisk')}</span><strong>${escapeHtml(riskLevelLabel(summary.overall_risk))}</strong></div>
        <div><span class="summary-label">${t('aiDataQuality')}</span><strong>${escapeHtml(dataQualityLabel(summary.data_quality))}</strong></div>
        <div><span class="summary-label">${t('aiTimeHorizon')}</span><strong>${escapeHtml(phaseLabel(summary.phase))}</strong></div>
      </div>
    </section>
  `;
}

function aiEvidenceValue(evidence, key) {
  return escapeHtml(evidence?.[key] || '-');
}

function renderAiSignal(signal) {
  const evidence = signal.evidence || {};
  const risks = Array.isArray(signal.risks) ? signal.risks : [];
  const checks = Array.isArray(signal.suggested_checks) ? signal.suggested_checks : [];
  const invalidation = Array.isArray(signal.invalidation) ? signal.invalidation : [];
  return `
    <article class="ai-signal-card ${escapeHtml(signal.action || '')}">
      <div class="ai-signal-head">
        <div>
          <strong>${escapeHtml(signal.item_name || signal.item_id || '-')}</strong>
          <small>${escapeHtml(signal.category || '')}${signal.item_id ? ` / ${escapeHtml(signal.item_id)}` : ''}</small>
        </div>
        <div class="ai-signal-badges">
          <span>${escapeHtml(aiActionLabel(signal.action))}</span>
          <span>${escapeHtml(t('confidence'))}: ${escapeHtml(confidenceLabel(signal.confidence))}</span>
        </div>
      </div>
      <div class="ai-signal-meta">
        ${signal.time_horizon ? `<span>${t('aiTimeHorizon')}: ${escapeHtml(signal.time_horizon)}</span>` : ''}
      </div>
      <p class="ai-signal-body"><strong>${t('aiThesis')}:</strong> ${escapeHtml(signal.thesis || '-')}</p>
      <div class="ai-evidence-grid">
        <div><span>${t('aiEvidencePriceAction')}</span><p>${aiEvidenceValue(evidence, 'price_action')}</p></div>
        <div><span>${t('aiEvidenceLiquidity')}</span><p>${aiEvidenceValue(evidence, 'liquidity')}</p></div>
        <div><span>${t('aiEvidenceDemandDriver')}</span><p>${aiEvidenceValue(evidence, 'demand_driver')}</p></div>
        <div><span>${t('aiEvidenceBenchmarkView')}</span><p>${aiEvidenceValue(evidence, 'benchmark_view')}</p></div>
      </div>
      ${renderAiListPanel(t('aiRisks'), risks, '-')}
      ${renderAiListPanel(t('aiSuggestedChecks'), checks, '-')}
      ${renderAiListPanel(t('aiInvalidation'), invalidation, '-')}
    </article>
  `;
}

function renderAiAssessmentContent(job, emptyText = t('aiAnalysisEmpty')) {
  const assessment = job?.assessment;
  if (!assessment) {
    return `<p class="text-secondary">${escapeHtml(emptyText)}</p>`;
  }
  const signals = Array.isArray(assessment.signals) ? assessment.signals : [];
  const doNotTrade = (assessment.do_not_trade || []).map(item => `${item.item_id || '-'}: ${item.reason || '-'}`);
  return `
    ${renderAiSummary(assessment)}
    <section class="ai-list-panel">
      <h3>${t('aiSignals')}</h3>
      ${signals.length ? `<div class="ai-signals-grid">${signals.map(renderAiSignal).join('')}</div>` : `<p class="text-secondary">${t('aiNoSignals')}</p>`}
    </section>
    ${renderAiListPanel(t('aiMissingData'), assessment.missing_data || [], t('aiNoMissingData'))}
    ${renderAiListPanel(t('aiDoNotTrade'), doNotTrade, '-')}
    ${job.analysis_path ? `<div class="ai-audit-path">${t('aiAuditPath')}: ${escapeHtml(job.analysis_path)}</div>` : ''}
  `;
}

function renderAiAssessment(job) {
  const result = byId('ai-analysis-result');
  if (!result) return;
  result.innerHTML = renderAiAssessmentContent(job);
}

function renderAiPanel() {
  renderAiContextStrip();
  const status = byId('ai-analysis-status');
  const button = byId('run-ai-analysis');
  if (button) button.disabled = Boolean(state.aiAnalysis.isRunning) || !accountCanUseAi();
  if (!accountCanUseAi()) {
    if (status) status.textContent = t('aiAnalysisNoAccess');
    const result = byId('ai-analysis-result');
    if (result) result.innerHTML = `<p class="text-secondary">${t('aiAnalysisNoAccess')}</p>`;
    return;
  }
  const job = state.aiAnalysis.job;
  if (status) {
    if (state.aiAnalysis.isRunning) {
      status.innerHTML = loadingMarkup(t('aiAnalysisRunning'), 'inline');
    } else if (job?.status === 'completed') {
      status.textContent = t('aiAnalysisComplete');
    } else if (job?.status === 'failed') {
      status.textContent = job.error || t('aiAnalysisFailed');
    } else {
      status.textContent = '';
    }
  }
  if (job?.status === 'completed') {
    renderAiAssessment(job);
  } else if (job?.status === 'failed') {
    const result = byId('ai-analysis-result');
    if (result) result.innerHTML = `<p class="text-secondary">${escapeHtml(job.error || t('aiAnalysisFailed'))}</p>`;
  } else if (!job) {
    const result = byId('ai-analysis-result');
    if (result) result.innerHTML = `<p class="text-secondary">${t('aiAnalysisEmpty')}</p>`;
  }
  renderCurrencyAnalysisPanel();
  renderAiHistory();
}

function renderAiHistory() {
  const list = byId('ai-history-list');
  if (!list) return;
  if (!accountCanUseAi()) {
    list.innerHTML = '';
    return;
  }
  if (state.aiHistory.isLoading) {
    list.innerHTML = loadingMarkup(t('aiHistoryLoading'));
    return;
  }
  if (state.aiHistory.error) {
    list.innerHTML = `<p class="text-secondary">${escapeHtml(state.aiHistory.error)}</p>`;
    return;
  }
  if (!state.aiHistory.loaded) {
    list.innerHTML = `<p class="text-secondary">${t('aiHistoryEmpty')}</p>`;
    return;
  }
  if (!state.aiHistory.items.length) {
    list.innerHTML = `<p class="text-secondary">${t('aiHistoryEmpty')}</p>`;
    return;
  }
  list.innerHTML = state.aiHistory.items.map(item => `
    <article class="ai-history-card">
      <div>
        <strong>${escapeHtml([item.league, item.category || item.item, item.target].filter(Boolean).join(' / ') || item.file)}</strong>
        <small>${formatDateTime(item.created_at)} · ${escapeHtml(item.file || '')}</small>
      </div>
      <p>${escapeHtml(item.market_read || t('aiNoSignals'))}</p>
      <div class="pin-meta">
        <span>${t('aiOverallRisk')}: ${escapeHtml(riskLevelLabel(item.overall_risk))}</span>
        <span>${t('aiDataQuality')}: ${escapeHtml(dataQualityLabel(item.data_quality))}</span>
        <span>${t('aiSignals')}: ${formatAmount(item.signals_count || 0)}</span>
      </div>
      ${item.path ? `<div class="ai-audit-path">${t('aiAuditPath')}: ${escapeHtml(item.path)}</div>` : ''}
    </article>
  `).join('');
}

async function loadAiHistory() {
  if (!accountCanUseAi() || state.aiHistory.isLoading) return;
  state.aiHistory.isLoading = true;
  state.aiHistory.error = '';
  renderAiHistory();
  try {
    const data = await fetchAccountJson('/api/ai/history?limit=20');
    state.aiHistory.items = data.analyses || [];
    state.aiHistory.loaded = true;
  } catch (error) {
    state.aiHistory.error = error.message || String(error);
  } finally {
    state.aiHistory.isLoading = false;
    renderAiHistory();
  }
}

function clearAiPollTimer() {
  if (state.aiAnalysis.pollTimer) {
    clearTimeout(state.aiAnalysis.pollTimer);
    state.aiAnalysis.pollTimer = null;
  }
}

async function pollAiAnalysis(jobId) {
  try {
    const job = await fetchAccountJson(`/api/ai/market-analysis/${encodeURIComponent(jobId)}`);
    state.aiAnalysis.job = job;
    state.aiAnalysis.isRunning = ['queued', 'running'].includes(job.status);
    renderAiPanel();
    if (state.aiAnalysis.isRunning) {
      state.aiAnalysis.pollTimer = setTimeout(() => pollAiAnalysis(jobId), 2500);
    }
  } catch (error) {
    state.aiAnalysis.isRunning = false;
    state.aiAnalysis.job = { status: 'failed', error: error.message || String(error) };
    renderAiPanel();
  }
}

async function runAiAnalysis() {
  if (!accountCanUseAi() || state.aiAnalysis.isRunning) return;
  clearAiPollTimer();
  const payload = {
    league: byId('live-league')?.value || '',
    category: state.selectedCategory,
    target: selectedTarget(),
    status: byId('live-status')?.value || 'any',
    league_day: byId('ai-league-day')?.value || null,
    limit: Number(byId('ai-row-limit')?.value || 80),
    max_candidates: Number(byId('ai-max-candidates')?.value || 10),
    refresh: Boolean(byId('ai-refresh-before-analysis')?.checked),
  };
  state.aiAnalysis.isRunning = true;
  state.aiAnalysis.job = { status: 'queued', params: payload };
  renderAiPanel();
  try {
    const job = await sendAccountJson('/api/ai/market-analysis', payload);
    state.aiAnalysis.job = job;
    state.aiAnalysis.isRunning = ['queued', 'running'].includes(job.status);
    renderAiPanel();
    if (job.job_id && state.aiAnalysis.isRunning) {
      state.aiAnalysis.pollTimer = setTimeout(() => pollAiAnalysis(job.job_id), 1200);
    }
  } catch (error) {
    state.aiAnalysis.isRunning = false;
    state.aiAnalysis.job = { status: 'failed', error: error.message || String(error) };
    renderAiPanel();
  }
}

function fillCurrencyAnalysisSelect() {
  const select = byId('currency-analysis-id');
  if (!select) return;
  const entries = state.categories.Currency || [];
  const current = select.value || (state.selectedCategory === 'Currency' && state.selectedItemId) || (hasTarget('divine') ? 'divine' : entries[0]?.id);
  fillSelect(select, entries.map(entry => ({ id: entry.id, text: entryName(entry) })), current);
}

function fillCurrencySignalsSelect() {
  const select = byId('currency-signals-id');
  if (!select) return [];
  const currencies = state.categories.Currency || [];
  const fragments = (state.categories.Fragments || []).filter(entry => CURRENCY_SIGNAL_FRAGMENT_IDS.has(entry.id));
  const target = selectedTarget();
  const entries = [...currencies, ...fragments].filter(entry => entry.id !== target);
  const currentValue = select.value;
  const categorySelection = state.selectedCategory === 'Currency' && state.selectedItemId !== target ? state.selectedItemId : '';
  const targetDefault = target === 'divine' ? 'exalted' : target === 'exalted' ? 'divine' : '';
  const preferred = currentValue && currentValue !== target ? currentValue : categorySelection || targetDefault;
  const current = entries.some(entry => entry.id === preferred) ? preferred : entries[0]?.id;
  fillSelect(select, entries.map(entry => ({ id: entry.id, text: entryName(entry) })), current);
  if (!entries.length) fillSelect(select, [{ id: '', text: t('currencySignalsNoCurrencies') }], '');
  return entries;
}

function currencyTrendLabel(value) {
  const key = {
    strengthening: 'currencyTrendStrengthening',
    weakening: 'currencyTrendWeakening',
    sideways: 'currencyTrendSideways',
    unknown: 'currencyTrendUnknown',
  }[value || 'unknown'];
  return t(key || 'currencyTrendUnknown');
}

function volatilityLabel(value) {
  const key = {
    high: 'volatilityHigh',
    medium: 'volatilityMedium',
    low: 'volatilityLow',
    unknown: 'volatilityUnknown',
  }[value || 'unknown'];
  return t(key || 'volatilityUnknown');
}

function dataQualityLabel(value) {
  if (!value) return '-';
  const key = {
    full: 'dataQualityFull',
    good: 'dataQualityGood',
    partial: 'dataQualityPartial',
    poor: 'dataQualityPoor',
    unknown: 'dataQualityUnknown',
  }[value];
  return key ? t(key) : String(value).replaceAll('_', ' ');
}

function currencyChangeCards(changes = {}) {
  const windows = [
    ['1h', 'currencyChange1h'],
    ['6h', 'currencyChange6h'],
    ['24h', 'currencyChange24h'],
    ['72h', 'currencyChange72h'],
    ['7d', 'currencyChange7d'],
  ];
  return `
    <div class="currency-change-grid" aria-label="${t('currencyChangeWindows')}">
      ${windows.map(([key, labelKey]) => {
        const value = optionalFiniteNumber(changes[key]);
        const className = value > 0 ? 'change-up' : value < 0 ? 'change-down' : '';
        return `<div><span class="summary-label">${t(labelKey)}</span><strong class="${className}">${value === null ? '-' : formatChange(value)}</strong></div>`;
      }).join('')}
    </div>
  `;
}

function currencyAnalysisPayload() {
  return {
    league: byId('live-league')?.value || '',
    currency_id: byId('currency-analysis-id')?.value || '',
    target: selectedTarget(),
    status: byId('live-status')?.value || 'any',
    league_day: byId('ai-league-day')?.value || null,
    history_limit: Number(byId('currency-history-limit')?.value || 1500),
    horizon_hours: Number(byId('currency-horizon-hours')?.value || 24),
    forecast_points: Number(byId('currency-forecast-points')?.value || 12),
    refresh: Boolean(byId('currency-refresh-before-analysis')?.checked),
  };
}

function currencySignalsKey() {
  return `${byId('live-league')?.value || ''}|${byId('currency-signals-id')?.value || ''}|${selectedTarget()}`;
}

function currencySignalHintLabel(code) {
  const keys = {
    momentum_up: 'currencySignalMomentumUp',
    momentum_down: 'currencySignalMomentumDown',
    no_edge: 'currencySignalNoEdge',
    stale: 'currencySignalStale',
    insufficient: 'currencySignalInsufficient',
    event_watch: 'currencySignalEventWatch',
    low_activity: 'currencySignalLowActivity',
    season_end: 'currencySignalSeasonEnd',
  };
  return t(keys[code] || 'currencySignalUnknown');
}

function signalDate(value) {
  if (!value) return '-';
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat(state.lang === 'ru' ? 'ru-RU' : 'en', { dateStyle: 'medium', timeZone: 'UTC' }).format(date);
}

function signalPercent(value) {
  const number = optionalFiniteNumber(value);
  return number === null ? '-' : formatChange(number);
}

function signalMae(value) {
  const number = optionalFiniteNumber(value);
  if (number === null) return '-';
  const valueText = new Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', { maximumFractionDigits: 2 }).format(number);
  return `${valueText} ${t('currencySignalsPercentagePoints')}`;
}

function signalLeagueName(value) {
  const keys = {
    'Fate of the Vaal': 'currencySignalsVaalLeague',
    'Runes of Aldur': 'currencySignalsAldurLeague',
    'Forbidden Rites': 'currencySignalsRitesLeague',
    'Conquerors of Wraeclast': 'currencySignalsConquerorsLeague',
  };
  return keys[value] ? t(keys[value]) : (state.leagues.find(item => item.id === value)?.text || value || '');
}

function signalWeekdayLabel(value) {
  const keys = ['weekdayMon', 'weekdayTue', 'weekdayWed', 'weekdayThu', 'weekdayFri', 'weekdaySat', 'weekdaySun'];
  const index = Number(value);
  return keys[index] ? t(keys[index]) : '-';
}

function renderCurrencySignals(signals) {
  const result = byId('currency-signals-result');
  if (!result) return;
  if (!signals) {
    result.innerHTML = `<p class="text-secondary">${t('currencySignalsEmpty')}</p>`;
    return;
  }
  const weekly = signals.weekly || {};
  const weeks = Array.isArray(weekly.weeks) ? weekly.weeks : [];
  const weekdays = Array.isArray(weekly.weekdays) ? weekly.weekdays : [];
  const hint = signals.hint || (signals.stale ? 'stale' : 'insufficient');
  const hintClass = ['momentum_up', 'momentum_down'].includes(hint) ? hint : 'neutral';
  const forecast = optionalFiniteNumber(weekly.forecast_pct);
  const baselineError = optionalFiniteNumber(weekly.baseline_error_pct);
  const modelError = optionalFiniteNumber(weekly.model_error_pct);
  const strategyError = optionalFiniteNumber(weekly.strategy_error_pct);
  const strategyTestCount = Number(weekly.strategy_test_count || 0);
  const fullWeekCount = optionalFiniteNumber(weekly.full_week_count ?? weekly.backtest_count ?? weekly.weeks.length) ?? 0;
  const latestRate = optionalFiniteNumber(signals.latest_rate);
  const activityRatio = optionalFiniteNumber(signals.activity_ratio);
  const phase = signals.phase || {};
  const phaseSamples = Array.isArray(phase.samples) ? phase.samples : [];
  const phaseName = phase.week ? `${t('currencySignalsWeek')} ${phase.week}` : '-';
  const phaseSamplesLabel = phaseSamples.length
    ? phaseSamples.map(sample => {
      const league = signalLeagueName(sample.league);
      return `${escapeHtml(league)}: ${signalPercent(sample.change_pct)}`;
    }).join(' · ')
    : t('currencySignalsWeekdaysEmpty');
  const seasonality = weekdays.length
    ? `<div class="currency-signals-weekdays">${weekdays.map(item => {
      const label = signalWeekdayLabel(item.weekday);
      return `<span><small>${escapeHtml(label)}</small><strong>${signalPercent(item.median_pct)}</strong><small>${t('currencySignalsSamples')}: ${formatAmount(item.count || 0)}</small></span>`;
    }).join('')}</div>`
    : `<p class="text-secondary">${t('currencySignalsWeekdaysEmpty')}</p>`;
  const weekdayValidation = weekly.weekday_validation;
  const validationText = weekdayValidation
    ? `${t('currencySignalsBestDayFirstHalf')}: ${signalWeekdayLabel(weekdayValidation.weekday)} ${signalPercent(weekdayValidation.train_median_pct)}; ${t('currencySignalsSecondHalf')}: ${signalPercent(weekdayValidation.test_median_pct)}; ${t('currencySignalsAboveTrend')} ${formatAmount(weekdayValidation.positive_count || 0)}/${formatAmount(weekdayValidation.test_count || 0)} ${t('currencySignalsWeeksLabel')}.`
    : t('currencySignalsWeekdayValidationEmpty');
  const forecastModel = weekly.model === 'flat' ? t('currencySignalsBaseScenario') : weekly.model === 'momentum' ? t('currencySignalsMomentumScenario') : t('currencySignalsForecastModelUnknown');
  const noEdgeHint = hint === 'no_edge' ? `<p class="currency-signals-action-hint">${t('currencySignalsNoEdgeAction')}</p>` : '';
  result.innerHTML = `
    <div class="currency-signal-summary ${hintClass}">
      <strong>${escapeHtml(currencySignalHintLabel(hint))}</strong>
      ${signals.stale ? `<span>${t('currencySignalsStaleNote')}</span>` : ''}
      ${signals.as_of ? `<small>${t('currencySignalsAsOf')}: ${escapeHtml(signalDate(signals.as_of))}</small>` : ''}
    </div>
    ${noEdgeHint}
    <div class="currency-signals-stats">
      <div><span class="summary-label">${t('currencySignalsLatestRate')}</span><strong>${latestRate === null ? '-' : `${formatPriceAmount(latestRate)} ${currencyLabel(signals.target || selectedTarget())}`}</strong></div>
      <div><span class="summary-label">${t('currencySignalsActivity')}</span><strong>${activityRatio === null ? '-' : `${new Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en', { maximumFractionDigits: 2 }).format(activityRatio)}×`}</strong></div>
      <div><span class="summary-label">${t('currencySignalsForecast')}</span><strong>${forecast === null ? '-' : signalPercent(forecast)}</strong></div>
      <div><span class="summary-label">${t('currencySignalsFullWeeks')}</span><strong>${formatAmount(fullWeekCount)}</strong></div>
      <div><span class="summary-label">${t('currencySignalsFlatMae')}</span><strong>${signalMae(baselineError)}</strong></div>
      <div><span class="summary-label">${t('currencySignalsMomentumMae')}</span><strong>${signalMae(modelError)}</strong></div>
      <div><span class="summary-label">${t('currencySignalsStrategyMae')}</span><strong>${signalMae(strategyError)}</strong><small>${t('currencySignalsStrategyWeeks')}: ${formatAmount(strategyTestCount)}</small></div>
    </div>
    <section class="currency-signals-subsection">
      <h5>${t('currencySignalsWeekly')}</h5>
      ${weekly.as_of ? `<p class="currency-forecast-note">${t('currencySignalsAsOf')}: ${escapeHtml(signalDate(weekly.as_of))}${weekly.model ? ` · ${t('currencySignalsForecastModel')}: ${escapeHtml(forecastModel)}` : ''}${weekly.model === 'flat' ? ` · ${t('currencySignalsBaseScenarioNote')}` : ''}</p>` : ''}
      ${weeks.length ? `<div class="currency-signals-weeks">${weeks.map(week => `<span><small>${escapeHtml(signalDate(week.date))}</small><strong>${signalPercent(week.change_pct)}</strong></span>`).join('')}</div>` : `<p class="text-secondary">${t('currencySignalsWeeksEmpty')}</p>`}
    </section>
    <section class="currency-signals-phase"><strong>${t('currencySignalsPhase')}: ${escapeHtml(phaseName)} · ${signalPercent(phase.median_pct)}</strong><small>${phaseSamples.length} ${t('currencySignalsAnalogues')}: ${phaseSamplesLabel}</small></section>
    <section class="currency-signals-subsection"><h5>${t('currencySignalsWeekdayPattern')}</h5>${seasonality}<p class="currency-forecast-note currency-signals-validation">${escapeHtml(validationText)}</p></section>
    ${signals.source ? `<small class="currency-signals-source">${t('currencySignalsDataSource')}: ${escapeHtml(signals.source)}</small>` : ''}
  `;
}

function safeExternalUrl(value) {
  try {
    const url = new URL(value || '');
    return url.protocol === 'https:' ? url.href : '';
  } catch (_) {
    return '';
  }
}

async function loadCurrencySignals({ force = false } = {}) {
  const result = byId('currency-signals-result');
  const payload = { ...currencyAnalysisPayload(), currency_id: byId('currency-signals-id')?.value || '' };
  if (!payload.league || !payload.currency_id) {
    state.currencyAnalysis.signals = null;
    state.currencyAnalysis.signalsLoadedKey = '';
    renderCurrencySignals(null);
    return null;
  }
  const key = currencySignalsKey();
  if (!force && (state.currencyAnalysis.signalsLoadedKey === key || state.currencyAnalysis.signalsLoadingKey === key)) return state.currencyAnalysis.signals;
  state.currencyAnalysis.signalsLoading = true;
  state.currencyAnalysis.signalsLoadingKey = key;
  state.currencyAnalysis.signalsError = '';
  if (result) result.innerHTML = `<p class="text-secondary">${loadingMarkup(t('currencySignalsLoading'), 'inline')}</p>`;
  try {
    const params = new URLSearchParams({ league: payload.league, currency_id: payload.currency_id, target: payload.target });
    const response = await fetch(`/api/trade/currency-signals?${params.toString()}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.error) throw new Error(response.status === 404 ? t('currencySignalsBackendMissing') : (data.error || data.detail || t('currencySignalsFailed')));
    if (currencySignalsKey() !== key) return null;
    state.currencyAnalysis.signals = data;
    state.currencyAnalysis.signalsLoadedKey = key;
    return data;
  } catch (error) {
    if (currencySignalsKey() === key) {
      state.currencyAnalysis.signals = null;
      state.currencyAnalysis.signalsError = error.message || String(error);
      state.currencyAnalysis.signalsLoadedKey = key;
    }
    return null;
  } finally {
    if (state.currencyAnalysis.signalsLoadingKey === key) {
      state.currencyAnalysis.signalsLoading = false;
      state.currencyAnalysis.signalsLoadingKey = '';
    }
    renderCurrencySignalsPanel();
  }
}

function optionalFiniteNumber(value) {
  if (value === null || value === undefined || value === '') return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function renderCurrencyAnalysisContext(context) {
  const result = byId('currency-analysis-result');
  if (!result) return;
  if (!context) {
    result.innerHTML = `<p class="text-secondary">${t('currencyAnalysisEmpty')}</p>`;
    return;
  }
  const currency = context.currency || {};
  const trend = context.trend || {};
  const forecast = context.forecast || {};
  const changes = trend.change_pct || {};
  const history = (context.price_history || [])
    .map(point => ({ ts: Number(point.created_ts || 0), value: Number(point.value) }))
    .filter(point => Number.isFinite(point.ts) && point.ts > 0 && Number.isFinite(point.value) && point.value > 0);
  const forecastPoints = (forecast.points || [])
    .map(point => ({ ts: Number(point.created_ts || 0), value: Number(point.value) }))
    .filter(point => Number.isFinite(point.ts) && point.ts > 0 && Number.isFinite(point.value) && point.value > 0);
  const latestPoint = history[history.length - 1];
  const forecastSeries = latestPoint ? [latestPoint, ...forecastPoints] : forecastPoints;
  const risks = Array.isArray(trend.risk_flags) ? trend.risk_flags : [];
  const change24h = optionalFiniteNumber(trend.change_pct?.['24h']);
  const forecastChange = optionalFiniteNumber(forecast.expected_change_pct);
  result.innerHTML = `
    <section class="ai-summary-card">
      <h3>${t('currencyTrendSummary')}</h3>
      <div class="currency-summary-grid">
        <div><span class="summary-label">${t('currencyLatestPrice')}</span><strong>${currency.latest_price ? `${formatPriceAmount(currency.latest_price)} ${currencyLabel(currency.target)}` : '-'}</strong></div>
        <div><span class="summary-label">${t('currencyTrendDirection')}</span><strong>${escapeHtml(currencyTrendLabel(trend.direction))}</strong></div>
        <div><span class="summary-label">${t('currencyVolatility')}</span><strong>${escapeHtml(volatilityLabel(trend.volatility))}</strong></div>
        <div><span class="summary-label">${t('currencyDataQuality')}</span><strong>${escapeHtml(dataQualityLabel(trend.data_quality))}</strong></div>
        <div><span class="summary-label">${t('currencyHistoryPoints')}</span><strong>${formatAmount(trend.history_points || 0)}</strong></div>
      </div>
      ${currencyChangeCards(changes)}
    </section>
    <section class="currency-analysis-charts">
      <article class="currency-chart-card">
        <h3>${t('currencyTrendChart')}</h3>
        ${miniSignalChart(history.map(point => point.value), t('currencyTrendBasis'), null, change24h, { series: history, changeLabel: t('currencyChange24h') })}
      </article>
      <article class="currency-chart-card">
        <h3>${t('currencyForecastChart')} · ${t('currencyExpectedChange')}: ${Number.isFinite(forecastChange) ? formatChange(forecastChange) : '-'}</h3>
        ${miniSignalChart(forecastSeries.map(point => point.value), t('currencyForecastBasis'), null, forecastChange, { series: forecastSeries, changeLabel: t('currencyExpectedChange') })}
        <p class="currency-forecast-note">${t('currencyForecastDisclaimer')} ${t('currencyForecastConfidence')}: ${escapeHtml(confidenceLabel(forecast.confidence))}.</p>
      </article>
    </section>
    <section class="ai-list-panel">
      <h3>${t('currencyRiskFlags')}</h3>
      ${risks.length ? `<div class="currency-risk-list">${risks.map(item => `<span>${escapeHtml(riskFlagLabel(item))}</span>`).join('')}</div>` : `<p class="text-secondary">${t('currencyNoRisks')}</p>`}
    </section>
  `;
}

function renderCurrencyAiResult() {
  const result = byId('currency-ai-result');
  if (!result) return;
  const job = state.currencyAnalysis.aiJob;
  if (state.currencyAnalysis.aiRunning) {
    result.innerHTML = `<section class="ai-list-panel">${loadingMarkup(t('currencyAiRunning'))}</section>`;
    return;
  }
  if (job?.status === 'completed') {
    result.innerHTML = `<section><h3>${t('currencyAiAdvice')}</h3>${renderAiAssessmentContent(job, '')}</section>`;
  } else if (job?.status === 'failed') {
    result.innerHTML = `<p class="text-secondary">${escapeHtml(job.error || t('aiAnalysisFailed'))}</p>`;
  } else {
    result.innerHTML = '';
  }
}

function renderCurrencyAnalysisPanel() {
  fillCurrencyAnalysisSelect();
  const status = byId('currency-analysis-status');
  const runButton = byId('run-currency-analysis');
  const aiButton = byId('run-ai-currency-analysis');
  if (runButton) runButton.disabled = Boolean(state.currencyAnalysis.isLoading);
  if (aiButton) aiButton.disabled = Boolean(state.currencyAnalysis.aiRunning) || !accountCanUseAi();
  if (status) {
    if (state.currencyAnalysis.isLoading) {
      status.innerHTML = loadingMarkup(t('currencyAnalysisLoading'), 'inline');
    } else if (state.currencyAnalysis.aiRunning) {
      status.innerHTML = loadingMarkup(t('currencyAiRunning'), 'inline');
    } else if (state.currencyAnalysis.error) {
      status.textContent = t('currencyAnalysisFailed');
    } else if (state.currencyAnalysis.context) {
      status.textContent = t('currencyAnalysisReady');
    } else {
      status.textContent = '';
    }
  }
  if (state.currencyAnalysis.error && !state.currencyAnalysis.context) {
    const result = byId('currency-analysis-result');
    if (result) result.innerHTML = `<p class="text-secondary">${escapeHtml(state.currencyAnalysis.error)}</p>`;
  } else {
    renderCurrencyAnalysisContext(state.currencyAnalysis.context);
  }
  renderCurrencyAiResult();
}

function renderCurrencySignalsPanel() {
  const entries = fillCurrencySignalsSelect();
  const button = byId('refresh-currency-signals');
  if (button) button.disabled = state.currencyAnalysis.signalsLoading;
  const result = byId('currency-signals-result');
  if (!result) return;
  if (!entries.length) {
    result.innerHTML = `<p class="text-secondary">${t('currencySignalsNoCurrencies')}</p>`;
    return;
  }
  if (state.currencyAnalysis.signalsError) {
    result.innerHTML = `<p class="text-secondary">${escapeHtml(state.currencyAnalysis.signalsError)}</p>`;
  } else {
    renderCurrencySignals(state.currencyAnalysis.signals);
  }
  const payload = { ...currencyAnalysisPayload(), currency_id: byId('currency-signals-id')?.value || '' };
  const key = currencySignalsKey();
  if (payload.league && payload.currency_id && state.currencyAnalysis.signalsLoadedKey !== key && state.currencyAnalysis.signalsLoadingKey !== key) {
    loadCurrencySignals().catch(() => {});
  }
  renderPositionAdvicePanel();
}

function positionAdviceKey() {
  return [
    byId('live-league')?.value || '',
    byId('position-advice-capital')?.value || '1000',
    byId('position-advice-spread')?.value || '4',
    byId('position-advice-holding')?.value || 'exalted',
  ].join('|');
}

function positionAdviceReason(code) {
  const keys = {
    blocked: 'portfolioReasonBlocked',
    invalid_input: 'portfolioReasonInvalidInput',
    insufficient_history: 'portfolioReasonInsufficientHistory',
    position_too_small: 'portfolioReasonPositionTooSmall',
    stale_history: 'portfolioReasonStaleHistory',
    spread_exceeds_edge: 'portfolioReasonSpreadExceedsEdge',
    no_edge: 'portfolioReasonNoEdge',
    hold_current: 'portfolioReasonHoldCurrent',
    exit_to_cash: 'portfolioReasonExitToCash',
    position_sized: 'portfolioReasonPositionSized',
  };
  return t(keys[code] || 'portfolioReasonNoEdge');
}

function positionAdvicePhase(phase) {
  const keys = { early: 'portfolioAdviceEarly', middle: 'portfolioAdviceMiddle', late: 'portfolioAdviceLate' };
  return keys[phase] ? t(keys[phase]) : '-';
}

function renderPositionAdvice(data) {
  const result = byId('position-advice-result');
  if (!result) return;
  if (!data) {
    result.innerHTML = `<p class="text-secondary">${t('portfolioAdviceLoading')}</p>`;
    return;
  }
  const asset = String(data.asset || byId('position-advice-holding')?.value || 'exalted');
  const allocation = optionalFiniteNumber(data.allocation);
  const knownRate = optionalFiniteNumber(data.known_rate);
  const maxUnits = optionalFiniteNumber(data.max_units);
  const actionable = ['position_sized', 'exit_to_cash'].includes(data.reason);
  const priceAsset = data.reason === 'exit_to_cash' ? byId('position-advice-holding')?.value : asset;
  const assetLabel = currencyLabel(asset);
  const primaryLabel = data.reason === 'exit_to_cash'
    ? t('portfolioAdviceAction')
    : actionable ? t('portfolioAdviceAsset') : t('portfolioAdviceCurrent');
  result.innerHTML = `
    <div class="portfolio-advice-card ${actionable ? 'position' : 'hold'}">
      <div class="portfolio-advice-primary">
        <span class="summary-label">${primaryLabel}</span>
        <strong>${escapeHtml(assetLabel)}</strong>
      </div>
      <div class="portfolio-advice-stats">
        <div><span class="summary-label">${t('portfolioAdviceAllocation')}</span><strong>${!actionable || allocation === null ? '—' : `${new Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', { maximumFractionDigits: 1 }).format(allocation * 100)}%`}</strong></div>
        <div><span class="summary-label">${t('portfolioAdvicePhase')}</span><strong>${positionAdvicePhase(data.phase)}</strong></div>
        <div><span class="summary-label">${t('portfolioAdviceKnownRate')}</span><strong>${knownRate === null ? '-' : `${formatPriceAmount(knownRate)} ${escapeHtml(currencyLabel('exalted'))} / ${escapeHtml(currencyLabel(priceAsset))}`}</strong></div>
        <div><span class="summary-label">${t('portfolioAdviceMaxUnits')}</span><strong>${!actionable || maxUnits === null ? '—' : formatAmount(Math.max(0, Math.trunc(maxUnits)))}</strong></div>
      </div>
      <p class="portfolio-advice-reason"><strong>${t('portfolioAdviceReason')}:</strong> ${escapeHtml(positionAdviceReason(data.reason))}</p>
      <small class="portfolio-advice-cost-note">${t('portfolioAdviceCostsNote')}</small>
    </div>
  `;
}

function renderPositionAdvicePanel() {
  const button = byId('refresh-position-advice');
  const result = byId('position-advice-result');
  if (!result) return;
  if (button) button.disabled = state.positionAdvice.isLoading;
  if (state.positionAdvice.error) result.innerHTML = `<p class="text-secondary">${escapeHtml(state.positionAdvice.error)}</p>`;
  else if (state.positionAdvice.isLoading && !state.positionAdvice.data) result.innerHTML = `<p class="text-secondary">${loadingMarkup(t('portfolioAdviceLoading'), 'inline')}</p>`;
  else renderPositionAdvice(state.positionAdvice.data);
  const key = positionAdviceKey();
  if (byId('live-league')?.value && state.positionAdvice.loadedKey !== key && state.positionAdvice.loadingKey !== key) {
    loadPositionAdvice().catch(() => {});
  }
}

async function loadPositionAdvice({ force = false } = {}) {
  const league = byId('live-league')?.value || '';
  const capital = byId('position-advice-capital')?.value || '1000';
  const spreadPct = byId('position-advice-spread')?.value || '4';
  const holding = byId('position-advice-holding')?.value || 'exalted';
  if (!league) return null;
  const key = positionAdviceKey();
  if (!force && (state.positionAdvice.loadedKey === key || state.positionAdvice.loadingKey === key)) return state.positionAdvice.data;
  state.positionAdvice.isLoading = true;
  state.positionAdvice.loadingKey = key;
  state.positionAdvice.error = '';
  if (!state.positionAdvice.data) renderPositionAdvicePanel();
  try {
    const params = new URLSearchParams({ league, capital, spread_pct: spreadPct, holding });
    const response = await fetch(`/api/trade/position-advice?${params.toString()}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.error) throw new Error(response.status === 404 ? t('portfolioAdviceBackendMissing') : (data.error || data.detail || t('portfolioAdviceFailed')));
    if (positionAdviceKey() !== key) return null;
    state.positionAdvice.data = data;
    state.positionAdvice.loadedKey = key;
    return data;
  } catch (error) {
    if (positionAdviceKey() === key) {
      state.positionAdvice.error = error.message || String(error);
      state.positionAdvice.loadedKey = key;
    }
    return null;
  } finally {
    if (state.positionAdvice.loadingKey === key) {
      state.positionAdvice.isLoading = false;
      state.positionAdvice.loadingKey = '';
    }
    renderPositionAdvicePanel();
  }
}

function schedulePositionAdvice() {
  if (state.positionAdvice.timer) clearTimeout(state.positionAdvice.timer);
  state.positionAdvice.data = null;
  state.positionAdvice.error = '';
  state.positionAdvice.loadedKey = '';
  renderPositionAdvice(state.positionAdvice.data);
  state.positionAdvice.timer = setTimeout(() => loadPositionAdvice({ force: true }), 250);
}

function clearCurrencyAiPollTimer() {
  if (state.currencyAnalysis.pollTimer) {
    clearTimeout(state.currencyAnalysis.pollTimer);
    state.currencyAnalysis.pollTimer = null;
  }
}

async function runCurrencyAnalysis({ refreshOverride = null } = {}) {
  if (state.currencyAnalysis.isLoading) return null;
  clearCurrencyAiPollTimer();
  const payload = currencyAnalysisPayload();
  if (refreshOverride !== null) payload.refresh = Boolean(refreshOverride);
  state.currencyAnalysis.isLoading = true;
  state.currencyAnalysis.aiJob = null;
  state.currencyAnalysis.error = '';
  renderCurrencyAnalysisPanel();
  try {
    const params = new URLSearchParams();
    Object.entries(payload).forEach(([key, value]) => {
      if (value !== null && value !== undefined && value !== '') params.set(key, String(value));
    });
    const response = await fetch(`/api/trade/currency-analysis?${params.toString()}`);
    const context = await response.json();
    if (!response.ok || context.error) {
      const message = response.status === 404
        ? t('currencyAnalysisBackendMissing')
        : (context.error || context.detail || t('currencyAnalysisFailed'));
      throw new Error(message);
    }
    state.currencyAnalysis.context = context;
    return context;
  } catch (error) {
    state.currencyAnalysis.context = null;
    state.currencyAnalysis.error = error.message || String(error);
    return null;
  } finally {
    state.currencyAnalysis.isLoading = false;
    renderCurrencyAnalysisPanel();
  }
}

async function pollAiCurrencyAnalysis(jobId) {
  try {
    const job = await fetchAccountJson(`/api/ai/currency-analysis/${encodeURIComponent(jobId)}`);
    state.currencyAnalysis.aiJob = job;
    if (job.context) state.currencyAnalysis.context = job.context;
    state.currencyAnalysis.aiRunning = ['queued', 'running'].includes(job.status);
    renderCurrencyAnalysisPanel();
    if (state.currencyAnalysis.aiRunning) {
      state.currencyAnalysis.pollTimer = setTimeout(() => pollAiCurrencyAnalysis(jobId), 2500);
    }
  } catch (error) {
    state.currencyAnalysis.aiRunning = false;
    state.currencyAnalysis.aiJob = { status: 'failed', error: error.message || String(error) };
    renderCurrencyAnalysisPanel();
  }
}

async function runAiCurrencyAnalysis() {
  if (!accountCanUseAi() || state.currencyAnalysis.aiRunning) return;
  clearCurrencyAiPollTimer();
  const payload = currencyAnalysisPayload();
  state.currencyAnalysis.aiRunning = true;
  state.currencyAnalysis.aiJob = { status: 'queued', params: payload };
  state.currencyAnalysis.error = '';
  renderCurrencyAnalysisPanel();
  try {
    const job = await sendAccountJson('/api/ai/currency-analysis', payload);
    state.currencyAnalysis.aiJob = job;
    if (job.context) state.currencyAnalysis.context = job.context;
    state.currencyAnalysis.aiRunning = ['queued', 'running'].includes(job.status);
    renderCurrencyAnalysisPanel();
    if (job.job_id && state.currencyAnalysis.aiRunning) {
      state.currencyAnalysis.pollTimer = setTimeout(() => pollAiCurrencyAnalysis(job.job_id), 1200);
    }
  } catch (error) {
    state.currencyAnalysis.aiRunning = false;
    state.currencyAnalysis.aiJob = { status: 'failed', error: error.message || String(error) };
    renderCurrencyAnalysisPanel();
  }
}

function rubMarketTarget() {
  if (state.rubMarket.target) return state.rubMarket.target;
  if (hasTarget('divine')) return 'divine';
  return state.account.benchmarkCurrency || selectedTarget() || defaultTarget();
}

function rubMarketHistoryDays() {
  const days = Number(state.rubMarket.historyDays);
  if (days === 0 || days === 7 || days === 30) return days;
  return 30;
}

function rubMarketKey() {
  return `${byId('live-league')?.value || ''}|${rubMarketTarget()}|${rubMarketHistoryDays()}`;
}

function formatRub(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '-';
  return new Intl.NumberFormat(state.lang === 'ru' ? 'ru-RU' : 'en-US', {
    style: 'currency',
    currency: 'RUB',
    maximumFractionDigits: number < 1 ? 4 : 2,
  }).format(number);
}

function rubMarketPrice(row) {
  const value = Number(row?.market_price ?? row?.trimmed_median ?? row?.median);
  return Number.isFinite(value) && value > 0 ? value : null;
}

function rubRateFor(currencyId) {
  if (!accountFiatRubEnabled()) return null;
  const row = state.rubMarket.context?.by_currency?.[currencyId];
  return rubMarketPrice(row);
}

function rubEquivalent(value, currencyId) {
  const amount = Number(value);
  const rate = rubRateFor(currencyId);
  if (!Number.isFinite(amount) || amount <= 0 || !rate) return null;
  return amount * rate;
}

function rubEquivalentMeta(value, currencyId) {
  const rubValue = rubEquivalent(value, currencyId);
  if (rubValue === null) return '';
  return `<span>${t('rubEquivalent')}: ${formatRub(rubValue)}</span>`;
}

function rubHistorySeries() {
  return (state.rubMarket.context?.focus_hourly_history || state.rubMarket.context?.focus_history || [])
    .map(point => ({ ts: Number(point.hour_ts || point.created_ts || 0), value: rubMarketPrice(point) }))
    .filter(point => Number.isFinite(point.ts) && point.ts > 0 && Number.isFinite(point.value) && point.value > 0);
}

async function loadRubMarket(options = {}) {
  if (!accountFiatRubEnabled() || state.rubMarket.isLoading) return;
  const key = rubMarketKey();
  if (!options.refresh && state.rubMarket.context && state.rubMarket.loadedKey === key) return;
  state.rubMarket.isLoading = true;
  state.rubMarket.error = '';
  renderRubMarketPanel();
  const controller = typeof AbortController === 'function' ? new AbortController() : null;
  const timeoutId = controller ? window.setTimeout(() => controller.abort(), 25000) : null;
  try {
    const params = new URLSearchParams({
      league: byId('live-league')?.value || '',
      target: rubMarketTarget(),
      refresh: options.refresh ? 'true' : 'false',
      history_days: String(rubMarketHistoryDays()),
    });
    const data = await fetchAccountJson(
      `/api/account/funpay-rub?${params.toString()}`,
      controller ? { signal: controller.signal } : {},
    );
    state.rubMarket.context = data;
    state.rubMarket.loadedKey = key;
  } catch (error) {
    state.rubMarket.error = error.name === 'AbortError' ? t('accountRequestError') : (error.message || String(error));
  } finally {
    if (timeoutId) window.clearTimeout(timeoutId);
    state.rubMarket.isLoading = false;
    renderRubMarketPanel();
    renderCabinet();
  }
}

function rubFlowLabel(row) {
  const stockDelta = optionalFiniteNumber(row.listed_stock_delta_last);
  const offersDelta = optionalFiniteNumber(row.offers_delta_last);
  const parts = [];
  if (stockDelta !== null) {
    const label = stockDelta > 0 ? t('rubSupplyAdded') : stockDelta < 0 ? t('rubSupplyReduced') : t('rubSupplyFlat');
    parts.push(`${label}: ${formatAmount(Math.abs(stockDelta))}`);
  }
  if (offersDelta !== null) {
    const label = offersDelta > 0 ? t('rubOffersAdded') : offersDelta < 0 ? t('rubOffersRemoved') : t('rubOffersFlat');
    parts.push(`${label}: ${formatAmount(Math.abs(offersDelta))}`);
  }
  return parts.join(' · ') || '-';
}

function rubSignalText(row) {
  const change = optionalFiniteNumber(row.change_24h_pct);
  const stockDelta = optionalFiniteNumber(row.listed_stock_delta_last);
  const offersDelta = optionalFiniteNumber(row.offers_delta_last);
  if (change === null) return t('rubSignalNeedHistory');
  if (change >= 5 && (stockDelta !== null && stockDelta < 0 || offersDelta !== null && offersDelta < 0)) {
    return t('rubSignalSellWindow');
  }
  if (change <= -5 && (stockDelta !== null && stockDelta > 0 || offersDelta !== null && offersDelta > 0)) {
    return t('rubSignalBuyWindow');
  }
  if (change >= 5) return t('rubSignalRising');
  if (change <= -5) return t('rubSignalFalling');
  return t('rubSignalNeutral');
}

function rubLowMarketBasis(row) {
  const lowOffers = optionalFiniteNumber(row.low_market_offers);
  const totalOffers = optionalFiniteNumber(row.offers);
  const ignored = optionalFiniteNumber(row.ignored_high_offers);
  const lowStock = optionalFiniteNumber(row.low_market_stock);
  const ceiling = optionalFiniteNumber(row.low_market_ceiling);
  const parts = [];
  if (lowOffers !== null && totalOffers !== null) parts.push(`${t('rubLowMarketOffers')}: ${formatAmount(lowOffers)} / ${formatAmount(totalOffers)}`);
  if (lowStock !== null) parts.push(`${t('rubLowMarketStock')}: ${formatAmount(lowStock)}`);
  if (ignored !== null && ignored > 0) parts.push(`${t('rubIgnoredHighOffers')}: ${formatAmount(ignored)}`);
  if (ceiling !== null) parts.push(`${t('rubLowMarketCeiling')}: ${formatRub(ceiling)}`);
  return parts.join(' · ') || t('rubLowMarketFallback');
}

function rubWeekdayLabel(weekday) {
  const index = Number(weekday);
  const keys = ['weekdayMon', 'weekdayTue', 'weekdayWed', 'weekdayThu', 'weekdayFri', 'weekdaySat', 'weekdaySun'];
  return keys[index] ? t(keys[index]) : '-';
}

function rubHourRangeLabel(interval) {
  const rawStart = Number(interval?.start_hour ?? 0);
  const start = Math.max(0, Math.min(23, Number.isFinite(rawStart) ? rawStart : 0));
  const rawEnd = Number(interval?.end_hour ?? start + 1);
  const endRaw = Math.max(1, Math.min(24, Number.isFinite(rawEnd) ? rawEnd : start + 1));
  const end = Math.max(start + 1, endRaw);
  const fmt = hour => `${String(hour).padStart(2, '0')}:00`;
  return `${fmt(start)}-${fmt(end)}`;
}

function rubCalendarConfidenceLabel(value) {
  const key = {
    ok: 'rubCalendarConfidenceOk',
    partial: 'rubCalendarConfidencePartial',
    insufficient: 'rubCalendarConfidenceInsufficient',
  }[value || 'insufficient'];
  return t(key || 'rubCalendarConfidenceInsufficient');
}

function rubWeekdayShortLabel(weekday) {
  const index = Number(weekday);
  const keys = ['weekdayMonShort', 'weekdayTueShort', 'weekdayWedShort', 'weekdayThuShort', 'weekdayFriShort', 'weekdaySatShort', 'weekdaySunShort'];
  return keys[index] ? t(keys[index]) : '-';
}

function formatRubFreshness(seconds) {
  const num = optionalFiniteNumber(seconds);
  if (num === null) return '';
  if (num < 90) return `${t('rubFreshnessPrefix')}: ${t('rubJustNow')}`;
  const mins = Math.round(num / 60);
  if (mins < 90) return `${t('rubFreshnessPrefix')}: ${mins} ${t('rubMinutesAgo')}`;
  const hours = Math.round(num / 3600);
  if (hours < 48) return `${t('rubFreshnessPrefix')}: ${hours} ${t('rubHoursAgo')}`;
  const days = Math.round(num / 86400);
  return `${t('rubFreshnessPrefix')}: ${days} ${t('rubDaysAgo')}`;
}

function rubCurrencyOptionLabel(item) {
  const localized = currencyLabel(item.id);
  if (localized && localized !== item.id) return localized;
  return state.lang === 'ru' ? (item.name || item.id) : item.id;
}

function syncRubMarketControls(context) {
  const currencySelect = byId('rub-currency-select');
  const available = Array.isArray(context.available_currencies) ? context.available_currencies : [];
  if (currencySelect) {
    const items = available.length
      ? available
      : [{ id: rubMarketTarget(), name: rubMarketTarget() }];
    const currentTarget = rubMarketTarget();
    const hasCurrent = items.some(item => item.id === currentTarget);
    const effectiveTarget = (hasCurrent || state.rubMarket.isLoading) ? currentTarget : items[0].id;
    const optionMarkup = items
      .map(item => `<option value="${escapeHtml(item.id)}"${item.id === effectiveTarget ? ' selected' : ''}>${escapeHtml(rubCurrencyOptionLabel(item))}</option>`)
      .join('');
    if (currencySelect.dataset.renderedOptions !== optionMarkup) {
      currencySelect.innerHTML = optionMarkup;
      currencySelect.dataset.renderedOptions = optionMarkup;
    }
    if (items.some(item => item.id === effectiveTarget)) {
      currencySelect.value = effectiveTarget;
    }
    // После завершения загрузки, если выбранная ранее валюта отсутствует в новой лиге, синхронизируем состояние и подгружаем её контекст.
    if (available.length && !hasCurrent && effectiveTarget && effectiveTarget !== currentTarget && !state.rubMarket.isLoading) {
      state.rubMarket.target = effectiveTarget;
      localStorage.setItem('poe2-rub-target', effectiveTarget);
      loadRubMarket({ refresh: true }).catch(() => {});
    }
  }
  const daysSelect = byId('rub-history-days');
  if (daysSelect) {
    daysSelect.value = String(rubMarketHistoryDays());
  }
}

function rubTrendDirectionLabel(direction) {
  const map = {
    up: 'rubTrendUp',
    down: 'rubTrendDown',
    flat: 'rubTrendFlat',
    unknown: 'rubTrendUnknown',
  };
  return t(map[direction] || 'rubTrendUnknown');
}

function rubWeekendBiasLabel(bias) {
  const map = {
    weekend_higher: 'rubWeekendHigher',
    weekend_lower: 'rubWeekendLower',
    neutral: 'rubWeekendNeutral',
    insufficient_data: 'rubWeekendInsufficient',
  };
  return t(map[bias] || 'rubWeekendInsufficient');
}

function rubForecastConfidenceLabel(conf) {
  const map = {
    high: 'rubForecastConfidenceHigh',
    medium: 'rubForecastConfidenceMedium',
    low: 'rubForecastConfidenceLow',
  };
  return t(map[conf] || 'rubForecastConfidenceLow');
}

function renderRubDynamicsMarkup(context) {
  const dynamics = context.dynamics;
  if (!dynamics) return '';
  const trend = dynamics.trend || {};
  const cov = dynamics.coverage || {};
  const wknd = dynamics.weekend_effect || {};
  const fc = dynamics.forecast || {};
  const cross = dynamics.cross_league_reference || null;
  const inGame = dynamics.in_game_reference || null;

  const slopeDay = optionalFiniteNumber(trend.slope_pct_per_day);
  const slopeWeek = optionalFiniteNumber(trend.slope_pct_per_week);
  const devTrend = optionalFiniteNumber(trend.deviation_from_trend_pct);
  const volDay = optionalFiniteNumber(trend.daily_volatility_pct);

  const trendParts = [];
  if (slopeDay !== null) trendParts.push(`${t('rubTrendSlopeDay')}: ${formatChange(slopeDay)}`);
  if (slopeWeek !== null) trendParts.push(`${t('rubTrendSlopeWeek')}: ${formatChange(slopeWeek)}`);
  if (devTrend !== null) trendParts.push(`${t('rubTrendDeviation')}: ${formatChange(devTrend)}`);
  if (volDay !== null) trendParts.push(`${t('rubVolatilityDay')}: ${volDay.toFixed(1)}%`);
  const covLine = `${t('rubCoverageDays')}: ${formatAmount(cov.observed_days || 0)}${cov.missing_days > 0 ? ` · ${t('rubCoverageGaps')}: ${formatAmount(cov.missing_days)}` : ''}`;

  const wkndContrast = optionalFiniteNumber(wknd.shrunk_contrast_pct ?? wknd.paired_contrast_pct);
  const wkndValueClass = wknd.bias === 'weekend_higher' ? 'change-up' : wknd.bias === 'weekend_lower' ? 'change-down' : '';
  const wkndHeadline = wkndContrast !== null && wknd.paired_weeks >= 2
    ? `${formatChange(wkndContrast)} · ${rubWeekendBiasLabel(wknd.bias)}`
    : rubWeekendBiasLabel(wknd.bias);
  const wkndMeta = `${t('rubPairedWeeks')}: ${formatAmount(wknd.paired_weeks || 0)} (${formatAmount(wknd.workweek_days || 0)} / ${formatAmount(wknd.weekend_days || 0)} ${t('rubWeekdayDaysShort')})`;

  let crossNote = '';
  if (cross && cross.league_days > 0) {
    const cWknd = cross.weekend_effect || {};
    const cVal = optionalFiniteNumber(cWknd.shrunk_contrast_pct ?? cWknd.unpaired_diff_pct);
    const cDetail = cVal !== null
      ? `${formatChange(cVal)} (${t('rubPairedWeeks')}: ${formatAmount(cWknd.paired_weeks || 0)}, ${formatAmount(cross.league_days)} ${t('rubLeagueDaysLabel')})`
      : `${formatAmount(cross.league_days)} ${t('rubLeagueDaysLabel')}`;
    crossNote = `<small class="rub-cross-note">${t('rubCrossLeagueNote')}: ${escapeHtml(cDetail)}</small>`;
  }

  const fcTargetLabel = fc.target_kind === 'next_workweek' ? t('rubForecastTargetWorkweek') : t('rubForecastTargetWeekend');
  const fcChange = optionalFiniteNumber(fc.projected_change_pct);
  const fcLow = optionalFiniteNumber(fc.range_low);
  const fcHigh = optionalFiniteNumber(fc.range_high);
  const fcTrendPart = optionalFiniteNumber(fc.trend_component_pct);
  const fcSeasPart = optionalFiniteNumber(fc.seasonal_component_pct);
  const fcValueClass = fc.direction === 'up' ? 'change-up' : fc.direction === 'down' ? 'change-down' : '';

  let fcHeadline = t('rubForecastInsufficient');
  let fcSub1 = t('rubForecastEarlyHint');
  if (fc.status !== 'insufficient_data' && fcLow !== null && fcHigh !== null) {
    fcHeadline = `${formatRub(fcLow)} – ${formatRub(fcHigh)}${fcChange !== null ? ` (${formatChange(fcChange)})` : ''}`;
    fcSub1 = `${fcTargetLabel}${fc.target_date ? ` (${escapeHtml(fc.target_date)})` : ''} · ${t('rubForecastBreakdown')}: ${fcTrendPart !== null ? formatChange(fcTrendPart) : '-'} / ${fcSeasPart !== null ? formatChange(fcSeasPart) : '-'}`;
  }
  const inGameLine = inGame && optionalFiniteNumber(inGame.price) !== null
    ? `<small class="rub-ingame-note">${t('rubInGameRef')}: ${formatAmount(inGame.price)} ${escapeHtml(currencyLabel(inGame.quote_currency))}${optionalFiniteNumber(inGame.change_24h_pct) !== null ? ` (${t('rubChange24h')}: ${formatChange(inGame.change_24h_pct)})` : ''}</small>`
    : '';

  return `
    <article class="rub-analysis-card rub-dynamics-card">
      <span class="summary-label">${t('rubTrendTitle')}</span>
      <strong class="${trend.direction === 'up' ? 'change-up' : trend.direction === 'down' ? 'change-down' : ''}">${rubTrendDirectionLabel(trend.direction)}</strong>
      <small>${escapeHtml(trendParts.join(' · ') || covLine)}</small>
      <small>${escapeHtml(covLine)}</small>
    </article>
    <article class="rub-analysis-card rub-dynamics-card">
      <span class="summary-label">${t('rubWeekendTitle')}</span>
      <strong class="${wkndValueClass}">${escapeHtml(wkndHeadline)}</strong>
      <small>${escapeHtml(wkndMeta)}</small>
      ${crossNote}
    </article>
    <article class="rub-analysis-card rub-dynamics-card">
      <span class="summary-label">${t('rubForecastTitle')}</span>
      <strong class="${fcValueClass}">${escapeHtml(fcHeadline)}</strong>
      <small>${escapeHtml(fcSub1)}</small>
      <small>${rubForecastConfidenceLabel(fc.confidence)}</small>
      ${inGameLine}
    </article>
  `;
}

function renderRubWeekdayStripMarkup(context) {
  const dynamics = context.dynamics;
  if (!dynamics) return '';
  const primaryWeekdays = Array.isArray(dynamics.weekdays) ? dynamics.weekdays : [];
  const primaryActive = primaryWeekdays.filter(item => item.shrunk_residual_pct !== null).length;
  const cross = dynamics.cross_league_reference;
  const useCross = primaryActive < 3 && cross && Array.isArray(cross.weekdays) && cross.weekdays.some(item => item.shrunk_residual_pct !== null);
  const rows = useCross ? cross.weekdays : primaryWeekdays;
  if (!rows.some(item => item.shrunk_residual_pct !== null)) return '';

  const maxAbs = Math.max(4, ...rows.map(item => Math.abs(Number(item.shrunk_residual_pct || 0))));
  const title = useCross ? t('rubWeekdayStripCrossTitle') : t('rubWeekdayStripTitle');
  const cells = rows.map(item => {
    const val = optionalFiniteNumber(item.shrunk_residual_pct);
    const pctHeight = val !== null ? Math.min(100, Math.max(8, Math.round((Math.abs(val) / maxAbs) * 100))) : 0;
    const cls = val === null ? 'empty' : val > 0.5 ? 'up' : val < -0.5 ? 'down' : 'flat';
    const isWeekend = Number(item.weekday) >= 4;
    return `
      <div class="rub-weekday-cell ${cls}${isWeekend ? ' weekend' : ''}">
        <span class="rub-weekday-name">${rubWeekdayShortLabel(item.weekday)}</span>
        <div class="rub-weekday-bar-track">
          ${val !== null ? `<div class="rub-weekday-bar" style="height:${pctHeight}%"></div>` : ''}
        </div>
        <strong class="rub-weekday-val">${val !== null ? formatChange(val) : '-'}</strong>
        <small>${formatAmount(item.days || 0)} ${t('rubWeekdayDaysShort')}</small>
      </div>
    `;
  }).join('');

  return `
    <div class="rub-weekday-strip-head">
      <span class="summary-label">${escapeHtml(title)}</span>
    </div>
    <div class="rub-weekday-strip-grid">${cells}</div>
  `;
}

function rubCalendarRecommendationCard(kind, data, calendar) {
  if (!data) {
    return `
      <article class="rub-analysis-card rub-calendar-card ${kind}">
        <span class="summary-label">${t(kind === 'sell' ? 'rubSellWindowTitle' : 'rubBuyWindowTitle')}</span>
        <strong>${t('rubCalendarNeedData')}</strong>
        <small>${t('rubCalendarNeedDataHint')}</small>
      </article>
    `;
  }
  const intervals = Array.isArray(data.hour_intervals) ? data.hour_intervals : [];
  const intervalText = intervals.length ? intervals.map(rubHourRangeLabel).join(', ') : t('rubCalendarNoIntervals');
  const avgPrice = optionalFiniteNumber(data.avg_price);
  const relTrend = optionalFiniteNumber(data.rel_to_trend_pct);
  const sourceText = data.hour_source === 'all_days' ? t('rubCalendarAllDaysHours') : t('rubCalendarWeekdayHours');
  const relPart = relTrend !== null ? ` · ${t('rubCalendarRelTrend')}: ${formatChange(relTrend)}` : '';
  const basisNote = data.basis === 'detrended' ? ` · ${t('rubCalendarDetrendedHint')}` : '';
  return `
    <article class="rub-analysis-card rub-calendar-card ${kind}">
      <span class="summary-label">${t(kind === 'sell' ? 'rubSellWindowTitle' : 'rubBuyWindowTitle')}</span>
      <strong>${rubWeekdayLabel(data.weekday)} · ${escapeHtml(intervalText)}</strong>
      <small>${t('rubCalendarAvg')}: ${avgPrice === null ? '-' : formatRub(avgPrice)}${relPart} · ${t('rubCalendarPoints')}: ${formatAmount(data.points || 0)}</small>
      <small>${sourceText} · ${rubCalendarConfidenceLabel(calendar?.confidence)}${basisNote}</small>
    </article>
  `;
}

function renderRubMarketPanel() {
  const panel = byId('rub-market-panel');
  const toggle = byId('fiat-rub-enabled');
  if (toggle) toggle.checked = accountFiatRubEnabled();
  if (!panel) return;
  const shouldShow = accountFiatRubEnabled() && state.accountActiveTab === 'rub';
  panel.classList.toggle('d-none', !shouldShow);
  if (!shouldShow) return;
  const status = byId('rub-market-status');
  if (status) {
    if (state.rubMarket.isLoading) {
      status.innerHTML = loadingMarkup(t('rubMarketLoading'), 'inline');
    } else {
      status.textContent = state.rubMarket.error || '';
    }
  }
  if (!state.rubMarket.context && !state.rubMarket.isLoading && !state.rubMarket.error) {
    loadRubMarket().catch(() => {});
    return;
  }
  const context = state.rubMarket.context || {};
  syncRubMarketControls(context);

  const leagueMeta = byId('rub-league-meta');
  if (leagueMeta) {
    const fl = context.funpay_league || {};
    const matchedName = fl.matched && Array.isArray(fl.matched_leagues) && fl.matched_leagues.length
      ? fl.matched_leagues.map(item => item.league).join(', ')
      : '';
    const freshness = formatRubFreshness(context.data_freshness_seconds);
    const leagueBadge = fl.matched
      ? `<span class="rub-meta-pill ok">${t('rubLeagueMatched')}: ${escapeHtml(matchedName)}</span>`
      : `<span class="rub-meta-pill warn">${t('rubLeagueUnmatched')}</span>`;
    const freshBadge = freshness ? `<span class="rub-meta-pill">${escapeHtml(freshness)}</span>` : '';
    leagueMeta.innerHTML = context.snapshot ? `${leagueBadge}${freshBadge}` : '';
  }

  const focus = context.focus || {};
  const focusPrice = rubMarketPrice(focus);
  const onlineRef = optionalFiniteNumber(focus.online_reference_price);
  const change24 = optionalFiniteNumber(focus.change_24h_pct);
  const change7d = optionalFiniteNumber(focus.change_7d_pct);
  const summary = byId('rub-market-summary');
  if (summary) {
    const snapshot = context.snapshot || {};
    const priceSub = onlineRef !== null && focusPrice
      ? `<small>${t('rubLowMarketSub')}: ${formatRub(focusPrice)}${focus.thin_market ? ` · ${t('rubThinMarket')}` : ''}</small>`
      : (focus.thin_market ? `<small>${t('rubThinMarket')}</small>` : '');
    summary.innerHTML = `
      <div>
        <span class="summary-label">${onlineRef !== null ? t('rubOnlineRefRate') : t('rubLowMarketRate')}</span>
        <strong>${onlineRef !== null ? formatRub(onlineRef) : (focusPrice ? formatRub(focusPrice) : '-')}</strong>
        ${priceSub}
      </div>
      <div>
        <span class="summary-label">${t('rubChange24h')} / ${t('rubChange7d')}</span>
        <strong class="${change24 > 0 ? 'change-up' : change24 < 0 ? 'change-down' : ''}">${change24 === null ? '-' : formatChange(change24)}</strong>
        <small>${t('rubChange7d')}: ${change7d === null ? '-' : formatChange(change7d)}</small>
      </div>
      <div>
        <span class="summary-label">${t('rubListedStock')}</span>
        <strong>${formatAmount(focus.listed_stock)}</strong>
        <small>${t('rubLowMarketStock')}: ${formatAmount(focus.low_market_stock)}</small>
      </div>
      <div>
        <span class="summary-label">${t('rubSellers')}</span>
        <strong>${formatAmount(focus.online_sellers || 0)} / ${formatAmount(focus.seller_count || 0)}</strong>
        <small>${t('rubOnlineOfTotal')}</small>
      </div>
      <div>
        <span class="summary-label">${t('marketSnapshot')}</span>
        <strong>${snapshot.created_at ? formatDateTime(snapshot.created_at) : '-'}</strong>
      </div>
    `;
  }
  const chart = byId('rub-market-chart');
  if (chart) {
    const history = rubHistorySeries();
    chart.innerHTML = history.length >= 2
      ? miniSignalChart(history.map(point => point.value), t('rubHourlyLowMarket'), focusPrice, focus.change_24h_pct, { series: history, changeLabel: t('rubChange24h') })
      : `<div class="account-market-chart empty">${t('rubHistoryNoData')}</div>`;
  }
  const dynamicsEl = byId('rub-market-dynamics');
  if (dynamicsEl) {
    dynamicsEl.innerHTML = focusPrice ? renderRubDynamicsMarkup(context) : '';
  }
  const weekdaysEl = byId('rub-market-weekdays');
  if (weekdaysEl) {
    const stripHtml = focusPrice ? renderRubWeekdayStripMarkup(context) : '';
    weekdaysEl.innerHTML = stripHtml;
    weekdaysEl.classList.toggle('d-none', !stripHtml);
  }
  const analytics = byId('rub-market-analytics');
  if (analytics) {
    analytics.innerHTML = focusPrice
      ? `
        <article class="rub-analysis-card">
          <span class="summary-label">${t('rubPriceBasis')}</span>
          <strong>${formatRub(focus.best)} - ${formatRub(focus.low_market_ceiling || focusPrice)}</strong>
          <small>${escapeHtml(rubLowMarketBasis(focus))}</small>
        </article>
        <article class="rub-analysis-card">
          <span class="summary-label">${t('rubFlow')}</span>
          <strong>${escapeHtml(rubFlowLabel(focus))}</strong>
          <small>${t('rubFlowProxyHint')}</small>
        </article>
        <article class="rub-analysis-card">
          <span class="summary-label">${t('rubMarketSignal')}</span>
          <strong>${escapeHtml(rubSignalText(focus))}</strong>
          <small>${t('rubMarketSignalHint')}</small>
        </article>
        <article class="rub-analysis-card">
          <span class="summary-label">${t('rubDepth')}</span>
          <strong>${formatAmount(focus.online_low_sellers ?? focus.low_market_sellers ?? focus.seller_count ?? 0)} / ${formatAmount(focus.online_sellers || 0)}</strong>
          <small>${t('rubDepthHint')}</small>
        </article>
      `
      : `<p class="text-secondary">${t('rubMarketNoData')}</p>`;
  }
  const calendarEl = byId('rub-market-calendar');
  if (calendarEl) {
    const calendar = context.calendar_recommendations || {};
    calendarEl.innerHTML = focusPrice
      ? `
        ${rubCalendarRecommendationCard('buy', calendar.buy, calendar)}
        ${rubCalendarRecommendationCard('sell', calendar.sell, calendar)}
      `
      : '';
  }
  const sourceLink = byId('rub-market-source-link');
  if (sourceLink) {
    sourceLink.href = context.source_url || 'https://funpay.com/chips/209/';
  }
  scheduleMiniCanvasHydrate();
}

function renderNotificationPanel() {
  fillNotificationControls();
  const status = byId('telegram-config-status');
  if (status) {
    status.textContent = state.account.telegramConfigured ? t('telegramConfigured') : t('telegramNotConfigured');
  }
  const list = byId('notifications-list');
  if (!list) return;
  if (!state.account.pins.length) {
    list.innerHTML = `<p class="text-secondary">${t('notificationsNeedPins')}</p>`;
    return;
  }
  list.innerHTML = state.account.notifications.length
    ? state.account.notifications.map(renderNotificationCard).join('')
    : `<p class="text-secondary">${t('noNotifications')}</p>`;
}

function renderCabinet() {
  const panel = byId('cabinet-panel');
  if (!panel) return;
  const authPanel = byId('auth-panel');
  const dashboard = byId('account-dashboard');
  authPanel?.classList.toggle('d-none', state.account.authenticated);
  dashboard?.classList.toggle('d-none', !state.account.authenticated);
  if (!state.account.authenticated) {
    setText('pinned-count', '0');
    setText('open-trades-count', '0');
    setText('closed-trades-count', '0');
    renderTradeReportSummary();
    renderAccountTabs();
    renderRubMarketPanel();
    return;
  }
  fillAccountTargetCurrencySelect();
  fillBenchmarkCurrencySelect();
  renderAccountTabs();
  renderRubMarketPanel();
  setText('account-user-label', state.account.user?.display_name || state.account.user?.username || '');
  const defaultSellerInput = byId('default-seller-account');
  if (defaultSellerInput && document.activeElement !== defaultSellerInput) {
    defaultSellerInput.value = accountDefaultSeller();
  }
  const openTrades = state.account.trades.filter(trade => trade.status !== 'closed');
  const closedTrades = state.account.trades.filter(trade => trade.status === 'closed');
  const basePins = state.account.pins.filter(isBaseMarketPin);
  const regularPins = state.account.pins.filter(pin => !isBaseMarketPin(pin));
  setText('pinned-count', state.account.pins.length);
  setText('open-trades-count', openTrades.length);
  setText('closed-trades-count', closedTrades.length);
  renderTradeReportSummary();
  const pinsList = byId('pins-list');
  if (pinsList) {
    pinsList.innerHTML = regularPins.length
      ? regularPins.map(renderPinCard).join('')
      : `<p class="text-secondary">${t('noPinnedPositions')}</p>`;
  }
  const basePinsList = byId('base-pins-list');
  if (basePinsList) {
    basePinsList.innerHTML = basePins.length
      ? basePins.map(renderPinCard).join('')
      : `<p class="text-secondary">${t('noTrackedBases')}</p>`;
  }
  const openTradesList = byId('open-trades-list');
  if (openTradesList) {
    openTradesList.innerHTML = openTrades.length
      ? openTrades.map(renderTradeCard).join('')
      : `<p class="text-secondary">${t('noOpenTrades')}</p>`;
  }
  const closedTradesList = byId('closed-trades-list');
  if (closedTradesList) {
    closedTradesList.innerHTML = closedTrades.length
      ? closedTrades.map(renderTradeCard).join('')
      : `<p class="text-secondary">${t('noClosedTrades')}</p>`;
  }
  queueAccountChartSeriesLoad();
  renderAdminPanel();
  renderNotificationPanel();
}

// Currency and filter options

function hasTarget(target) {
  return (state.categories.Currency || []).some(entry => entry.id === target);
}

function defaultTarget() {
  if (hasTarget('exalted')) return 'exalted';
  if (hasTarget('divine')) return 'divine';
  return (state.categories.Currency || [])[0]?.id || 'divine';
}

function currencyEntry(target) {
  return (state.categories.Currency || []).find(entry => entry.id === target);
}

function currencyLabel(target) {
  if (String(target || '').startsWith('basket:')) return t('marketBasketBenchmark');
  const entry = currencyEntry(target);
  if (!entry) return target || '-';
  return entryName(entry);
}

function currencyIcon(target) {
  return currencyEntry(target)?.image || '';
}

function currencyMarkup(target) {
  if (!target) return '-';
  const icon = currencyIcon(target);
  const label = currencyLabel(target);
  const code = state.lang === 'ru' ? '' : `<span class="currency-code">(${escapeHtml(target)})</span>`;
  return `${icon ? `<img src="${escapeHtml(icon)}" alt="">` : ''}<span>${escapeHtml(label)}</span>${code}`;
}

function selectedTarget() {
  return byId('target-currency')?.value || defaultTarget();
}

function accountTargetCurrency() {
  const fallback = defaultTarget();
  if (!hasTarget(state.account.targetCurrency)) {
    state.account.targetCurrency = fallback;
    localStorage.setItem('poe2-account-target', state.account.targetCurrency);
  }
  return state.account.targetCurrency || fallback;
}

function renderCurrencyElement(element, target) {
  if (!element) return;
  element.innerHTML = currencyMarkup(target);
}

function renderTargetCurrencyInfo(target = selectedTarget()) {
  renderCurrencyElement(byId('target-currency-preview'), target);
  renderCurrencyElement(byId('summary-target-currency'), target);
  const shortLabel = target ? `(${currencyLabel(target)})` : '';
  setText('best-target-label', shortLabel);
  setText('median-target-label', shortLabel);
}

function targetOptions(includeAuto = false) {
  const currencyEntries = state.categories.Currency || [];
  const ordered = preferredTargets
    .map(id => currencyEntries.find(entry => entry.id === id))
    .filter(Boolean)
    .map(entry => ({ id: entry.id, text: state.lang === 'ru' ? entryName(entry) : `${entryName(entry)} (${entry.id})` }));
  if (!includeAuto) return ordered;
  return [{ id: 'auto', text: t('autoTarget') }, ...ordered];
}

function currencyOptions() {
  const currencyEntries = state.categories.Currency || [];
  const seen = new Set();
  return [...preferredTargets, ...currencyEntries.map(entry => entry.id)]
    .map(id => currencyEntries.find(entry => entry.id === id))
    .filter(Boolean)
    .filter(entry => {
      if (seen.has(entry.id)) return false;
      seen.add(entry.id);
      return true;
    })
    .map(entry => ({ id: entry.id, text: state.lang === 'ru' ? entryName(entry) : `${entryName(entry)} (${entry.id})` }));
}

function benchmarkOptions() {
  return [
    { id: 'basket:liquid-core', text: t('marketBasketBenchmark') },
    ...targetOptions(false),
  ];
}

function availableTargetIds() {
  return targetOptions(false).map(entry => entry.id);
}

function statusOptions() {
  return [
    { id: 'any', text: t('statusAny') },
    { id: 'online', text: t('statusOnline') },
  ];
}

function autoRefreshOptions() {
  return [
    { id: '0', text: t('autoRefreshOff') },
    { id: '30000', text: t('autoRefresh30s') },
    { id: '60000', text: t('autoRefresh1m') },
    { id: '300000', text: t('autoRefresh5m') },
    { id: '1800000', text: t('autoRefresh30m') },
    { id: '3600000', text: t('autoRefresh1h') },
  ];
}

// Market table

function sortValue(row, key) {
  if (key === 'name') return row.name.toLowerCase();
  if (key === 'id') return row.id.toLowerCase();
  const value = row[key];
  return value === null || value === undefined || value === '' ? null : Number(value);
}

function compareRows(left, right) {
  const key = state.sort.key;
  const direction = state.sort.direction === 'asc' ? 1 : -1;
  const a = sortValue(left, key);
  const b = sortValue(right, key);
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === 'string' && typeof b === 'string') {
    return a.localeCompare(b, state.lang === 'ru' ? 'ru' : 'en') * direction;
  }
  return (a - b) * direction;
}

function renderSortIndicators() {
  document.querySelectorAll('[data-sort-key]').forEach(button => {
    const active = button.dataset.sortKey === state.sort.key;
    button.classList.toggle('active', active);
    const icon = button.querySelector('.sort-icon');
    if (icon) icon.textContent = active ? (state.sort.direction === 'asc' ? '↑' : '↓') : '↕';
  });
}

function fillSelect(select, entries, selectedId) {
  select.innerHTML = '';
  entries.forEach(entry => {
    const option = document.createElement('option');
    option.value = entry.id;
    option.textContent = entry.text;
    if (entry.id === selectedId) option.selected = true;
    select.appendChild(option);
  });
}

function fillStatusSelect() {
  const select = byId('live-status');
  if (!select) return;
  const selected = select.value || 'any';
  fillSelect(select, statusOptions(), selected);
}

function fillTargetCurrencySelect() {
  const select = byId('target-currency');
  if (!select) return;
  const selected = select.value || defaultTarget();
  fillSelect(select, targetOptions(false), selected);
}

function fillBaseMarketPriceCurrencySelect() {
  const select = byId('base-market-price-currency');
  if (!select) return;
  const stored = localStorage.getItem(BASE_MARKET_PRICE_CURRENCY_STORAGE_KEY);
  const selected = hasTarget(select.value)
    ? select.value
    : hasTarget(stored)
      ? stored
      : selectedTarget();
  fillSelect(select, currencyOptions(), selected);
  updateBaseMarketPriceCurrencyIcon();
}

function fillBenchmarkCurrencySelect() {
  const select = byId('benchmark-currency');
  if (!select) return;
  const fallback = 'basket:liquid-core';
  const selected = state.account.benchmarkCurrency && (state.account.benchmarkCurrency.startsWith('basket:') || hasTarget(state.account.benchmarkCurrency))
    ? state.account.benchmarkCurrency
    : fallback;
  state.account.benchmarkCurrency = selected;
  fillSelect(select, benchmarkOptions(), selected);
}

function fillAccountTargetCurrencySelect() {
  const select = byId('account-target-currency');
  if (!select) return;
  fillSelect(select, targetOptions(false), accountTargetCurrency());
}

function fillAutoRefreshSelect() {
  const select = byId('auto-refresh-interval');
  if (!select) return;
  fillSelect(select, autoRefreshOptions(), String(state.autoRefreshMs || 0));
}

function selectCategoryById(categoryId, itemIdToOpen = null) {
  const category = state.categoryMeta.find(item => item.id === categoryId) || { id: categoryId, label: categoryId };
  state.selectedCategory = category.id;
  state.selectedItemId = itemIdToOpen || null;
  state.activeTrades = [];
  state.activeTradesKey = '';
  state.historyTrends = [];
  state.historyTrendsKey = '';
  state.pendingHistoryTrendsData = null;
  state.isLoadingHistoryTrends = false;
  state.marketDiagnostics = null;
  state.marketDiagnosticsKey = '';
  state.marketDiagnosticsError = '';
  state.isLoadingMarketDiagnostics = false;
  state.detailSeriesCache = {};
  state.detailSeriesLoading = {};
  state.detailSeriesRetryAt = {};
  setText('category-title', categoryName(category));
  if (!itemIdToOpen) {
    closeItemDetail();
  }
  if (!categorySidebarPinned() || itemIdToOpen) {
    switchMainView('market');
  }
  renderCategories();
  renderMarket();
  renderAdvice((state.rates[state.selectedCategory] || {}).advice || []);
  renderAiPanel();
  const loadPromise = loadLatestCachedRates();
  if (itemIdToOpen) {
    openItemDetail(itemIdToOpen);
  }
  return loadPromise;
}

function renderCategories() {
  const list = byId('category-list');
  if (!list) return;
  const sidebarOpen = isCategorySidebarOpen();
  list.innerHTML = '';
  state.categoryMeta.forEach(category => {
    const button = document.createElement('button');
    button.type = 'button';
    button.tabIndex = sidebarOpen ? 0 : -1;
    button.className = `category-button ${category.id === state.selectedCategory ? 'active' : ''}`;
    button.innerHTML = `
      ${category.icon ? `<img src="${category.icon}" alt="">` : '<span class="category-placeholder"></span>'}
      <span>${categoryName(category)}</span>
      <small>${category.count}</small>
    `;
    button.addEventListener('click', () => {
      selectCategoryById(category.id);
    });
    list.appendChild(button);
  });
}

function renderMarket() {
  const body = byId('market-results');
  if (!body) return;
  renderTargetCurrencyInfo((state.rates[state.selectedCategory] || {}).target || selectedTarget());
  const search = (byId('market-search').value || '').toLowerCase();
  const entries = (state.categories[state.selectedCategory] || [])
    .filter(entry => !search || entry.text.toLowerCase().includes(search) || (entry.text_ru || '').toLowerCase().includes(search) || entry.id.toLowerCase().includes(search));
  const categoryRates = state.rates[state.selectedCategory] || {};
  const rateRows = new Map((categoryRates.rows || []).map(row => [row.id, row]));
  const visibleRows = entries.map(entry => {
    const priced = rateRows.get(entry.id) || entry;
    return {
      entry,
      priced,
      name: entryName(entry),
      id: entry.id,
      best: priced.best,
      median: priced.median,
      change: priced.change,
      offers: priced.offers || 0,
      volume: priced.volume || 0,
    };
  }).sort(compareRows);
  setText('items-total', entries.length);
  setText('priced-total', [...rateRows.values()].filter(row => row.best !== null && row.best !== undefined).length);
  setText('rate-source', categoryRates.source || '-');
  setText('last-snapshot', formatSnapshotStamp(categoryRates));
  renderSortIndicators();
  body.innerHTML = '';
  if (!entries.length) {
    body.innerHTML = `<tr><td colspan="7" class="text-secondary">${t('noItems')}</td></tr>`;
    return;
  }
  visibleRows.forEach(row => {
    const { entry, priced } = row;
    const changeClass = Number(priced.change) > 0 ? 'change-up' : Number(priced.change) < 0 ? 'change-down' : '';
    const tr = document.createElement('tr');
    tr.className = `market-row ${entry.id === state.selectedItemId ? 'active' : ''}`;
    tr.dataset.itemId = entry.id;
    tr.innerHTML = `
      <td class="name-cell">${entry.image ? `<img src="${entry.image}" alt="">` : ''}<span>${entryName(entry)}</span></td>
      <td class="muted-id">${entry.id}</td>
      <td>${formatPriceAmount(priced.best)}</td>
      <td>${formatPriceAmount(priced.median)}</td>
      <td class="${changeClass}">${formatChange(priced.change)}</td>
      <td>${formatAmount(priced.offers || 0)}</td>
      <td>${formatAmount(priced.volume || 0)}</td>
    `;
    tr.addEventListener('click', () => openItemDetail(entry.id));
    body.appendChild(tr);
  });
}

// Seller lots

function lotNativePrice(lot) {
  return nativePriceText(lot?.price_amount, lot?.price_currency);
}

function nativePriceText(amount, currency) {
  if (amount === null || amount === undefined || amount === '' || !currency) return '-';
  return `${formatPriceAmount(amount)} ${currencyLabel(currency)}`;
}

function lotTargetPrice(value, target = selectedTarget()) {
  return value === null || value === undefined ? '-' : `${formatPriceAmount(value)} ${currencyLabel(target)}`;
}

function verdictLabel(kind) {
  if (kind === 'cheap') return t('verdictCheap');
  if (kind === 'fair') return t('verdictFair');
  if (kind === 'expensive') return t('verdictExpensive');
  return t('verdictUnknown');
}

function confidenceLabel(value) {
  if (value === 'high') return t('confidenceHigh');
  if (value === 'medium') return t('confidenceMedium');
  if (value === 'low') return t('confidenceLow');
  return t('confidenceInsufficient');
}

function comparisonLabel(mode) {
  if (mode === 'poe-ninja-aggregate') return t('comparisonPoeNinja');
  if (mode === 'base-only') return t('comparisonBaseOnly');
  if (mode === 'type-level-stat-ids') return t('comparisonExactStats');
  if (mode === 'type-level-stat-ids-minus-one') return t('comparisonStatsMinusOne');
  if (mode === 'type-level-loose-stats') return t('comparisonLooseStats');
  return t('comparisonTypeOnly');
}

function sellerLotProfileKey(lot) {
  return lot?.id || [lot?.seller, lot?.base_type, lot?.item_level, lot?.price_amount, lot?.price_currency].filter(Boolean).join(':');
}

function sellerLotProfile(lot) {
  const key = sellerLotProfileKey(lot);
  const profile = key ? state.sellerLotProfiles[key] : null;
  const ranges = profile?.ranges && typeof profile.ranges === 'object' ? profile.ranges : {};
  return {
    important: Array.isArray(profile?.important) ? profile.important : [],
    ignored: Array.isArray(profile?.ignored) ? profile.ignored : [],
    tier: Array.isArray(profile?.tier) ? profile.tier : [],
    ranges,
    baseOnly: Boolean(profile?.baseOnly),
    baseMode: ['required', 'ignored'].includes(profile?.baseMode) ? profile.baseMode : 'default',
  };
}

function persistSellerLotProfiles() {
  localStorage.setItem('poe2-seller-lot-profiles', JSON.stringify(state.sellerLotProfiles));
}

function sellerLotProfileParams(lot) {
  const profile = sellerLotProfile(lot);
  const params = {
    important_stats: profile.important.join(','),
    ignored_stats: profile.ignored.join(','),
    base_mode: profile.baseMode,
  };
  if (profile.baseOnly) {
    params.base_only = 'true';
  }
  if (profile.tier.length) {
    params.tier_stats = profile.tier.join(',');
  }
  const numericRanges = {};
  Object.entries(profile.ranges || {}).forEach(([statId, range]) => {
    const min = String(range?.min ?? '').trim();
    const max = String(range?.max ?? '').trim();
    const payload = {};
    if (min !== '' && Number.isFinite(Number(min))) payload.min = Number(min);
    if (max !== '' && Number.isFinite(Number(max))) payload.max = Number(max);
    if (Object.keys(payload).length) numericRanges[statId] = payload;
  });
  if (Object.keys(numericRanges).length) {
    params.stat_ranges = JSON.stringify(numericRanges);
  }
  return params;
}

function focusedSellerLot() {
  const lots = filteredSellerLots();
  return lots.find(item => item.id === state.focusedSellerLotId) || lots[0] || null;
}

function sellerLotFilterText() {
  return (byId('lot-query')?.value || '').trim().toLowerCase();
}

function sellerLotDisplayLimit() {
  const value = Number(byId('lot-limit')?.value || 200);
  return Number.isFinite(value) && value > 0 ? Math.min(value, 200) : 200;
}

function sellerLotMatchesFilter(lot, filterText) {
  if (!filterText) return true;
  const text = [
    lot.display_name,
    lot.name,
    lot.type_line,
    lot.base_type,
    lot.rarity,
    lot.stash,
    ...(lot.explicit_mods || []),
  ].filter(Boolean).join(' ').toLowerCase();
  return text.includes(filterText);
}

function filteredSellerLots() {
  const lots = state.sellerLots?.lots || [];
  const filterText = sellerLotFilterText();
  return filterText ? lots.filter(lot => sellerLotMatchesFilter(lot, filterText)) : lots;
}

const TABLIST_SELECTOR = '.navbar-main-tabs,.lot-subtabs,.account-tabs,.advice-tabs,.detail-chart-tabs';
const TAB_SELECTOR = '.main-view-tab,.lot-subtab,.account-tab,.advice-tab,.detail-chart-tab';

function isTabAvailable(tab) {
  return !tab.disabled && !tab.hidden && !tab.classList.contains('d-none') && !tab.classList.contains('is-hidden');
}

function tabPanels(tab) {
  if (tab.dataset.mainTab) return [...document.querySelectorAll(`[data-main-view="${tab.dataset.mainTab}"]`)];
  if (tab.dataset.lotTab) return [...document.querySelectorAll(`[data-lot-panel="${tab.dataset.lotTab}"]`)];
  if (tab.dataset.accountTab) return [...document.querySelectorAll(`[data-account-tab-panel="${tab.dataset.accountTab}"]`)];
  if (tab.dataset.adviceTab) return [byId(`advice-list-${tab.dataset.adviceTab}`)].filter(Boolean);
  if (tab.dataset.detailChart) return [byId('detail-chart')].filter(Boolean);
  return [];
}

function syncTabsA11y() {
  document.querySelectorAll(TABLIST_SELECTOR).forEach((list, listIndex) => {
    list.setAttribute('role', 'tablist');
    const label = list.matches('.navbar-main-tabs') ? 'navSections'
      : list.matches('.lot-subtabs') ? 'sellerLotsTitle'
      : list.matches('.account-tabs') ? 'cabinetTitle'
      : list.matches('.advice-tabs') ? 'detailedSignals' : 'chartMetricGroup';
    list.setAttribute('aria-label', t(label));
    const tabs = [...list.querySelectorAll(TAB_SELECTOR)];
    const current = tabs.find(tab => tab === document.activeElement && isTabAvailable(tab))
      || tabs.find(tab => tab.classList.contains('active') && isTabAvailable(tab)) || tabs.find(isTabAvailable);
    tabs.forEach((tab, tabIndex) => {
      if (!tab.id) tab.id = `ui-tab-${listIndex}-${tabIndex}`;
      tab.setAttribute('role', 'tab');
      tab.removeAttribute('aria-pressed');
      tab.setAttribute('aria-selected', String(tab.classList.contains('active')));
      tab.tabIndex = tab === current ? 0 : -1;
      const panels = tabPanels(tab);
      panels.forEach((panel, panelIndex) => {
        if (!panel.id) panel.id = `${tab.id}-panel-${panelIndex}`;
        panel.setAttribute('role', 'tabpanel');
        // У метрик графика общий контейнер, его подписывает выбранная вкладка.
        if (!tab.dataset.detailChart || tab.classList.contains('active')) panel.setAttribute('aria-labelledby', tab.id);
        panel.tabIndex = 0;
      });
      if (panels.length) tab.setAttribute('aria-controls', panels.map(panel => panel.id).join(' '));
    });
  });
  document.querySelectorAll('.language-switch .lang-btn').forEach(button => {
    button.setAttribute('aria-pressed', String(button.classList.contains('active')));
  });
}

function handleTablistKeydown(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  const tab = event.target.closest?.(TAB_SELECTOR);
  const list = tab?.closest(TABLIST_SELECTOR);
  if (!list) return;
  const tabs = [...list.querySelectorAll(TAB_SELECTOR)].filter(isTabAvailable);
  const index = tabs.indexOf(tab);
  if (index < 0) return;
  const last = tabs.length - 1;
  let next = index;
  if (event.key === 'Home') next = 0;
  else if (event.key === 'End') next = last;
  else if (event.key === 'ArrowRight') next = index === last ? 0 : index + 1;
  else next = index === 0 ? last : index - 1;
  event.preventDefault();
  tabs.forEach((item, position) => { item.tabIndex = position === next ? 0 : -1; });
  tabs[next].focus();
  // Стрелки перемещают фокус; Enter/Space активируют вкладку без лишних запросов.
  tabs[next].scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

function markCurrentNavLink() {
  document.querySelectorAll('.navbar-actions a[href]').forEach(link => {
    const url = new URL(link.href, window.location.href);
    if (url.pathname === window.location.pathname && url.search === window.location.search) {
      link.setAttribute('aria-current', 'page');
    }
  });
}

function initTabsA11y() {
  syncTabsA11y();
  markCurrentNavLink();
  document.addEventListener('keydown', handleTablistKeydown);
  document.addEventListener('focusout', event => {
    if (event.target.closest?.(TABLIST_SELECTOR)) requestAnimationFrame(syncTabsA11y);
  });
  let pending = false;
  new MutationObserver(() => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      syncTabsA11y();
    });
  }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initTabsA11y);
} else {
  initTabsA11y();
}

function renderLotSubtabs() {
  const activeTab = state.lotSubtab === 'bases' ? 'bases' : 'seller';
  document.querySelectorAll('[data-lot-tab]').forEach(button => {
    const active = button.dataset.lotTab === activeTab;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  document.querySelectorAll('[data-lot-panel]').forEach(panel => {
    panel.classList.toggle('d-none', panel.dataset.lotPanel !== activeTab);
  });
}

function switchLotSubtab(tab) {
  state.lotSubtab = tab === 'bases' ? 'bases' : 'seller';
  localStorage.setItem('poe2-lot-subtab', state.lotSubtab);
  renderLotSubtabs();
  if (state.lotSubtab === 'bases') {
    renderBaseMarket();
    if (!state.baseMarket && !state.isLoadingBaseMarket) {
      refreshBaseMarket(false);
    }
  } else {
    renderSellerLots();
  }
}

function normalizeBaseMarketLimit(value, fallback = BASE_MARKET_DEFAULT_LIMIT) {
  const normalized = String(value ?? '').trim();
  return BASE_MARKET_LIMIT_VALUES.has(normalized) ? normalized : fallback;
}

function normalizeBaseMarketMinIlvl(value) {
  const raw = String(value ?? '').trim();
  if (!raw) return '';
  const number = Number(raw);
  if (!Number.isFinite(number) || number <= 0) return '';
  return String(Math.max(1, Math.min(100, Math.round(number))));
}

function normalizeBaseMarketPriceTrigger(value) {
  const trigger = String(value ?? '').trim().toLowerCase();
  return trigger === 'above' || trigger === 'below' ? trigger : '';
}

function normalizeBaseMarketPriceValue(value) {
  const raw = String(value ?? '').trim().replace(',', '.');
  if (!raw) return '';
  const number = Number(raw);
  if (!Number.isFinite(number) || number <= 0) return '';
  return String(number);
}

function normalizeBaseMarketPriceCurrency(value) {
  const currency = String(value ?? '').trim();
  return hasTarget(currency) ? currency : selectedTarget();
}

function baseMarketPriceTriggerLabel(trigger) {
  if (trigger === 'above') return t('baseMarketPriceAbove');
  if (trigger === 'below') return t('baseMarketPriceBelow');
  return t('baseMarketPriceAny');
}

function updateBaseMarketPriceTriggerTitle() {
  const select = byId('base-market-price-trigger');
  if (!select) return;
  const trigger = normalizeBaseMarketPriceTrigger(select.value);
  const label = baseMarketPriceTriggerLabel(trigger);
  select.title = label;
  select.setAttribute('aria-label', `${t('baseMarketPriceTrigger')}: ${label}`);
}

function updateBaseMarketPriceCurrencyIcon() {
  const select = byId('base-market-price-currency');
  if (!select) return;
  const currency = normalizeBaseMarketPriceCurrency(select.value);
  const label = currencyLabel(currency);
  const icon = currencyIcon(currency);
  const image = byId('base-market-price-currency-icon');
  const fallback = byId('base-market-price-currency-fallback');
  select.title = label;
  select.setAttribute('aria-label', `${t('baseMarketPriceCurrency')}: ${label}`);
  if (image) {
    image.src = icon || '';
    image.alt = label;
    image.style.display = icon ? '' : 'none';
  }
  if (fallback) {
    fallback.textContent = icon ? '' : String(currency || '?').slice(0, 3).toUpperCase();
    fallback.style.display = icon ? 'none' : '';
  }
}

function restoreBaseMarketFilters() {
  const limit = byId('base-market-limit');
  if (limit) limit.value = normalizeBaseMarketLimit(localStorage.getItem(BASE_MARKET_LIMIT_STORAGE_KEY));
  const minIlvl = byId('base-market-min-ilvl');
  if (minIlvl) minIlvl.value = normalizeBaseMarketMinIlvl(localStorage.getItem(BASE_MARKET_MIN_ILVL_STORAGE_KEY));
  const priceTrigger = byId('base-market-price-trigger');
  if (priceTrigger) priceTrigger.value = normalizeBaseMarketPriceTrigger(localStorage.getItem(BASE_MARKET_PRICE_TRIGGER_STORAGE_KEY));
  const priceValue = byId('base-market-price-value');
  if (priceValue) priceValue.value = normalizeBaseMarketPriceValue(localStorage.getItem(BASE_MARKET_PRICE_VALUE_STORAGE_KEY));
  const priceCurrency = byId('base-market-price-currency');
  if (priceCurrency) priceCurrency.value = normalizeBaseMarketPriceCurrency(localStorage.getItem(BASE_MARKET_PRICE_CURRENCY_STORAGE_KEY));
  const hideWeakActivity = byId('base-market-hide-weak-activity');
  if (hideWeakActivity) hideWeakActivity.checked = localStorage.getItem(BASE_MARKET_HIDE_WEAK_ACTIVITY_STORAGE_KEY) === 'true';
  updateBaseMarketPriceTriggerTitle();
  updateBaseMarketPriceCurrencyIcon();
}

function persistBaseMarketLimit() {
  const limit = normalizeBaseMarketLimit(byId('base-market-limit')?.value);
  localStorage.setItem(BASE_MARKET_LIMIT_STORAGE_KEY, limit);
  const select = byId('base-market-limit');
  if (select) select.value = limit;
}

function persistBaseMarketMinIlvl(commit = false) {
  const input = byId('base-market-min-ilvl');
  const value = normalizeBaseMarketMinIlvl(input?.value);
  if (value) {
    localStorage.setItem(BASE_MARKET_MIN_ILVL_STORAGE_KEY, value);
  } else {
    localStorage.removeItem(BASE_MARKET_MIN_ILVL_STORAGE_KEY);
  }
  if (commit && input) input.value = value;
}

function persistBaseMarketPriceTrigger() {
  const select = byId('base-market-price-trigger');
  const trigger = normalizeBaseMarketPriceTrigger(select?.value);
  if (trigger) {
    localStorage.setItem(BASE_MARKET_PRICE_TRIGGER_STORAGE_KEY, trigger);
  } else {
    localStorage.removeItem(BASE_MARKET_PRICE_TRIGGER_STORAGE_KEY);
  }
  if (select) select.value = trigger;
  updateBaseMarketPriceTriggerTitle();
}

function persistBaseMarketPriceValue(commit = false) {
  const input = byId('base-market-price-value');
  const value = normalizeBaseMarketPriceValue(input?.value);
  if (value) {
    localStorage.setItem(BASE_MARKET_PRICE_VALUE_STORAGE_KEY, value);
  } else {
    localStorage.removeItem(BASE_MARKET_PRICE_VALUE_STORAGE_KEY);
  }
  if (commit && input) input.value = value;
}

function persistBaseMarketPriceCurrency() {
  const select = byId('base-market-price-currency');
  const currency = normalizeBaseMarketPriceCurrency(select?.value);
  localStorage.setItem(BASE_MARKET_PRICE_CURRENCY_STORAGE_KEY, currency);
  if (select) select.value = currency;
  updateBaseMarketPriceCurrencyIcon();
}

function persistBaseMarketHideWeakActivity() {
  const checked = Boolean(byId('base-market-hide-weak-activity')?.checked);
  localStorage.setItem(BASE_MARKET_HIDE_WEAK_ACTIVITY_STORAGE_KEY, checked ? 'true' : 'false');
}

function baseMarketRequestParams(forceRefresh = false) {
  const minIlvl = Number(byId('base-market-min-ilvl')?.value || 0);
  const priceTrigger = normalizeBaseMarketPriceTrigger(byId('base-market-price-trigger')?.value);
  const priceValue = normalizeBaseMarketPriceValue(byId('base-market-price-value')?.value);
  const params = {
    league: byId('live-league')?.value || '',
    target: selectedTarget(),
    status: 'securable',
    q: (byId('base-market-query')?.value || '').trim(),
    limit: normalizeBaseMarketLimit(byId('base-market-limit')?.value),
    sample_limit: '100',
  };
  if (Number.isFinite(minIlvl) && minIlvl > 0) params.min_ilvl = String(Math.round(minIlvl));
  if (priceTrigger && priceValue) {
    params.price_trigger = priceTrigger;
    params.price_value = priceValue;
    params.price_currency = normalizeBaseMarketPriceCurrency(byId('base-market-price-currency')?.value);
  }
  if (byId('base-market-hide-weak-activity')?.checked) params.hide_weak_activity = 'true';
  if (forceRefresh) params.refresh = 'true';
  return params;
}

function baseMarketLowPrice(row) {
  const value = Number(row?.low ?? row?.best ?? row?.median);
  return Number.isFinite(value) && value > 0 ? value : null;
}

function baseMarketMedianPrice(row) {
  const value = Number(row?.optimal ?? row?.market_median ?? row?.p25 ?? row?.median);
  return Number.isFinite(value) && value > 0 ? value : null;
}

function baseMarketConfidenceRank(row) {
  const value = String(row?.confidence || '').toLowerCase();
  if (value === 'high') return 3;
  if (value === 'medium') return 2;
  if (value === 'low') return 1;
  return 0;
}

function baseMarketSortValue(row, key) {
  if (key === 'name') return baseMarketRowName(row).toLowerCase();
  if (key === 'group') return baseMarketGroupLabel(row).toLowerCase();
  if (key === 'low') return baseMarketLowPrice(row);
  if (key === 'optimal') return baseMarketMedianPrice(row);
  if (key === 'lots') {
    const total = baseMarketExactTotal(row);
    if (total) return total;
    const count = Number(row?.count ?? row?.clean_count ?? row?.offers ?? row?.volume);
    return Number.isFinite(count) && count > 0 ? count : null;
  }
  if (key === 'checked') {
    const count = Number(row?.clean_count ?? row?.count ?? 0);
    const fetched = Number(row?.fetched_count ?? row?.raw_count ?? 0);
    const value = Math.max(count, fetched);
    return Number.isFinite(value) && value > 0 ? value : null;
  }
  if (key === 'confidence') return baseMarketConfidenceRank(row);
  return baseMarketLowPrice(row);
}

function compareBaseMarketRows(left, right) {
  const key = state.baseMarketSort.key || 'low';
  const direction = state.baseMarketSort.direction === 'desc' ? -1 : 1;
  const a = baseMarketSortValue(left, key);
  const b = baseMarketSortValue(right, key);
  if (a === null && b === null) return baseMarketRowName(left).localeCompare(baseMarketRowName(right), state.lang === 'ru' ? 'ru' : 'en');
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === 'string' && typeof b === 'string') {
    const byText = a.localeCompare(b, state.lang === 'ru' ? 'ru' : 'en') * direction;
    return byText || (baseMarketLowPrice(left) ?? Infinity) - (baseMarketLowPrice(right) ?? Infinity);
  }
  const byValue = (a - b) * direction;
  return byValue || baseMarketRowName(left).localeCompare(baseMarketRowName(right), state.lang === 'ru' ? 'ru' : 'en');
}

function sortedBaseMarketRows(rows) {
  return [...(rows || [])].sort(compareBaseMarketRows);
}

function baseMarketDefaultSortDirection(key) {
  if (key === 'name' || key === 'group' || key === 'low' || key === 'optimal') return 'asc';
  return 'desc';
}

function setBaseMarketSort(key) {
  if (!key) return;
  if (state.baseMarketSort.key === key) {
    state.baseMarketSort.direction = state.baseMarketSort.direction === 'asc' ? 'desc' : 'asc';
  } else {
    state.baseMarketSort.key = key;
    state.baseMarketSort.direction = baseMarketDefaultSortDirection(key);
  }
  localStorage.setItem('poe2-base-market-sort-key', state.baseMarketSort.key);
  localStorage.setItem('poe2-base-market-sort-direction', state.baseMarketSort.direction);
  renderBaseMarket();
}

function baseMarketSortButton(key, label) {
  const active = state.baseMarketSort.key === key;
  const icon = active ? (state.baseMarketSort.direction === 'asc' ? '↑' : '↓') : '↕';
  return `
    <button class="base-market-sort-button ${active ? 'active' : ''}" type="button" data-base-market-sort-key="${escapeHtml(key)}">
      <span>${escapeHtml(label)}</span>
      <span class="sort-icon" aria-hidden="true">${icon}</span>
    </button>
  `;
}

function renderBaseMarketSortHeader() {
  return `
    <div class="base-market-sort-row" role="row">
      ${baseMarketSortButton('name', t('baseMarketSortBase'))}
      ${baseMarketSortButton('low', t('baseMarketLowPrice'))}
      ${baseMarketSortButton('optimal', t('baseMarketMedianPrice'))}
      ${baseMarketSortButton('lots', t('baseMarketSortLots'))}
      ${baseMarketSortButton('confidence', t('confidence'))}
    </div>
  `;
}

function baseMarketWarning() {
  const errors = state.baseMarket?.errors || [];
  if (errors.some(error => String(error?.error || '').toLowerCase().includes('rate limited'))) {
    return t('baseMarketRateLimited');
  }
  return errors.length ? t('baseMarketPartialError') : '';
}

function baseMarketRefreshJob() {
  return state.baseMarket?.refresh_job || null;
}

function baseMarketJobIsActive(job = baseMarketRefreshJob()) {
  return ['queued', 'running', 'rate_limited'].includes(String(job?.status || ''));
}

function baseMarketJobText(job = baseMarketRefreshJob()) {
  const status = String(job?.status || '');
  if (!status) return '';
  const fetched = Number(job?.fetched_count || 0);
  const clean = Number(job?.clean_count || 0);
  const processed = Number(job?.processed_count || 0);
  const baseTotal = Number(job?.base_total || 0);
  const catalogTotal = Number(job?.catalog_total || 0);
  const priority = Number(job?.priority_recheck_count || 0);
  const baseProgress = baseTotal > 0 ? `${t('baseMarketBatchProgress')}: ${formatAmount(processed)} / ${formatAmount(baseTotal)} ${t('baseMarketBasesProgress')}` : '';
  const catalogProgress = catalogTotal > 0 ? `${t('baseMarketCatalogProgress')}: ${formatAmount(catalogTotal)}` : '';
  const priorityProgress = priority > 0 ? `${t('baseMarketPriorityRecheck')}: ${formatAmount(priority)}` : '';
  const lotProgress = fetched > 0
    ? `${t('baseMarketLotsChecked')}: ${formatAmount(clean)} / ${formatAmount(fetched)}`
    : '';
  const progress = [baseProgress, catalogProgress, priorityProgress, lotProgress].filter(Boolean).join(' · ');
  if (status === 'queued') return t('baseMarketRefreshQueued');
  if (status === 'running') return [t('baseMarketRefreshRunning'), progress].filter(Boolean).join(': ');
  if (status === 'rate_limited') {
    const retryAt = Number(job?.retry_at || 0);
    const seconds = retryAt ? Math.max(0, retryAt - Date.now() / 1000) : Number(job?.retry_after || 0);
    const retryText = Number.isFinite(seconds) && seconds > 0 ? `${t('baseMarketRetryIn')} ${formatAgeSeconds(seconds)}` : '';
    return [t('baseMarketRefreshRateLimited'), retryText].filter(Boolean).join(' · ');
  }
  if (status === 'done') return [t('baseMarketRefreshDone'), progress].filter(Boolean).join(': ');
  if (status === 'failed') return t('baseMarketRefreshFailed');
  return '';
}

function scheduleBaseMarketPoll() {
  if (state.baseMarketPollTimer) {
    window.clearTimeout(state.baseMarketPollTimer);
    state.baseMarketPollTimer = null;
  }
  const job = baseMarketRefreshJob();
  if (!baseMarketJobIsActive(job)) return;
  const retryAt = Number(job?.retry_at || 0);
  const retryDelay = retryAt ? Math.max(5000, Math.min(60000, (retryAt * 1000) - Date.now())) : 0;
  const delay = retryDelay || 5000;
  const shouldRetryRefresh = String(job?.status || '') === 'rate_limited' && (!retryAt || Date.now() >= retryAt * 1000);
  state.baseMarketPollTimer = window.setTimeout(() => refreshBaseMarket(shouldRetryRefresh), delay);
}

function baseMarketRowName(row) {
  return state.lang === 'ru' ? (row?.text_ru || row?.text || row?.query_type || '-') : (row?.text || row?.text_ru || row?.query_type || '-');
}

function baseMarketGroupLabel(row) {
  return state.lang === 'ru'
    ? (row?.base_class_label_ru || row?.category_label_ru || t('baseMarketUnknownGroup'))
    : (row?.base_class_label || row?.category_label || row?.category_label_ru || t('baseMarketUnknownGroup'));
}

function baseMarketIconMarkup(row, extraClass = '') {
  const image = row?.image || row?.icon_url || '';
  const key = String(row?.icon_key || 'base').replace(/[^a-z0-9_-]/gi, '').toLowerCase() || 'base';
  if (image) {
    return `<span class="base-market-icon ${extraClass}"><img src="${escapeHtml(image)}" alt="" loading="lazy" decoding="async" data-icon-key="${escapeHtml(key)}"></span>`;
  }
  return `<span class="base-market-icon base-market-icon-fallback base-market-icon-${escapeHtml(key)} ${extraClass}" aria-hidden="true"></span>`;
}

document.addEventListener('error', event => {
  const image = event.target;
  if (!image?.matches?.('.base-market-icon img')) return;
  const wrapper = image.closest('.base-market-icon');
  const key = String(image.dataset.iconKey || 'base').replace(/[^a-z0-9_-]/gi, '').toLowerCase() || 'base';
  wrapper?.classList.add('base-market-icon-fallback', `base-market-icon-${key}`);
  image.remove();
}, true);

function baseMarketPriceText(value, target) {
  return value ? lotTargetPrice(value, target) : t('baseMarketNoPrice');
}

function priceStackMarkup(primary, secondary = '') {
  return `
    <span class="base-market-price-stack">
      <strong>${escapeHtml(primary || t('baseMarketNoPrice'))}</strong>
      ${secondary ? `<small>${escapeHtml(secondary)}</small>` : ''}
    </span>
  `;
}

function baseMarketLowPriceMarkup(row, target) {
  const native = row?.best_native || null;
  const low = baseMarketLowPrice(row);
  if (native?.amount && native?.currency) {
    const converted = native.price_target ? `${t('baseMarketConvertedToTarget')}: ${lotTargetPrice(native.price_target, target)}` : '';
    return priceStackMarkup(nativePriceText(native.amount, native.currency), converted);
  }
  return priceStackMarkup(baseMarketPriceText(low, target));
}

function baseMarketTargetPriceMarkup(value, target) {
  return priceStackMarkup(baseMarketPriceText(value, target));
}

function baseMarketOptimalPriceMarkup(row, target) {
  const native = row?.optimal_native || null;
  const optimal = baseMarketMedianPrice(row);
  if (native?.amount && native?.currency) {
    const converted = native.price_target ? `${t('baseMarketConvertedToTarget')}: ${lotTargetPrice(native.price_target, target)}` : '';
    return priceStackMarkup(nativePriceText(native.amount, native.currency), converted);
  }
  return baseMarketTargetPriceMarkup(optimal, target);
}

function baseMarketRangeText(row, target) {
  const low = Number(row?.p25);
  const high = Number(row?.p75);
  if (Number.isFinite(low) && low > 0 && Number.isFinite(high) && high > 0) {
    return `${lotTargetPrice(low, target)} - ${lotTargetPrice(high, target)}`;
  }
  if (Number.isFinite(low) && low > 0) return lotTargetPrice(low, target);
  if (Number.isFinite(high) && high > 0) return lotTargetPrice(high, target);
  return t('baseMarketNoPrice');
}

function renderBaseMarketCurrencyGroups(row) {
  const target = state.baseMarket?.target || selectedTarget();
  const groups = row?.price_currency_groups || [];
  if (!groups.length) return '';
  return `
    <div class="base-market-currency-breakdown">
      <strong>${t('baseMarketCurrencyBreakdown')}</strong>
      <div>
        ${groups.map(group => {
          const converted = group.low_target ? `${t('baseMarketConvertedToTarget')}: ${lotTargetPrice(group.low_target, target)}` : '';
          return `
            <span>
              <strong>${escapeHtml(nativePriceText(group.low_amount, group.currency))}</strong>
              <small>${escapeHtml([`${t('marketLots')}: ${formatAmount(group.count || 0)}`, converted].filter(Boolean).join(' · '))}</small>
            </span>
          `;
        }).join('')}
      </div>
    </div>
  `;
}

function baseMarketIsExact(row) {
  return row?.total_scope === 'exact';
}

function baseMarketExactTotal(row) {
  const value = Number(row?.total);
  return baseMarketIsExact(row) && Number.isFinite(value) && value > 0 ? value : null;
}

function baseMarketAnalyzedText(row) {
  const clean = Number(row?.count || row?.clean_count || row?.offers || 0);
  const fetched = Number(row?.raw_count || row?.fetched_count || 0);
  const stale = Number(row?.stale_count || 0);
  const text = fetched > 0 ? `${formatAmount(clean)} / ${formatAmount(fetched)}` : formatAmount(clean);
  return stale > 0 ? `${text} · ${t('staleListingsIgnored')}: ${formatAmount(stale)}` : text;
}

function baseMarketRecentListings(row) {
  const value = Number(row?.recent_listing_count || 0);
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function baseMarketDemandText(row) {
  const recent = baseMarketRecentListings(row);
  if (row?.high_demand) {
    return `${t('baseMarketHighDemand')} · ${t('baseMarketRecentListings')}: ${formatAmount(recent)}`;
  }
  if (row?.recent_high_demand) {
    const triggerCount = Number(row?.recent_high_demand_count || 0);
    const countText = triggerCount > 0 ? ` · ${t('baseMarketRecentListings')}: ${formatAmount(triggerCount)}` : '';
    const age = Number(row?.recent_high_demand_age_seconds);
    const ageText = Number.isFinite(age) ? ` · ${t('baseMarketLastDemandSpike')}: ${formatAgeSeconds(age)}` : '';
    return `${t('baseMarketRecentDemand')}${countText}${ageText}`;
  }
  if (!recent) return t('baseMarketDemandNormal');
  return `${t('baseMarketDemandNormal')} · ${t('baseMarketRecentListings')}: ${formatAmount(recent)}`;
}

function baseMarketDemandBadge(row) {
  if (row?.high_demand) {
    return `<span class="advice-badge demand">${escapeHtml(t('baseMarketHighDemand'))}</span>`;
  }
  if (row?.recent_high_demand) {
    return `<span class="advice-badge demand">${escapeHtml(t('baseMarketRecentDemand'))}</span>`;
  }
  return '';
}

function baseMarketWeakActivityText(row) {
  if (row?.recent_high_demand) return '';
  if (!row?.weak_activity) return '';
  const fresh = Number(row?.clean_count ?? row?.count ?? 0);
  const threshold = Number(row?.weak_activity_fresh_threshold || 5);
  const observed = Number(row?.weak_activity_observed_count ?? row?.raw_count ?? row?.fetched_count ?? 0);
  const parts = [t('baseMarketWeakActivity')];
  if (Number.isFinite(fresh) && Number.isFinite(threshold) && threshold > 0) {
    parts.push(`${t('baseMarketFreshUnder14d')}: ${formatAmount(fresh)} / ${formatAmount(threshold)}`);
  }
  if (Number.isFinite(observed) && observed > 0) {
    parts.push(`${t('baseMarketObservedLots')}: ${formatAmount(observed)}`);
  }
  return parts.join(' · ');
}

function baseMarketWeakActivityBadge(row) {
  if (row?.recent_high_demand) return '';
  if (!row?.weak_activity) return '';
  return `<span class="advice-badge weak-activity">${escapeHtml(t('baseMarketWeakActivity'))}</span>`;
}

function baseMarketLotsLabel(row) {
  if (baseMarketExactTotal(row)) return t('baseMarketTotalFound');
  if (row?.total_scope === 'stored_snapshot' || state.baseMarket?.stored) return t('baseMarketStoredLots');
  return t('baseMarketAnalyzedLots');
}

function baseMarketLotsValue(row) {
  const total = baseMarketExactTotal(row);
  return total ? formatAmount(total) : baseMarketAnalyzedText(row);
}

function baseMarketErrorLabel(errorText) {
  const text = String(errorText || '').toLowerCase();
  if (!text) return '';
  if (text.includes('rate limited')) return t('baseMarketPricesPending');
  return t('baseMarketPartialError');
}

function baseMarketRowState(row) {
  const stateText = baseMarketLowPrice(row) ? t('baseMarketHasPriceData') : (baseMarketErrorLabel(row?.error) || t('baseMarketPricesPending'));
  const demandText = (row?.high_demand || row?.recent_high_demand) ? baseMarketDemandText(row) : '';
  const weakActivityText = baseMarketWeakActivityText(row);
  return [weakActivityText, demandText, stateText].filter(Boolean).join(' · ');
}

function historySeriesCacheIsFresh(entry, revisionTs) {
  const age = Date.now() - Number(entry?.fetchedAt || 0);
  return (
    Array.isArray(entry?.series)
    && Number(entry?.revisionTs || 0) === Number(revisionTs || 0)
    && age >= 0
    && age < HISTORY_SERIES_CACHE_TTL_MS
  );
}

function historySeriesRetryPending(retryAt, key) {
  return Number(retryAt?.[key] || 0) > Date.now();
}

function baseMarketHistoryKey(row, market = state.baseMarket || {}) {
  const data = market || {};
  return `${data.league || ''}|${data.target || ''}|${data.status || ''}|${row?.id || ''}`;
}

async function loadBaseMarketHistory(row) {
  const market = state.baseMarket || {};
  const key = baseMarketHistoryKey(row, market);
  const revisionTs = Number(market.created_ts || 0);
  const currentPrice = baseMarketLowPrice(row);
  const currentTs = Number(row?.stored_created_ts || 0);
  const cached = state.baseMarketHistoryCache[key];
  if (
    !row?.id
    || historySeriesCacheIsFresh(cached, revisionTs)
    || state.baseMarketHistoryLoading[key]
    || historySeriesRetryPending(state.baseMarketHistoryRetryAt, key)
  ) return;
  state.baseMarketHistoryLoading[key] = true;
  try {
    const params = new URLSearchParams({
      limit: String(HISTORY_SERIES_LIMIT),
      league: state.baseMarket?.league || byId('live-league')?.value || '',
      category: 'ItemBases',
      item_id: row.id,
      target: state.baseMarket?.target || selectedTarget(),
      status: state.baseMarket?.status || byId('live-status')?.value || 'any',
      metric: 'price',
    });
    const response = await fetch(`/api/trade/history/item?${params.toString()}`);
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
    const seen = new Set();
    const series = (data.series || [])
      .sort((left, right) => Number(left.created_ts || 0) - Number(right.created_ts || 0))
      .map(point => {
        const ts = Number(point.created_ts || 0);
        const value = Number(point.value);
        if (!ts || seen.has(ts) || !Number.isFinite(value) || value <= 0) return null;
        seen.add(ts);
        return { ts, value };
      })
      .filter(Boolean);
    if (currentPrice && currentTs && !seen.has(currentTs)) {
      series.push({ ts: currentTs, value: currentPrice });
    }
    state.baseMarketHistoryCache[key] = { series, revisionTs, fetchedAt: Date.now() };
    delete state.baseMarketHistoryRetryAt[key];
  } catch {
    state.baseMarketHistoryRetryAt[key] = Date.now() + HISTORY_SERIES_RETRY_MS;
  } finally {
    delete state.baseMarketHistoryLoading[key];
    if (baseMarketHistoryKey(row) === key) renderBaseMarketDetail();
  }
}

function renderBaseMarketSamples(row) {
  const target = state.baseMarket?.target || selectedTarget();
  const lots = row?.sample_lots || [];
  if (!lots.length) return `<p class="text-secondary">${t('baseMarketNoSamples')}</p>`;
  return `
    <div class="base-market-samples">
      ${lots.map(lot => `
        <div class="base-market-sample">
          <strong>${escapeHtml(lotNativePrice(lot))}</strong>
          ${lot.price_target ? `<small>${escapeHtml(`${t('baseMarketConvertedToTarget')}: ${lotTargetPrice(lot.price_target, target)}`)}</small>` : ''}
          <small>${escapeHtml([lot.seller, listingAgeText(lot), lot.item_level ? `ilvl ${lot.item_level}` : '', lot.stash].filter(Boolean).join(' · '))}</small>
        </div>
      `).join('')}
    </div>
  `;
}

function isBaseMarketPin(pin) {
  return pin?.category === 'ItemBases';
}

function renderBaseMarketDetail() {
  const panel = byId('base-market-detail');
  if (!panel) return;
  const rows = sortedBaseMarketRows(state.baseMarket?.rows || []);
  const row = rows.find(item => item.id === state.focusedBaseMarketId) || rows[0] || null;
  if (!state.baseMarket || !row) {
    panel.innerHTML = '';
    return;
  }
  state.focusedBaseMarketId = row.id || state.focusedBaseMarketId;
  const target = state.baseMarket.target || selectedTarget();
  const key = baseMarketHistoryKey(row);
  const historyEntry = state.baseMarketHistoryCache[key];
  const history = historyEntry?.series || [];
  if (!historySeriesCacheIsFresh(historyEntry, state.baseMarket?.created_ts) && !state.baseMarketHistoryLoading[key]) {
    loadBaseMarketHistory(row);
  }
  const chart = history.length >= 2
    ? miniSignalChart(history.map(point => point.value), t('baseMarketLowChartBasis'), baseMarketLowPrice(row), null, { series: history, changeLabel: t('baseMarketLowChange') })
    : miniSignalChart(row.sparkline || [], t('baseMarketLowChartBasis'), baseMarketLowPrice(row));
  const rowState = baseMarketRowState(row);
  panel.innerHTML = `
    <article class="base-market-detail-card">
      <div class="base-market-detail-head">
        <div class="base-market-detail-title">
          ${baseMarketIconMarkup(row, 'base-market-icon-lg')}
          <div>
            <strong>${escapeHtml(baseMarketRowName(row))}</strong>
            ${baseMarketDemandBadge(row)}
            ${baseMarketWeakActivityBadge(row)}
            <small>${escapeHtml([baseMarketGroupLabel(row), row.min_ilvl ? `ilvl >= ${row.min_ilvl}` : ''].filter(Boolean).join(' / '))}</small>
            <small>${escapeHtml(rowState)}</small>
          </div>
        </div>
        <span class="advice-badge">${t('baseMarketPureBasis')}</span>
      </div>
      <div class="base-market-summary">
        <div><span>${t('baseMarketLowPrice')}</span>${baseMarketLowPriceMarkup(row, target)}</div>
        <div><span>${t('baseMarketMedianPrice')}</span>${baseMarketOptimalPriceMarkup(row, target)}</div>
        <div><span>${t('marketRange')}</span><strong>${baseMarketRangeText(row, target)}</strong></div>
        <div><span>${baseMarketLotsLabel(row)}</span><strong>${baseMarketLotsValue(row)}</strong></div>
        <div><span>${t('baseMarketAnalyzedLots')}</span><strong>${baseMarketAnalyzedText(row)}</strong></div>
        <div><span>${t('baseMarketDemand')}</span><strong>${escapeHtml(baseMarketDemandText(row))}</strong></div>
      </div>
      ${!baseMarketIsExact(row) ? `<p class="base-market-context-note">${t('baseMarketOverviewSampleHint')}</p>` : ''}
      ${renderBaseMarketCurrencyGroups(row)}
      ${chart}
      <div class="lot-profile-similar">
        <strong>${t('nearestPrices')}</strong>
        ${renderBaseMarketSamples(row)}
      </div>
      <div class="pin-trade-row">
        ${!baseMarketIsExact(row) ? `<button class="btn btn-primary btn-sm" type="button" data-base-refine="${escapeHtml(row.id || '')}">${t('refineBaseMarket')}</button>` : ''}
        <button class="btn btn-outline-light btn-sm" type="button" data-base-track="${escapeHtml(row.id || '')}">${t('trackBaseMarket')}</button>
      </div>
    </article>
  `;
}

async function trackFocusedBaseMarket() {
  const status = byId('base-market-status');
  if (!state.account.authenticated) {
    switchMainView('cabinet');
    setAccountStatus(t('loginRequiredForPin'));
    if (status) status.textContent = t('loginRequiredForPin');
    return;
  }
  const rows = sortedBaseMarketRows(state.baseMarket?.rows || []);
  const row = rows.find(item => item.id === state.focusedBaseMarketId) || rows[0] || null;
  if (!row) return;
  const target = state.baseMarket?.target || selectedTarget();
  try {
    await sendAccountJson('/api/account/pins', {
      league: state.baseMarket?.league || byId('live-league')?.value || '',
      category: 'ItemBases',
      item_id: row.id,
      item_name: row.text || baseMarketRowName(row),
      item_name_ru: row.text_ru || row.text || baseMarketRowName(row),
      icon_url: row.image || '',
      target_currency: target,
      last_price: baseMarketLowPrice(row),
      last_source: state.baseMarket?.source || '',
      note: t('baseMarketPureBasis'),
    });
    state.accountActiveTab = 'bases';
    localStorage.setItem('poe2-account-tab', state.accountActiveTab);
    await refreshAccountData(t('baseTrackSaved'));
    if (status) status.textContent = t('baseTrackSaved');
    showToast(t('baseTrackSaved'), { description: row.text_ru || row.text || baseMarketRowName(row), tone: 'ok' });
  } catch (error) {
    const message = error.message || String(error);
    if (status) status.textContent = message;
    showToast(message, { tone: 'error' });
  }
}

async function refineFocusedBaseMarket() {
  const rows = sortedBaseMarketRows(state.baseMarket?.rows || []);
  const row = rows.find(item => item.id === state.focusedBaseMarketId) || rows[0] || null;
  const input = byId('base-market-query');
  if (!row || !input) return;
  input.value = state.lang === 'ru'
    ? (row.text_ru || row.type_ru || row.text || row.query_type || baseMarketRowName(row))
    : (row.query_type || row.text || row.text_ru || baseMarketRowName(row));
  await refreshBaseMarket(true);
}

function renderBaseMarketRow(row) {
  const target = state.baseMarket?.target || selectedTarget();
  const active = row.id && row.id === state.focusedBaseMarketId;
  return `
    <button class="base-market-row ${active ? 'active' : ''}" type="button" data-base-market-focus="${escapeHtml(row.id || '')}">
      <div class="base-market-main">
        <div class="base-market-title-line">
          ${baseMarketIconMarkup(row)}
          <strong>${escapeHtml(baseMarketRowName(row))}</strong>
          ${baseMarketDemandBadge(row)}
          ${baseMarketWeakActivityBadge(row)}
        </div>
        <small>${escapeHtml([baseMarketGroupLabel(row), row.min_ilvl ? `ilvl >= ${row.min_ilvl}` : '', t('baseMarketPureBasis')].filter(Boolean).join(' · '))}</small>
        <small>${escapeHtml(baseMarketRowState(row))}</small>
      </div>
      <div><small class="base-market-label">${t('baseMarketLowPrice')}</small>${baseMarketLowPriceMarkup(row, target)}</div>
      <div><small class="base-market-label">${t('baseMarketMedianPrice')}</small>${baseMarketOptimalPriceMarkup(row, target)}</div>
      <div><small class="base-market-label">${baseMarketLotsLabel(row)}</small><span>${baseMarketLotsValue(row)}</span></div>
      <div><small class="base-market-label">${t('confidence')}</small><span>${confidenceLabel(row.confidence)}</span></div>
    </button>
  `;
}

function renderBaseMarket() {
  const list = byId('base-market-results');
  const status = byId('base-market-status');
  if (!list) return;
  renderLotSubtabs();
  if (state.isLoadingBaseMarket && !state.baseMarket) {
    list.innerHTML = '';
    renderBaseMarketDetail();
    if (status) status.innerHTML = loadingMarkup(t('baseMarketLoading'), 'inline');
    return;
  }
  if (!state.baseMarket) {
    list.innerHTML = `<p class="text-secondary">${t('baseMarketEmpty')}</p>`;
    renderBaseMarketDetail();
    if (status) status.textContent = state.baseMarketError || '';
    return;
  }
  const rows = sortedBaseMarketRows(state.baseMarket.rows || []);
  if (status) {
    const cached = state.baseMarket.cached || state.baseMarket.stored ? ` · ${t('cacheLabel')}` : '';
    const priced = state.baseMarket.priced_total ?? rows.filter(row => baseMarketLowPrice(row)).length;
    const warning = baseMarketWarning();
    const jobText = baseMarketJobText();
    const pending = !priced && warning ? ` · ${t('baseMarketPricesPending')}` : '';
    status.textContent = state.baseMarketError || `${t('baseMarketInstantOnly')} · ${t('baseMarketShown')}: ${formatAmount(rows.length)} / ${formatAmount(state.baseMarket.matched_total || rows.length)} · ${t('baseMarketPriced')}: ${formatAmount(priced)}${cached}${warning ? ` · ${warning}` : ''}${pending}${jobText ? ` · ${jobText}` : ''}`;
  }
  if (!rows.length) {
    const emptyKey = baseMarketJobIsActive() ? 'baseMarketCollectingNoMatches' : state.baseMarket.stored === false ? 'baseMarketEmpty' : 'baseMarketNoResults';
    list.innerHTML = `<p class="text-secondary">${t(emptyKey)}</p>`;
    renderBaseMarketDetail();
    return;
  }
  if (!state.focusedBaseMarketId || !rows.some(row => row.id === state.focusedBaseMarketId)) {
    state.focusedBaseMarketId = rows[0]?.id || '';
  }
  list.innerHTML = `${renderBaseMarketSortHeader()}${rows.map(renderBaseMarketRow).join('')}`;
  renderBaseMarketDetail();
}

async function refreshBaseMarket(forceRefresh = true) {
  const status = byId('base-market-status');
  const button = byId('refresh-base-market');
  const params = baseMarketRequestParams(forceRefresh);
  if (!params.league) {
    if (status) status.textContent = t('leaguesLoadError');
    return;
  }
  const searchParams = new URLSearchParams(params);
  const requestIdentity = { ...params };
  delete requestIdentity.refresh;
  const requestKey = new URLSearchParams(requestIdentity).toString();
  if (state.isLoadingBaseMarket) {
    const currentIdentity = { ...(state.baseMarketParams || {}) };
    delete currentIdentity.refresh;
    const currentKey = new URLSearchParams(currentIdentity).toString();
    if (!forceRefresh && currentKey === requestKey) return;
  }
  if (state.baseMarketAbortController) {
    state.baseMarketAbortController.abort();
  }
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), 120000);
  const requestId = state.baseMarketRequestId + 1;
  state.baseMarketRequestId = requestId;
  state.baseMarketAbortController = controller;
  state.baseMarketParams = params;
  state.isLoadingBaseMarket = true;
  state.baseMarketError = '';
  if (button) button.disabled = true;
  if (state.baseMarket) {
    if (status) status.innerHTML = loadingMarkup(t('baseMarketLoading'), 'inline');
  } else {
    renderBaseMarket();
  }
  try {
    const response = await fetch(`/api/trade/item-base-market?${searchParams.toString()}`, { signal: controller.signal });
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
    if (requestId !== state.baseMarketRequestId) return;
    const previousFocus = state.focusedBaseMarketId;
    state.baseMarket = data;
    const rows = data.rows || [];
    state.focusedBaseMarketId = previousFocus && rows.some(row => row.id === previousFocus)
      ? previousFocus
      : (rows[0]?.id || '');
  } catch (error) {
    if (requestId !== state.baseMarketRequestId) return;
    const isAbort = error?.name === 'AbortError';
    state.baseMarketError = isAbort ? t('baseMarketTimeout') : (error.message || String(error));
    if (status) status.textContent = state.baseMarketError;
    state.baseMarket = state.baseMarket || { rows: [] };
  } finally {
    window.clearTimeout(timeoutId);
    if (requestId !== state.baseMarketRequestId) return;
    state.isLoadingBaseMarket = false;
    state.baseMarketAbortController = null;
    if (button) button.disabled = false;
    renderBaseMarket();
    scheduleBaseMarketPoll();
  }
}

function focusBaseMarketRow(baseId) {
  if (!baseId) return;
  state.focusedBaseMarketId = baseId;
  renderBaseMarket();
}

function statModValueText(mod) {
  const min = Number(mod?.min);
  const max = Number(mod?.max);
  const hasMin = Number.isFinite(min);
  const hasMax = Number.isFinite(max);
  if (hasMin && hasMax && min !== max) return `${formatAmount(min)} - ${formatAmount(max)}`;
  if (hasMax) return formatAmount(max);
  if (hasMin) return formatAmount(min);
  return '-';
}

function statModTierText(mod) {
  const parts = [];
  if (mod?.tier) parts.push(`${t('affixTier')}: ${cleanPoeText(mod.tier)}`);
  if (mod?.level) parts.push(`${t('affixLevel')}: ${formatAmount(mod.level)}`);
  return parts.join(' · ') || '-';
}

function renderFocusedSimilarLots(lot, target) {
  const sampleLots = (lot.similar_lots || []).slice(0, 6);
  if (!sampleLots.length) {
    return `<p class="text-secondary">${t('noSimilarLots')}</p>`;
  }
  return `
    <div class="lot-profile-samples">
      ${sampleLots.map(item => `
        <div class="lot-profile-sample">
          <span>${escapeHtml(cleanPoeText(item.display_name || item.type_line || '-'))}</span>
          <strong>${lotTargetPrice(item.price_target, target)}</strong>
          <small>${escapeHtml([item.seller, item.item_level ? `ilvl ${item.item_level}` : '', item.stash].filter(Boolean).join(' · '))}</small>
        </div>
      `).join('')}
    </div>
  `;
}

function renderSellerLotProfilePanel() {
  const panel = byId('seller-lot-profile-panel');
  if (!panel) return;
  const lot = focusedSellerLot();
  if (!state.sellerLots || !lot) {
    panel.innerHTML = '';
    return;
  }
  state.focusedSellerLotId = lot.id || state.focusedSellerLotId;
  const profile = sellerLotProfile(lot);
  const statMods = (lot.stat_mods || [])
    .filter(mod => mod.id && ['explicit', 'fractured', 'implicit', 'rune', 'desecrated'].includes(mod.type))
    .slice(0, 12);
  const lotName = cleanPoeText(lot.display_name);
  const lotBase = cleanPoeText(lot.base_type || lot.type_line || '');
  const target = lot.target || selectedTarget();
  const market = lot.market || {};
  panel.innerHTML = `
    <div class="lot-stat-profile">
      <div class="lot-stat-profile-head">
        <div>
          <span>${t('sellerStatProfile')}</span>
          <strong>${escapeHtml(lotName)}</strong>
          <small>${escapeHtml([rarityLabel(lot.rarity), lotBase, lot.item_level ? `ilvl ${lot.item_level}` : ''].filter(Boolean).join(' / '))}</small>
        </div>
        <div class="lot-profile-price-strip">
          <span>${t('sellerPrice')}: <strong>${lotNativePrice(lot)}</strong></span>
          <span>${t('currentMarketPrice')}: <strong>${market.pending ? t('marketEvaluating') : lotTargetPrice(market.current, target)}</strong></span>
          <span>${t('marketRange')}: <strong>${lotTargetPrice(market.min, target)} - ${lotTargetPrice(market.p75, target)}</strong></span>
        </div>
      </div>
      <div class="lot-stat-row base-row">
        <div class="lot-stat-main">
          <strong>${t('sellerBaseProperty')}</strong>
          <span>${escapeHtml(lotBase || '-')}</span>
        </div>
        <div class="lot-stat-actions">
          <label class="lot-stat-check">
            <input type="checkbox" data-lot-profile-base="required" data-lot-id="${escapeHtml(lot.id || '')}" ${profile.baseMode !== 'ignored' || profile.baseOnly ? 'checked' : ''}>
            <span>${t('sellerBaseImportant')}</span>
          </label>
          <label class="lot-stat-check">
            <input type="checkbox" data-lot-profile-base-only="true" data-lot-id="${escapeHtml(lot.id || '')}" ${profile.baseOnly ? 'checked' : ''}>
            <span>${t('sellerBaseOnly')}</span>
          </label>
        </div>
      </div>
      ${statMods.length ? statMods.map(mod => {
        const statId = String(mod.id);
        let resolvedMod = mod;
        if (!mod.text) {
          const rawPool = [
            ...(lot.explicit_mods || []),
            ...(lot.implicit_mods || []),
            ...(lot.rune_mods || []),
            ...(lot.desecrated_mods || []),
          ];
          const matchedRaw = rawPool.find(item => item && typeof item === 'object' && (item.hash === statId || item.hash === `stat.${statId}`));
          if (matchedRaw) {
            const firstSub = Array.isArray(matchedRaw.mods) && matchedRaw.mods[0] && typeof matchedRaw.mods[0] === 'object' ? matchedRaw.mods[0] : {};
            const firstMag = Array.isArray(firstSub.magnitudes) && firstSub.magnitudes[0] && typeof firstSub.magnitudes[0] === 'object' ? firstSub.magnitudes[0] : {};
            resolvedMod = {
              ...mod,
              text: matchedRaw.description || matchedRaw.text || '',
              name: firstSub.name || mod.name || '',
              tier: firstSub.tier ?? mod.tier,
              level: firstSub.level ?? mod.level,
              min: firstMag.min !== undefined ? Number(firstMag.min) : mod.min,
              max: firstMag.max !== undefined ? Number(firstMag.max) : mod.max,
            };
          }
        }
        const label = cleanPoeText(resolvedMod.text || resolvedMod.name || statId);
        const range = profile.ranges[statId] || {};
        return `
          <div class="lot-stat-row">
            <div class="lot-stat-main">
              <span>${escapeHtml(label)}</span>
              <small>${escapeHtml(statModTierText(resolvedMod))} · ${t('affixValue')}: ${escapeHtml(statModValueText(resolvedMod))}</small>
            </div>
            <div class="lot-stat-actions">
              <label class="lot-stat-check">
                <input type="checkbox" data-lot-profile="important" data-lot-id="${escapeHtml(lot.id || '')}" data-stat-id="${escapeHtml(statId)}" ${profile.important.includes(statId) ? 'checked' : ''}>
                <span>${t('sellerStatImportantShort')}</span>
              </label>
              <label class="lot-stat-check">
                <input type="checkbox" data-lot-profile="ignored" data-lot-id="${escapeHtml(lot.id || '')}" data-stat-id="${escapeHtml(statId)}" ${profile.ignored.includes(statId) ? 'checked' : ''}>
                <span>${t('sellerStatIgnoredShort')}</span>
              </label>
              <label class="lot-stat-check">
                <input type="checkbox" data-lot-profile="tier" data-lot-id="${escapeHtml(lot.id || '')}" data-stat-id="${escapeHtml(statId)}" ${profile.tier.includes(statId) ? 'checked' : ''}>
                <span>${t('sellerStatTierShort')}</span>
              </label>
              <span class="lot-stat-range">
                <input type="number" inputmode="decimal" step="any" data-lot-range="min" data-lot-id="${escapeHtml(lot.id || '')}" data-stat-id="${escapeHtml(statId)}" value="${escapeHtml(range.min ?? '')}" placeholder="${t('affixMin')}">
                <input type="number" inputmode="decimal" step="any" data-lot-range="max" data-lot-id="${escapeHtml(lot.id || '')}" data-stat-id="${escapeHtml(statId)}" value="${escapeHtml(range.max ?? '')}" placeholder="${t('affixMax')}">
              </span>
            </div>
          </div>
        `;
      }).join('') : `<p class="text-secondary">${t('sellerNoStatProperties')}</p>`}
      <div class="lot-profile-similar">
        <strong>${t('nearestPrices')}</strong>
        ${renderFocusedSimilarLots(lot, target)}
      </div>
    </div>
  `;
}

function sellerLotProfilePatch(lot, nextProfile) {
  const key = sellerLotProfileKey(lot);
  const ranges = nextProfile.ranges || {};
  const normalizedRanges = {};
  Object.entries(ranges).forEach(([statId, range]) => {
    const min = String(range?.min ?? '').trim();
    const max = String(range?.max ?? '').trim();
    if (min || max) normalizedRanges[statId] = { min, max };
  });
  const normalized = {
    important: nextProfile.important || [],
    ignored: nextProfile.ignored || [],
    tier: nextProfile.tier || [],
    ranges: normalizedRanges,
    baseOnly: Boolean(nextProfile.baseOnly),
    baseMode: nextProfile.baseMode || 'default',
  };
  if (
    normalized.important.length
    || normalized.ignored.length
    || normalized.tier.length
    || Object.keys(normalized.ranges).length
    || normalized.baseOnly
    || normalized.baseMode !== 'default'
  ) {
    state.sellerLotProfiles[key] = normalized;
  } else {
    delete state.sellerLotProfiles[key];
  }
}

async function recalculateFocusedSellerLot(lot) {
  persistSellerLotProfiles();
  lot.market = { ...(lot.market || {}), pending: true };
  renderSellerLotProfilePanel();
  renderSellerLots();
  const params = state.sellerLotsParams;
  if (params) {
    await fetchSellerLotMarket(lot, params, state.sellerLotsRequestId || Date.now());
  }
}

async function updateSellerLotBaseProfile(lotId, checked) {
  const lot = (state.sellerLots?.lots || []).find(item => item.id === lotId);
  if (!lot) return;
  const current = sellerLotProfile(lot);
  current.baseMode = checked ? 'required' : 'ignored';
  if (!checked) current.baseOnly = false;
  sellerLotProfilePatch(lot, current);
  await recalculateFocusedSellerLot(lot);
}

async function updateSellerLotBaseOnlyProfile(lotId, checked) {
  const lot = (state.sellerLots?.lots || []).find(item => item.id === lotId);
  if (!lot) return;
  const current = sellerLotProfile(lot);
  sellerLotProfilePatch(lot, { ...current, baseOnly: checked, baseMode: checked ? 'required' : current.baseMode });
  await recalculateFocusedSellerLot(lot);
}

async function updateSellerLotPropertyProfile(lotId, statId, mode, checked) {
  const lot = (state.sellerLots?.lots || []).find(item => item.id === lotId);
  if (!lot || !statId) return;
  const current = sellerLotProfile(lot);
  const important = new Set(current.important);
  const ignored = new Set(current.ignored);
  const tier = new Set(current.tier);
  const ranges = { ...(current.ranges || {}) };
  if (mode === 'important') {
    if (checked) {
      important.add(statId);
      ignored.delete(statId);
    } else {
      important.delete(statId);
    }
  } else if (mode === 'ignored') {
    if (checked) {
      ignored.add(statId);
      important.delete(statId);
      tier.delete(statId);
      delete ranges[statId];
    } else {
      ignored.delete(statId);
    }
  } else if (mode === 'tier') {
    if (checked) {
      tier.add(statId);
      important.add(statId);
      ignored.delete(statId);
    } else {
      tier.delete(statId);
    }
  }
  sellerLotProfilePatch(lot, { ...current, important: [...important], ignored: [...ignored], tier: [...tier], ranges });
  await recalculateFocusedSellerLot(lot);
}

async function updateSellerLotRangeProfile(lotId, statId, bound, value) {
  const lot = (state.sellerLots?.lots || []).find(item => item.id === lotId);
  if (!lot || !statId || !['min', 'max'].includes(bound)) return;
  const current = sellerLotProfile(lot);
  const ranges = { ...(current.ranges || {}) };
  const range = { ...(ranges[statId] || {}) };
  const normalizedValue = String(value || '').trim();
  if (normalizedValue) range[bound] = normalizedValue;
  else delete range[bound];
  if (range.min || range.max) {
    ranges[statId] = range;
  } else {
    delete ranges[statId];
  }
  const important = new Set(current.important);
  const ignored = new Set(current.ignored);
  if (ranges[statId]) {
    important.add(statId);
    ignored.delete(statId);
  }
  sellerLotProfilePatch(lot, { ...current, important: [...important], ignored: [...ignored], ranges });
  await recalculateFocusedSellerLot(lot);
}

async function focusSellerLot(lotId) {
  if (!lotId) return;
  state.focusedSellerLotId = lotId;
  renderSellerLotProfilePanel();
  renderSellerLots();
  const lot = focusedSellerLot();
  if (lot?.market?.pending && state.sellerLotsParams) {
    await fetchSellerLotMarket(lot, state.sellerLotsParams, state.sellerLotsRequestId || Date.now());
  }
}

function renderSellerLotPropertySummary(lot) {
  const profile = sellerLotProfile(lot);
  const parts = [];
  if (profile.baseMode === 'required') parts.push(t('sellerBaseImportant'));
  if (profile.baseMode === 'ignored') parts.push(t('sellerBaseIgnored'));
  if (profile.baseOnly) parts.push(t('sellerBaseOnly'));
  if (profile.important.length) parts.push(`${t('sellerStatImportant')}: ${formatAmount(profile.important.length)}`);
  if (profile.ignored.length) parts.push(`${t('sellerStatIgnored')}: ${formatAmount(profile.ignored.length)}`);
  if (profile.tier.length) parts.push(`${t('sellerStatTierFocus')}: ${formatAmount(profile.tier.length)}`);
  if (Object.keys(profile.ranges || {}).length) parts.push(`${t('affixValueRange')}: ${formatAmount(Object.keys(profile.ranges).length)}`);
  return parts.length ? `<span class="lot-card-note">${t('manualProfile')}: ${escapeHtml(parts.join(' · '))}</span>` : '';
}

function renderSellerBaseSummary() {
  const panel = byId('seller-base-summary-panel');
  if (!panel) return;
  const rows = state.sellerLots?.base_summary || [];
  if (!state.sellerLots || !rows.length) {
    panel.innerHTML = '';
    return;
  }
  const target = state.sellerLots.target || selectedTarget();
  panel.innerHTML = `
    <div class="seller-base-summary">
      <div class="seller-base-summary-head">
        <strong>${t('topSellerBases')}</strong>
        <span>${t('topSellerBasesHint')}</span>
      </div>
      <div class="seller-base-grid">
        ${rows.slice(0, 8).map(row => `
          <button class="seller-base-card" type="button" data-base-filter="${escapeHtml(row.base_type || '')}">
            <span>${escapeHtml(cleanPoeText(row.base_type || '-'))}</span>
            <small>${escapeHtml([rarityLabel(row.rarity), row.item_level ? `ilvl ${row.item_level}` : ''].filter(Boolean).join(' / '))}</small>
            <strong>${lotTargetPrice(row.median, target)}</strong>
            <small>${t('averagePrice')}: ${lotTargetPrice(row.avg, target)} · ${t('marketLots')}: ${formatAmount(row.count || 0)}</small>
          </button>
        `).join('')}
      </div>
    </div>
  `;
}

function renderSellerLotStatProfile(lot) {
  const statMods = (lot.stat_mods || [])
    .filter(mod => mod.id && ['explicit', 'fractured', 'implicit', 'rune', 'desecrated'].includes(mod.type))
    .slice(0, 8);
  if (!statMods.length) return '';
  return `<span class="lot-card-note">${t('propertyCount')}: ${formatAmount(statMods.length)}</span>`;
}

function sellerUnitNote(lot, market, target) {
  const stackSize = Number(lot.stack_size || 1);
  const parts = [];
  if (stackSize > 1) parts.push(`${t('stackSize')}: ${formatAmount(stackSize)}`);
  if (market?.unit_priced && lot.price_unit_target) parts.push(`${t('perUnit')}: ${lotTargetPrice(lot.price_unit_target, target)}`);
  return parts.length ? `<span class="lot-card-note">${parts.join(' · ')}</span>` : '';
}

function marketSourceNote(market) {
  if (market?.source === 'poe.ninja') {
    const change = market.change === null || market.change === undefined ? '' : ` · ${t('last7days')}: ${formatChange(market.change)}`;
    return `${t('source')}: poe.ninja · ${t('volume')}: ${formatAmount(market.volume || 0)}${change}`;
  }
  const stale = Number(market?.stale_count || 0);
  const staleText = stale > 0 ? ` · ${t('staleListingsIgnored')}: ${formatAmount(stale)}` : '';
  const demandText = market?.high_demand
    ? ` · ${t('baseMarketHighDemand')}: ${formatAmount(market?.recent_listing_count || 0)}`
    : market?.recent_high_demand
      ? ` · ${t('baseMarketRecentDemand')}: ${formatAmount(market?.recent_high_demand_count || 0)}`
      : '';
  return `${t('marketLots')}: ${formatAmount(market?.count || 0)}${demandText}${staleText}`;
}

function renderSellerLotCard(lot) {
  const market = lot.market || {};
  const verdict = lot.verdict || { kind: 'unknown' };
  const target = lot.target || selectedTarget();
  const explicitLines = (lot.explicit_mods || []).map(cleanPoeText).filter(Boolean);
  const implicitLines = (lot.implicit_mods || []).map(cleanPoeText).filter(Boolean);
  const previewMods = [...implicitLines.slice(0, 1), ...explicitLines.slice(0, 3)].slice(0, 3);
  const modsMarkup = previewMods.length
    ? `<div class="lot-mod-pills">${previewMods.map(text => `<span class="lot-mod-pill">${escapeHtml(text)}</span>`).join('')}</div>`
    : '';
  const delta = verdict.delta_pct === null || verdict.delta_pct === undefined ? '' : ` (${formatChange(verdict.delta_pct)})`;
  const lotName = cleanPoeText(lot.display_name);
  const lotBase = cleanPoeText(lot.base_type);
  const rarityKey = String(lot.rarity || '').toLowerCase();
  const manualProfile = market.comparison?.manual_profile ? ` · ${t('manualProfile')}` : '';
  const active = lot.id && lot.id === state.focusedSellerLotId;
  const listedAge = listingAgeText(lot);
  return `
    <article class="lot-card rarity-${escapeHtml(rarityKey || 'normal')} ${escapeHtml(verdict.kind || 'unknown')} ${active ? 'active' : ''}" data-lot-focus data-lot-id="${escapeHtml(lot.id || '')}" tabindex="0">
      <div class="lot-card-grid">
        <div class="lot-card-main-col">
          <div class="lot-title">
            ${lot.icon ? `<span class="lot-icon-frame"><img src="${escapeHtml(lot.icon)}" alt=""></span>` : '<span class="category-placeholder"></span>'}
            <div class="lot-title-copy">
              <strong>${escapeHtml(lotName)}</strong>
              <small>${escapeHtml([rarityLabel(lot.rarity), lotBase, lot.item_level ? `ilvl ${lot.item_level}` : ''].filter(Boolean).join(' / '))}</small>
            </div>
          </div>
          ${modsMarkup}
          <div class="lot-card-meta-row">
            ${renderSellerLotStatProfile(lot)}
            ${renderSellerLotPropertySummary(lot)}
          </div>
          <div class="lot-card-note lot-card-stash-line">${t('stashSection')}: ${escapeHtml(lot.stash || '-')} · ${t('listed')}: ${formatDateTime(lot.indexed)}${listedAge ? ` (${escapeHtml(listedAge)})` : ''}</div>
        </div>
        <div class="lot-metric-col">
          <span class="lot-card-label">${t('sellerPrice')}</span>
          <strong class="lot-card-value">${lotNativePrice(lot)}</strong>
          <span class="lot-card-note">${lotTargetPrice(lot.price_target, target)}</span>
          ${sellerUnitNote(lot, market, target)}
        </div>
        <div class="lot-metric-col">
          <span class="lot-card-label">${t('currentMarketPrice')}</span>
          ${market.pending ? loadingMarkup(t('marketEvaluating'), 'inline') : `
            <strong class="lot-card-value">${lotTargetPrice(market.current, target)}</strong>
            <span class="lot-card-note">${marketSourceNote(market)}</span>
            <span class="lot-card-note">${t('confidence')}: ${confidenceLabel(market.confidence)} · ${comparisonLabel(market.comparison?.mode)}${manualProfile}</span>
          `}
        </div>
        <div class="lot-metric-col">
          <span class="lot-card-label">${t('marketRange')}</span>
          <strong class="lot-card-value">${lotTargetPrice(market.min, target)} - ${lotTargetPrice(market.p75, target)}</strong>
          <span class="lot-card-note">${market.source === 'poe.ninja' ? t('poeNinjaAggregateBasis') : t('similarBasis')}</span>
        </div>
        <div class="lot-verdict-col">
          <span class="advice-badge">${verdictLabel(verdict.kind)}</span>
          <strong class="lot-card-value">${delta || '-'}</strong>
          <button class="lot-focus-button" type="button" data-lot-focus data-lot-id="${escapeHtml(lot.id || '')}">${t('openLotDetails')}</button>
        </div>
      </div>
    </article>
  `;
}

function renderSellerLots() {
  const list = byId('lot-results');
  if (!list) return;
  if (state.isLoadingSellerLots) {
    list.innerHTML = '';
    renderSellerBaseSummary();
    renderSellerLotProfilePanel();
    return;
  }
  if (!state.sellerLots) {
    list.innerHTML = `<p class="text-secondary">${t('sellerLotsEmpty')}</p>`;
    renderSellerBaseSummary();
    renderSellerLotProfilePanel();
    return;
  }
  const filteredLots = filteredSellerLots();
  const lots = filteredLots.slice(0, sellerLotDisplayLimit());
  const status = byId('lot-search-status');
  if (status) {
    const total = state.sellerLots.matched_total ?? state.sellerLots.total ?? state.sellerLots.lots?.length ?? 0;
    const shown = Math.min(filteredLots.length, sellerLotDisplayLimit());
    status.textContent = `${t('marketLots')}: ${formatAmount(shown)} / ${formatAmount(total)} · ${t('sellerLocalFilterHint')} · ${t('autoMarketLimit')}: ${formatAmount(Math.min(SELLER_LOT_AUTO_MARKET_LIMIT, state.sellerLots.lots?.length || 0))}`;
  }
  if (!filteredLots.length) {
    list.innerHTML = `<p class="text-secondary">${t('sellerLotsNoResults')}</p>`;
    renderSellerBaseSummary();
    renderSellerLotProfilePanel();
    return;
  }
  if (!state.focusedSellerLotId || !filteredLots.some(lot => lot.id === state.focusedSellerLotId)) {
    state.focusedSellerLotId = lots[0]?.id || '';
  }
  list.innerHTML = lots.map(renderSellerLotCard).join('');
  renderSellerBaseSummary();
  renderSellerLotProfilePanel();
}

function renderItemParser() {
  const result = byId('item-parser-result');
  const status = byId('item-parser-status');
  if (!result) return;
  if (status) {
    if (state.itemParser.isLoading) {
      status.innerHTML = loadingMarkup(t(state.itemParser.loadingKey || 'itemParserLoading'), 'inline');
    } else {
      status.textContent = state.itemParser.error || '';
    }
  }
  const payload = state.itemParser.result;
  const parsed = payload?.parsed || payload;
  if (!parsed) {
    result.innerHTML = '';
    return;
  }
  const hint = parsed.pricing_hint || {};
  const market = payload?.market || null;
  const sampleLots = payload?.sample_lots || [];
  const target = payload?.target || selectedTarget();
  result.innerHTML = `
    <article class="item-parser-card">
      <div class="pin-title">
        <span class="category-placeholder"></span>
        <div>
          <strong>${escapeHtml(parsed.display_name || '-')}</strong>
          <small>${escapeHtml([parsed.rarity, parsed.item_level ? `ilvl ${parsed.item_level}` : ''].filter(Boolean).join(' / '))}</small>
        </div>
      </div>
      <div class="pin-meta">
        <span>${t('parserPricingMode')}: ${escapeHtml(hint.mode || '-')}</span>
        <span>${t('confidence')}: ${confidenceLabel(hint.confidence)}</span>
        <span>${t('affixes')}: ${formatAmount(parsed.mod_count || 0)}</span>
      </div>
      ${(parsed.mods || []).length ? `<div class="item-parser-mods">${parsed.mods.slice(0, 8).map(mod => `<span>${escapeHtml(mod)}</span>`).join('')}</div>` : ''}
      ${market ? `
        <div class="item-parser-market">
          <div>
            <span class="summary-label">${t('itemMarketEstimate')}</span>
            <strong>${lotTargetPrice(market.current, target)}</strong>
          </div>
          <div>
            <span class="summary-label">${t('marketRange')}</span>
            <strong>${lotTargetPrice(market.min, target)} - ${lotTargetPrice(market.p75, target)}</strong>
          </div>
          <div>
            <span class="summary-label">${t('marketLots')}</span>
            <strong>${formatAmount(market.count || 0)} / ${formatAmount(market.candidate_count || market.total || 0)}</strong>
          </div>
          <div>
            <span class="summary-label">${t('confidence')}</span>
            <strong>${confidenceLabel(market.confidence)}</strong>
          </div>
        </div>
        <p class="text-secondary">${comparisonLabel(market.comparison?.mode)} · ${t('itemMarketEstimateHint')}</p>
        ${sampleLots.length ? `<div class="item-parser-samples">${sampleLots.slice(0, 5).map(lot => `
          <span>${escapeHtml(lot.display_name || lot.type_line || '-')} · ${lotTargetPrice(lot.price_target, target)}</span>
        `).join('')}</div>` : ''}
      ` : `<p class="text-secondary">${t('itemParserResultHint')}</p>`}
    </article>
  `;
}

async function parsePastedItem() {
  const text = byId('item-parser-text')?.value || '';
  if (!text.trim()) {
    state.itemParser.error = t('itemParserTextRequired');
    renderItemParser();
    return;
  }
  state.itemParser.isLoading = true;
  state.itemParser.error = '';
  state.itemParser.loadingKey = 'itemParserLoading';
  renderItemParser();
  try {
    const data = await sendJson('/api/trade/item-text/parse', { text });
    state.itemParser.result = data;
  } catch (error) {
    state.itemParser.error = error.message || String(error);
    state.itemParser.result = null;
  } finally {
    state.itemParser.isLoading = false;
    state.itemParser.loadingKey = '';
    renderItemParser();
  }
}

async function pricePastedItem() {
  const text = byId('item-parser-text')?.value || '';
  if (!text.trim()) {
    state.itemParser.error = t('itemParserTextRequired');
    renderItemParser();
    return;
  }
  state.itemParser.isLoading = true;
  state.itemParser.error = '';
  state.itemParser.loadingKey = 'itemPricingLoading';
  renderItemParser();
  try {
    const data = await sendJson('/api/trade/item-text/price', {
      text,
      league: byId('live-league')?.value || '',
      target: selectedTarget(),
      status: byId('live-status')?.value || 'any',
    });
    state.itemParser.result = data;
  } catch (error) {
    state.itemParser.error = error.message || String(error);
    state.itemParser.result = null;
  } finally {
    state.itemParser.isLoading = false;
    state.itemParser.loadingKey = '';
    renderItemParser();
  }
}

async function fetchSellerLotMarket(lot, params, requestId) {
  if (!lot.id || state.sellerLotsRequestId !== requestId) return;
  const profileParams = sellerLotProfileParams(lot);
  const marketParams = new URLSearchParams({
    league: params.league,
    seller: params.seller,
    lot_id: lot.id,
    target: params.target,
    status: params.status,
    ...profileParams,
  });
  const cacheKey = marketParams.toString();
  try {
    const cached = state.sellerLotMarketCache[cacheKey];
    let data = cached;
    if (!data) {
      const controller = new AbortController();
      const timeoutId = window.setTimeout(() => controller.abort(), 45000);
      try {
        const response = await fetch(`/api/trade/seller-lot-market?${marketParams.toString()}`, { signal: controller.signal });
        data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
      } finally {
        window.clearTimeout(timeoutId);
      }
    }
    if (!cached) state.sellerLotMarketCache[cacheKey] = data;
    if (state.sellerLotsRequestId !== requestId || !state.sellerLots?.lots) return;
    const targetLot = state.sellerLots.lots.find(item => item.id === lot.id);
    if (!targetLot) return;
    targetLot.market = data.market || targetLot.market;
    targetLot.verdict = data.verdict || targetLot.verdict;
    targetLot.price_target = data.price_target ?? targetLot.price_target;
    targetLot.target = data.target || targetLot.target;
    targetLot.similar_lots = data.sample_lots || targetLot.similar_lots || [];
    renderSellerLots();
  } catch (error) {
    if (state.sellerLotsRequestId !== requestId || !state.sellerLots?.lots) return;
    const targetLot = state.sellerLots.lots.find(item => item.id === lot.id);
    if (!targetLot) return;
    targetLot.market = { ...(targetLot.market || {}), pending: false, confidence: 'insufficient', error: error.message || String(error) };
    renderSellerLots();
  }
}

async function loadSellerLotMarkets(params, requestId) {
  const lots = state.sellerLots?.lots || [];
  const queue = lots.filter(lot => lot.id).slice(0, SELLER_LOT_AUTO_MARKET_LIMIT);
  const workers = [0, 1].map(async () => {
    while (queue.length && state.sellerLotsRequestId === requestId) {
      const lot = queue.shift();
      await fetchSellerLotMarket(lot, params, requestId);
    }
  });
  await Promise.allSettled(workers);
  const status = byId('lot-search-status');
  if (state.sellerLotsRequestId === requestId && status && state.sellerLots) {
    const total = state.sellerLots.matched_total ?? state.sellerLots.total ?? state.sellerLots.lots?.length ?? 0;
    status.textContent = `${t('marketLots')}: ${formatAmount(total)} · ${t('autoMarketLimit')}: ${formatAmount(Math.min(SELLER_LOT_AUTO_MARKET_LIMIT, lots.length))}`;
  }
}

async function searchSellerLots() {
  const seller = (byId('lot-seller')?.value || '').trim();
  const status = byId('lot-search-status');
  const button = byId('search-lots');
  if (!seller) {
    if (status) status.textContent = t('sellerRequired');
    return;
  }
  const league = byId('live-league')?.value || '';
  const target = selectedTarget();
  const liveStatus = byId('live-status')?.value || 'any';
  const limit = '200';
  const params = { league, seller, target, status: liveStatus, limit };
  state.sellerLotsParams = params;
  const searchParams = new URLSearchParams({ ...params, analyze: 'false' });
  const cacheKey = searchParams.toString();
  if (state.sellerLotsCache[cacheKey]) {
    state.sellerLots = state.sellerLotsCache[cacheKey];
    state.focusedSellerLotId = filteredSellerLots()[0]?.id || state.sellerLots.lots?.[0]?.id || '';
    if (status) status.textContent = `${t('marketLots')}: ${formatAmount(state.sellerLots.matched_total ?? state.sellerLots.total ?? state.sellerLots.lots?.length ?? 0)} · ${t('cacheLabel')} · ${t('sellerLocalFilterHint')}`;
    renderSellerLots();
    state.sellerLotsRequestId = Date.now();
    loadSellerLotMarkets(params, state.sellerLotsRequestId);
    return;
  }
  const requestId = Date.now();
  state.sellerLotsRequestId = requestId;
  if (state.sellerLotsAbortController) {
    state.sellerLotsAbortController.abort();
  }
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), 90000);
  state.sellerLotsAbortController = controller;
  state.isLoadingSellerLots = true;
  state.sellerLots = null;
  if (status) setLoadingStatus(status, t('sellerLotsLoading'));
  if (button) button.disabled = true;
  renderSellerLots();
  try {
    const response = await fetch(`/api/trade/seller-lots?${searchParams.toString()}`, { signal: controller.signal });
    const data = await response.json();
    if (state.sellerLotsRequestId !== requestId) return;
    if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
    state.sellerLots = data;
    state.focusedSellerLotId = data.lots?.[0]?.id || '';
    state.sellerLotsCache[cacheKey] = data;
    if (status) {
      const cacheLabel = data.cached ? ` · ${t('cacheLabel')}` : '';
      const timeoutLabel = data.analysis_timed_out ? ` · ${t('partialResults')}` : '';
      const fetchedLabel = data.fetched_total && data.total && data.fetched_total < data.total ? ` · ${t('sellerFetched')}: ${formatAmount(data.fetched_total)} / ${formatAmount(data.total)}` : '';
      status.textContent = `${t('marketLots')}: ${formatAmount(data.matched_total ?? data.total ?? data.lots?.length ?? 0)}${fetchedLabel}${cacheLabel}${timeoutLabel} · ${t('sellerLocalFilterHint')}`;
    }
    loadSellerLotMarkets(params, requestId);
  } catch (error) {
    if (state.sellerLotsRequestId !== requestId) return;
    state.sellerLots = { lots: [] };
    const isAbort = error?.name === 'AbortError';
    if (status) status.textContent = isAbort ? t('sellerLotsTimeout') : (error.message || String(error));
  } finally {
    window.clearTimeout(timeoutId);
    if (state.sellerLotsRequestId === requestId) {
      state.isLoadingSellerLots = false;
      state.sellerLotsAbortController = null;
      if (button) button.disabled = false;
      renderSellerLots();
    }
  }
}

// Item detail and charts

function fillDetailTargetSelect() {
  const select = byId('detail-target-currency');
  if (!select) return;
  const previous = select.value || state.detailTarget || 'auto';
  fillSelect(select, targetOptions(true), previous);
  if (![...select.options].some(option => option.value === previous)) {
    select.value = 'auto';
  }
}

function findEntry(itemId) {
  return (state.categories[state.selectedCategory] || []).find(entry => entry.id === itemId);
}

function findAnyEntry(itemId) {
  for (const entries of Object.values(state.categories)) {
    const entry = entries.find(item => item.id === itemId);
    if (entry) return entry;
  }
  return null;
}

function adviceEntryName(itemId, preferredName = '') {
  const normalizedName = String(preferredName || '').trim();
  const isMissingName = !normalizedName || normalizedName.toLowerCase() === 'none' || normalizedName === itemId;
  if (!itemId) return isMissingName ? '' : normalizedName;
  const entry = findAnyEntry(itemId);
  if (entry) {
    const localized = entryName(entry);
    if (localized && localized !== itemId) return localized;
  }
  return isMissingName ? itemId : normalizedName;
}

function entryIcon(entry) {
  return entry?.image || '';
}

function itemTitleMarkup(name, icon) {
  return `<span class="advice-item-title">${icon ? `<img src="${escapeHtml(icon)}" alt="">` : ''}<span>${escapeHtml(name)}</span></span>`;
}

function ratesCacheKey(target) {
  const league = byId('live-league')?.value || '';
  const status = byId('live-status')?.value || 'any';
  return `${league}|${state.selectedCategory}|${target}|${status}`;
}

function rowsById(data) {
  return new Map((data?.rows || []).map(row => [row.id, row]));
}

function currentRowFor(itemId) {
  const tableRates = state.rates[state.selectedCategory] || {};
  return rowsById(tableRates).get(itemId) || findEntry(itemId);
}

function autoTargetFor(row) {
  const currentTarget = (state.rates[state.selectedCategory] || {}).target || byId('target-currency')?.value || defaultTarget();
  const value = Number(row?.best ?? row?.median);
  if (currentTarget === 'exalted' && Number.isFinite(value) && value >= 250 && hasTarget('divine')) return 'divine';
  if (currentTarget === 'divine' && Number.isFinite(value) && value > 0 && value < 0.25 && hasTarget('exalted')) return 'exalted';
  return currentTarget || defaultTarget();
}

async function ensureRatesForTarget(target) {
  const tableRates = state.rates[state.selectedCategory] || {};
  if (tableRates.target === target) return tableRates;
  const key = ratesCacheKey(target);
  const league = byId('live-league').value;
  const status = byId('live-status').value;
  const cached = state.detailRates[key];
  let stored = null;
  try {
    stored = await fetchLatestStoredRates({
      league,
      category: state.selectedCategory,
      target,
      status,
      sinceTs: Number(cached?.created_ts || 0),
    });
  } catch {
    stored = null;
  }
  if (stored) {
    state.detailRates[key] = stored;
    return stored;
  }
  if (cached) return cached;

  const params = new URLSearchParams({ league, category: state.selectedCategory, target, status });
  const response = await fetch(`/api/trade/category-rates?${params.toString()}`);
  const data = await response.json();
  if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
  state.detailRates[key] = data;
  return data;
}

function positiveFiniteValues(values) {
  return (values || [])
    .map(Number)
    .filter(value => Number.isFinite(value) && value > 0);
}

function priceSeriesFromChange(values, currentValue, totalChange = null) {
  const current = Number(currentValue);
  if (!Number.isFinite(current) || current <= 0) return [];
  const points = (values || [])
    .map(Number)
    .filter(Number.isFinite);
  const numericChange = Number(totalChange);
  let changes = points;
  if (Number.isFinite(numericChange) && Math.abs(numericChange) > 0.0001 && points.length >= 2) {
    const last = points[points.length - 1];
    const inferredScale = last / numericChange;
    const looksScaled = inferredScale > 0
      && Math.abs(inferredScale - 1) > 0.08
      && (points.some(value => value <= -99.9 || Math.abs(value) > 500) || Math.abs(last - numericChange) > Math.max(0.5, Math.abs(numericChange) * 0.2));
    if (looksScaled) {
      changes = points.map(value => value / inferredScale);
    }
  }
  changes = changes.filter(value => value > -99.9);
  if (changes.length < 2) return [];
  const lastFactor = 1 + (changes[changes.length - 1] / 100);
  if (lastFactor <= 0) return [];
  const baseline = current / lastFactor;
  return changes
    .map(change => baseline * (1 + change / 100))
    .filter(value => Number.isFinite(value) && value > 0);
}

function priceSeriesForRow(row) {
  const currentValue = Number(row?.best ?? row?.median);
  const values = positiveFiniteValues(row?.sparkline || []);
  if (row?.sparkline_kind === 'price') return values;
  if (!Number.isFinite(currentValue) || currentValue <= 0) return values;
  if (values.length >= 2) {
    const last = values[values.length - 1];
    if (last > 0 && Math.abs(last - currentValue) / currentValue < 0.08) return values;
  }
  return priceSeriesFromChange(row?.sparkline || [], currentValue, row?.change);
}

function chartValuesForCurrent(values, currentValue, totalChange = null) {
  const current = Number(currentValue);
  const positiveValues = positiveFiniteValues(values);
  if (!Number.isFinite(current) || current <= 0) return positiveValues;
  const last = positiveValues[positiveValues.length - 1];
  if (positiveValues.length >= 2 && last > 0 && Math.abs(last - current) / current < 0.08) return positiveValues;
  const converted = priceSeriesFromChange(values, current, totalChange);
  return converted.length ? converted : positiveValues;
}

function accountChartKey(item) {
  const market = item?.market || {};
  return [
    item?.league || '',
    item?.category || '',
    market.target_currency || item?.target_currency || item?.entry_currency || selectedTarget(),
    'any',
    item?.item_id || '',
  ].join('|');
}

function accountChartRequest(item) {
  const market = item?.market || {};
  const isItemBase = item?.category === 'ItemBases';
  return {
    key: accountChartKey(item),
    league: item?.league || '',
    category: item?.category || '',
    target: market.target_currency || item?.target_currency || item?.entry_currency || selectedTarget(),
    status: 'any',
    itemId: item?.item_id || '',
    revisionTs: Number(market.created_ts || 0),
    currentTs: isItemBase
      ? Number(market.stored_created_ts || item?.stored_created_ts || 0)
      : Number(market.created_ts || 0),
    currentValue: Number(market.price || item?.last_price || 0),
  };
}

function visibleTimedSeries(series) {
  if (!series?.length) return [];
  const latestTs = Math.max(...series.map(point => Number(point.ts || 0)).filter(Number.isFinite));
  const cutoffTs = latestTs - selectedChartDays() * 86400;
  return series
    .filter(point => Number(point.ts || 0) >= cutoffTs)
    .filter(point => Number.isFinite(point.value) && point.value > 0);
}

function hourlyTimedSeries(series) {
  if (!series?.length) return [];
  const buckets = new Map();
  series.forEach(point => {
    const ts = Number(point.ts || 0);
    const value = Number(point.value);
    if (!Number.isFinite(ts) || ts <= 0 || !Number.isFinite(value) || value <= 0) return;
    const hourTs = Math.floor(ts / 3600) * 3600;
    const previous = buckets.get(hourTs);
    if (!previous || ts >= previous.ts) {
      buckets.set(hourTs, { ts, hourTs, value });
    }
  });
  return [...buckets.values()]
    .sort((left, right) => left.hourTs - right.hourTs)
    .map(point => ({ ts: point.hourTs, value: point.value }));
}

function timedSeriesSpanDays(series) {
  const timestamps = (series || [])
    .map(point => Number(point.ts || 0))
    .filter(value => Number.isFinite(value) && value > 0);
  if (timestamps.length < 2) return 0;
  return (Math.max(...timestamps) - Math.min(...timestamps)) / 86400;
}

function timedSeriesCoversDays(series, days) {
  return timedSeriesSpanDays(series) >= Math.max(1, Number(days || 0) - 1.1);
}

function updateMaxChartDaysFromSeries(seriesList = []) {
  const previous = state.maxChartDaysAvailable;
  const maxSpan = Math.max(0, ...seriesList.map(timedSeriesSpanDays));
  state.maxChartDaysAvailable = maxSpan >= 29.5 ? 30 : maxSpan >= 13.5 ? 14 : 7;
  if (state.maxChartDaysAvailable !== previous) {
    fillChartDaysSelects();
  }
}

function accountChartCachedSeries(item) {
  return state.accountChartSeriesCache[accountChartKey(item)]?.series || [];
}

async function loadAccountChartSeries(request) {
  if (!request.itemId || !request.league || !request.category || !request.target) return;
  const cached = state.accountChartSeriesCache[request.key];
  if (
    historySeriesCacheIsFresh(cached, request.revisionTs || request.currentTs)
    || state.accountChartSeriesLoading[request.key]
    || historySeriesRetryPending(state.accountChartSeriesRetryAt, request.key)
  ) return;
  state.accountChartSeriesLoading[request.key] = true;
  try {
    const params = new URLSearchParams({
      limit: String(HISTORY_SERIES_LIMIT),
      league: request.league,
      category: request.category,
      item_id: request.itemId,
      target: request.target,
      status: request.status,
      metric: 'price',
    });
    const response = await fetch(`/api/trade/history/item?${params.toString()}`);
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
    const seen = new Set();
    const series = (data.series || [])
      .filter(point => point && Number(point.created_ts || 0) > 0)
      .sort((left, right) => Number(left.created_ts || 0) - Number(right.created_ts || 0))
      .map(point => {
        const createdTs = Number(point.created_ts || 0);
        if (seen.has(createdTs)) return null;
        seen.add(createdTs);
        const value = Number(point.value);
        return Number.isFinite(value) && value > 0 ? { ts: createdTs, value } : null;
      })
      .filter(value => value !== null);
    if (request.currentTs > 0 && request.currentValue > 0 && !seen.has(request.currentTs)) {
      series.push({ ts: request.currentTs, value: request.currentValue });
    }
    state.accountChartSeriesCache[request.key] = { series, revisionTs: request.revisionTs || request.currentTs, fetchedAt: Date.now() };
    delete state.accountChartSeriesRetryAt[request.key];
  } catch {
    state.accountChartSeriesRetryAt[request.key] = Date.now() + HISTORY_SERIES_RETRY_MS;
  } finally {
    delete state.accountChartSeriesLoading[request.key];
  }
}

function queueAccountChartSeriesLoad() {
  if (!state.account.authenticated || state.mainView !== 'cabinet') return;
  const items = [
    ...state.account.pins,
    ...state.account.trades,
  ];
  const requests = Array.from(new Map(items.map(item => {
    const request = accountChartRequest(item);
    return [request.key, request];
  })).values()).filter(request => (
    request.itemId
    && !historySeriesCacheIsFresh(state.accountChartSeriesCache[request.key], request.revisionTs || request.currentTs)
    && !state.accountChartSeriesLoading[request.key]
    && !historySeriesRetryPending(state.accountChartSeriesRetryAt, request.key)
  ));
  updateMaxChartDaysFromSeries(items.map(accountChartCachedSeries));
  if (!requests.length) return;
  Promise.all(requests.map(loadAccountChartSeries)).then(() => {
    updateMaxChartDaysFromSeries(items.map(accountChartCachedSeries));
    if (state.mainView === 'cabinet') renderCabinet();
  });
}

function chartMetric() {
  return state.detailChartMetric === 'demand' ? 'demand' : 'price';
}

function chartStyle() {
  if (chartMetric() === 'demand') return 'area';
  return state.detailChartStyle === 'area' ? 'area' : 'candles';
}

function chartLayerEnabled(layer) {
  if (!state.detailChartLayers || typeof state.detailChartLayers !== 'object') return true;
  return state.detailChartLayers[layer] !== false;
}

function persistDetailChartPreferences() {
  localStorage.setItem('poe2-detail-chart-style', state.detailChartStyle === 'area' ? 'area' : 'candles');
  localStorage.setItem('poe2-detail-chart-layers', JSON.stringify(state.detailChartLayers || { ema: true, levels: true, volume: true }));
}

function renderDetailChartTabs() {
  const metric = chartMetric();
  const isDemand = metric === 'demand';
  const style = chartStyle();
  document.querySelectorAll('[data-detail-chart]').forEach(button => {
    const active = button.dataset.detailChart === metric;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  document.querySelectorAll('[data-detail-chart-style]').forEach(button => {
    const active = button.dataset.detailChartStyle === style;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
    button.disabled = isDemand;
  });
  document.querySelectorAll('[data-detail-chart-layer]').forEach(button => {
    const layer = button.dataset.detailChartLayer;
    const active = chartLayerEnabled(layer);
    const hideForDemand = isDemand && (layer === 'levels' || layer === 'volume');
    button.classList.toggle('active', active && !hideForDemand);
    button.classList.toggle('d-none', hideForDemand);
    button.setAttribute('aria-pressed', active && !hideForDemand ? 'true' : 'false');
  });
  const styleGroup = document.querySelector('.detail-chart-style-tabs');
  if (styleGroup) styleGroup.classList.toggle('d-none', isDemand);
}

function detailSeriesKey(currentData, itemId, metric) {
  return `${historyTrendsKey(currentData)}|${itemId}|${metric}`;
}

async function loadHistoricalItemSeries(currentData, itemId, metric) {
  const key = detailSeriesKey(currentData, itemId, metric);
  const revisionTs = Number(currentData?.created_ts || 0);
  const cached = state.detailSeriesCache[key];
  if (historySeriesCacheIsFresh(cached, revisionTs)) return cached.series;
  if (state.detailSeriesLoading[key]) return state.detailSeriesLoading[key];
  if (historySeriesRetryPending(state.detailSeriesRetryAt, key)) return cached?.series || [];

  const request = (async () => {
    try {
      const params = new URLSearchParams({
        limit: String(HISTORY_SERIES_LIMIT),
        league: currentData.league || byId('live-league')?.value || '',
        category: currentData.category || state.selectedCategory,
        item_id: itemId,
        target: currentData.target || selectedTarget(),
        status: currentData.status || byId('live-status')?.value || 'any',
        metric,
      });
      const response = await fetch(`/api/trade/history/item?${params.toString()}`);
      const data = await response.json();
      if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
      const currentRow = rowsById(currentData).get(itemId);
      const currentValue = metric === 'demand' ? Number(currentRow?.volume) : rateValue(currentRow);
      const currentTs = currentData.category === 'ItemBases'
        ? Number(currentRow?.stored_created_ts || 0)
        : revisionTs;
      const points = [...(data.series || [])];
      if (currentValue > 0 && currentTs > 0) {
        points.push({ created_ts: currentTs, value: currentValue });
      }
      const sortedPoints = points
        .filter(point => point && Number(point.created_ts || 0) > 0)
        .sort((left, right) => Number(left.created_ts || 0) - Number(right.created_ts || 0));
      const seen = new Set();
      const series = sortedPoints
        .map(point => {
          const createdTs = Number(point.created_ts || 0);
          if (seen.has(createdTs)) return null;
          seen.add(createdTs);
          const value = Number(point.value);
          return Number.isFinite(value) && value > 0 ? { ts: createdTs, value } : null;
        })
        .filter(value => value !== null);
      state.detailSeriesCache[key] = { series, revisionTs, fetchedAt: Date.now() };
      delete state.detailSeriesRetryAt[key];
      updateMaxChartDaysFromSeries([series]);
      return series;
    } catch {
      state.detailSeriesRetryAt[key] = Date.now() + HISTORY_SERIES_RETRY_MS;
      return cached?.series || [];
    } finally {
      delete state.detailSeriesLoading[key];
    }
  })();
  state.detailSeriesLoading[key] = request;
  return request;
}

async function loadDemandSeries(currentData, itemId) {
  return loadHistoricalItemSeries(currentData, itemId, 'demand');
}

function historyChartLabels(series) {
  if (!series.length) return [];
  const firstTs = Number(series[0].ts || 0);
  const lastTs = Number(series[series.length - 1].ts || 0);
  const locale = state.lang === 'ru' ? 'ru-RU' : 'en-GB';
  const options = lastTs - firstTs <= 36 * 60 * 60
    ? { hour: '2-digit', minute: '2-digit' }
    : { day: '2-digit', month: '2-digit' };
  const formatter = new Intl.DateTimeFormat(locale, options);
  return series.map(point => formatter.format(new Date(Number(point.ts || 0) * 1000)));
}

function intermediateGridX(points, subdivisions = 4) {
  if (!Array.isArray(points) || points.length < 2 || points.length > 40) return [];
  const lines = [];
  for (let index = 0; index < points.length - 1; index += 1) {
    const left = points[index].x;
    const right = points[index + 1].x;
    for (let step = 1; step < subdivisions; step += 1) {
      lines.push(left + ((right - left) * step) / subdivisions);
    }
  }
  return lines;
}

function normalizedTimedSeries(series, length) {
  if (!Array.isArray(series) || series.length !== length) return [];
  const normalized = series
    .map(point => ({ ts: Number(point.ts || 0), value: Number(point.value) }))
    .filter(point => Number.isFinite(point.ts) && point.ts > 0 && Number.isFinite(point.value) && point.value > 0);
  return normalized.length === length ? normalized : [];
}

function timeGridX(series, leftPad, plotWidth, stepHours = 6) {
  if (series.length < 2) return [];
  const minTs = series[0].ts;
  const maxTs = series[series.length - 1].ts;
  const range = maxTs - minTs;
  if (range <= 0) return [];
  const stepSeconds = stepHours * 3600;
  let cursor = Math.ceil(minTs / stepSeconds) * stepSeconds;
  const lines = [];
  while (cursor < maxTs) {
    if (cursor > minTs) {
      lines.push(leftPad + ((cursor - minTs) / range) * plotWidth);
    }
    cursor += stepSeconds;
  }
  return lines;
}

function timedAxisLabels(points, series) {
  if (!points.length || !series.length) return [];
  const locale = state.lang === 'ru' ? 'ru-RU' : 'en-GB';
  const dayFormatter = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit' });
  const hourFormatter = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' });
  const spanSeconds = series[series.length - 1].ts - series[0].ts;
  const labels = [];
  if (spanSeconds <= 36 * 3600) {
    const step = Math.max(1, Math.ceil((points.length - 1) / 6));
    points.forEach((point, index) => {
      if (index === 0 || index === points.length - 1 || index % step === 0) {
        labels.push({ point, label: hourFormatter.format(new Date(series[index].ts * 1000)) });
      }
    });
    return labels;
  }
  const seenDays = new Set();
  points.forEach((point, index) => {
    const date = new Date(series[index].ts * 1000);
    const key = `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
    if (seenDays.has(key)) return;
    seenDays.add(key);
    labels.push({ point, label: dayFormatter.format(date) });
  });
  const step = Math.max(1, Math.ceil(labels.length / 7));
  return labels.filter((label, index) => index === 0 || index === labels.length - 1 || index % step === 0);
}

let miniChartIdCounter = 0;
let miniChartInteractionsBound = false;

function openTradeEntryPriceFor(itemId, target) {
  const trades = state.account?.trades || [];
  if (!itemId || !trades.length) return null;
  const openMatches = trades.filter(trade => (
    trade
    && String(trade.status || '').toLowerCase() === 'open'
    && String(trade.item_id || '') === String(itemId)
    && (!target || String(trade.entry_currency || '') === String(target))
    && Number(trade.entry_price) > 0
  ));
  if (!openMatches.length) return null;
  const latest = openMatches.sort((a, b) => Number(b.created_ts || b.id || 0) - Number(a.created_ts || a.id || 0))[0];
  return Number(latest.entry_price);
}

function destroyDetailChartEngine() {
  if (state.detailChartEngine && typeof state.detailChartEngine.destroy === 'function') {
    state.detailChartEngine.destroy();
  }
  state.detailChartEngine = null;
}

function detailChartTimestampFormatter(spanSeconds, withTime = true) {
  const locale = state.lang === 'ru' ? 'ru-RU' : 'en-GB';
  if (!withTime) {
    return new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit' });
  }
  if (spanSeconds <= 36 * 3600) {
    return new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' });
  }
  return new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

function chooseCandleBucketSeconds(spanSeconds, pointCount) {
  if (spanSeconds <= 0 || pointCount <= 12) return 0;
  const candidates = [1800, 3600, 7200, 14400, 21600, 28800, 43200, 86400];
  for (const sec of candidates) {
    const estimated = spanSeconds / sec;
    if (estimated <= 64) return sec;
  }
  return 86400;
}

function matchVolumeForBar(barTs, bucketSec, volumeSeries) {
  if (!Array.isArray(volumeSeries) || !volumeSeries.length || !barTs) return null;
  const tolerance = Math.max(bucketSec ? bucketSec * 1.5 : 7200, 7200);
  let bestVal = null;
  let bestDist = Infinity;
  for (let i = 0; i < volumeSeries.length; i += 1) {
    const pt = volumeSeries[i];
    const dist = Math.abs(Number(pt.ts || 0) - barTs);
    if (dist <= tolerance && dist < bestDist && Number.isFinite(Number(pt.value)) && Number(pt.value) > 0) {
      bestDist = dist;
      bestVal = Number(pt.value);
    }
  }
  return bestVal;
}

function buildDetailChartBars(values, options = {}) {
  const data = positiveFiniteValues(values);
  if (data.length < 2) return [];
  const rawList = Array.isArray(options.rawSeries)
    ? options.rawSeries
      .map(pt => ({ ts: Number(pt.ts || 0), value: Number(pt.value) }))
      .filter(pt => Number.isFinite(pt.ts) && pt.ts > 0 && Number.isFinite(pt.value) && pt.value > 0)
      .sort((a, b) => a.ts - b.ts)
    : [];
  const timedSeries = rawList.length >= 2 ? rawList : normalizedTimedSeries(options.series, data.length);
  const volumeSeries = Array.isArray(options.volumeSeries)
    ? options.volumeSeries
      .map(pt => ({ ts: Number(pt.ts || 0), value: Number(pt.value) }))
      .filter(pt => Number.isFinite(pt.ts) && pt.ts > 0 && Number.isFinite(pt.value) && pt.value > 0)
      .sort((a, b) => a.ts - b.ts)
    : [];

  let bars = [];
  if (timedSeries.length >= 2) {
    const minTs = timedSeries[0].ts;
    const maxTs = timedSeries[timedSeries.length - 1].ts;
    const spanSec = Math.max(0, maxTs - minTs);
    const bucketSec = chooseCandleBucketSeconds(spanSec, timedSeries.length);
    if (bucketSec > 0) {
      const buckets = new Map();
      timedSeries.forEach(pt => {
        const key = Math.floor(pt.ts / bucketSec) * bucketSec;
        let bucket = buckets.get(key);
        if (!bucket) {
          bucket = { ts: key, values: [], lastTs: pt.ts };
          buckets.set(key, bucket);
        }
        bucket.values.push(pt.value);
        if (pt.ts > bucket.lastTs) bucket.lastTs = pt.ts;
      });
      const ordered = [...buckets.values()].sort((a, b) => a.ts - b.ts);
      if (ordered.length >= 4) {
        let prevClose = ordered[0].values[0];
        bars = ordered.map((bucket, idx) => {
          const open = idx === 0 ? bucket.values[0] : prevClose;
          const close = bucket.values[bucket.values.length - 1];
          const high = Math.max(open, close, ...bucket.values);
          const low = Math.min(open, close, ...bucket.values);
          prevClose = close;
          return {
            ts: bucket.lastTs || bucket.ts,
            o: open,
            h: high,
            l: low,
            c: close,
            v: matchVolumeForBar(bucket.lastTs || bucket.ts, bucketSec, volumeSeries),
            bucketSec,
          };
        });
      }
    }
    if (!bars.length) {
      let prevClose = timedSeries[0].value;
      bars = timedSeries.map((pt, idx) => {
        const open = idx === 0 ? pt.value : prevClose;
        const close = pt.value;
        prevClose = close;
        return {
          ts: pt.ts,
          o: open,
          h: Math.max(open, close),
          l: Math.min(open, close),
          c: close,
          v: matchVolumeForBar(pt.ts, 3600, volumeSeries),
          bucketSec: 3600,
        };
      });
    }
  } else {
    const nowSec = Math.floor(Date.now() / 1000);
    const spanDays = Math.max(1, Number(options.days || selectedChartDays() || 7));
    const stepSec = Math.max(3600, Math.round((spanDays * 86400) / Math.max(1, data.length - 1)));
    let prevClose = data[0];
    bars = data.map((value, idx) => {
      const open = idx === 0 ? value : prevClose;
      const close = value;
      prevClose = close;
      return {
        ts: nowSec - (data.length - 1 - idx) * stepSec,
        o: open,
        h: Math.max(open, close),
        l: Math.min(open, close),
        c: close,
        v: null,
        bucketSec: stepSec,
      };
    });
  }

  const emaPeriod = Math.max(3, Math.min(9, Math.round(bars.length / 4)));
  const k = 2 / (emaPeriod + 1);
  let ema = bars[0].c;
  bars.forEach((bar, idx) => {
    ema = idx === 0 ? bar.c : bar.c * k + ema * (1 - k);
    bar.ema = ema;
  });
  return bars;
}

function canvasRoundRectPath(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  if (typeof ctx.roundRect === 'function') {
    ctx.roundRect(x, y, w, h, radius);
    return;
  }
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + w - radius, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + radius);
  ctx.lineTo(x + w, y + h - radius);
  ctx.quadraticCurveTo(x + w, y + h, x + w - radius, y + h);
  ctx.lineTo(x + radius, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - radius);
  ctx.lineTo(x, y + radius);
  ctx.quadraticCurveTo(x, y, x + radius, y);
  ctx.closePath();
}

function renderSparkline(values, options = {}) {
  destroyDetailChartEngine();
  const chart = byId('detail-chart');
  const legendBar = byId('detail-chart-legend');
  const ohlcvBar = byId('detail-chart-ohlcv');
  const resetZoomBtn = byId('detail-chart-reset-zoom');
  if (!chart) return;

  const allBars = buildDetailChartBars(values, options);
  if (allBars.length < 2) {
    if (legendBar) legendBar.classList.add('d-none');
    if (resetZoomBtn) resetZoomBtn.classList.add('d-none');
    chart.innerHTML = `<div class="detail-chart-empty">${options.emptyText || t('chartNoData')}</div>`;
    return;
  }

  if (legendBar) legendBar.classList.remove('d-none');
  chart.innerHTML = `<canvas class="detail-chart-canvas" role="img" aria-label="${escapeHtml(options.label || t('priceChartLabel'))}"></canvas>`;
  const canvas = chart.querySelector('canvas');
  if (!canvas) return;

  const isDemand = options.metric === 'demand' || chartMetric() === 'demand';
  const unitText = options.unit ? ` ${options.unit}` : '';
  const medianLevel = !isDemand && Number(options.median) > 0 ? Number(options.median) : null;
  const entryLevel = !isDemand && Number(options.entryPrice) > 0 ? Number(options.entryPrice) : null;

  const localState = {
    bars: allBars,
    zoomCount: null,
    hoverIdx: null,
    dragging: false,
    dragStartIdx: null,
    dragEndIdx: null,
    geom: null,
  };

  const getVisibleBars = () => {
    const count = localState.zoomCount
      ? Math.max(6, Math.min(localState.bars.length, localState.zoomCount))
      : localState.bars.length;
    return localState.bars.slice(-count);
  };

  const updateResetButton = () => {
    if (!resetZoomBtn) return;
    const active = localState.zoomCount !== null || (localState.dragStartIdx !== null && localState.dragEndIdx !== null);
    resetZoomBtn.classList.toggle('d-none', !active);
  };

  const updateOhlcvBar = (bar, visible, formatter) => {
    if (!ohlcvBar || !bar) return;
    const spanSec = visible.length > 1 ? Math.max(0, visible[visible.length - 1].ts - visible[0].ts) : 0;
    const timeText = detailChartTimestampFormatter(spanSec, true).format(new Date(bar.ts * 1000));
    const showCandles = !isDemand && chartStyle() === 'candles';
    const diff = bar.c - bar.o;
    const pct = bar.o > 0 ? (diff / bar.o) * 100 : 0;
    const deltaClass = diff >= 0 ? 'change-up' : 'change-down';
    const volMarkup = Number.isFinite(bar.v) && bar.v > 0
      ? `<span>${escapeHtml(t('chartOhlcVolume'))}: <strong>${escapeHtml(formatAmount(bar.v))}</strong></span>`
      : '';

    if (showCandles) {
      ohlcvBar.innerHTML = [
        `<span>${escapeHtml(t('chartOhlcTime'))}: <strong>${escapeHtml(timeText)}</strong></span>`,
        `<span>${escapeHtml(t('chartOhlcOpen'))}: <strong>${escapeHtml(formatter(bar.o))}</strong></span>`,
        `<span>${escapeHtml(t('chartOhlcHigh'))}: <strong class="change-up">${escapeHtml(formatter(bar.h))}</strong></span>`,
        `<span>${escapeHtml(t('chartOhlcLow'))}: <strong class="change-down">${escapeHtml(formatter(bar.l))}</strong></span>`,
        `<span>${escapeHtml(t('chartOhlcClose'))}: <strong>${escapeHtml(formatter(bar.c))}${escapeHtml(unitText)}</strong></span>`,
        `<span class="${deltaClass}"><strong>${escapeHtml(formatChange(pct))}</strong></span>`,
        volMarkup,
      ].filter(Boolean).join('');
    } else {
      const baseVal = visible[0]?.c || bar.c;
      const winPct = baseVal > 0 ? ((bar.c - baseVal) / baseVal) * 100 : 0;
      const winClass = winPct >= 0 ? 'change-up' : 'change-down';
      ohlcvBar.innerHTML = [
        `<span>${escapeHtml(t('chartOhlcTime'))}: <strong>${escapeHtml(timeText)}</strong></span>`,
        `<span>${escapeHtml(t('chartOhlcValue'))}: <strong>${escapeHtml(formatter(bar.c))}${escapeHtml(unitText)}</strong></span>`,
        `<span class="${winClass}"><strong>${escapeHtml(formatChange(winPct))}</strong></span>`,
        volMarkup,
      ].filter(Boolean).join('');
    }
  };

  const draw = () => {
    const rect = chart.getBoundingClientRect();
    const W = Math.max(280, Math.round(rect.width || chart.clientWidth || 720));
    const H = Math.max(240, Math.round(rect.height || 296));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const visible = getVisibleBars();
    const n = visible.length;
    if (n < 2) return;

    const showVolume = !isDemand && chartLayerEnabled('volume') && visible.some(b => Number.isFinite(b.v) && b.v > 0);
    const showEma = chartLayerEnabled('ema');
    const showLevels = !isDemand && chartLayerEnabled('levels');
    const useCandles = !isDemand && chartStyle() === 'candles';

    const padL = 12;
    const padR = 72;
    const padT = 18;
    const padB = 26;
    const volH = showVolume ? 52 : 0;
    const volGap = showVolume ? 12 : 0;

    const plotL = padL;
    const plotR = W - padR;
    const plotW = Math.max(60, plotR - plotL);
    const priceT = padT;
    const priceB = H - padB - volH - volGap;
    const priceH = Math.max(70, priceB - priceT);
    const volT = priceB + volGap;
    const volB = H - padB;

    let minP = Infinity;
    let maxP = -Infinity;
    let minIdx = 0;
    let maxIdx = 0;
    visible.forEach((b, idx) => {
      if (b.l < visible[minIdx].l) minIdx = idx;
      if (b.h > visible[maxIdx].h) maxIdx = idx;
      if (b.l < minP) minP = b.l;
      if (b.h > maxP) maxP = b.h;
    });
    if (showLevels && medianLevel !== null) {
      minP = Math.min(minP, medianLevel);
      maxP = Math.max(maxP, medianLevel);
    }
    if (showLevels && entryLevel !== null) {
      minP = Math.min(minP, entryLevel);
      maxP = Math.max(maxP, entryLevel);
    }
    const rawSpan = maxP - minP;
    const padVal = rawSpan > 0 ? rawSpan * 0.12 : Math.max(Math.abs(maxP) * 0.05, 0.01);
    minP = Math.max(0, minP - padVal);
    maxP = maxP + padVal;
    const pSpan = maxP - minP || 1;

    const yFmt = chartAmountFormatter(minP, maxP, 5);
    const slotW = plotW / n;
    const xOf = i => plotL + (i + 0.5) * slotW;
    const yOf = p => priceB - ((p - minP) / pSpan) * priceH;

    localState.geom = { plotL, plotR, plotW, priceT, priceB, priceH, volT, volB, slotW, n, visible, xOf, yOf, yFmt };

    // Colors from theme tokens
    const cs = getComputedStyle(document.documentElement);
    const bgCol = cs.getPropertyValue('--c-in').trim() || '#0b1319';
    const s2Col = cs.getPropertyValue('--c-s2').trim() || '#17222b';
    const lnCol = cs.getPropertyValue('--c-ln').trim() || '#22313b';
    const ln2Col = cs.getPropertyValue('--c-ln2').trim() || '#2d3b45';
    const acCol = cs.getPropertyValue('--c-ac').trim() || '#00d19a';
    const txCol = cs.getPropertyValue('--c-tx').trim() || '#e6edf3';
    const muCol = cs.getPropertyValue('--c-mu').trim() || '#91a7b7';
    const okCol = cs.getPropertyValue('--c-ok').trim() || '#25e7a1';
    const badCol = cs.getPropertyValue('--c-bad').trim() || '#ff6b6b';
    const warnCol = cs.getPropertyValue('--c-warn').trim() || '#ffd166';
    const emaCol = '#60a5fa';

    ctx.fillStyle = bgCol;
    ctx.fillRect(0, 0, W, H);

    // Horizontal price grid + Right Y-axis labels
    ctx.font = '500 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
    const ySteps = 5;
    for (let s = 0; s <= ySteps; s += 1) {
      const ratio = s / ySteps;
      const y = Math.round(priceT + ratio * priceH) + 0.5;
      const val = maxP - ratio * pSpan;
      ctx.strokeStyle = 'rgba(145, 167, 183, 0.11)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(plotL, y);
      ctx.lineTo(plotR, y);
      ctx.stroke();

      ctx.fillStyle = muCol;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(yFmt(val), plotR + 7, y);
    }

    // Vertical time grid + Bottom X-axis labels
    const spanSec = Math.max(0, visible[n - 1].ts - visible[0].ts);
    const xFormatter = detailChartTimestampFormatter(spanSec, spanSec <= 48 * 3600);
    const tickCount = Math.max(2, Math.min(7, Math.floor(plotW / 105)));
    const tickStep = Math.max(1, Math.ceil((n - 1) / tickCount));
    for (let i = 0; i < n; i += tickStep) {
      const x = Math.round(xOf(i)) + 0.5;
      ctx.strokeStyle = 'rgba(145, 167, 183, 0.06)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, priceT);
      ctx.lineTo(x, volB);
      ctx.stroke();

      ctx.fillStyle = muCol;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(xFormatter.format(new Date(visible[i].ts * 1000)), x, volB + 7);
    }

    // Axis hairlines
    ctx.strokeStyle = lnCol;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(plotR + 0.5, priceT);
    ctx.lineTo(plotR + 0.5, volB);
    ctx.moveTo(plotL, volB + 0.5);
    ctx.lineTo(plotR, volB + 0.5);
    if (showVolume) {
      ctx.moveTo(plotL, volT - 4.5);
      ctx.lineTo(plotR, volT - 4.5);
    }
    ctx.stroke();

    // Drag-to-measure shaded region
    const hasRange = localState.dragStartIdx !== null
      && localState.dragEndIdx !== null
      && localState.dragStartIdx !== localState.dragEndIdx
      && visible[localState.dragStartIdx]
      && visible[localState.dragEndIdx];
    if (hasRange) {
      const i0 = Math.min(localState.dragStartIdx, localState.dragEndIdx);
      const i1 = Math.max(localState.dragStartIdx, localState.dragEndIdx);
      const x0 = xOf(i0);
      const x1 = xOf(i1);
      const up = visible[i1].c >= visible[i0].c;
      const col = up ? okCol : badCol;
      ctx.fillStyle = up ? 'rgba(37, 231, 161, 0.14)' : 'rgba(255, 107, 107, 0.14)';
      ctx.fillRect(x0, priceT, x1 - x0, priceH);
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(x0, priceT);
      ctx.lineTo(x0, priceB);
      ctx.moveTo(x1, priceT);
      ctx.lineTo(x1, priceB);
      ctx.stroke();
    }

    // Volume histogram pane
    if (showVolume) {
      const maxVol = Math.max(...visible.map(b => Number(b.v || 0))) || 1;
      const barW = Math.max(2, Math.min(14, slotW * 0.62));
      visible.forEach((b, i) => {
        if (!Number.isFinite(b.v) || b.v <= 0) return;
        const up = b.c >= b.o;
        const bh = Math.max(2, (b.v / maxVol) * (volB - volT - 4));
        const isHov = localState.hoverIdx === i;
        ctx.fillStyle = up
          ? (isHov ? 'rgba(37, 231, 161, 0.82)' : 'rgba(37, 231, 161, 0.32)')
          : (isHov ? 'rgba(255, 107, 107, 0.82)' : 'rgba(255, 107, 107, 0.32)');
        ctx.fillRect(xOf(i) - barW / 2, volB - bh, barW, bh);
      });
      ctx.fillStyle = muCol;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'top';
      ctx.fillText(t('chartVolumePaneLabel'), plotR + 7, volT);
    }

    // Main series: OHLC Candles or Smooth Bezier Area
    if (useCandles) {
      const bodyW = Math.max(2.5, Math.min(14, slotW * 0.64));
      visible.forEach((b, i) => {
        const x = xOf(i);
        const up = b.c >= b.o;
        const col = up ? okCol : badCol;
        const yH = yOf(b.h);
        const yL = yOf(b.l);
        const yO = yOf(b.o);
        const yC = yOf(b.c);
        const top = Math.min(yO, yC);
        const hBody = Math.max(2, Math.abs(yC - yO));

        ctx.strokeStyle = col;
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.moveTo(Math.round(x) + 0.5, yH);
        ctx.lineTo(Math.round(x) + 0.5, yL);
        ctx.stroke();

        ctx.fillStyle = col;
        ctx.fillRect(x - bodyW / 2, top, bodyW, hBody);
      });
    } else {
      const grad = ctx.createLinearGradient(0, priceT, 0, priceB);
      grad.addColorStop(0, isDemand ? 'rgba(96, 165, 250, 0.28)' : 'rgba(0, 209, 154, 0.28)');
      grad.addColorStop(1, isDemand ? 'rgba(96, 165, 250, 0.01)' : 'rgba(0, 209, 154, 0.01)');

      ctx.beginPath();
      visible.forEach((b, i) => {
        const x = xOf(i);
        const y = yOf(b.c);
        if (i === 0) ctx.moveTo(x, y);
        else {
          const px = xOf(i - 1);
          const py = yOf(visible[i - 1].c);
          const mx = (px + x) / 2;
          ctx.bezierCurveTo(mx, py, mx, y, x, y);
        }
      });
      ctx.lineTo(xOf(n - 1), priceB);
      ctx.lineTo(xOf(0), priceB);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.beginPath();
      visible.forEach((b, i) => {
        const x = xOf(i);
        const y = yOf(b.c);
        if (i === 0) ctx.moveTo(x, y);
        else {
          const px = xOf(i - 1);
          const py = yOf(visible[i - 1].c);
          const mx = (px + x) / 2;
          ctx.bezierCurveTo(mx, py, mx, y, x, y);
        }
      });
      ctx.strokeStyle = isDemand ? emaCol : acCol;
      ctx.lineWidth = 2.3;
      ctx.stroke();
    }

    // EMA line
    if (showEma) {
      ctx.save();
      ctx.beginPath();
      visible.forEach((b, i) => {
        const x = xOf(i);
        const y = yOf(b.ema);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.strokeStyle = emaCol;
      ctx.lineWidth = 1.45;
      ctx.setLineDash([4, 3]);
      ctx.stroke();
      ctx.restore();
    }

    // Min / Max Peak Callouts
    const drawPeak = (idx, val, isMax) => {
      const label = `${isMax ? t('chartPeakMax') : t('chartPeakMin')} ${yFmt(val)}`;
      ctx.font = '600 10.5px ui-monospace, SFMono-Regular, monospace';
      const tw = ctx.measureText(label).width;
      const x = Math.max(plotL + tw / 2 + 4, Math.min(plotR - tw / 2 - 4, xOf(idx)));
      const y = isMax ? Math.max(priceT + 9, yOf(val) - 9) : Math.min(priceB - 9, yOf(val) + 11);
      ctx.fillStyle = muCol;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, x, y);
    };
    drawPeak(maxIdx, visible[maxIdx].h, true);
    drawPeak(minIdx, visible[minIdx].l, false);

    // Median & User Open Trade Entry reference levels
    if (showLevels && medianLevel !== null) {
      const my = Math.round(yOf(medianLevel)) + 0.5;
      ctx.save();
      ctx.strokeStyle = 'rgba(145, 167, 183, 0.48)';
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.moveTo(plotL, my);
      ctx.lineTo(plotR, my);
      ctx.stroke();
      ctx.restore();

      const mTag = `${t('chartMedianLabel')} ${yFmt(medianLevel)}`;
      ctx.font = '600 10px system-ui, sans-serif';
      const mtw = ctx.measureText(mTag).width + 10;
      canvasRoundRectPath(ctx, plotL + 6, Math.max(priceT + 2, my - 16), mtw, 15, 4);
      ctx.fillStyle = 'rgba(16, 25, 32, 0.86)';
      ctx.fill();
      ctx.fillStyle = muCol;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(mTag, plotL + 11, Math.max(priceT + 9.5, my - 8.5));
    }

    if (showLevels && entryLevel !== null) {
      const ey = Math.round(yOf(entryLevel)) + 0.5;
      ctx.save();
      ctx.strokeStyle = warnCol;
      ctx.lineWidth = 1.25;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(plotL, ey);
      ctx.lineTo(plotR, ey);
      ctx.stroke();
      ctx.restore();

      canvasRoundRectPath(ctx, plotR + 2, ey - 9, padR - 4, 18, 4);
      ctx.fillStyle = 'rgba(255, 209, 102, 0.2)';
      ctx.fill();
      ctx.strokeStyle = warnCol;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = warnCol;
      ctx.font = '700 10.5px ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(yFmt(entryLevel), plotR + 6, ey);

      const lastClose = visible[n - 1].c;
      const pnlPct = ((lastClose - entryLevel) / entryLevel) * 100;
      const tag = `${t('chartEntryLabel')} ${yFmt(entryLevel)} · ${formatChange(pnlPct)}`;
      ctx.font = '600 10.5px system-ui, sans-serif';
      const tw = ctx.measureText(tag).width + 12;
      canvasRoundRectPath(ctx, plotL + 6, Math.max(priceT + 2, ey - 18), tw, 16, 4);
      ctx.fillStyle = s2Col;
      ctx.fill();
      ctx.strokeStyle = 'rgba(255, 209, 102, 0.55)';
      ctx.stroke();
      ctx.fillStyle = pnlPct >= 0 ? okCol : badCol;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(tag, plotL + 12, Math.max(priceT + 10, ey - 10));
    }

    // Contextual clickable GGG event markers strictly inside visible chart window
    localState.eventHotspots = [];
    if (showLevels && state.currencyAnalysis?.signals) {
      const rawEvents = [
        ...(Array.isArray(state.currencyAnalysis.signals.events) ? state.currencyAnalysis.signals.events : []),
        ...(Array.isArray(state.currencyAnalysis.signals.official_news?.items) ? state.currencyAnalysis.signals.official_news.items : []),
      ];
      const minTs = visible[0].ts;
      const maxTs = visible[n - 1].ts;
      const seenDates = new Set();
      rawEvents.forEach(ev => {
        const dateStr = String(ev?.date || '').slice(0, 10);
        if (!dateStr || seenDates.has(dateStr)) return;
        const evTs = Math.floor(Date.parse(`${dateStr}T12:00:00Z`) / 1000);
        if (!Number.isFinite(evTs) || evTs < minTs || evTs > maxTs) return;
        const url = safeExternalUrl(ev?.source_url);
        if (!url) return;
        seenDates.add(dateStr);
        let nearestIdx = 0;
        let bestDist = Infinity;
        for (let i = 0; i < n; i += 1) {
          const dist = Math.abs(visible[i].ts - evTs);
          if (dist < bestDist) {
            bestDist = dist;
            nearestIdx = i;
          }
        }
        const ex = Math.round(xOf(nearestIdx)) + 0.5;
        ctx.save();
        ctx.strokeStyle = 'rgba(255, 209, 102, 0.42)';
        ctx.setLineDash([2, 3]);
        ctx.beginPath();
        ctx.moveTo(ex, priceT);
        ctx.lineTo(ex, priceB);
        ctx.stroke();
        ctx.restore();

        const patchVer = String(ev?.title_en || ev?.title || '').match(/\b\d+\.\d+(?:\.\d+)?[a-z]?\b/i)?.[0];
        const rawTitle = state.lang === 'ru'
          ? (patchVer ? `${t('currencySignalsPatchUpdate')} ${patchVer}` : (ev?.title_ru || t('currencySignalsGggNews')))
          : (ev?.title_en || ev?.title || t('currencySignalsGggNews'));
        const shortTitle = `${String(rawTitle).slice(0, 22)}${String(rawTitle).length > 22 ? '…' : ''} ↗`;
        ctx.font = '600 10px system-ui, sans-serif';
        const tw = ctx.measureText(shortTitle).width + 12;
        const bx = Math.max(plotL + 4, Math.min(plotR - tw - 4, ex - tw / 2));
        const by = priceT + 2;
        const bh = 17;
        canvasRoundRectPath(ctx, bx, by, tw, bh, 4);
        ctx.fillStyle = 'rgba(255, 209, 102, 0.16)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(255, 209, 102, 0.52)';
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.fillStyle = warnCol;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(shortTitle, bx + tw / 2, by + bh / 2 + 0.5);
        localState.eventHotspots.push({ x: bx, y: by, w: tw, h: bh, url });
      });
    }

    // Live current price dashed guide + right Y-axis highlight pill
    const lastBar = visible[n - 1];
    const ly = Math.round(yOf(lastBar.c)) + 0.5;
    const periodUp = lastBar.c >= visible[0].c;
    const liveCol = isDemand ? emaCol : (periodUp ? okCol : badCol);
    ctx.save();
    ctx.strokeStyle = liveCol;
    ctx.globalAlpha = 0.45;
    ctx.setLineDash([2, 3]);
    ctx.beginPath();
    ctx.moveTo(plotL, ly);
    ctx.lineTo(plotR, ly);
    ctx.stroke();
    ctx.restore();

    canvasRoundRectPath(ctx, plotR + 2, ly - 10, padR - 4, 20, 4);
    ctx.fillStyle = liveCol;
    ctx.fill();
    ctx.fillStyle = '#06110e';
    ctx.font = '700 11px ui-monospace, monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(yFmt(lastBar.c), plotR + 6, ly + 0.5);

    // Range measurement pill
    if (hasRange) {
      const i0 = Math.min(localState.dragStartIdx, localState.dragEndIdx);
      const i1 = Math.max(localState.dragStartIdx, localState.dragEndIdx);
      const b0 = visible[i0];
      const b1 = visible[i1];
      const diff = b1.c - b0.c;
      const pct = b0.c > 0 ? (diff / b0.c) * 100 : 0;
      const up = diff >= 0;
      const col = up ? okCol : badCol;
      const hrs = Math.max(1, Math.round((b1.ts - b0.ts) / 3600));
      const dur = hrs >= 24
        ? `${Math.floor(hrs / 24)}${t('chartDaysShort')} ${hrs % 24}${t('chartHoursShort')}`
        : `${hrs}${t('chartHoursShort')}`;
      const sign = diff >= 0 ? '+' : '';
      const line1 = `${sign}${yFmt(diff)}${unitText} (${formatChange(pct)})`;
      const line2 = `${i1 - i0} ${t('chartBarsShort')} · ${dur}`;

      ctx.font = '700 11.5px ui-monospace, monospace';
      const w1 = ctx.measureText(line1).width;
      ctx.font = '500 10.5px system-ui, sans-serif';
      const w2 = ctx.measureText(line2).width;
      const boxW = Math.max(w1, w2) + 22;
      const boxH = 38;
      const midX = (xOf(i0) + xOf(i1)) / 2;
      const bx = Math.max(plotL + 6, Math.min(plotR - boxW - 6, midX - boxW / 2));
      const by = priceT + 14;

      canvasRoundRectPath(ctx, bx, by, boxW, boxH, 7);
      ctx.fillStyle = s2Col;
      ctx.fill();
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.25;
      ctx.stroke();

      ctx.textAlign = 'center';
      ctx.fillStyle = col;
      ctx.font = '700 11.5px ui-monospace, monospace';
      ctx.fillText(line1, bx + boxW / 2, by + 13);
      ctx.fillStyle = muCol;
      ctx.font = '500 10.5px system-ui, sans-serif';
      ctx.fillText(line2, bx + boxW / 2, by + 27);
    }

    // Magnetic Crosshair + Live Axis Pills
    if (localState.hoverIdx !== null && visible[localState.hoverIdx]) {
      const hb = visible[localState.hoverIdx];
      const hx = Math.round(xOf(localState.hoverIdx)) + 0.5;
      const hy = Math.round(yOf(hb.c)) + 0.5;

      ctx.save();
      ctx.strokeStyle = 'rgba(230, 237, 243, 0.35)';
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(hx, priceT);
      ctx.lineTo(hx, volB);
      ctx.moveTo(plotL, hy);
      ctx.lineTo(plotR, hy);
      ctx.stroke();
      ctx.restore();

      ctx.beginPath();
      ctx.arc(hx, hy, 4.2, 0, Math.PI * 2);
      ctx.fillStyle = isDemand ? emaCol : acCol;
      ctx.fill();
      ctx.lineWidth = 1.8;
      ctx.strokeStyle = bgCol;
      ctx.stroke();

      // Right Y-axis crosshair pill
      canvasRoundRectPath(ctx, plotR + 2, hy - 10, padR - 4, 20, 4);
      ctx.fillStyle = s2Col;
      ctx.fill();
      ctx.strokeStyle = ln2Col;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = txCol;
      ctx.font = '700 11px ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(yFmt(hb.c), plotR + 6, hy + 0.5);

      // Bottom X-axis crosshair date pill
      const dtText = detailChartTimestampFormatter(spanSec, true).format(new Date(hb.ts * 1000));
      ctx.font = '600 10.5px ui-monospace, monospace';
      const dtW = ctx.measureText(dtText).width + 14;
      const dtX = Math.max(plotL, Math.min(plotR - dtW, hx - dtW / 2));
      canvasRoundRectPath(ctx, dtX, volB + 3, dtW, 19, 4);
      ctx.fillStyle = s2Col;
      ctx.fill();
      ctx.strokeStyle = ln2Col;
      ctx.stroke();
      ctx.fillStyle = txCol;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(dtText, dtX + dtW / 2, volB + 12.5);
    }

    updateOhlcvBar(visible[localState.hoverIdx ?? (n - 1)], visible, yFmt);
    updateResetButton();
  };

  const idxFromClientX = clientX => {
    const geom = localState.geom;
    if (!geom) return 0;
    const rect = canvas.getBoundingClientRect();
    const x = clientX - rect.left;
    const raw = Math.floor((x - geom.plotL) / geom.slotW);
    return Math.max(0, Math.min(geom.n - 1, raw));
  };

  const hitEventHotspot = (clientX, clientY) => {
    const spots = localState.eventHotspots || [];
    if (!spots.length) return null;
    const rect = canvas.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    return spots.find(spot => x >= spot.x && x <= spot.x + spot.w && y >= spot.y && y <= spot.y + spot.h) || null;
  };

  const onPointerDown = event => {
    if (event.button !== 0 || !localState.geom) return;
    const spot = hitEventHotspot(event.clientX, event.clientY);
    if (spot?.url) {
      window.open(spot.url, '_blank', 'noopener,noreferrer');
      return;
    }
    const idx = idxFromClientX(event.clientX);
    localState.dragging = true;
    localState.dragStartIdx = idx;
    localState.dragEndIdx = idx;
    localState.hoverIdx = idx;
    try { canvas.setPointerCapture(event.pointerId); } catch {}
    draw();
  };

  const onPointerMove = event => {
    if (!localState.geom) return;
    const spot = !localState.dragging ? hitEventHotspot(event.clientX, event.clientY) : null;
    canvas.style.cursor = spot ? 'pointer' : 'crosshair';
    const idx = idxFromClientX(event.clientX);
    localState.hoverIdx = idx;
    if (localState.dragging) {
      localState.dragEndIdx = idx;
    }
    draw();
  };

  const onPointerUp = () => {
    if (!localState.dragging) return;
    localState.dragging = false;
    if (localState.dragStartIdx === localState.dragEndIdx) {
      localState.dragStartIdx = null;
      localState.dragEndIdx = null;
    }
    draw();
  };

  const onPointerLeave = () => {
    if (localState.dragging) return;
    localState.hoverIdx = null;
    draw();
  };

  const onDoubleClick = () => {
    localState.zoomCount = null;
    localState.dragStartIdx = null;
    localState.dragEndIdx = null;
    draw();
  };

  const onWheel = event => {
    if (localState.bars.length <= 8) return;
    event.preventDefault();
    const currentCount = localState.zoomCount || localState.bars.length;
    const step = Math.max(2, Math.round(currentCount * 0.16));
    const next = Math.max(6, Math.min(localState.bars.length, currentCount + (event.deltaY > 0 ? step : -step)));
    localState.zoomCount = next >= localState.bars.length ? null : next;
    localState.dragStartIdx = null;
    localState.dragEndIdx = null;
    draw();
  };

  canvas.addEventListener('pointerdown', onPointerDown);
  canvas.addEventListener('pointermove', onPointerMove);
  canvas.addEventListener('pointerup', onPointerUp);
  canvas.addEventListener('pointerleave', onPointerLeave);
  canvas.addEventListener('dblclick', onDoubleClick);
  canvas.addEventListener('wheel', onWheel, { passive: false });

  let observer = null;
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(() => draw());
    observer.observe(chart);
  }

  state.detailChartEngine = {
    redraw: draw,
    resetZoom: onDoubleClick,
    setVolumeSeries(volSeries) {
      if (!Array.isArray(volSeries) || !volSeries.length) return;
      localState.bars.forEach(bar => {
        bar.v = matchVolumeForBar(bar.ts, bar.bucketSec || 3600, volSeries);
      });
      draw();
    },
    destroy() {
      canvas.removeEventListener('pointerdown', onPointerDown);
      canvas.removeEventListener('pointermove', onPointerMove);
      canvas.removeEventListener('pointerup', onPointerUp);
      canvas.removeEventListener('pointerleave', onPointerLeave);
      canvas.removeEventListener('dblclick', onDoubleClick);
      canvas.removeEventListener('wheel', onWheel);
      if (observer) observer.disconnect();
    },
  };

  draw();
}

let miniChartResizeObserver = null;
let miniChartMutationObserver = null;
let miniChartHydrateQueued = false;

function drawMiniCanvasChart(chartEl, hoverIdx = null) {
  if (!chartEl) return;
  const wrap = chartEl.querySelector('.mini-chart-canvas-wrap');
  const canvas = chartEl.querySelector('canvas.mini-chart-canvas');
  if (!wrap || !canvas) return;

  const rect = wrap.getBoundingClientRect();
  const W = Math.round(rect.width || wrap.clientWidth || 0);
  const H = Math.round(rect.height || wrap.clientHeight || 148);
  if (W < 60 || H < 60) return;

  let meta = chartEl._miniChartMeta;
  if (!meta) {
    try {
      meta = JSON.parse(chartEl.dataset.miniChart || 'null');
      chartEl._miniChartMeta = meta;
    } catch {
      return;
    }
  }
  const pts = meta?.pts;
  if (!Array.isArray(pts) || pts.length < 2) return;

  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
  }
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const cs = getComputedStyle(document.documentElement);
  const bgCol = cs.getPropertyValue('--c-in').trim() || '#0b1319';
  const s2Col = cs.getPropertyValue('--c-s2').trim() || '#17222b';
  const lnCol = cs.getPropertyValue('--c-ln').trim() || '#22313b';
  const ln2Col = cs.getPropertyValue('--c-ln2').trim() || '#2d3b45';
  const txCol = cs.getPropertyValue('--c-tx').trim() || '#e6edf3';
  const muCol = cs.getPropertyValue('--c-mu').trim() || '#91a7b7';
  const okCol = cs.getPropertyValue('--c-ok').trim() || '#25e7a1';
  const badCol = cs.getPropertyValue('--c-bad').trim() || '#ff6b6b';
  const warnCol = cs.getPropertyValue('--c-warn').trim() || '#ffd166';
  const emaCol = '#60a5fa';

  const isUp = meta.up !== false;
  const accent = isUp ? okCol : warnCol;
  const accentRgb = isUp ? '37, 231, 161' : '255, 209, 102';

  const values = pts.map(p => p.v);
  let minP = Math.min(...values);
  let maxP = Math.max(...values);
  let minIdx = 0;
  let maxIdx = 0;
  values.forEach((v, i) => {
    if (v < values[minIdx]) minIdx = i;
    if (v > values[maxIdx]) maxIdx = i;
  });
  const rawSpan = maxP - minP;
  const padVal = rawSpan > 0 ? rawSpan * 0.16 : Math.max(Math.abs(maxP) * 0.05, 0.01);
  minP = Math.max(0, minP - padVal);
  maxP = maxP + padVal;
  const span = maxP - minP || 1;
  const yFmt = chartAmountFormatter(minP, maxP, 4);

  const padL = 8;
  const padR = 58;
  const padT = 16;
  const padB = 22;
  const plotL = padL;
  const plotR = W - padR;
  const plotW = Math.max(40, plotR - plotL);
  const plotT = padT;
  const plotB = H - padB;
  const plotH = Math.max(40, plotB - plotT);
  const n = pts.length;

  const hasTimed = pts.every(p => Number.isFinite(p.ts) && p.ts > 0) && pts[n - 1].ts > pts[0].ts;
  const minTs = hasTimed ? pts[0].ts : 0;
  const tsSpan = hasTimed ? (pts[n - 1].ts - minTs) : 1;

  const coords = pts.map((p, i) => ({
    x: hasTimed
      ? plotL + ((p.ts - minTs) / tsSpan) * plotW
      : plotL + (i / (n - 1)) * plotW,
    y: plotB - ((p.v - minP) / span) * plotH,
    v: p.v,
    lbl: p.lbl,
    shortLbl: p.shortLbl || p.lbl,
  }));
  chartEl._miniChartGeom = { plotL, plotR, plotT, plotB, coords, W, H, yFmt };

  // Clear surface
  ctx.fillStyle = bgCol;
  ctx.fillRect(0, 0, W, H);

  // Horizontal grid + crisp right Y-axis labels
  ctx.font = '500 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
  const ySteps = 3;
  for (let s = 0; s <= ySteps; s += 1) {
    const ratio = s / ySteps;
    const y = Math.round(plotT + ratio * plotH) + 0.5;
    const val = maxP - ratio * span;
    ctx.strokeStyle = 'rgba(145, 167, 183, 0.11)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(plotL, y);
    ctx.lineTo(plotR, y);
    ctx.stroke();

    ctx.fillStyle = muCol;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(yFmt(val), plotR + 6, y);
  }

  // Vertical grid + crisp bottom X-axis labels
  const maxXTicks = Math.max(2, Math.min(5, Math.floor(plotW / 76)));
  const xStep = Math.max(1, Math.ceil((n - 1) / (maxXTicks - 1)));
  ctx.font = '500 10px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
  for (let i = 0; i < n; i += xStep) {
    const c = coords[i];
    const x = Math.round(c.x) + 0.5;
    ctx.strokeStyle = 'rgba(145, 167, 183, 0.06)';
    ctx.beginPath();
    ctx.moveTo(x, plotT);
    ctx.lineTo(x, plotB);
    ctx.stroke();

    ctx.fillStyle = muCol;
    ctx.textAlign = i === 0 ? 'left' : (i >= n - 1 ? 'right' : 'center');
    ctx.textBaseline = 'top';
    ctx.fillText(c.shortLbl, i === 0 ? Math.max(plotL, x) : x, plotB + 5);
  }
  if ((n - 1) % xStep !== 0 && coords[n - 1].x - coords[Math.floor((n - 1) / xStep) * xStep].x > 42) {
    ctx.fillStyle = muCol;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'top';
    ctx.fillText(coords[n - 1].shortLbl, plotR, plotB + 5);
  }

  // Axis hairlines
  ctx.strokeStyle = lnCol;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(plotR + 0.5, plotT);
  ctx.lineTo(plotR + 0.5, plotB);
  ctx.moveTo(plotL, plotB + 0.5);
  ctx.lineTo(plotR, plotB + 0.5);
  ctx.stroke();

  // Smooth Bezier area gradient
  const grad = ctx.createLinearGradient(0, plotT, 0, plotB);
  grad.addColorStop(0, `rgba(${accentRgb}, 0.28)`);
  grad.addColorStop(1, `rgba(${accentRgb}, 0.01)`);

  ctx.beginPath();
  coords.forEach((c, i) => {
    if (i === 0) ctx.moveTo(c.x, c.y);
    else {
      const prev = coords[i - 1];
      const mx = (prev.x + c.x) / 2;
      ctx.bezierCurveTo(mx, prev.y, mx, c.y, c.x, c.y);
    }
  });
  ctx.lineTo(coords[n - 1].x, plotB);
  ctx.lineTo(coords[0].x, plotB);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();

  // Subtle EMA trend line when enough points
  if (n >= 5) {
    const k = 2 / (Math.min(7, Math.max(3, Math.round(n / 3))) + 1);
    let ema = coords[0].v;
    ctx.save();
    ctx.beginPath();
    coords.forEach((c, i) => {
      ema = i === 0 ? c.v : c.v * k + ema * (1 - k);
      const ey = plotB - ((ema - minP) / span) * plotH;
      if (i === 0) ctx.moveTo(c.x, ey);
      else ctx.lineTo(c.x, ey);
    });
    ctx.strokeStyle = 'rgba(96, 165, 250, 0.55)';
    ctx.lineWidth = 1.15;
    ctx.setLineDash([3, 3]);
    ctx.stroke();
    ctx.restore();
  }

  // Smooth Bezier price line
  ctx.beginPath();
  coords.forEach((c, i) => {
    if (i === 0) ctx.moveTo(c.x, c.y);
    else {
      const prev = coords[i - 1];
      const mx = (prev.x + c.x) / 2;
      ctx.bezierCurveTo(mx, prev.y, mx, c.y, c.x, c.y);
    }
  });
  ctx.strokeStyle = accent;
  ctx.lineWidth = 2.1;
  ctx.lineCap = 'round';
  ctx.stroke();

  // Auto Min / Max labels (only when hovering is off)
  if (hoverIdx === null && rawSpan > 0) {
    ctx.font = '600 9.5px ui-monospace, SFMono-Regular, monospace';
    ctx.fillStyle = muCol;
    const drawMiniPeak = (idx, isMax) => {
      const c = coords[idx];
      const lbl = yFmt(c.v);
      const tw = ctx.measureText(lbl).width;
      const x = Math.max(plotL + tw / 2 + 2, Math.min(plotR - tw / 2 - 2, c.x));
      const y = isMax ? Math.max(plotT + 7, c.y - 8) : Math.min(plotB - 7, c.y + 9);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(lbl, x, y);
    };
    drawMiniPeak(maxIdx, true);
    drawMiniPeak(minIdx, false);
  }

  // Dashed current price line + glowing endpoint + right Y-axis live badge
  const lastC = coords[n - 1];
  const ly = Math.round(lastC.y) + 0.5;
  ctx.save();
  ctx.strokeStyle = accent;
  ctx.globalAlpha = 0.42;
  ctx.setLineDash([2, 3]);
  ctx.beginPath();
  ctx.moveTo(plotL, ly);
  ctx.lineTo(plotR, ly);
  ctx.stroke();
  ctx.restore();

  ctx.beginPath();
  ctx.arc(lastC.x, lastC.y, 3.2, 0, Math.PI * 2);
  ctx.fillStyle = accent;
  ctx.fill();

  canvasRoundRectPath(ctx, plotR + 2, ly - 9, padR - 4, 18, 4);
  ctx.fillStyle = accent;
  ctx.fill();
  ctx.fillStyle = '#06110e';
  ctx.font = '700 10.5px ui-monospace, SFMono-Regular, monospace';
  ctx.textAlign = 'left';
  ctx.textBaseline = 'middle';
  ctx.fillText(yFmt(lastC.v), plotR + 6, ly + 0.5);

  // Magnetic Crosshair + Live Axis Pills + Top-left Readout on hover
  if (hoverIdx !== null && coords[hoverIdx]) {
    const hc = coords[hoverIdx];
    const hx = Math.round(hc.x) + 0.5;
    const hy = Math.round(hc.y) + 0.5;

    ctx.save();
    ctx.strokeStyle = 'rgba(230, 237, 243, 0.36)';
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(hx, plotT);
    ctx.lineTo(hx, plotB);
    ctx.moveTo(plotL, hy);
    ctx.lineTo(plotR, hy);
    ctx.stroke();
    ctx.restore();

    ctx.beginPath();
    ctx.arc(hx, hy, 6.5, 0, Math.PI * 2);
    ctx.fillStyle = `rgba(${accentRgb}, 0.24)`;
    ctx.fill();

    ctx.beginPath();
    ctx.arc(hx, hy, 3.6, 0, Math.PI * 2);
    ctx.fillStyle = accent;
    ctx.fill();
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = bgCol;
    ctx.stroke();

    // Right Y-axis crosshair price pill
    canvasRoundRectPath(ctx, plotR + 2, hy - 9, padR - 4, 18, 4);
    ctx.fillStyle = s2Col;
    ctx.fill();
    ctx.strokeStyle = ln2Col;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = txCol;
    ctx.font = '700 10.5px ui-monospace, SFMono-Regular, monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(yFmt(hc.v), plotR + 6, hy + 0.5);

    // Bottom X-axis date pill
    ctx.font = '600 9.5px ui-monospace, SFMono-Regular, monospace';
    const dtw = ctx.measureText(hc.lbl).width + 10;
    const dtx = Math.max(plotL, Math.min(plotR - dtw, hx - dtw / 2));
    canvasRoundRectPath(ctx, dtx, plotB + 2, dtw, 17, 4);
    ctx.fillStyle = s2Col;
    ctx.fill();
    ctx.strokeStyle = ln2Col;
    ctx.stroke();
    ctx.fillStyle = txCol;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(hc.lbl, dtx + dtw / 2, plotB + 10.5);

    // Compact top-left live readout pill inside canvas
    const delta = meta.first > 0 ? ((hc.v - meta.first) / meta.first) * 100 : null;
    const deltaStr = delta !== null ? ` (${formatChange(delta)})` : '';
    const readout = `${hc.lbl} · ${yFmt(hc.v)}${deltaStr}`;
    ctx.font = '600 10.5px ui-monospace, SFMono-Regular, monospace';
    const rw = Math.min(plotW - 8, ctx.measureText(readout).width + 12);
    canvasRoundRectPath(ctx, plotL + 4, plotT + 2, rw, 18, 4);
    ctx.fillStyle = 'rgba(16, 25, 32, 0.92)';
    ctx.fill();
    ctx.strokeStyle = ln2Col;
    ctx.stroke();
    ctx.fillStyle = delta !== null ? (delta >= 0 ? okCol : badCol) : txCol;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(readout, plotL + 10, plotT + 11);
  }
}

function hydrateMiniCanvasCharts() {
  document.querySelectorAll('.advice-chart[data-mini-chart]').forEach(chartEl => {
    const wrap = chartEl.querySelector('.mini-chart-canvas-wrap');
    if (wrap && miniChartResizeObserver && !wrap._miniObserved) {
      wrap._miniObserved = true;
      miniChartResizeObserver.observe(wrap);
    }
    drawMiniCanvasChart(chartEl, null);
  });
}

function scheduleMiniCanvasHydrate() {
  if (miniChartHydrateQueued) return;
  miniChartHydrateQueued = true;
  window.requestAnimationFrame(() => {
    miniChartHydrateQueued = false;
    hydrateMiniCanvasCharts();
  });
}

function bindMiniChartInteractions() {
  if (miniChartInteractionsBound) return;
  miniChartInteractionsBound = true;

  if (typeof ResizeObserver !== 'undefined') {
    miniChartResizeObserver = new ResizeObserver(entries => {
      entries.forEach(entry => {
        const chartEl = entry.target?.closest?.('.advice-chart[data-mini-chart]');
        if (chartEl) drawMiniCanvasChart(chartEl, null);
      });
    });
  }

  if (typeof MutationObserver !== 'undefined' && document.body) {
    miniChartMutationObserver = new MutationObserver(() => scheduleMiniCanvasHydrate());
    miniChartMutationObserver.observe(document.body, { childList: true, subtree: true });
  }

  let activeChart = null;

  document.addEventListener('pointermove', event => {
    const canvas = event.target?.closest?.('.advice-chart[data-mini-chart] canvas.mini-chart-canvas');
    const chartEl = canvas?.closest('.advice-chart[data-mini-chart]') || null;
    if (activeChart && activeChart !== chartEl) {
      drawMiniCanvasChart(activeChart, null);
    }
    activeChart = chartEl;
    if (!chartEl || !canvas) return;

    if (!chartEl._miniChartGeom) drawMiniCanvasChart(chartEl, null);
    const geom = chartEl._miniChartGeom;
    if (!geom?.coords?.length) return;

    const rect = canvas.getBoundingClientRect();
    if (!rect.width) return;
    const x = event.clientX - rect.left;
    let bestIdx = 0;
    let bestDist = Infinity;
    for (let i = 0; i < geom.coords.length; i += 1) {
      const dist = Math.abs(geom.coords[i].x - x);
      if (dist < bestDist) {
        bestDist = dist;
        bestIdx = i;
      }
    }
    drawMiniCanvasChart(chartEl, bestIdx);
  });

  document.addEventListener('pointerleave', () => {
    if (activeChart) {
      drawMiniCanvasChart(activeChart, null);
      activeChart = null;
    }
  });

  document.addEventListener('click', event => {
    const chartEl = event.target?.closest?.('.advice-chart[data-mini-item-id]');
    if (!chartEl) return;
    const itemId = chartEl.dataset.miniItemId;
    if (!itemId) return;
    const itemCategory = chartEl.dataset.miniCategory || '';
    if (itemCategory && itemCategory !== state.selectedCategory && state.categories[itemCategory]) {
      selectCategoryById(itemCategory, itemId);
      return;
    }
    if (findEntry(itemId)) {
      switchMainView('market');
      openItemDetail(itemId);
    }
  });

  scheduleMiniCanvasHydrate();
}

function miniSignalChart(values, basisText, currentValue = null, changeValue = null, options = {}) {
  const data = chartValuesForCurrent(values, currentValue, changeValue);
  if (data.length < 2) {
    return `<aside class="advice-chart empty"><span>${t('noSignalChart')}</span></aside>`;
  }
  const absoluteCurrent = Number(currentValue);
  const canScaleValues = Number.isFinite(absoluteCurrent) && absoluteCurrent > 0 && data.every(value => value > 0);
  const scale = canScaleValues ? absoluteCurrent / data[data.length - 1] : 1;
  const scaledData = data.map(value => value * scale);
  const timedSeries = normalizedTimedSeries(options.series, data.length);
  const displayCurrent = scaledData[scaledData.length - 1];
  const firstValue = scaledData[0];
  const directionClass = displayCurrent >= firstValue ? 'up' : 'down';
  const hasExplicitChange = changeValue !== null && changeValue !== undefined && changeValue !== '' && Number.isFinite(Number(changeValue));
  const change = hasExplicitChange ? Number(changeValue) : (firstValue ? ((displayCurrent - firstValue) / firstValue) * 100 : null);
  const changeLabel = options.changeLabel || t('sevenDayChange');
  const min = Math.min(...scaledData);
  const max = Math.max(...scaledData);
  const yValueFormatter = chartAmountFormatter(min, max, 4);

  const locale = state.lang === 'ru' ? 'ru-RU' : 'en-GB';
  const dateFormatter = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit' });
  const dateTimeFormatter = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  const timeFormatter = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' });
  const spanSec = timedSeries.length >= 2 ? Math.max(0, timedSeries[timedSeries.length - 1].ts - timedSeries[0].ts) : 0;
  const today = new Date();
  const xLabels = Array.isArray(options.xLabels) ? options.xLabels : [];

  const payload = {
    up: displayCurrent >= firstValue,
    first: firstValue,
    current: displayCurrent,
    pts: scaledData.map((value, index) => {
      const ts = timedSeries[index]?.ts || null;
      let lbl = xLabels[index] || '';
      let shortLbl = lbl;
      if (!lbl && ts) {
        const d = new Date(ts * 1000);
        lbl = dateTimeFormatter.format(d);
        shortLbl = spanSec > 0 && spanSec <= 36 * 3600 ? timeFormatter.format(d) : dateFormatter.format(d);
      } else if (!lbl) {
        const d = new Date(today);
        d.setDate(today.getDate() - (scaledData.length - 1 - index));
        lbl = dateFormatter.format(d);
        shortLbl = lbl;
      }
      return { v: value, ts, lbl, shortLbl };
    }),
  };

  const itemIdAttr = options.itemId ? ` data-mini-item-id="${escapeHtml(options.itemId)}"` : '';
  const categoryAttr = options.category ? ` data-mini-category="${escapeHtml(options.category)}"` : '';
  const clickableClass = options.itemId ? ' is-clickable' : '';

  return `
    <aside class="advice-chart ${directionClass}${clickableClass}" data-mini-chart="${escapeHtml(JSON.stringify(payload))}"${itemIdAttr}${categoryAttr}>
      <div class="mini-chart-canvas-wrap">
        <canvas class="mini-chart-canvas" role="img" aria-label="${escapeHtml(t('priceChartLabel'))}"></canvas>
      </div>
      <div class="advice-chart-label"><span>${t('currentPoint')}: ${yValueFormatter(displayCurrent)}</span><span>${escapeHtml(changeLabel)}: ${formatChange(change)}</span></div>
      <div class="advice-chart-basis">${t('signalBasis')}: ${basisText}</div>
    </aside>
  `;
}

function renderAdviceCard(card, contentHtml, chartHtml) {
  const layoutClass = chartHtml ? 'advice-card-layout' : 'advice-card-layout no-chart';
  card.innerHTML = `
    <div class="${layoutClass}">
      <div class="advice-card-content">${contentHtml}</div>
      ${chartHtml || ''}
    </div>
  `;
}

async function renderDetailChart(row, currentData, target, requestItemId) {
  renderDetailChartTabs();
  const metric = chartMetric();
  if (metric === 'demand') {
    setText('detail-chart-title', `${t('chartMetricDemand')} · ${chartPeriodLabel(selectedChartDays(), selectedChartDays())}`);
    byId('detail-note').innerHTML = loadingMarkup(t('loading'));
    try {
      const series = await loadDemandSeries(currentData, row.id);
      if (state.selectedItemId !== requestItemId || chartMetric() !== 'demand') return;
      const latestTs = Number(currentData.created_ts || Date.now() / 1000);
      const cutoffTs = latestTs - selectedChartDays() * 86400;
      const filteredRaw = series.filter(point => Number(point.ts || 0) >= cutoffTs);
      const visibleSeries = hourlyTimedSeries(filteredRaw);
      setText('detail-chart-title', `${t('chartMetricDemand')} · ${chartPeriodLabel(selectedChartDays(), visibleSeries.length)}`);
      renderSparkline(visibleSeries.map(point => point.value), {
        emptyText: t('demandChartNoData'),
        label: t('demandChartLabel'),
        series: visibleSeries,
        rawSeries: filteredRaw,
        metric: 'demand',
      });
      setText('detail-note', `${t('detailDemandSourceNote')} ${t('source')}: ${currentData.source || '-'}.`);
    } catch (error) {
      if (state.selectedItemId !== requestItemId || chartMetric() !== 'demand') return;
      setText('detail-note', error.message || String(error));
      renderSparkline([], { emptyText: t('demandChartNoData'), label: t('demandChartLabel'), metric: 'demand' });
    }
    return;
  }

  const priceValues = limitedChartValues(priceSeriesForRow(row));
  const unit = currencyLabel(target);
  const median = Number(row?.median) > 0 ? Number(row.median) : null;
  const entryPrice = openTradeEntryPriceFor(row.id, target);
  const cachedDemand = state.detailSeriesCache[detailSeriesKey(currentData, row.id, 'demand')]?.series || [];

  const attachAsyncVolume = cutoffTs => {
    if (cachedDemand.length) return;
    loadDemandSeries(currentData, row.id).then(volSeries => {
      if (state.selectedItemId !== requestItemId || chartMetric() !== 'price') return;
      const filteredVol = (volSeries || []).filter(point => Number(point.ts || 0) >= cutoffTs);
      if (filteredVol.length && state.detailChartEngine) {
        state.detailChartEngine.setVolumeSeries(filteredVol);
      }
    }).catch(() => {});
  };

  try {
    byId('detail-note').innerHTML = loadingMarkup(t('loading'));
    const series = await loadHistoricalItemSeries(currentData, row.id, 'price');
    if (state.selectedItemId !== requestItemId || chartMetric() !== 'price') return;
    const latestTs = Number(currentData.created_ts || Date.now() / 1000);
    const cutoffTs = latestTs - selectedChartDays() * 86400;
    const filteredRaw = series.filter(point => Number(point.ts || 0) >= cutoffTs);
    const visibleSeries = hourlyTimedSeries(filteredRaw);
    if (timedSeriesCoversDays(visibleSeries, selectedChartDays()) && visibleSeries.length > priceValues.length) {
      setText('detail-chart-title', `${t('chartMetricPrice')} (${unit}) · ${chartPeriodLabel(selectedChartDays(), visibleSeries.length)}`);
      renderSparkline(visibleSeries.map(point => point.value), {
        emptyText: t('chartNoData'),
        label: t('priceChartLabel'),
        series: visibleSeries,
        rawSeries: filteredRaw,
        volumeSeries: cachedDemand.filter(point => Number(point.ts || 0) >= cutoffTs),
        median,
        entryPrice,
        unit,
        metric: 'price',
      });
      setText('detail-note', `${t('detailSourceNote')} ${t('source')}: ${currentData.source || '-'}.`);
      attachAsyncVolume(cutoffTs);
      return;
    }
  } catch {
    if (state.selectedItemId !== requestItemId || chartMetric() !== 'price') return;
  }

  setText('detail-chart-title', `${t('chartMetricPrice')} (${unit}) · ${chartPeriodLabel(selectedChartDays(), priceValues.length)}`);
  renderSparkline(priceValues, {
    emptyText: t('chartNoData'),
    label: t('priceChartLabel'),
    median,
    entryPrice,
    unit,
    metric: 'price',
    days: selectedChartDays(),
  });
  setText('detail-note', `${t('detailSourceNote')} ${t('source')}: ${currentData.source || '-'}.`);
  if (!state.detailSeriesCache[detailSeriesKey(currentData, row.id, 'price')]) {
    loadHistoricalItemSeries(currentData, row.id, 'price').catch(() => {});
  }
}

function dismissToast(toastId) {
  const idx = state.toasts.findIndex(item => item.id === toastId);
  if (idx === -1) return;
  const [removed] = state.toasts.splice(idx, 1);
  if (removed?.timer) window.clearTimeout(removed.timer);
  renderToasts();
}

function renderToasts() {
  const host = byId('toast-stack');
  if (!host) return;
  host.innerHTML = state.toasts.map((toast, idx) => `
    <div class="sonner-toast tone-${escapeHtml(toast.tone)}" data-index="${idx}" data-toast-id="${toast.id}">
      <div class="sonner-toast-body">
        <span class="sonner-toast-dot" aria-hidden="true"></span>
        <div class="sonner-toast-copy">
          <div class="sonner-toast-title">${escapeHtml(toast.title)}</div>
          ${toast.description ? `<div class="sonner-toast-desc">${escapeHtml(toast.description)}</div>` : ''}
        </div>
        ${toast.actionLabel ? `<button type="button" class="sonner-toast-action" data-toast-action="${toast.id}">${escapeHtml(toast.actionLabel)}</button>` : ''}
        <button type="button" class="sonner-toast-close" data-toast-dismiss="${toast.id}" aria-label="${escapeHtml(t('toastDismiss'))}">×</button>
      </div>
      <div class="sonner-toast-bar"><span style="animation-duration:${toast.duration}ms"></span></div>
    </div>
  `).join('');

  host.querySelectorAll('[data-toast-dismiss]').forEach(btn => {
    btn.addEventListener('click', () => dismissToast(Number(btn.dataset.toastDismiss)));
  });
  host.querySelectorAll('[data-toast-action]').forEach(btn => {
    btn.addEventListener('click', () => {
      const id = Number(btn.dataset.toastAction);
      const item = state.toasts.find(entry => entry.id === id);
      dismissToast(id);
      if (item && typeof item.onAction === 'function') item.onAction();
    });
  });
}

function showToast(title, options = {}) {
  if (!title) return;
  const host = byId('toast-stack');
  if (!host) return;
  const id = ++state.toastSeq;
  const duration = Number(options.duration || 4200);
  const toast = {
    id,
    title: String(title),
    description: options.description ? String(options.description) : '',
    tone: ['ok', 'warn', 'error', 'info'].includes(options.tone) ? options.tone : 'info',
    duration,
    actionLabel: options.actionLabel ? String(options.actionLabel) : '',
    onAction: typeof options.onAction === 'function' ? options.onAction : null,
    timer: null,
  };
  toast.timer = window.setTimeout(() => dismissToast(id), duration);
  state.toasts.unshift(toast);
  while (state.toasts.length > 3) {
    const popped = state.toasts.pop();
    if (popped?.timer) window.clearTimeout(popped.timer);
  }
  renderToasts();
}

function setDetailDrawerOpen(open) {
  const panel = byId('item-detail-panel');
  const backdrop = byId('detail-drawer-backdrop');
  if (!panel) return;
  if (open) {
    panel.classList.remove('d-none');
    panel.style.transform = '';
    if (backdrop) backdrop.classList.remove('d-none');
    document.body.classList.add('detail-drawer-open');
    window.requestAnimationFrame(() => {
      panel.classList.add('is-open');
      state.detailChartEngine?.redraw();
    });
  } else {
    panel.classList.remove('is-open');
    panel.classList.add('d-none');
    panel.style.transform = '';
    if (backdrop) backdrop.classList.add('d-none');
    document.body.classList.remove('detail-drawer-open');
  }
}

function closeItemDetail() {
  const hadSelection = Boolean(state.selectedItemId);
  state.selectedItemId = null;
  destroyDetailChartEngine();
  setDetailDrawerOpen(false);
  if (hadSelection) {
    document.querySelectorAll('#market-results .market-row.active').forEach(row => row.classList.remove('active'));
  }
}

function stepSelectedMarketRow(delta) {
  if (state.mainView !== 'market' || !state.selectedItemId) return false;
  const rows = [...document.querySelectorAll('#market-results tr.market-row[data-item-id]')];
  if (!rows.length) return false;
  const idx = rows.findIndex(row => row.dataset.itemId === state.selectedItemId);
  if (idx === -1) return false;
  const nextRow = rows[(idx + delta + rows.length) % rows.length];
  if (!nextRow?.dataset.itemId) return false;
  openItemDetail(nextRow.dataset.itemId);
  nextRow.scrollIntoView({ block: 'nearest' });
  return true;
}

function bindDetailDrawerEvents() {
  byId('detail-drawer-close')?.addEventListener('click', closeItemDetail);
  byId('detail-drawer-backdrop')?.addEventListener('click', closeItemDetail);

  // Mobile Vaul-style pull-down dismiss on drag handle
  const handle = byId('detail-drawer-handle');
  const panel = byId('item-detail-panel');
  if (handle && panel) {
    let dragStartY = null;
    let dragDy = 0;
    handle.addEventListener('pointerdown', event => {
      if (window.innerWidth > 760) return;
      dragStartY = event.clientY;
      dragDy = 0;
      panel.classList.add('is-dragging');
      try { handle.setPointerCapture(event.pointerId); } catch {}
    });
    handle.addEventListener('pointermove', event => {
      if (dragStartY === null) return;
      dragDy = Math.max(0, event.clientY - dragStartY);
      panel.style.transform = `translateY(${dragDy}px)`;
    });
    handle.addEventListener('pointerup', () => {
      if (dragStartY === null) return;
      panel.classList.remove('is-dragging');
      dragStartY = null;
      if (dragDy > 90) {
        closeItemDetail();
      } else {
        panel.style.transform = '';
      }
    });
  }
}

function cmdkEntries(query) {
  const q = String(query || '').trim().toLowerCase();
  const results = [];

  // 1. Cross-category market items
  const currentEntries = state.categories[state.selectedCategory] || [];
  const itemHits = [];
  if (!q) {
    const catRates = rowsById(state.rates[state.selectedCategory] || {});
    const target = (state.rates[state.selectedCategory] || {}).target || selectedTarget();
    currentEntries.slice(0, 6).forEach(entry => {
      const row = catRates.get(entry.id);
      const priceStr = row && rateValue(row) ? `${formatPriceAmount(rateValue(row))} ${currencyLabel(target)}` : '';
      itemHits.push({
        group: t('cmdkGroupItems'),
        label: entryName(entry),
        meta: priceStr || categoryName(state.categoryMeta.find(c => c.id === state.selectedCategory) || { label: state.selectedCategory }),
        icon: entry.image || '',
        run: () => openItemDetail(entry.id),
      });
    });
  } else {
    for (const meta of state.categoryMeta) {
      const entries = state.categories[meta.id] || [];
      const catRates = rowsById(state.rates[meta.id] || {});
      const target = (state.rates[meta.id] || {}).target || selectedTarget();
      const catLabel = categoryName(meta);
      for (const entry of entries) {
        const ruName = entryName(entry);
        const hay = `${ruName} ${entry.text || ''} ${entry.id || ''} ${catLabel}`.toLowerCase();
        if (!hay.includes(q)) continue;
        const row = catRates.get(entry.id);
        const priceStr = row && rateValue(row) ? `${formatPriceAmount(rateValue(row))} ${currencyLabel(target)}` : '';
        itemHits.push({
          group: t('cmdkGroupItems'),
          label: ruName,
          meta: priceStr ? `${priceStr} · ${catLabel}` : catLabel,
          icon: entry.image || '',
          score: ruName.toLowerCase().startsWith(q) ? 0 : 1,
          run: () => {
            if (state.selectedCategory === meta.id && state.mainView === 'market') {
              openItemDetail(entry.id);
            } else {
              selectCategoryById(meta.id, entry.id);
            }
          },
        });
        if (itemHits.length >= 24) break;
      }
      if (itemHits.length >= 24) break;
    }
    itemHits.sort((a, b) => (a.score ?? 1) - (b.score ?? 1));
  }
  results.push(...itemHits.slice(0, 14));

  // 2. Categories
  state.categoryMeta.forEach(meta => {
    const label = categoryName(meta);
    if (!q || `${label} ${meta.id}`.toLowerCase().includes(q)) {
      results.push({
        group: t('cmdkGroupCategories'),
        label,
        meta: String(meta.count || ''),
        icon: meta.icon || '',
        run: () => selectCategoryById(meta.id),
      });
    }
  });

  // 3. Views & Subviews
  const views = [
    { id: 'market', label: t('marketTab'), run: () => switchMainView('market') },
    { id: 'signals', label: t('signalsTab'), run: () => switchMainView('signals') },
    { id: 'lots', label: t('sellerLotsTab'), run: () => switchMainView('lots') },
    {
      id: 'bases',
      label: t('cmdkActionBaseMarket'),
      run: () => {
        state.lotSubtab = 'bases';
        localStorage.setItem('poe2-lot-subtab', 'bases');
        switchMainView('lots');
      },
    },
    {
      id: 'parser',
      label: t('cmdkActionItemParser'),
      run: () => {
        switchMainView('lots');
        window.setTimeout(() => byId('item-parser-text')?.focus(), 40);
      },
    },
    { id: 'cabinet', label: t('cabinetTab'), run: () => switchMainView('cabinet') },
  ];
  if (accountCanUseAi()) {
    views.push({ id: 'ai', label: t('aiTab'), run: () => switchMainView('ai') });
  }
  if (state.account.user?.is_admin) {
    views.push({ id: 'admin', label: t('adminTab'), run: () => switchMainView('admin') });
  }
  views.forEach(v => {
    if (!q || `${v.label} ${v.id}`.toLowerCase().includes(q)) {
      results.push({ group: t('cmdkGroupViews'), label: v.label, meta: '', run: v.run });
    }
  });

  // 4. Quick actions (target currency, refresh, language)
  const actions = [
    {
      label: t('cmdkActionRefresh'),
      meta: categoryName(state.categoryMeta.find(c => c.id === state.selectedCategory) || { label: state.selectedCategory }),
      run: () => refreshRates(),
    },
    ...['exalted', 'divine', 'chaos'].filter(hasTarget).map(code => ({
      label: `${t('cmdkActionTargetPrefix')}: ${currencyLabel(code)}`,
      meta: code,
      run: () => {
        const sel = byId('target-currency');
        if (sel && sel.value !== code) {
          sel.value = code;
          sel.dispatchEvent(new Event('change'));
          showToast(t('toastTargetChanged'), { description: currencyLabel(code), tone: 'info' });
        }
      },
    })),
    {
      label: t('cmdkActionSwitchLang'),
      meta: state.lang === 'ru' ? 'EN' : 'RU',
      run: () => {
        state.lang = state.lang === 'ru' ? 'en' : 'ru';
        localStorage.setItem('poe2-lang', state.lang);
        applyLanguage();
      },
    },
  ];
  actions.forEach(action => {
    if (!q || `${action.label} ${action.meta}`.toLowerCase().includes(q)) {
      results.push({ group: t('cmdkGroupActions'), ...action });
    }
  });

  return results;
}

function renderCmdkList() {
  const list = byId('cmdk-list');
  const input = byId('cmdk-input');
  if (!list || !input) return;
  const items = cmdkEntries(input.value);
  state.cmdkIndex = Math.max(0, Math.min(state.cmdkIndex, Math.max(0, items.length - 1)));
  if (!items.length) {
    list.innerHTML = `<div class="cmdk-empty">${escapeHtml(t('cmdkEmpty'))}</div>`;
    list._cmdkItems = [];
    return;
  }
  let html = '';
  let lastGroup = '';
  items.forEach((item, index) => {
    if (item.group !== lastGroup) {
      lastGroup = item.group;
      html += `<div class="cmdk-group-label">${escapeHtml(item.group)}</div>`;
    }
    const active = index === state.cmdkIndex;
    html += `
      <button type="button" class="cmdk-item${active ? ' active' : ''}" role="option" aria-selected="${active ? 'true' : 'false'}" data-cmdk-idx="${index}">
        <span class="cmdk-item-main">
          ${item.icon ? `<img class="cmdk-item-icon" src="${escapeHtml(item.icon)}" alt="">` : ''}
          <span class="cmdk-item-label">${escapeHtml(item.label)}</span>
        </span>
        ${item.meta ? `<span class="cmdk-item-meta">${escapeHtml(item.meta)}</span>` : ''}
      </button>
    `;
  });
  list.innerHTML = html;
  list._cmdkItems = items;
  list.querySelectorAll('[data-cmdk-idx]').forEach(btn => {
    btn.addEventListener('click', () => {
      const target = items[Number(btn.dataset.cmdkIdx)];
      closeCmdk();
      if (target && typeof target.run === 'function') target.run();
    });
  });
  list.querySelector('.cmdk-item.active')?.scrollIntoView({ block: 'nearest' });
}

function openCmdk() {
  const modal = byId('cmdk-modal');
  const input = byId('cmdk-input');
  if (!modal || !input) return;
  state.cmdkReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  state.cmdkOpen = true;
  state.cmdkIndex = 0;
  modal.classList.remove('d-none');
  input.value = '';
  renderCmdkList();
  window.setTimeout(() => input.focus(), 15);
}

function closeCmdk() {
  const modal = byId('cmdk-modal');
  if (!modal) return;
  state.cmdkOpen = false;
  modal.classList.add('d-none');
  if (state.cmdkReturnFocus && typeof state.cmdkReturnFocus.focus === 'function') {
    state.cmdkReturnFocus.focus();
  }
  state.cmdkReturnFocus = null;
}

function bindCmdkEvents() {
  byId('cmdk-trigger-btn')?.addEventListener('click', openCmdk);
  byId('cmdk-close-btn')?.addEventListener('click', closeCmdk);
  byId('cmdk-modal')?.addEventListener('click', event => {
    if (event.target === byId('cmdk-modal')) closeCmdk();
  });
  byId('cmdk-input')?.addEventListener('input', () => {
    state.cmdkIndex = 0;
    renderCmdkList();
  });

  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && String(event.key || '').toLowerCase() === 'k') {
      event.preventDefault();
      if (state.cmdkOpen) closeCmdk();
      else openCmdk();
      return;
    }
    if (state.cmdkOpen) {
      const list = byId('cmdk-list');
      const count = list?._cmdkItems?.length || 0;
      if (event.key === 'Escape') {
        event.preventDefault();
        closeCmdk();
      } else if (event.key === 'ArrowDown' && count) {
        event.preventDefault();
        state.cmdkIndex = (state.cmdkIndex + 1) % count;
        renderCmdkList();
      } else if (event.key === 'ArrowUp' && count) {
        event.preventDefault();
        state.cmdkIndex = (state.cmdkIndex - 1 + count) % count;
        renderCmdkList();
      } else if (event.key === 'Enter' && count) {
        event.preventDefault();
        const item = list._cmdkItems[state.cmdkIndex];
        closeCmdk();
        if (item && typeof item.run === 'function') item.run();
      }
      return;
    }
    if (event.key === 'Escape' && state.selectedItemId && state.mainView === 'market') {
      event.preventDefault();
      closeItemDetail();
      return;
    }
    const activeTag = document.activeElement?.tagName;
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(activeTag)) return;
    if (state.selectedItemId && state.mainView === 'market') {
      if (event.key === 'ArrowDown') {
        if (stepSelectedMarketRow(1)) event.preventDefault();
      } else if (event.key === 'ArrowUp') {
        if (stepSelectedMarketRow(-1)) event.preventDefault();
      }
    }
  });
}

async function renderSelectedItemDetail() {
  const panel = byId('item-detail-panel');
  if (!panel || !state.selectedItemId) return;
  const requestItemId = state.selectedItemId;
  const entry = findEntry(state.selectedItemId);
  if (!entry) {
    setDetailDrawerOpen(false);
    return;
  }
  setDetailDrawerOpen(true);
  setText('detail-name', entryName(entry));
  setText('detail-id', entry.id);
  const detailIcon = byId('detail-icon');
  if (entry.image) {
    detailIcon.src = entry.image;
  } else {
    detailIcon.removeAttribute('src');
  }

  const select = byId('detail-target-currency');
  state.detailTarget = select?.value || 'auto';
  const baseRow = currentRowFor(entry.id);
  const target = state.detailTarget === 'auto' ? autoTargetFor(baseRow) : state.detailTarget;
  renderCurrencyElement(byId('detail-target-currency-preview'), target);
  setText('detail-value-target-label', `(${currencyLabel(target)})`);
  setText('detail-median-target-label', `(${currencyLabel(target)})`);
  byId('detail-note').innerHTML = loadingMarkup(t('loading'));
  try {
    const data = await ensureRatesForTarget(target);
    if (state.selectedItemId !== requestItemId) return;
    const row = rowsById(data).get(entry.id) || entry;
    setText('detail-value', `${formatPriceAmount(row.best)} ${currencyLabel(target)}`);
    setText('detail-median', `${formatPriceAmount(row.median)} ${currencyLabel(target)}`);
    setText('detail-volume', formatAmount(row.volume || 0));
    const detailChange = byId('detail-change');
    if (detailChange) {
      detailChange.textContent = formatChange(row.change);
      detailChange.className = Number(row.change) > 0 ? 'change-up' : Number(row.change) < 0 ? 'change-down' : '';
    }
    await renderDetailChart(row, data, target, requestItemId);
  } catch (error) {
    const isDemand = chartMetric() === 'demand';
    renderDetailChartTabs();
    setText('detail-chart-title', isDemand ? t('chartMetricDemand') : t('chartMetricPrice'));
    setText('detail-note', error.message || String(error));
    renderSparkline([], {
      emptyText: isDemand ? t('demandChartNoData') : t('chartNoData'),
      label: isDemand ? t('demandChartLabel') : t('priceChartLabel'),
    });
  }
}

function openItemDetail(itemId) {
  state.selectedItemId = itemId;
  fillDetailTargetSelect();
  renderMarket();
  renderSelectedItemDetail();
}

function allowedMainViews() {
  const views = [...PUBLIC_MAIN_VIEWS];
  if (state.account.user?.is_admin) views.push('admin');
  if (accountCanUseAi()) views.push('ai');
  return views;
}

function categorySidebarPinned() {
  return state.mainView === 'market' || state.mainView === 'signals';
}

function isCategorySidebarOpen() {
  return categorySidebarPinned() || state.categorySidebarOpen;
}

function renderCategorySidebar() {
  const shell = document.querySelector('.app-shell');
  if (!shell) return;
  const pinned = categorySidebarPinned();
  const open = isCategorySidebarOpen();
  shell.classList.toggle('categories-drawer-pinned', pinned);
  shell.classList.toggle('categories-drawer-open', open);
  shell.classList.toggle('categories-drawer-collapsed', !open);
  const toggle = byId('category-sidebar-toggle');
  if (toggle) {
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', open ? t('collapseCategories') : t('expandCategories'));
    toggle.title = open ? t('collapseCategories') : t('expandCategories');
    const icon = toggle.querySelector('.category-sidebar-toggle-icon');
    if (icon) icon.textContent = open ? '‹' : '›';
  }
  const list = byId('category-list');
  if (list) {
    list.setAttribute('aria-hidden', String(!open));
    if ('inert' in list) {
      list.inert = !open;
    }
    list.querySelectorAll('button').forEach(button => {
      button.tabIndex = open ? 0 : -1;
    });
  }
}

function renderMainControls() {
  document.querySelectorAll('[data-main-control-views]').forEach(element => {
    const views = String(element.dataset.mainControlViews || '')
      .split(/\s+/)
      .filter(Boolean);
    element.classList.toggle('view-hidden', !views.includes(state.mainView));
  });
}

function switchMainView(view) {
  state.mainView = allowedMainViews().includes(view) ? view : 'market';
  if (!categorySidebarPinned()) {
    state.categorySidebarOpen = false;
  }
  document.querySelectorAll('.main-view-tab').forEach(button => {
    button.classList.toggle('active', button.dataset.mainTab === state.mainView);
  });
  document.querySelectorAll('[data-main-view]').forEach(element => {
    element.classList.toggle('view-hidden', element.dataset.mainView !== state.mainView);
  });
  if (state.mainView !== 'market') {
    setDetailDrawerOpen(false);
  } else if (state.selectedItemId) {
    setDetailDrawerOpen(true);
  }
  renderMainControls();
  if (state.mainView === 'signals' && state.activeAdviceTab === 'cross') loadCrossCurrencyDeals();
  if (state.mainView === 'lots') {
    renderLotSubtabs();
    if (state.lotSubtab === 'bases') {
      renderBaseMarket();
      if (byId('live-league')?.value && !state.baseMarket && !state.isLoadingBaseMarket) {
        refreshBaseMarket(false);
      }
    } else {
      renderSellerLots();
    }
  }
  if (state.mainView === 'cabinet') renderCabinet();
  if (state.mainView === 'admin') renderAdminPanel();
  if (state.mainView === 'ai') {
    renderAiPanel();
    if (accountCanUseAi() && !state.aiHistory.loaded && !state.aiHistory.isLoading) {
      loadAiHistory().catch(() => {});
    }
  }
  renderCategorySidebar();
  renderMainViewHeader();
  if (window.location.pathname === '/') {
    const params = new URLSearchParams(window.location.search);
    if (state.mainView === 'market' || state.mainView === 'cabinet') {
      params.delete('view');
    } else {
      params.set('view', state.mainView);
    }
    const query = params.toString();
    window.history.replaceState(null, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`);
  }
}

// Signal rendering

function renderAdvice(advice) {
  const panel = byId('advice-panel');
  if (!panel) return;
  state.advice = advice || [];
  panel.classList.remove('d-none');
  renderMarketSignals();
  renderTrendSignals();
  renderOperationSignals();
  renderCrossDeals();
  renderActiveTrades();
  switchAdviceTab(state.activeAdviceTab);
}

function currentSignalRows(options = {}) {
  const minVolume = options.minVolume ?? MARKET_SIGNAL_MIN_VOLUME;
  const categoryRates = state.rates[state.selectedCategory] || {};
  const rateRows = rowsById(categoryRates);
  return (state.categories[state.selectedCategory] || [])
    .map(entry => {
      const row = rateRows.get(entry.id);
      const change = Number(row?.change);
      const volume = Number(row?.volume || 0);
      const value = rateValue(row);
      if (!row || !Number.isFinite(change) || !value || volume < minVolume) return null;
      return { entry, row, change, volume, value, target: categoryRates.target || selectedTarget(), execution: row.execution || null };
    })
    .filter(Boolean);
}

function marketSignalRows() {
  return currentSignalRows({ minVolume: 0 })
    .filter(item => Math.abs(item.change) >= MARKET_SIGNAL_NOTABLE_CHANGE || item.volume > 0);
}

function snapshotRowValue(row) {
  const value = Number(row?.median ?? row?.best);
  return Number.isFinite(value) && value > 0 ? value : null;
}

function buildHistoryTrends(currentData, history) {
  const currentTs = Number(currentData?.created_ts || 0);
  const previous = [...(history || [])]
    .sort((left, right) => Number(right.created_ts || 0) - Number(left.created_ts || 0))
    .find(snapshot => Number(snapshot.created_ts || 0) < currentTs - 0.001);
  if (!previous) return [];
  const previousRows = rowsById(previous);
  return (state.categories[state.selectedCategory] || [])
    .map(entry => {
      const currentRow = rowsById(currentData).get(entry.id);
      const previousRow = previousRows.get(entry.id);
      const currentValue = snapshotRowValue(currentRow);
      const previousValue = snapshotRowValue(previousRow);
      if (!currentValue || !previousValue) return null;
      const delta = currentValue - previousValue;
      const deltaPct = (delta / previousValue) * 100;
      if (!Number.isFinite(deltaPct) || Math.abs(deltaPct) < 2) return null;
      return {
        entry,
        currentRow,
        previousValue,
        currentValue,
        delta,
        deltaPct,
        target: currentData.target || selectedTarget(),
      };
    })
    .filter(Boolean)
    .sort((left, right) => Math.abs(right.deltaPct) - Math.abs(left.deltaPct))
    .slice(0, 12);
}

function historyTrendsKey(data = state.rates[state.selectedCategory] || {}) {
  return [
    data.league || byId('live-league')?.value || '',
    data.category || state.selectedCategory,
    data.target || selectedTarget(),
    data.status || byId('live-status')?.value || 'any',
    data.created_ts || '',
  ].join('|');
}

function liquidityKind(volume) {
  if (volume < MARKET_SIGNAL_MIN_VOLUME) return 'low';
  if (volume < MARKET_SIGNAL_MEDIUM_VOLUME) return 'medium';
  return 'high';
}

function liquidityLabel(volume) {
  const kind = liquidityKind(volume);
  if (kind === 'high') return t('liquidityHigh');
  if (kind === 'medium') return t('liquidityMedium');
  return t('liquidityLow');
}

function riskLabel(item) {
  if (item.volume < MARKET_SIGNAL_MIN_VOLUME) return t('riskHigh');
  if (item.volume < MARKET_SIGNAL_MEDIUM_VOLUME) return t('riskMedium');
  return t('riskLow');
}

function signalSeverity(item, direction) {
  if (item.volume < MARKET_SIGNAL_MIN_VOLUME) return 'watch';
  const strong = Math.abs(item.change) >= MARKET_SIGNAL_STRONG_CHANGE;
  if (direction === 'drop') return strong ? 'weak' : 'watch';
  if (direction === 'rise') return strong ? 'signal' : 'watch';
  return 'watch';
}

function rangePosition(item) {
  const values = priceSeriesForRow(item.row);
  if (Number.isFinite(item.value)) values.push(item.value);
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return null;
  return Math.max(0, Math.min(1, (item.value - min) / (max - min)));
}

function rangePositionLabel(position) {
  if (position === null || position === undefined) return '-';
  if (position <= 0.35) return t('rangeLow');
  if (position >= 0.65) return t('rangeHigh');
  return t('rangeMid');
}

function dealAction(item) {
  if (item.change < 0) {
    return {
      kind: 'buy',
      label: t('dealBuyDip'),
      reason: t('dealBuyDipReason'),
    };
  }
  return {
    kind: 'sell',
    label: t('dealSellMomentum'),
    reason: t('dealSellMomentumReason'),
  };
}

function rangeAlignment(item, position) {
  if (position === null || position === undefined) return 0.9;
  return item.change < 0
    ? 1.15 - Math.min(1, position) * 0.4
    : 0.75 + Math.min(1, position) * 0.4;
}

function scoredDealCandidate(item) {
  const position = rangePosition(item);
  const alignment = rangeAlignment(item, position);
  const changeScore = Math.abs(item.change) * 1.08;
  const volumeScore = Math.log10(item.volume + 1) * 12;
  const score = Math.max(1, Math.min(100, Math.round((changeScore + volumeScore) * alignment)));
  return {
    ...item,
    action: dealAction(item),
    position,
    score,
  };
}

function dealCandidates(rows) {
  return rows
    .filter(item => item.volume >= MARKET_SIGNAL_MIN_VOLUME && Math.abs(item.change) >= MARKET_SIGNAL_NOTABLE_CHANGE)
    .map(scoredDealCandidate)
    .sort((left, right) => right.score - left.score || right.volume - left.volume)
    .slice(0, MARKET_SIGNAL_TOP_CANDIDATES);
}

function dealSeverity(score) {
  if (score >= 75) return 'signal';
  if (score >= 50) return 'weak';
  return 'watch';
}

function renderMarketSignals() {
  const panel = byId('advice-list-market');
  if (!panel) return;
  const rows = marketSignalRows();
  if (!rows.length) {
    panel.innerHTML = `<p class="text-secondary">${t('noMarketSignals')}</p>`;
    return;
  }
  const drops = rows
    .filter(item => item.volume >= MARKET_SIGNAL_MIN_VOLUME && item.change <= -MARKET_SIGNAL_NOTABLE_CHANGE)
    .sort((left, right) => left.change - right.change || right.volume - left.volume)
    .slice(0, 5);
  const rises = rows
    .filter(item => item.volume >= MARKET_SIGNAL_MIN_VOLUME && item.change >= MARKET_SIGNAL_NOTABLE_CHANGE)
    .sort((left, right) => right.change - left.change || right.volume - left.volume)
    .slice(0, 5);
  const lowLiquidity = rows
    .filter(item => item.volume > 0 && item.volume < MARKET_SIGNAL_MIN_VOLUME && Math.abs(item.change) >= MARKET_SIGNAL_STRONG_CHANGE)
    .sort((left, right) => Math.abs(right.change) - Math.abs(left.change))
    .slice(0, 5);
  panel.innerHTML = `
    <p class="text-secondary market-signal-hint">${t('marketSignalsHint')}</p>
    ${renderMarketHealthSection(rows)}
    ${renderMarketDiagnosticsSection()}
    ${renderDealCandidateSection(dealCandidates(rows))}
    ${renderRecipeSignalSection()}
    ${renderHistoryTrendSection()}
    <div class="market-signal-board">
      ${renderMarketSignalGroup(t('marketDrops'), drops, 'drop', t('noMarketDrops'))}
      ${renderMarketSignalGroup(t('marketRises'), rises, 'rise', t('noMarketRises'))}
      ${renderMarketSignalGroup(t('marketLowLiquidity'), lowLiquidity, 'risk', t('noMarketLowLiquidity'))}
    </div>
  `;
}

function renderRecipeSignalSection() {
  const recipes = (state.rates[state.selectedCategory] || {}).recipes || {};
  const opportunities = recipes.opportunities || [];
  const setCosts = recipes.set_costs || [];
  if (!opportunities.length && !setCosts.length && !recipes.known_recipes && !recipes.known_sets) return '';
  return `
    <section class="recipe-signal-section">
      <h3>${t('recipeSignals')}</h3>
      ${opportunities.length
        ? `<div class="recipe-signal-list">${opportunities.slice(0, 8).map(renderRecipeSignal).join('')}</div>`
        : `<p class="text-secondary">${t('noRecipeSignals')}</p>`}
      ${setCosts.length
        ? `<div class="recipe-signal-list">${setCosts.slice(0, 6).map(renderRecipeSetCost).join('')}</div>`
        : ''}
    </section>
  `;
}

function renderRecipeSignal(item) {
  const severity = item.severity || 'watch';
  const rawSourceName = state.lang === 'ru' ? item.source_name_ru : item.source_name_en;
  const rawResultName = state.lang === 'ru' ? item.result_name_ru : item.result_name_en;
  const sourceName = adviceEntryName(item.source, rawSourceName);
  const resultName = adviceEntryName(item.result, rawResultName);
  return `
    <article class="advice-card ${severity}">
      <div class="advice-card-layout no-chart">
        <div class="advice-card-content">
          <div class="advice-title-row"><span class="advice-badge">${severityBadgeLabel(severity)}</span><strong>${escapeHtml(sourceName || item.source)} → ${escapeHtml(resultName || item.result)}</strong></div>
          <p>${item.input_count} × ${escapeHtml(sourceName || item.source)} → ${escapeHtml(resultName || item.result)} · ${t('profit')}: ${formatPriceAmount(item.profit)} ${escapeHtml(currencyLabel(item.target))} (${formatChange(Number(item.margin || 0) * 100)})</p>
          <div class="deal-meta">
            <span>${t('executionQuality')}: ${escapeHtml(executionQualityLabel(item.execution?.quality))}</span>
            <span>${t('minVolume')}: ${formatAmount(item.execution?.volume || 0)}</span>
          </div>
        </div>
      </div>
    </article>
  `;
}

function renderRecipeSetCost(item) {
  const label = state.lang === 'ru' ? item.label_ru : item.label_en;
  const components = (item.components || []).map(component => {
    const rawName = state.lang === 'ru' ? component.source_name_ru : component.source_name_en;
    const name = adviceEntryName(component.source, rawName);
    return `${component.input_count} × ${name || component.source}`;
  });
  return `
    <article class="advice-card watch">
      <div class="advice-card-layout no-chart">
        <div class="advice-card-content">
          <div class="advice-title-row"><span class="advice-badge">${t('recipeEntrySet')}</span><strong>${escapeHtml(label || item.set_id || '-')}</strong></div>
          <p>${t('entrySetCost')}: ${formatPriceAmount(item.set_cost)} ${escapeHtml(currencyLabel(item.target))} · ${escapeHtml(components.join(' + '))}</p>
          <div class="deal-meta">
            <span>${t('executionQuality')}: ${escapeHtml(executionQualityLabel(item.execution?.quality))}</span>
            <span>${t('minVolume')}: ${formatAmount(item.execution?.volume || 0)}</span>
          </div>
        </div>
      </div>
    </article>
  `;
}

function renderMarketHealthSection(rows) {
  const total = (state.categories[state.selectedCategory] || []).length;
  const priced = rows.length;
  const high = rows.filter(item => liquidityKind(item.volume) === 'high').length;
  const medium = rows.filter(item => liquidityKind(item.volume) === 'medium').length;
  const low = rows.filter(item => item.volume > 0 && liquidityKind(item.volume) === 'low').length;
  const strong = rows.filter(item => Math.abs(item.change) >= MARKET_SIGNAL_STRONG_CHANGE).length;
  const executable = rows.filter(item => item.execution?.executable).length;
  const risky = rows.filter(item => (item.execution?.risk_flags || []).length).length;
  return `
    <section class="market-health-grid">
      <div>
        <span class="summary-label">${t('marketCoverage')}</span>
        <strong>${formatAmount(priced)} / ${formatAmount(total)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('executableSignals')}</span>
        <strong>${formatAmount(executable)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('riskyRows')}</span>
        <strong>${formatAmount(risky)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('liquidityHigh')}</span>
        <strong>${formatAmount(high)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('liquidityMedium')}</span>
        <strong>${formatAmount(medium)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('liquidityLow')}</span>
        <strong>${formatAmount(low)}</strong>
      </div>
      <div>
        <span class="summary-label">${t('strongMoves')}</span>
        <strong>${formatAmount(strong)}</strong>
      </div>
    </section>
  `;
}

function freshnessLabel(value) {
  const key = {
    fresh: 'freshnessFresh',
    aging: 'freshnessAging',
    stale: 'freshnessStale',
    missing: 'freshnessMissing',
  }[value || 'missing'];
  return t(key || 'freshnessMissing');
}

function diagnosticWarningLabel(value) {
  const key = {
    stale_snapshot: 'diagnosticStaleSnapshot',
    low_coverage: 'diagnosticLowCoverage',
    source_errors: 'diagnosticSourceErrors',
    many_risky_rows: 'diagnosticManyRiskyRows',
    short_history: 'diagnosticShortHistory',
  }[value || ''];
  return key ? t(key) : riskFlagLabel(value);
}

function backtestActionLabel(value) {
  const key = {
    buy_dip: 'signalBuyDip',
    sell_momentum: 'signalSellMomentum',
  }[value || ''];
  return key ? t(key) : (value || '-');
}

function renderMarketDiagnosticsSamples(samples = []) {
  const items = Array.isArray(samples) ? samples.slice(0, 4) : [];
  if (!items.length) return '';
  return `
    <div class="diagnostic-samples">
      ${items.map(item => {
        const outcomeClass = Number(item.outcome_pct || 0) >= 0 ? 'change-up' : 'change-down';
        return `
          <span>
            ${escapeHtml(item.item_name || item.item_id || '-')}
            · ${escapeHtml(backtestActionLabel(item.action))}
            · <strong class="${outcomeClass}">${formatChange(item.outcome_pct)}</strong>
          </span>
        `;
      }).join('')}
    </div>
  `;
}

function renderMarketDiagnosticsSection() {
  const currentData = state.rates[state.selectedCategory] || {};
  const key = marketDiagnosticsKey(currentData);
  if (state.isLoadingMarketDiagnostics && state.marketDiagnosticsKey === key) {
    return `<section class="market-diagnostics-section">${loadingMarkup(t('marketDiagnosticsLoading'))}</section>`;
  }
  if (state.marketDiagnosticsError && state.marketDiagnosticsKey === key) {
    return `<section class="market-diagnostics-section"><p class="text-secondary">${escapeHtml(state.marketDiagnosticsError)}</p></section>`;
  }
  const diagnostics = state.marketDiagnosticsKey === key ? state.marketDiagnostics : null;
  if (!diagnostics) return '';
  const health = diagnostics.health || {};
  const backtest = diagnostics.backtest || {};
  const warnings = Array.isArray(health.warnings) ? health.warnings : [];
  const successRate = backtest.success_rate === null || backtest.success_rate === undefined ? '-' : `${formatAmount(backtest.success_rate)}%`;
  const averageOutcome = backtest.average_outcome_pct === null || backtest.average_outcome_pct === undefined
    ? '-'
    : formatChange(backtest.average_outcome_pct);
  return `
    <section class="market-diagnostics-section">
      <div class="diagnostics-header">
        <h3>${t('marketDiagnostics')}</h3>
        <small>${t('marketBacktest')}: ${formatAmount(backtest.horizon_hours || 24)} ${t('hoursShort')}</small>
      </div>
      <div class="market-health-grid diagnostics-grid">
        <div>
          <span class="summary-label">${t('marketDataQuality')}</span>
          <strong>${escapeHtml(dataQualityLabel(health.data_quality))}</strong>
        </div>
        <div>
          <span class="summary-label">${t('marketDataAge')}</span>
          <strong>${escapeHtml(formatAgeSeconds(health.age_seconds))}</strong>
          <small>${escapeHtml(freshnessLabel(health.freshness))}</small>
        </div>
        <div>
          <span class="summary-label">${t('marketCoverage')}</span>
          <strong>${formatAmount(health.priced || 0)} / ${formatAmount(health.expected || 0)}</strong>
          <small>${formatAmount(health.coverage_pct || 0)}%</small>
        </div>
        <div>
          <span class="summary-label">${t('marketBacktestEvaluated')}</span>
          <strong>${formatAmount(backtest.evaluated || 0)}</strong>
          <small>${t('marketBacktestPending')}: ${formatAmount(backtest.pending || 0)}</small>
        </div>
        <div>
          <span class="summary-label">${t('marketBacktestSuccess')}</span>
          <strong>${successRate}</strong>
          <small>${formatAmount(backtest.successful || 0)} / ${formatAmount(backtest.evaluated || 0)}</small>
        </div>
        <div>
          <span class="summary-label">${t('marketBacktestOutcome')}</span>
          <strong>${averageOutcome}</strong>
          <small>${t('marketBacktest')}</small>
        </div>
      </div>
      ${warnings.length
        ? `<div class="diagnostic-warning-list"><span>${t('marketDiagnosticsWarnings')}:</span>${warnings.map(item => `<strong>${escapeHtml(diagnosticWarningLabel(item))}</strong>`).join('')}</div>`
        : ''}
      ${Number(backtest.evaluated || 0) ? renderMarketDiagnosticsSamples(backtest.samples || []) : `<p class="text-secondary">${t('backtestNoSignals')}</p>`}
    </section>
  `;
}

function renderHistoryTrendSection() {
  if (state.isLoadingHistoryTrends) {
    return `<section class="history-trend-section"><h3>${t('snapshotTrend')}</h3>${loadingMarkup(t('snapshotTrendLoading'))}</section>`;
  }
  if (!state.historyTrends.length) {
    return '';
  }
  const cheaper = state.historyTrends
    .filter(item => item.deltaPct < 0)
    .sort((left, right) => left.deltaPct - right.deltaPct)
    .slice(0, 4);
  const pricier = state.historyTrends
    .filter(item => item.deltaPct > 0)
    .sort((left, right) => right.deltaPct - left.deltaPct)
    .slice(0, 4);
  if (!cheaper.length && !pricier.length) return '';
  return `
    <section class="history-trend-section">
      <h3>${t('snapshotTrend')}</h3>
      <div class="history-trend-grid">
        ${renderHistoryTrendGroup(t('snapshotCheaper'), cheaper, t('noSnapshotCheaper'))}
        ${renderHistoryTrendGroup(t('snapshotPricier'), pricier, t('noSnapshotPricier'))}
      </div>
    </section>
  `;
}

function renderHistoryTrendGroup(title, items, emptyText) {
  return `
    <div class="history-trend-group">
      <h4>${title}</h4>
      ${items.length ? items.map(renderHistoryTrendItem).join('') : `<p class="text-secondary">${emptyText}</p>`}
    </div>
  `;
}

function renderHistoryTrendItem(item) {
  const changeClass = item.deltaPct > 0 ? 'change-up' : 'change-down';
  return `
    <article class="history-trend-item">
      <strong>${itemTitleMarkup(entryName(item.entry), entryIcon(item.entry))}</strong>
      <span class="${changeClass}">${formatChange(item.deltaPct)}</span>
      <small>${formatPriceAmount(item.previousValue)} → ${formatPriceAmount(item.currentValue)} ${currencyLabel(item.target)}</small>
    </article>
  `;
}

function renderDealCandidateSection(items) {
  return `
    <section class="deal-candidate-section">
      <h3>${t('dealCandidates')}</h3>
      <div class="deal-candidate-grid">
        ${items.length ? items.map(renderDealCandidate).join('') : `<p class="text-secondary">${t('noDealCandidates')}</p>`}
      </div>
    </section>
  `;
}

function renderDealCandidate(item) {
  const changeClass = item.change > 0 ? 'change-up' : 'change-down';
  const severity = dealSeverity(item.score);
  const rangeText = rangePositionLabel(item.position);
  const rangePct = item.position === null || item.position === undefined ? '' : ` (${Math.round(item.position * 100)}%)`;
  return `
    <article class="advice-card ${severity}">
      <div class="deal-candidate-layout">
        <div class="deal-score">
          <span>${t('dealScore')}</span>
          <strong>${item.score}</strong>
        </div>
        <div class="advice-card-content">
          <div class="advice-title-row"><span class="advice-badge">${item.action.label}</span><strong>${itemTitleMarkup(entryName(item.entry), entryIcon(item.entry))}</strong></div>
          <p>${item.action.reason}</p>
          <div class="deal-meta">
            <span>${t('value')}: ${formatPriceAmount(item.value)} ${currencyLabel(item.target)}</span>
            <span>${t('last7days')}: <span class="${changeClass}">${formatChange(item.change)}</span></span>
            <span>${t('volume')}: ${formatAmount(item.volume)}</span>
            <span>${t('riskLabel')}: ${riskLabel(item)}</span>
            <span>${t('rangePosition')}: ${rangeText}${rangePct}</span>
          </div>
        </div>
        ${miniSignalChart(item.row.sparkline || [], t('priceChartBasis'), item.value, item.change, { itemId: item.entry?.id || item.row?.id })}
      </div>
    </article>
  `;
}

function renderMarketSignalGroup(title, items, direction, emptyText) {
  return `
    <section class="market-signal-group">
      <h3>${title}</h3>
      <div class="market-signal-list">
        ${items.length ? items.map(item => renderMarketSignalItem(item, direction)).join('') : `<p class="text-secondary">${emptyText}</p>`}
      </div>
    </section>
  `;
}

function renderMarketSignalItem(item, direction) {
  const changeClass = item.change > 0 ? 'change-up' : 'change-down';
  const severity = signalSeverity(item, direction);
  const badge = direction === 'drop' ? t('priceDrop') : direction === 'rise' ? t('priceRise') : t('riskLabel');
  return `
    <article class="advice-card ${severity}">
      <div class="advice-card-layout compact">
        <div class="advice-card-content">
          <div class="advice-title-row"><span class="advice-badge">${badge}</span><strong>${itemTitleMarkup(entryName(item.entry), entryIcon(item.entry))}</strong></div>
          <p>${formatPriceAmount(item.value)} ${currencyLabel(item.target)} · <span class="${changeClass}">${formatChange(item.change)}</span></p>
          <div class="deal-meta">
            <span>${t('volume')}: ${formatAmount(item.volume)}</span>
            <span>${t('liquidity')}: ${liquidityLabel(item.volume)}</span>
            ${item.row.max_volume_currency ? `<span>${t('tradedFor')}: ${currencyMarkup(item.row.max_volume_currency)}</span>` : ''}
          </div>
        </div>
        ${miniSignalChart(item.row.sparkline || [], t('priceChartBasis'), item.value, item.change, { itemId: item.entry?.id || item.row?.id })}
      </div>
    </article>
  `;
}

function trendSignals(direction) {
  const rows = currentSignalRows().filter(item => direction === 'buy' ? item.change < 0 : item.change > 0);
  return rows.sort((left, right) => {
    const changeOrder = direction === 'buy' ? left.change - right.change : right.change - left.change;
    return changeOrder || right.volume - left.volume;
  }).slice(0, 30);
}

function renderTrendSignals() {
  renderTrendSignalList(byId('advice-list-buy'), trendSignals('buy'), 'buy');
  renderTrendSignalList(byId('advice-list-sell'), trendSignals('sell'), 'sell');
}

function renderTrendSignalList(list, signals, direction) {
  if (!list) return;
  list.innerHTML = '';
  if (!signals.length) {
    list.innerHTML = `<p class="text-secondary">${t(direction === 'buy' ? 'noBuySignals' : 'noSellSignals')}</p>`;
    return;
  }
  signals.forEach(item => {
    const card = document.createElement('article');
    card.className = `advice-card ${direction === 'buy' ? 'weak' : 'signal'}`;
    const badge = direction === 'buy' ? t('priceDrop') : t('priceRise');
    const action = direction === 'buy' ? t('buySignals') : t('sellSignals');
    renderAdviceCard(card, `
      <div class="advice-title-row"><span class="advice-badge">${badge}</span><strong>${itemTitleMarkup(entryName(item.entry), entryIcon(item.entry))}</strong></div>
      <p>${action}: ${formatPriceAmount(item.value)} ${currencyLabel(item.target)} (${formatChange(item.change)})</p>
      <div class="deal-meta"><span>${t('volume')}: ${formatAmount(item.volume)}</span><span>${t('offers')}: ${formatAmount(item.row.offers || 0)}</span></div>
    `, miniSignalChart(item.row.sparkline || [], t('priceChartBasis'), item.value, item.change, { itemId: item.entry?.id || item.row?.id }));
    list.appendChild(card);
  });
}

function severityBadgeLabel(severity) {
  if (severity === 'signal') return t('signalLabel');
  if (severity === 'weak') return t('weakSignalLabel');
  return t('watchLabel');
}

const RECIPE_CATEGORY_LABELS_RU = {
  Delirium: 'Делириум',
  Breach: 'Разлом',
  Fragments: 'Фрагменты',
  Ritual: 'Ритуал',
};

function categoryLabelById(categoryId) {
  if (!categoryId) return '';
  const meta = (state.categoryMeta || []).find(item => item.id === categoryId);
  if (meta) return categoryName(meta);
  if (state.lang === 'ru' && RECIPE_CATEGORY_LABELS_RU[categoryId]) {
    return RECIPE_CATEGORY_LABELS_RU[categoryId];
  }
  return categoryId;
}

function snapshotAgeText(ts) {
  const numeric = Number(ts);
  if (!Number.isFinite(numeric) || numeric <= 0) return '-';
  const age = Math.max(0, Date.now() / 1000 - numeric);
  return formatAgeSeconds(age);
}

function formatExchangeRatePair(rate, fromId, toId) {
  const numeric = Number(rate);
  if (!Number.isFinite(numeric) || numeric <= 0) return '-';
  if (numeric >= 0.1) {
    return `1 ${currencyLabel(fromId)} = ${formatPriceAmount(numeric)} ${currencyLabel(toId)}`;
  }
  const inverse = 1 / numeric;
  return `${formatPriceAmount(inverse)} ${currencyLabel(fromId)} = 1 ${currencyLabel(toId)}`;
}

function opsAllKey() {
  const league = byId('live-league')?.value || '';
  const target = selectedTarget();
  const status = byId('live-status')?.value || 'any';
  return `${league}|all-recipes|${target}|${status}`;
}

function currentCategoryHasModeledRecipes(currentData = state.rates[state.selectedCategory] || {}) {
  const recipes = currentData.recipes || {};
  if (Number(recipes.known_recipes || 0) > 0 || Number(recipes.known_sets || 0) > 0) return true;
  if ((recipes.opportunities || []).length > 0 || (recipes.set_costs || []).length > 0) return true;
  if (OPS_RECIPE_CATEGORIES.includes(state.selectedCategory)) return true;
  return (state.advice || []).some(item => item && item.kind && item.kind !== 'note');
}

function opsEffectiveScope(currentData = state.rates[state.selectedCategory] || {}) {
  const mode = state.opsControls.scope || 'auto';
  if (mode === 'current' || mode === 'all') return mode;
  return currentCategoryHasModeledRecipes(currentData) ? 'current' : 'all';
}

async function loadAllRecipeOperations(force = false) {
  const key = opsAllKey();
  const league = byId('live-league')?.value || '';
  if (!league) return;
  if (!force && state.opsControls.isLoadingAll && state.opsControls.loadingKey === key) {
    return;
  }
  if (!force && state.opsControls.allKey === key && state.opsControls.allData && !state.opsControls.allError) {
    return;
  }
  state.opsControls.abortController?.abort();
  const controller = new AbortController();
  state.opsControls.abortController = controller;
  const requestId = ++state.opsControls.requestId;
  state.opsControls.loadingKey = key;
  state.opsControls.isLoadingAll = true;
  state.opsControls.allError = '';
  if (state.activeAdviceTab === 'ops') renderOperationSignals();
  try {
    const params = new URLSearchParams({
      league,
      category: 'all',
      target: selectedTarget(),
      status: byId('live-status')?.value || 'any',
    });
    const response = await fetch(`/api/trade/recipes?${params.toString()}`, { signal: controller.signal });
    const data = await response.json();
    if (requestId !== state.opsControls.requestId) return;
    if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
    state.opsControls.allData = data;
    state.opsControls.allKey = key;
    state.opsControls.allError = '';
  } catch (error) {
    if (error?.name === 'AbortError' || requestId !== state.opsControls.requestId) return;
    state.opsControls.allError = error.message || String(error);
  } finally {
    if (requestId === state.opsControls.requestId) {
      state.opsControls.isLoadingAll = false;
      state.opsControls.loadingKey = '';
      if (state.activeAdviceTab === 'ops') renderOperationSignals();
    }
  }
}

function renderOperationLadder(item) {
  const steps = Array.isArray(item.chain_steps) ? item.chain_steps : [];
  if (steps.length < 2) return '';
  const nodes = steps.map(step => {
    const rawName = state.lang === 'ru' ? step.name_ru : step.name_en;
    const label = adviceEntryName(step.id, rawName);
    const entry = findAnyEntry(step.id);
    const icon = entryIcon(entry);
    return `
      <span class="ops-ladder-node">
        <span class="ops-ladder-count">${formatAmount(step.count)}×</span>
        ${icon ? `<img src="${escapeHtml(icon)}" alt="">` : ''}
        <span>${escapeHtml(label)}</span>
      </span>
    `;
  }).join('<span class="advice-arrow">→</span>');
  return `
    <div class="ops-ladder">
      <span class="ops-ladder-label">${t('opsChainLadder')}</span>
      <div class="ops-ladder-track">${nodes}</div>
    </div>
  `;
}

function renderOperationCard(item, { showCategory = false, fallbackTs = null } = {}) {
  const severity = item.severity || 'watch';
  const rawSourceName = state.lang === 'ru' ? item.source_name_ru : item.source_name_en;
  const rawResultName = state.lang === 'ru' ? item.result_name_ru : item.result_name_en;
  const sourceName = adviceEntryName(item.source, rawSourceName);
  const resultName = adviceEntryName(item.result, rawResultName);
  const target = item.target || selectedTarget();
  const targetLabel = escapeHtml(currencyLabel(target));
  const craftCost = Number(item.craft_cost);
  const resultValue = Number(item.result_value);
  const profit = Number(item.profit);
  const marginPct = Number(item.margin || 0) * 100;
  const unitCost = Number(item.unit_cost || (Number(item.input_count) > 0 ? craftCost / Number(item.input_count) : 0));
  const profitClass = profit > 0 ? 'change-up' : profit < 0 ? 'change-down' : '';
  const kindLabel = item.kind === 'emotion_path' ? t('opsEmotionKind') : t('opsRecipeKind');
  const categoryChip = showCategory && item.category
    ? `<span class="ops-chip ops-chip-category">${escapeHtml(categoryLabelById(item.category))}</span>`
    : '';
  const stepsCount = Number(item.path_steps || 1);
  const inputPrefix = Number(item.input_count || 1) > 1 ? `<span class="ops-qty-pill">${formatAmount(item.input_count)}×</span>` : '';
  const execution = item.execution || {};
  const riskFlags = (item.risk_flags || execution.risk_flags || []).slice(0, 4);
  const snapTs = item.snapshot_ts || fallbackTs;
  const chartHtml = miniSignalChart(
    item.result_sparkline || [],
    t('opsResultChartNote'),
    item.result_value,
    item.result_change ?? null,
    { itemId: item.result, category: item.category || state.selectedCategory },
  );
  const card = document.createElement('article');
  card.className = `advice-card ops-card ${severity}`;
  renderAdviceCard(
    card,
    `
      <div class="ops-card-head">
        <div class="advice-title-row">
          <span class="advice-badge">${severityBadgeLabel(severity)}</span>
          <span class="ops-chip">${kindLabel}</span>
          ${categoryChip}
          <span class="ops-chip">${formatAmount(stepsCount)} ${t('opsStepsShort')}</span>
        </div>
        <div class="ops-card-path">
          ${inputPrefix}
          <strong>${adviceTitleMarkup(item, sourceName, resultName)}</strong>
        </div>
      </div>
      <div class="ops-kpi-grid">
        <div class="ops-kpi">
          <span>${t('opsCraftCost')}</span>
          <strong>${formatPriceAmount(craftCost)} ${targetLabel}</strong>
          ${unitCost > 0 ? `<small>${formatAmount(item.input_count || 1)} × ${formatPriceAmount(unitCost)} ${t('opsUnitPrice')}</small>` : ''}
        </div>
        <div class="ops-kpi">
          <span>${t('opsResultValue')}</span>
          <strong>${formatPriceAmount(resultValue)} ${targetLabel}</strong>
          <small>${escapeHtml(resultName)}</small>
        </div>
        <div class="ops-kpi">
          <span>${t('profit')}</span>
          <strong class="${profitClass}">${profit > 0 ? '+' : ''}${formatPriceAmount(profit)} ${targetLabel}</strong>
          <small>${t('minVolume')}: ${formatAmount(item.min_volume ?? execution.volume ?? 0)}</small>
        </div>
        <div class="ops-kpi">
          <span>${t('margin')}</span>
          <strong class="${profitClass}">${formatChange(marginPct)}</strong>
          <small>${t('executionQuality')}: ${escapeHtml(executionQualityLabel(execution.quality))}</small>
        </div>
      </div>
      ${renderOperationLadder(item)}
      <div class="ops-card-footer">
        <span class="ops-meta-pill quality-${escapeHtml(execution.quality || 'partial')}">${t('executionQuality')}: ${escapeHtml(executionQualityLabel(execution.quality))}</span>
        ${snapTs ? `<span class="ops-meta-pill">${t('opsSnapshotFreshness')}: ${escapeHtml(snapshotAgeText(snapTs))}</span>` : ''}
        ${riskFlags.map(flag => `<span class="ops-meta-pill is-risk">${escapeHtml(riskFlagLabel(flag))}</span>`).join('')}
      </div>
    `,
    chartHtml,
  );
  return card;
}

function renderOpsEntrySetCard(item, { showCategory = false, fallbackTs = null } = {}) {
  const label = state.lang === 'ru' ? item.label_ru : item.label_en;
  const targetLabel = escapeHtml(currencyLabel(item.target || selectedTarget()));
  const execution = item.execution || {};
  const snapTs = item.snapshot_ts || fallbackTs;
  const componentsHtml = (item.components || []).map(component => {
    const rawName = state.lang === 'ru' ? component.source_name_ru : component.source_name_en;
    const name = adviceEntryName(component.source, rawName);
    const entry = findAnyEntry(component.source);
    const icon = entryIcon(entry);
    return `
      <span class="ops-set-part">
        ${icon ? `<img src="${escapeHtml(icon)}" alt="">` : ''}
        <span>${formatAmount(component.input_count)} × ${escapeHtml(name)}</span>
        <small>${formatPriceAmount(component.cost)} ${targetLabel}</small>
      </span>
    `;
  }).join('');
  return `
    <article class="advice-card ops-set-card watch">
      <div class="advice-card-layout no-chart">
        <div class="advice-card-content">
          <div class="ops-set-head">
            <div class="advice-title-row">
              <span class="advice-badge">${t('recipeEntrySet')}</span>
              ${showCategory && item.category ? `<span class="ops-chip ops-chip-category">${escapeHtml(categoryLabelById(item.category))}</span>` : ''}
              <strong>${escapeHtml(label || item.set_id || '-')}</strong>
            </div>
            <div class="ops-set-total">
              <span>${t('entrySetCost')}</span>
              <strong>${formatPriceAmount(item.set_cost)} ${targetLabel}</strong>
            </div>
          </div>
          <div class="ops-set-parts">${componentsHtml}</div>
          <div class="ops-card-footer">
            <span class="ops-meta-pill quality-${escapeHtml(execution.quality || 'partial')}">${t('executionQuality')}: ${escapeHtml(executionQualityLabel(execution.quality))}</span>
            <span class="ops-meta-pill">${t('minVolume')}: ${formatAmount(item.min_volume ?? execution.volume ?? 0)}</span>
            ${snapTs ? `<span class="ops-meta-pill">${t('opsSnapshotFreshness')}: ${escapeHtml(snapshotAgeText(snapTs))}</span>` : ''}
          </div>
        </div>
      </div>
    </article>
  `;
}

function renderOperationSignals() {
  const container = byId('advice-list-ops');
  if (!container) return;
  const currentData = state.rates[state.selectedCategory] || {};
  const hasCurrentRecipes = currentCategoryHasModeledRecipes(currentData);
  const scope = opsEffectiveScope(currentData);
  const maxSteps = Number(byId('chain-max-steps')?.value || 5);
  const filterMode = state.opsControls.filter || 'profitable';
  const sortMode = state.opsControls.sort || 'rank';

  if (scope === 'all' && state.opsControls.allKey !== opsAllKey() && !state.opsControls.isLoadingAll && !state.opsControls.allError) {
    loadAllRecipeOperations(false);
  }

  const allData = state.opsControls.allKey === opsAllKey() ? state.opsControls.allData : null;
  let rawOps = [];
  let rawSets = [];
  let snapshotTs = currentData.created_ts || null;

  if (scope === 'all' && allData) {
    rawOps = Array.isArray(allData.opportunities) ? allData.opportunities : [];
    rawSets = Array.isArray(allData.set_costs) ? allData.set_costs : [];
    snapshotTs = allData.created_ts || snapshotTs;
  } else if (scope === 'current') {
    const recipes = currentData.recipes || {};
    if (Array.isArray(recipes.opportunities) && recipes.opportunities.length) {
      rawOps = recipes.opportunities;
    } else {
      rawOps = (state.advice || []).filter(item => item && item.kind && item.kind !== 'note');
    }
    rawSets = Array.isArray(recipes.set_costs) ? recipes.set_costs : [];
  }

  const stepFiltered = rawOps.filter(item => Number(item.path_steps || 1) <= maxSteps);
  const filtered = stepFiltered.filter(item => {
    const profit = Number(item.profit || 0);
    const isExecutable = item.execution ? Boolean(item.execution.executable) : Boolean(item.executable !== false);
    if (filterMode === 'executable') return profit > 0 && isExecutable;
    if (filterMode === 'profitable') return profit > 0;
    return true;
  });

  const sorted = [...filtered].sort((left, right) => {
    if (sortMode === 'profit') return Number(right.profit || 0) - Number(left.profit || 0);
    if (sortMode === 'margin') return Number(right.margin || 0) - Number(left.margin || 0);
    return Number(right.rank_score || 0) - Number(left.rank_score || 0)
      || Number(right.margin || 0) - Number(left.margin || 0);
  });

  const executablePositiveCount = stepFiltered.filter(
    item => Number(item.profit || 0) > 0 && (item.execution ? Boolean(item.execution.executable) : true),
  ).length;
  const bestMargin = sorted.length ? Math.max(...sorted.map(item => Number(item.margin || 0) * 100)) : null;

  const autoAllBanner = state.opsControls.scope === 'auto' && !hasCurrentRecipes
    ? `<p class="ops-context-hint">${t('opsNoModeledRecipesHint')}</p>`
    : '';

  const categorySummaryBar = scope === 'all' && Array.isArray(allData?.categories)
    ? `
      <div class="ops-category-pills">
        <span class="ops-category-pills-label">${t('opsAllCategoriesLoaded')}:</span>
        ${allData.categories.map(cat => {
          const countLabel = cat.positive_count > 0
            ? `${formatAmount(cat.positive_count)}`
            : (cat.set_costs_count > 0 ? `${formatAmount(cat.set_costs_count)} ${t('recipeEntrySet').toLowerCase()}` : t('opsCategoryEmptyChip'));
          return `
            <button type="button" class="ops-category-pill${cat.category === state.selectedCategory ? ' active' : ''}${cat.positive_count > 0 ? ' has-profit' : ''}" data-ops-jump-category="${escapeHtml(cat.category)}">
              <span>${escapeHtml(categoryLabelById(cat.category))}</span>
              <small>${escapeHtml(countLabel)}</small>
            </button>
          `;
        }).join('')}
      </div>
    `
    : '';

  container.innerHTML = `
    <div class="ops-toolbar">
      <div class="ops-segmented" role="group" aria-label="${escapeHtml(t('bestOperations'))}">
        <button type="button" class="ops-seg-btn${scope === 'all' ? ' active' : ''}" data-ops-scope="all">${t('opsScopeAll')}</button>
        <button type="button" class="ops-seg-btn${scope === 'current' ? ' active' : ''}" data-ops-scope="current">${t('opsScopeCurrent')}</button>
      </div>
      <div class="ops-toolbar-filters">
        <select id="ops-filter-select" class="form-select form-select-sm" aria-label="${escapeHtml(t('bestOperations'))}">
          <option value="executable"${filterMode === 'executable' ? ' selected' : ''}>${t('opsFilterExecutable')}</option>
          <option value="profitable"${filterMode === 'profitable' ? ' selected' : ''}>${t('opsFilterProfitable')}</option>
          <option value="all"${filterMode === 'all' ? ' selected' : ''}>${t('opsFilterAll')}</option>
        </select>
        <select id="ops-sort-select" class="form-select form-select-sm" aria-label="${escapeHtml(t('opsSortRank'))}">
          <option value="rank"${sortMode === 'rank' ? ' selected' : ''}>${t('opsSortRank')}</option>
          <option value="profit"${sortMode === 'profit' ? ' selected' : ''}>${t('opsSortProfit')}</option>
          <option value="margin"${sortMode === 'margin' ? ' selected' : ''}>${t('opsSortMargin')}</option>
        </select>
      </div>
    </div>
    ${autoAllBanner}
    ${categorySummaryBar}
    ${scope === 'all' && state.opsControls.isLoadingAll ? loadingMarkup(t('opsLoadingAll')) : ''}
    ${scope === 'all' && state.opsControls.allError ? `<div class="alert alert-danger ops-error-box">${escapeHtml(state.opsControls.allError)}</div>` : ''}
    ${(!state.opsControls.isLoadingAll || scope === 'current') ? `
      <div class="ops-summary-strip">
        <div><span>${t('opsTotalFound')}</span><strong>${formatAmount(sorted.length)}</strong></div>
        <div><span>${t('opsExecutableCount')}</span><strong class="${executablePositiveCount > 0 ? 'change-up' : ''}">${formatAmount(executablePositiveCount)}</strong></div>
        <div><span>${t('opsBestMargin')}</span><strong class="${bestMargin && bestMargin > 0 ? 'change-up' : ''}">${bestMargin === null ? '-' : formatChange(bestMargin)}</strong></div>
        <div><span>${t('opsSnapshotFreshness')}</span><strong>${escapeHtml(snapshotAgeText(snapshotTs))}</strong></div>
      </div>
    ` : ''}
    <div id="ops-cards-host" class="advice-list ops-cards-grid"></div>
    ${rawSets.length ? `
      <section class="ops-entry-sets">
        <div class="ops-entry-sets-head">
          <h3>${t('opsEntrySetsTitle')}</h3>
          <p class="text-secondary">${t('opsEntrySetsHint')}</p>
        </div>
        <div class="ops-entry-sets-list">
          ${rawSets.map(item => renderOpsEntrySetCard(item, { showCategory: scope === 'all', fallbackTs: snapshotTs })).join('')}
        </div>
      </section>
    ` : ''}
  `;

  const host = byId('ops-cards-host');
  if (host) {
    if (sorted.length) {
      sorted.forEach(item => {
        host.appendChild(renderOperationCard(item, { showCategory: scope === 'all', fallbackTs: snapshotTs }));
      });
    } else if (!(scope === 'all' && state.opsControls.isLoadingAll)) {
      const emptyKey = rawOps.length ? 'opsEmptyFiltered' : 'noMarketChains';
      host.innerHTML = `<p class="text-secondary ops-empty-msg">${t(emptyKey)}</p>`;
    }
  }

  container.querySelectorAll('[data-ops-scope]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.opsControls.scope = btn.dataset.opsScope;
      if (state.opsControls.scope === 'all') {
        loadAllRecipeOperations(false);
      }
      renderOperationSignals();
    });
  });
  container.querySelectorAll('[data-ops-jump-category]').forEach(btn => {
    btn.addEventListener('click', () => {
      const cat = btn.dataset.opsJumpCategory;
      if (!cat) return;
      state.opsControls.scope = 'current';
      if (cat !== state.selectedCategory && state.categories[cat]) {
        selectCategoryById(cat);
      } else {
        renderOperationSignals();
      }
    });
  });
  byId('ops-filter-select')?.addEventListener('change', event => {
    state.opsControls.filter = event.target.value;
    renderOperationSignals();
  });
  byId('ops-sort-select')?.addEventListener('change', event => {
    state.opsControls.sort = event.target.value;
    renderOperationSignals();
  });
  scheduleMiniCanvasHydrate();
}

function renderActiveTradeOperation(item) {
  return `
    <article class="advice-card watch">
      <div class="advice-card-layout">
        <div class="advice-card-content">
          <div class="advice-title-row"><span class="advice-badge">${t('watchLabel')}</span><strong>${itemTitleMarkup(item.name, item.image)}</strong></div>
          <p>${t('buyFor')} ${formatPriceAmount(item.buy.value)} ${currencyLabel(item.buy.target)} → ${t('sellFor')} ${formatPriceAmount(item.sell.value)} ${currencyLabel(item.sell.target)}</p>
          <div class="deal-meta">
            <span>${t('spread')}: ${formatPriceAmount(item.profit)} ${currencyLabel(selectedTarget())} (${formatChange(item.margin * 100)})</span>
            <span>${t('demandVolume')}: ${formatAmount(item.volume)}</span>
          </div>
        </div>
        ${miniSignalChart(item.sparkline || [], t('priceChartBasis'), item.sell.value)}
      </div>
    </article>
  `;
}

function renderAdviceList(list, advice, emptyText) {
  list.innerHTML = '';
  if (!advice || !advice.length) {
    list.innerHTML = `<p class="text-secondary">${emptyText}</p>`;
    return;
  }
  advice.forEach(item => {
    const card = document.createElement('article');
    const severity = item.severity || item.kind || 'watch';
    card.className = `advice-card ${severity}`;
    const title = severityBadgeLabel(severity);
    const rawSourceName = state.lang === 'ru' ? item.source_name_ru : item.source_name_en;
    const rawResultName = state.lang === 'ru' ? item.result_name_ru : item.result_name_en;
    const sourceName = adviceEntryName(item.source, rawSourceName);
    const resultName = adviceEntryName(item.result, rawResultName);
    const message = adviceMessage(item, sourceName, resultName);
    const titleMarkup = adviceTitleMarkup(item, sourceName, resultName);
    const basis = state.lang === 'ru' ? item.basis_ru : item.basis_en;
    renderAdviceCard(
      card,
      `<div class="advice-title-row"><span class="advice-badge">${title}</span><strong>${titleMarkup}</strong></div><p>${message}</p>`,
      miniSignalChart(item.result_sparkline || [], basis || t('opsResultChartNote'), item.result_value, item.result_change ?? null, { itemId: item.result }),
    );
    list.appendChild(card);
  });
}

function adviceTitleMarkup(item, sourceName, resultName) {
  const sourceEntry = findAnyEntry(item.source);
  const resultEntry = findAnyEntry(item.result);
  if (sourceName && resultName) {
    return `
      <span class="advice-path">
        ${entryIcon(sourceEntry) ? `<img src="${escapeHtml(entryIcon(sourceEntry))}" alt="">` : ''}
        <span>${escapeHtml(sourceName)}</span>
        <span class="advice-arrow">→</span>
        ${entryIcon(resultEntry) ? `<img src="${escapeHtml(entryIcon(resultEntry))}" alt="">` : ''}
        <span>${escapeHtml(resultName)}</span>
      </span>
    `;
  }
  return itemTitleMarkup(sourceName || resultName || '', entryIcon(sourceEntry) || entryIcon(resultEntry));
}

function executionQualityLabel(quality) {
  if (quality === 'good') return t('executionGood');
  if (quality === 'partial') return t('executionPartial');
  if (quality === 'poor') return t('executionPoor');
  return quality || '-';
}

function riskFlagLabel(flag) {
  const labels = {
    missing_price: t('riskMissingPrice'),
    missing_volume: t('riskMissingVolume'),
    missing_listing_count: t('riskMissingListingCount'),
    low_volume: t('riskLowVolume'),
    thin_listings: t('riskThinListings'),
    wide_spread: t('riskWideSpread'),
    large_move_low_volume: t('riskLargeMoveLowVolume'),
    price_fixing_risk: t('riskPriceFixing'),
    sparkline_not_price: t('riskSparklineNotPrice'),
    stale_snapshot: t('riskStaleSnapshot'),
    short_history: t('riskShortHistory'),
    high_volatility: t('riskHighVolatility'),
    no_stock: t('crossRiskNoStock'),
    unknown_stock: t('crossRiskUnknownStock'),
    offline_offer: t('crossRiskOfflineOffer'),
    insufficient_stock: t('crossRiskInsufficientStock'),
    below_min_lot: t('crossRiskBelowMinLot'),
    lot_mismatch: t('crossRiskLotMismatch'),
    thin_orderbook: t('crossRiskThinOrderbook'),
    price_outlier: t('crossRiskPriceOutlier'),
  };
  return labels[flag] || String(flag || '-').replaceAll('_', ' ');
}

function emotionRiskText(item) {
  if (item.execution?.risk_flags?.length) {
    const flags = item.execution.risk_flags.slice(0, 3).map(riskFlagLabel).join('; ');
    return state.lang === 'ru'
      ? `Исполнимость: ${executionQualityLabel(item.execution.quality)}. Риски: ${flags}.`
      : `Execution: ${executionQualityLabel(item.execution.quality)}. Risks: ${flags}.`;
  }
  if (state.lang !== 'ru') {
    if (item.severity === 'signal') return 'Volume is acceptable and margin is meaningful.';
    if (item.low_volume) return 'Low volume: check the order book manually before trading.';
    if (item.severity === 'weak') return 'Estimated profit exists, but check the order book and price freshness.';
    return 'Margin is too small or negative for action.';
  }
  if (item.severity === 'signal') return 'Объем достаточный, маржа заметная.';
  if (item.low_volume) return 'Объем низкий: проверь стакан вручную перед сделкой.';
  if (item.severity === 'weak') return 'Есть расчетная прибыль, но проверь стакан и свежесть цены.';
  return 'Маржа слишком мала или отрицательная для действия.';
}

function adviceMessage(item, sourceName, resultName) {
  if (item.kind === 'emotion_path' && sourceName && resultName) {
    const target = currencyLabel(item.target);
    if (state.lang === 'ru') {
      return `${item.input_count} × ${sourceName} → ${resultName} (${item.path_steps} шаг.): прибыль ${formatPriceAmount(item.profit)} ${target}, маржа ${formatChange(item.margin * 100)}, минимальный объем ${formatAmount(item.min_volume)}. ${emotionRiskText(item)}`;
    }
    const stepLabel = item.path_steps === 1 ? 'step' : 'steps';
    return `${item.input_count} x ${sourceName} -> ${resultName} (${item.path_steps} ${stepLabel}): profit ${formatPriceAmount(item.profit)} ${target}, margin ${formatChange(item.margin * 100)}, minimum volume ${formatAmount(item.min_volume)}. ${emotionRiskText(item)}`;
  }
  return state.lang === 'ru' ? item.message_ru : item.message_en;
}

function crossSelectableCurrencies() {
  const entries = state.categories.Currency || [];
  const availableIds = new Set(entries.map(entry => entry.id).filter(Boolean));
  const ordered = [];
  const base = selectedTarget();
  const pushUnique = id => {
    if (!id || ordered.includes(id)) return;
    if (availableIds.size && !availableIds.has(id)) return;
    ordered.push(id);
  };
  pushUnique(base);
  CROSS_LIQUID_CANDIDATES.forEach(pushUnique);
  const currencyRates = state.rates.Currency?.rows || [];
  [...currencyRates]
    .filter(row => Number(row?.volume || 0) > 0)
    .sort((left, right) => Number(right.volume || 0) - Number(left.volume || 0))
    .slice(0, 12)
    .forEach(row => pushUnique(row.id));
  if (!ordered.length) {
    availableTargetIds().forEach(id => {
      if (id && !ordered.includes(id)) ordered.push(id);
    });
  }
  return ordered.slice(0, 12);
}

function crossPresetTargets(preset) {
  const selectable = crossSelectableCurrencies();
  const base = selectedTarget();
  if (preset === 'liquid') {
    const list = [base, ...selectable.filter(id => id !== base)].filter(Boolean);
    return list.slice(0, Math.min(6, CROSS_MAX_TARGETS));
  }
  const core = [base, ...availableTargetIds().filter(id => id !== base)].filter(Boolean);
  return core.slice(0, Math.min(3, CROSS_MAX_TARGETS));
}

function crossSelectedTargets() {
  const base = selectedTarget();
  const selectable = new Set(crossSelectableCurrencies());
  const raw = Array.isArray(state.crossControls.targets) && state.crossControls.targets.length
    ? state.crossControls.targets
    : crossPresetTargets(state.crossControls.preset || 'core');
  const ordered = [];
  if (base) ordered.push(base);
  raw.forEach(id => {
    if (!id || ordered.includes(id)) return;
    if (selectable.size && !selectable.has(id)) return;
    if (ordered.length < CROSS_MAX_TARGETS) ordered.push(id);
  });
  return ordered;
}

function syncChainDepthControl(tab = state.activeAdviceTab) {
  const control = byId('chain-depth-control');
  const select = byId('chain-max-steps');
  if (!control || !select) return;
  const visible = tab === 'ops' || tab === 'cross';
  control.classList.toggle('d-none', !visible);
  if (!visible) return;
  const currentVal = Number(select.value || 5);
  const minVal = tab === 'cross' ? 2 : 1;
  const maxVal = tab === 'cross'
    ? Math.max(2, Math.min(5, crossSelectedTargets().length || 3))
    : 5;
  const desired = Math.max(minVal, Math.min(maxVal, Number.isFinite(currentVal) ? currentVal : maxVal));
  const options = [];
  for (let value = minVal; value <= maxVal; value += 1) {
    options.push(`<option value="${value}"${value === desired ? ' selected' : ''}>${value}</option>`);
  }
  select.innerHTML = options.join('');
  select.value = String(desired);
}

function switchAdviceTab(tab) {
  state.activeAdviceTab = tab;
  document.querySelectorAll('.advice-tab').forEach(button => {
    button.classList.toggle('active', button.dataset.adviceTab === tab);
  });
  ['market', 'buy', 'sell', 'ops', 'active', 'cross'].forEach(name => {
    byId(`advice-list-${name}`)?.classList.toggle('d-none', name !== tab);
  });
  syncChainDepthControl(tab);
  if (tab === 'ops') renderOperationSignals();
  if (tab === 'active') loadActiveTrades();
  if (tab === 'cross') loadCrossCurrencyDeals();
}

function renderCrossCycleCard(cycle, { isNear = false, expanded = false } = {}) {
  const baseId = cycle.route?.[0] || selectedTarget();
  const baseLabel = escapeHtml(currencyLabel(baseId));
  const severity = isNear ? 'watch' : (cycle.severity || 'watch');
  const marginPct = Number(cycle.margin || 0) * 100;
  const rawMarginPct = Number((cycle.raw_margin ?? cycle.margin) || 0) * 100;
  const marginClass = marginPct > 0 ? 'change-up' : marginPct < 0 ? 'change-down' : '';
  const maxStart = Number(cycle.max_start_amount ?? cycle.min_volume ?? 0);
  const minStart = Number(cycle.min_start_amount ?? 1);
  const estProfit = Number(cycle.sample_profit ?? cycle.profit ?? 0);
  const leftovers = Array.isArray(cycle.leftovers) ? cycle.leftovers : [];
  const riskFlags = Array.isArray(cycle.risk_flags) ? cycle.risk_flags : [];
  const reliabilityLabel = !cycle.executable
    ? t('crossNotExecutable')
    : (riskFlags.length ? t('crossExecutableWarn') : t('crossExecutableOk'));
  const reliabilityClass = !cycle.executable ? 'change-down' : (riskFlags.length ? '' : 'change-up');
  const routeHtml = (cycle.route || []).map(currencyMarkup).join('<span class="advice-arrow">→</span>');
  const stepRows = (cycle.steps || []).map((step, index) => {
    const stepIn = Number(step.sample_amount_in || 0);
    const stepOut = Number(step.sample_amount_out || 0);
    const rateText = formatExchangeRatePair(step.effective_rate || step.rate, step.from, step.to);
    const secondRateText = step.second_best_rate
      ? ` · ${t('crossSecondRateLabel')}: ${formatExchangeRatePair(step.second_best_rate, step.from, step.to)}`
      : '';
    const stockText = step.stock_known === false || step.available_from === null || step.available_from === undefined
      ? t('crossRiskUnknownStock')
      : `${formatPriceAmount(step.available_from)} ${escapeHtml(currencyLabel(step.from))}`;
    return `
      <div class="cross-step-row">
        <span class="cross-step-index">${t('step')} ${index + 1}</span>
        <div class="cross-step-flow">
          <span class="cross-step-side">
            <small>${t('crossGiveLabel')}</small>
            <strong>${stepIn > 0 ? formatPriceAmount(stepIn) : '-'}</strong>
            <span class="cross-currency-inline">${currencyMarkup(step.from)}</span>
          </span>
          <span class="advice-arrow">→</span>
          <span class="cross-step-side">
            <small>${t('crossGetLabel')}</small>
            <strong>${stepOut > 0 ? formatPriceAmount(stepOut) : '-'}</strong>
            <span class="cross-currency-inline">${currencyMarkup(step.to)}</span>
          </span>
        </div>
        <div class="cross-step-meta">
          <span>${t('exchangeRate')}: ${escapeHtml(rateText)}${escapeHtml(secondRateText)}</span>
          <span>${t('crossStockLabel')}: ${stockText} · ${t('offers')}: ${formatAmount(step.offer_count || 0)}</span>
        </div>
      </div>
    `;
  }).join('');

  const leftoverPills = leftovers
    .filter(item => Number(item?.amount || 0) > 0)
    .map(item => `<span class="ops-meta-pill">${t('crossLeftoverLabel')}: ${formatPriceAmount(item.amount)} ${escapeHtml(currencyLabel(item.currency))}</span>`)
    .join('');

  const card = document.createElement('article');
  card.className = `advice-card cross-cycle-card ${severity}`;
  renderAdviceCard(card, `
    <div class="cross-card-head">
      <div class="advice-title-row">
        <span class="advice-badge">${severityBadgeLabel(severity)}</span>
        <span class="ops-chip">${formatAmount(cycle.step_count || (cycle.steps || []).length)} ${t('opsStepsShort')}</span>
        <strong class="advice-path">${routeHtml}</strong>
      </div>
    </div>
    <div class="cross-kpi-grid">
      <div class="ops-kpi">
        <span>${t('crossNetMargin')}</span>
        <strong class="${marginClass}">${formatChange(marginPct)}</strong>
        <small>${t('crossRawMargin')}: ${formatChange(rawMarginPct)}</small>
      </div>
      <div class="ops-kpi">
        <span>${t('crossMaxStart')}</span>
        <strong>${maxStart > 0 ? `${formatPriceAmount(maxStart)} ${baseLabel}` : '-'}</strong>
        <small>${t('crossMinLot')}: ${formatPriceAmount(minStart)} ${baseLabel}</small>
      </div>
      <div class="ops-kpi">
        <span>${t('crossEstProfit')}</span>
        <strong class="${estProfit > 0 ? 'change-up' : estProfit < 0 ? 'change-down' : ''}">${estProfit > 0 ? '+' : ''}${formatPriceAmount(estProfit)} ${baseLabel}</strong>
        <small>${t('start')}: ${formatPriceAmount(cycle.sample_start_amount || minStart)} ${baseLabel}</small>
      </div>
      <div class="ops-kpi">
        <span>${t('crossReliability')}</span>
        <strong class="${reliabilityClass}">${escapeHtml(reliabilityLabel)}</strong>
        ${cycle.min_offers !== null && cycle.min_offers !== undefined ? `<small>${t('offers')}: ≥ ${formatAmount(cycle.min_offers)}</small>` : ''}
      </div>
    </div>
    ${(riskFlags.length || leftoverPills) ? `
      <div class="ops-card-footer">
        ${riskFlags.map(flag => `<span class="ops-meta-pill is-risk">${escapeHtml(riskFlagLabel(flag))}</span>`).join('')}
        ${leftoverPills}
      </div>
    ` : ''}
    <details class="cross-steps-details"${expanded ? ' open' : ''}>
      <summary>${t('crossStepsToggle')} (${formatAmount((cycle.steps || []).length)})</summary>
      <div class="cross-step-list">${stepRows}</div>
    </details>
  `);
  return card;
}

function renderCrossRatesTable(edges, { expanded = false } = {}) {
  if (!Array.isArray(edges) || !edges.length) return '';
  const rowsHtml = edges.map(edge => {
    const flags = [];
    if (edge.stock_known === false) flags.push(t('crossRiskUnknownStock'));
    if (edge.online === false) flags.push(t('crossRiskOfflineOffer'));
    if (edge.low_volume) flags.push(t('riskLowVolume'));
    if (edge.price_outlier) flags.push(t('crossRiskPriceOutlier'));
    if (edge.lot_feasible === false) flags.push(t('crossRiskInsufficientStock'));
    const availCell = edge.stock_known === false || edge.available_from === null || edge.available_from === undefined
      ? escapeHtml(t('crossRiskUnknownStock'))
      : `${formatPriceAmount(edge.available_from)} ${escapeHtml(currencyLabel(edge.from))}`;
    return `
      <tr>
        <td><span class="cross-currency-inline">${currencyMarkup(edge.from)}</span></td>
        <td><span class="cross-currency-inline">${currencyMarkup(edge.to)}</span></td>
        <td>${escapeHtml(formatExchangeRatePair(edge.raw_rate || edge.rate, edge.from, edge.to))}</td>
        <td>${escapeHtml(formatExchangeRatePair(edge.effective_rate || edge.rate, edge.from, edge.to))}</td>
        <td>${availCell}</td>
        <td>${formatAmount(edge.offer_count || 0)}${flags.length ? ` <span class="ops-meta-pill is-risk">${escapeHtml(flags[0])}</span>` : ''}</td>
      </tr>
    `;
  }).join('');
  return `
    <details class="cross-rates-panel"${expanded ? ' open' : ''}>
      <summary>${t('crossCheckedRatesTitle')} (${formatAmount(edges.length)})</summary>
      <div class="active-trades-wrap">
        <table class="active-trades-table cross-rates-table">
          <thead>
            <tr>
              <th>${t('crossCheckedRatesFrom')}</th>
              <th>${t('crossCheckedRatesTo')}</th>
              <th>${t('crossCheckedRatesBest')}</th>
              <th>${t('crossCheckedRatesEffective')}</th>
              <th>${t('crossCheckedRatesStock')}</th>
              <th>${t('offers')}</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </details>
  `;
}

function renderCrossDeals() {
  const container = byId('advice-list-cross');
  if (!container) return;
  const base = selectedTarget();
  const selectable = crossSelectableCurrencies();
  const selected = crossSelectedTargets();
  const selectedSet = new Set(selected);
  const feePct = Number.isFinite(Number(state.crossControls.feePct)) ? Number(state.crossControls.feePct) : 0.3;
  const statusVal = state.crossControls.status || 'online';
  const preset = state.crossControls.preset || 'core';
  const meta = state.crossDealsMeta || null;

  const chipsHtml = selectable.map(id => {
    const isBase = id === base;
    const isSelected = selectedSet.has(id);
    const disabled = !isSelected && selected.length >= CROSS_MAX_TARGETS;
    return `
      <button type="button" class="cross-pool-chip${isSelected ? ' active' : ''}${isBase ? ' is-base' : ''}" data-cross-currency="${escapeHtml(id)}"${isBase || disabled ? ' disabled' : ''}>
        ${currencyMarkup(id)}
      </button>
    `;
  }).join('');

  let summaryHtml = '';
  if (meta) {
    const cacheTag = meta.cached ? t('crossCachedLabel') : t('crossFreshLabel');
    const warnParts = [];
    if (meta.rate_limited) {
      const retryText = meta.retry_after ? ` ${Math.ceil(Number(meta.retry_after))} ${t('crossSecondsShort')}` : '';
      warnParts.push(`${t('crossRateLimitedNotice')}${retryText}`);
    } else if (Number(meta.failed_pairs || 0) > 0) {
      warnParts.push(`${t('crossPartialWarning')} (${t('cycleErrors')}: ${formatAmount(meta.failed_pairs)})`);
    }
    summaryHtml = `
      <div class="cross-summary-strip">
        <div><span>${t('currencyCycleBasis')}</span><strong>${formatAmount(meta.edge_count || 0)} / ${formatAmount(meta.pair_count || 0)}</strong></div>
        <div><span>${t('afterBuffer')}</span><strong>${formatAmount((meta.fee_pct || 0) * 100)}%</strong></div>
        <div><span>${t('opsSnapshotFreshness')}</span><strong>${escapeHtml(snapshotAgeText(meta.created_ts))} · ${escapeHtml(cacheTag)}</strong></div>
        <div><span>${t('crossStatusLabel')}</span><strong>${escapeHtml(statusVal === 'online' ? t('statusOnline') : t('statusAny'))}</strong></div>
      </div>
      ${warnParts.length ? `<div class="cross-partial-alert">${escapeHtml(warnParts.join(' · '))}</div>` : ''}
    `;
  }

  let bodyHtml = '';
  if (selected.length < 2) {
    bodyHtml = `<p class="text-secondary">${t('crossNeedTwoCurrencies')}</p>`;
  } else if (state.isLoadingCrossDeals) {
    bodyHtml = loadingMarkup(t('crossLoading'));
  } else if (state.crossDealsError) {
    bodyHtml = `
      <div class="alert alert-danger cross-error-box">
        <div>
          <strong>${t('crossErrorTitle')}</strong>
          <p>${escapeHtml(state.crossDealsError)}</p>
        </div>
        <button id="cross-retry-btn" type="button" class="btn btn-outline-light btn-sm">${t('crossRetryBtn')}</button>
      </div>
    `;
  }

  container.innerHTML = `
    <div class="cross-toolbar">
      <div class="cross-toolbar-top">
        <div class="ops-segmented" role="group" aria-label="${escapeHtml(t('crossPoolLabel'))}">
          <button type="button" class="ops-seg-btn${preset === 'core' ? ' active' : ''}" data-cross-preset="core">${t('crossPresetCore')}</button>
          <button type="button" class="ops-seg-btn${preset === 'liquid' ? ' active' : ''}" data-cross-preset="liquid">${t('crossPresetLiquid')}</button>
        </div>
        <div class="cross-toolbar-params">
          <label class="cross-param-field">
            <span>${t('crossFeeLabel')}</span>
            <input id="cross-fee-input" class="form-control form-control-sm" type="number" min="0" max="10" step="0.1" value="${escapeHtml(String(feePct))}">
          </label>
          <label class="cross-param-field">
            <span>${t('crossStatusLabel')}</span>
            <select id="cross-status-select" class="form-select form-select-sm">
              <option value="online"${statusVal === 'online' ? ' selected' : ''}>${t('statusOnline')}</option>
              <option value="any"${statusVal === 'any' ? ' selected' : ''}>${t('statusAny')}</option>
            </select>
          </label>
          <button id="cross-refresh-btn" type="button" class="btn btn-primary btn-sm"${state.isLoadingCrossDeals ? ' disabled' : ''}>${t('crossRefreshBtn')}</button>
        </div>
      </div>
      <div class="cross-pool-row">
        <div class="cross-pool-chips">${chipsHtml}</div>
        <small class="text-secondary">${t('crossPoolLimitHint')}</small>
      </div>
    </div>
    ${summaryHtml}
    ${bodyHtml}
    <div id="cross-cycles-host" class="cross-cards-list"></div>
    <div id="cross-near-host"></div>
    <div id="cross-rates-host"></div>
  `;

  if (!state.isLoadingCrossDeals && !state.crossDealsError && selected.length >= 2 && meta) {
    const cyclesHost = byId('cross-cycles-host');
    const nearHost = byId('cross-near-host');
    const ratesHost = byId('cross-rates-host');
    const nearCycles = Array.isArray(state.crossNearDeals) ? state.crossNearDeals : [];
    const edges = Array.isArray(meta.edges) ? meta.edges : [];

    if (state.crossDeals.length && cyclesHost) {
      state.crossDeals.forEach((cycle, index) => {
        cyclesHost.appendChild(renderCrossCycleCard(cycle, { isNear: false, expanded: index === 0 }));
      });
    } else if (cyclesHost) {
      cyclesHost.innerHTML = `<p class="text-secondary cross-empty-msg">${nearCycles.length ? t('crossWatchHint') : t('noCrossDeals')}</p>`;
    }

    if (!state.crossDeals.length && nearCycles.length && nearHost) {
      nearHost.innerHTML = `<h3 class="cross-sub-heading">${t('crossNearTitle')}</h3><div id="cross-near-list" class="cross-cards-list"></div>`;
      const nearList = byId('cross-near-list');
      nearCycles.forEach(cycle => {
        nearList?.appendChild(renderCrossCycleCard(cycle, { isNear: true, expanded: false }));
      });
    }

    if (ratesHost && edges.length) {
      ratesHost.innerHTML = renderCrossRatesTable(edges, { expanded: !state.crossDeals.length });
    }
  }

  container.querySelectorAll('[data-cross-preset]').forEach(btn => {
    btn.addEventListener('click', () => {
      const nextPreset = btn.dataset.crossPreset;
      state.crossControls.preset = nextPreset;
      state.crossControls.targets = crossPresetTargets(nextPreset);
      syncChainDepthControl('cross');
      loadCrossCurrencyDeals(false);
    });
  });

  container.querySelectorAll('[data-cross-currency]').forEach(btn => {
    btn.addEventListener('click', () => {
      const id = btn.dataset.crossCurrency;
      if (!id || id === base) return;
      const current = crossSelectedTargets();
      let next;
      if (current.includes(id)) {
        next = current.filter(item => item !== id);
      } else if (current.length < CROSS_MAX_TARGETS) {
        next = [...current, id];
      } else {
        return;
      }
      state.crossControls.preset = 'custom';
      state.crossControls.targets = next;
      syncChainDepthControl('cross');
      loadCrossCurrencyDeals(false);
    });
  });

  byId('cross-fee-input')?.addEventListener('change', event => {
    const parsed = Number(event.target.value);
    state.crossControls.feePct = Number.isFinite(parsed) ? Math.max(0, Math.min(10, parsed)) : 0.3;
    loadCrossCurrencyDeals(false);
  });

  byId('cross-status-select')?.addEventListener('change', event => {
    state.crossControls.status = event.target.value === 'any' ? 'any' : 'online';
    loadCrossCurrencyDeals(false);
  });

  byId('cross-refresh-btn')?.addEventListener('click', () => {
    loadCrossCurrencyDeals(true);
  });

  byId('cross-retry-btn')?.addEventListener('click', () => {
    loadCrossCurrencyDeals(true);
  });
}

// Cross-currency and active trades

function rateValue(row) {
  const value = Number(row?.median ?? row?.best);
  return Number.isFinite(value) && value > 0 ? value : null;
}

function medianNumber(values) {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!sorted.length) return null;
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function inferConversionFactor(baseData, otherData) {
  const baseRows = rowsById(baseData);
  const ratios = [];
  (otherData?.rows || []).forEach(row => {
    const baseRow = baseRows.get(row.id);
    const baseValue = rateValue(baseRow);
    const otherValue = rateValue(row);
    if (baseValue && otherValue) ratios.push(baseValue / otherValue);
  });
  return medianNumber(ratios);
}

function crossDealsKey() {
  const league = byId('live-league')?.value || '';
  const targets = crossSelectedTargets();
  const status = state.crossControls.status || 'online';
  const maxSteps = Math.max(2, Math.min(5, Number(byId('chain-max-steps')?.value || targets.length || 4)));
  const feePct = Number.isFinite(Number(state.crossControls.feePct)) ? Number(state.crossControls.feePct) : 0.3;
  return `${league}|currency-cycles|${selectedTarget()}|${status}|${maxSteps}|${feePct.toFixed(2)}|${targets.join(',')}`;
}

function multiTargetDealsKey() {
  const league = byId('live-league')?.value || '';
  const status = byId('live-status')?.value || '';
  return `${league}|${state.selectedCategory}|${selectedTarget()}|${status}|${availableTargetIds().join(',')}`;
}

function datasetFactors(datasets, baseTarget) {
  const baseData = datasets.get(baseTarget);
  const factors = new Map([[baseTarget, 1]]);
  if (!baseData?.rows?.length) return factors;
  datasets.forEach((data, target) => {
    if (target === baseTarget) return;
    const factor = inferConversionFactor(baseData, data);
    if (factor) factors.set(target, factor);
  });
  return factors;
}

function tradeOptionsForEntry(entry, datasets, factors) {
  const options = [];
  datasets.forEach((data, target) => {
    const factor = factors.get(target);
    const row = rowsById(data).get(entry.id);
    const value = rateValue(row);
    const volume = Number(row?.volume || 0);
    if (factor && value && volume >= CROSS_MIN_VOLUME) {
      options.push({
        target,
        value,
        baseValue: value * factor,
        volume,
        row,
      });
    }
  });
  return options;
}

function buildCrossCurrencyDeals(datasets, baseTarget) {
  const baseData = datasets.get(baseTarget);
  if (!baseData?.rows?.length) return [];
  const factors = datasetFactors(datasets, baseTarget);
  const deals = [];
  (state.categories[state.selectedCategory] || []).forEach(entry => {
    const options = tradeOptionsForEntry(entry, datasets, factors);
    if (options.length < 2) return;
    options.sort((left, right) => left.baseValue - right.baseValue);
    const buy = options[0];
    const sell = options[options.length - 1];
    if (buy.target === sell.target) return;
    const profit = sell.baseValue - buy.baseValue;
    const margin = buy.baseValue ? profit / buy.baseValue : 0;
    const volume = Math.min(buy.volume, sell.volume);
    if (volume < CROSS_MIN_VOLUME) return;
    deals.push({
      id: entry.id,
      name: entryName(entry),
      buyTarget: buy.target,
      sellTarget: sell.target,
      buyValue: buy.value,
      sellValue: sell.value,
      baseTarget,
      profit,
      margin,
      volume,
      sparkline: (rowsById(baseData).get(entry.id) || {}).sparkline || [],
      profitable: profit > 0 && margin >= 0.005,
      severity: profit > 0 && margin >= 0.08 ? 'signal' : profit > 0 && margin >= 0.005 ? 'weak' : 'watch',
    });
  });
  return deals.sort((left, right) => {
    if (left.profitable !== right.profitable) return left.profitable ? -1 : 1;
    return right.margin - left.margin || right.profit - left.profit;
  }).slice(0, 30);
}

function buildActiveTradeTable(datasets, baseTarget) {
  const baseData = datasets.get(baseTarget);
  if (!baseData?.rows?.length) return [];
  const factors = datasetFactors(datasets, baseTarget);
  return (state.categories[state.selectedCategory] || [])
    .map(entry => {
      const options = tradeOptionsForEntry(entry, datasets, factors);
      if (!options.length) return null;
      options.sort((left, right) => left.baseValue - right.baseValue);
      const buy = options[0];
      const sell = options[options.length - 1];
      const profit = sell.baseValue - buy.baseValue;
      const margin = buy.baseValue ? profit / buy.baseValue : 0;
      const volume = Math.min(...options.map(option => option.volume));
      const baseRow = rowsById(baseData).get(entry.id);
      const marketRow = baseRow || sell.row || buy.row;
      const activity = Math.max(...options.map(option => option.volume));
      return {
        id: entry.id,
        entry,
        name: entryName(entry),
        image: entryIcon(entry),
        activity,
        volume,
        buy,
        sell,
        profit,
        margin,
        marketCurrency: marketRow?.max_volume_currency || '',
        marketRate: Number(marketRow?.max_volume_rate || 0),
        prices: options.sort((left, right) => availableTargetIds().indexOf(left.target) - availableTargetIds().indexOf(right.target)),
        sparkline: baseRow?.sparkline || sell.row?.sparkline || [],
      };
    })
    .filter(Boolean)
    .sort((left, right) => right.activity - left.activity)
    .slice(0, 20);
}

function renderMarketBasis(item) {
  if (!item.marketCurrency) return '-';
  return currencyMarkup(item.marketCurrency);
}

function renderActiveTrades() {
  const panel = byId('advice-list-active');
  if (!panel) return;
  if (state.isLoadingActiveTrades) {
    panel.innerHTML = loadingMarkup(t('activeTradesLoading'));
    return;
  }
  if (!state.activeTrades.length) {
    panel.innerHTML = `<p class="text-secondary">${t('noActiveTrades')}</p>`;
    return;
  }
  panel.innerHTML = `
    <p class="text-secondary">${t('activeTradesHint')}</p>
    <div class="active-trades-wrap">
      <table class="active-trades-table">
        <thead>
          <tr>
            <th>${t('name')}</th>
            <th>${t('activeScore')}</th>
            <th>${t('bestBuy')}</th>
            <th>${t('bestSell')}</th>
            <th>${t('tradedFor')}</th>
            <th>${t('profit')}</th>
            <th>${t('pricesByCurrency')}</th>
          </tr>
        </thead>
        <tbody>
          ${state.activeTrades.map(item => `
            <tr>
              <td>${itemTitleMarkup(item.name, item.image)}</td>
              <td>${formatAmount(item.activity)}</td>
              <td>${formatPriceAmount(item.buy.value)} ${currencyLabel(item.buy.target)}</td>
              <td>${formatPriceAmount(item.sell.value)} ${currencyLabel(item.sell.target)}</td>
              <td>${renderMarketBasis(item)}</td>
              <td class="${item.profit > 0 ? 'change-up' : ''}">${formatPriceAmount(item.profit)} ${currencyLabel(selectedTarget())} (${formatChange(item.margin * 100)})</td>
              <td>${item.prices.map(price => `${formatPriceAmount(price.value)} ${currencyLabel(price.target)}`).join(' / ')}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
}

async function loadActiveTrades() {
  const key = multiTargetDealsKey();
  if (state.activeTradesKey === key || state.isLoadingActiveTrades) {
    renderActiveTrades();
    if (state.activeAdviceTab === 'ops') renderOperationSignals();
    return;
  }
  const targets = availableTargetIds();
  if (targets.length < 2) {
    state.activeTrades = [];
    state.activeTradesKey = key;
    renderActiveTrades();
    if (state.activeAdviceTab === 'ops') renderOperationSignals();
    return;
  }
  state.isLoadingActiveTrades = true;
  renderActiveTrades();
  if (state.activeAdviceTab === 'ops') renderOperationSignals();
  try {
    const datasets = new Map();
    for (const target of targets) {
      datasets.set(target, await ensureRatesForTarget(target));
    }
    state.activeTrades = buildActiveTradeTable(datasets, selectedTarget());
    state.activeTradesKey = key;
  } catch {
    state.activeTrades = [];
    state.activeTradesKey = key;
  } finally {
    state.isLoadingActiveTrades = false;
    renderActiveTrades();
    if (state.activeAdviceTab === 'ops') renderOperationSignals();
  }
}

async function loadCrossCurrencyDeals(forceRefresh = false) {
  const key = crossDealsKey();
  const league = byId('live-league')?.value || '';
  const targets = crossSelectedTargets();
  if (!forceRefresh && state.isLoadingCrossDeals && state.crossDealsLoadingKey === key) {
    return;
  }
  if (!forceRefresh && state.crossDealsKey === key && !state.crossDealsError && !state.isLoadingCrossDeals) {
    renderCrossDeals();
    return;
  }
  if (!league || targets.length < 2) {
    state.crossDealsAbortController?.abort();
    state.crossDealsAbortController = null;
    state.crossDealsRequestId += 1;
    state.isLoadingCrossDeals = false;
    state.crossDealsLoadingKey = '';
    state.crossDeals = [];
    state.crossNearDeals = [];
    state.crossDealsMeta = null;
    state.crossDealsError = '';
    state.crossDealsKey = '';
    renderCrossDeals();
    return;
  }
  state.crossDealsAbortController?.abort();
  const controller = new AbortController();
  state.crossDealsAbortController = controller;
  const requestId = ++state.crossDealsRequestId;
  state.crossDealsLoadingKey = key;
  state.isLoadingCrossDeals = true;
  state.crossDealsError = '';
  renderCrossDeals();
  try {
    const feePctRatio = Math.max(0, Math.min(0.2, (Number(state.crossControls.feePct) || 0) / 100));
    const maxSteps = Math.max(2, Math.min(targets.length, Number(byId('chain-max-steps')?.value || targets.length)));
    const params = new URLSearchParams({
      league,
      base: selectedTarget(),
      targets: targets.join(','),
      status: state.crossControls.status || 'online',
      max_steps: String(maxSteps),
      min_margin: '0.001',
      fee_pct: feePctRatio.toFixed(4),
      min_volume: '1',
      limit: '30',
      near_limit: '6',
    });
    if (forceRefresh) params.set('refresh', 'true');
    const response = await fetch(`/api/trade/currency-cycles?${params.toString()}`, { signal: controller.signal });
    const data = await response.json();
    if (requestId !== state.crossDealsRequestId) return;
    if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
    const pairCount = Number(data.pair_count || 0);
    const edgeCount = Number(data.edge_count || 0);
    const failedPairs = Number(data.failed_pairs || 0);
    if (pairCount > 0 && edgeCount === 0 && failedPairs >= pairCount) {
      const retryText = data.rate_limited && data.retry_after
        ? `${t('crossRateLimitedNotice')} ${Math.ceil(Number(data.retry_after))} ${t('crossSecondsShort')}`
        : (data.errors?.[0]?.error || t('tradeError'));
      state.crossDeals = [];
      state.crossNearDeals = [];
      state.crossDealsMeta = data;
      state.crossDealsError = retryText;
      state.crossDealsKey = '';
      return;
    }
    state.crossDeals = Array.isArray(data.cycles) ? data.cycles : [];
    state.crossNearDeals = Array.isArray(data.near_cycles) ? data.near_cycles : [];
    state.crossDealsMeta = data;
    state.crossDealsError = '';
    state.crossDealsKey = key;
  } catch (error) {
    if (error?.name === 'AbortError' || requestId !== state.crossDealsRequestId) return;
    state.crossDeals = [];
    state.crossNearDeals = [];
    state.crossDealsMeta = null;
    state.crossDealsError = error?.message || t('tradeError');
    state.crossDealsKey = '';
  } finally {
    if (requestId === state.crossDealsRequestId) {
      state.isLoadingCrossDeals = false;
      state.crossDealsLoadingKey = '';
      renderCrossDeals();
    }
  }
}

// Data loading

function currentRatesContext(category = state.selectedCategory, target = selectedTarget()) {
  return {
    league: byId('live-league')?.value || '',
    category,
    target,
    status: byId('live-status')?.value || 'any',
  };
}

function ratesContextMatches(data, context) {
  return (
    (!data.league || data.league === context.league)
    && (!data.category || data.category === context.category)
    && (!data.target || data.target === context.target)
    && (!data.status || data.status === context.status)
  );
}

async function fetchLatestStoredRates({ league, category, target, status, sinceTs = 0 }) {
  if (!league || !category || !target || !status) return null;
  const params = new URLSearchParams({ league, category, target, status });
  if (Number(sinceTs) > 0) params.set('since_ts', String(Number(sinceTs)));
  const response = await fetch(`/api/trade/category-rates/latest?${params.toString()}`);
  const data = await response.json();
  if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
  if (data.unchanged) return null;
  if ((!data.stored && !data.cached) || !Array.isArray(data.rows) || !data.rows.length) return null;
  return data;
}

async function loadHistoryTrends(currentData) {
  const key = historyTrendsKey(currentData);
  if (!currentData?.created_ts) return;
  if (state.isLoadingHistoryTrends) {
    if (state.historyTrendsKey !== key) state.pendingHistoryTrendsData = currentData;
    return;
  }
  if (state.historyTrendsKey === key) return;
  state.historyTrendsKey = key;
  state.historyTrends = [];
  state.isLoadingHistoryTrends = true;
  renderMarketSignals();
  const params = new URLSearchParams({
    limit: '24',
    league: currentData.league || byId('live-league')?.value || '',
    category: currentData.category || state.selectedCategory,
    target: currentData.target || selectedTarget(),
    status: currentData.status || byId('live-status')?.value || 'any',
  });
  try {
    const response = await fetch(`/api/trade/history?${params.toString()}`);
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
    if (state.historyTrendsKey !== key) return;
    state.historyTrends = buildHistoryTrends(currentData, data.history || []);
  } catch {
    if (state.historyTrendsKey === key) state.historyTrends = [];
  } finally {
    if (state.historyTrendsKey === key) {
      state.isLoadingHistoryTrends = false;
      renderMarketSignals();
      const pending = state.pendingHistoryTrendsData;
      state.pendingHistoryTrendsData = null;
      if (pending && historyTrendsKey(pending) !== key) loadHistoryTrends(pending);
    }
  }
}

function marketDiagnosticsKey(data = state.rates[state.selectedCategory] || {}) {
  return [
    data.league || byId('live-league')?.value || '',
    data.category || state.selectedCategory,
    data.target || selectedTarget(),
    data.status || byId('live-status')?.value || 'any',
    data.created_ts || '',
  ].join('|');
}

async function loadMarketDiagnostics(currentData) {
  const key = marketDiagnosticsKey(currentData);
  if (!currentData?.created_ts || state.marketDiagnosticsKey === key || state.isLoadingMarketDiagnostics) return;
  state.marketDiagnosticsKey = key;
  state.marketDiagnostics = null;
  state.marketDiagnosticsError = '';
  state.isLoadingMarketDiagnostics = true;
  renderMarketSignals();
  const expectedItems = (state.categories[state.selectedCategory] || []).length;
  const params = new URLSearchParams({
    league: currentData.league || byId('live-league')?.value || '',
    category: currentData.category || state.selectedCategory,
    target: currentData.target || selectedTarget(),
    status: currentData.status || byId('live-status')?.value || 'any',
    expected_items: String(expectedItems),
    history_limit: '160',
    horizon_hours: '24',
  });
  try {
    const response = await fetch(`/api/trade/market-diagnostics?${params.toString()}`);
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || t('cacheLoadError'));
    if (state.marketDiagnosticsKey !== key) return;
    state.marketDiagnostics = data;
  } catch (error) {
    if (state.marketDiagnosticsKey === key) state.marketDiagnosticsError = error.message || String(error);
  } finally {
    if (state.marketDiagnosticsKey === key) {
      state.isLoadingMarketDiagnostics = false;
      renderMarketSignals();
    }
  }
}

function applyRatesData(data) {
  const category = data.category || state.selectedCategory;
  const previousTs = Number((state.rates[category] || {}).created_ts || 0);
  const currentTs = Number(data.created_ts || 0);
  state.rates[category] = data;
  if (currentTs > previousTs) {
    if (category === 'Currency') state.crossDealsKey = '';
    state.opsControls.allKey = '';
    state.activeTradesKey = '';
    state.account.benchmarkRates = {};
  }
  const contextPrefix = `${data.league || byId('live-league')?.value || ''}|${category}|`;
  Object.keys(state.detailRates).forEach(key => {
    if (key.startsWith(contextPrefix) && state.detailRates[key]?.target === data.target) {
      delete state.detailRates[key];
    }
  });
  setText('rate-source', data.source || '-');
  renderMarket();
  renderAdvice(data.advice || []);
  renderSelectedItemDetail();
  loadHistoryTrends(data);
  loadMarketDiagnostics(data);
  if (state.account.authenticated) {
    refreshAccountData().catch(() => {});
  }
}

async function loadLatestCachedRates(options = {}) {
  if (state.isCheckingLatest || (options.onlyIfNew && state.isRefreshing)) return false;
  const category = state.selectedCategory;
  const context = currentRatesContext(category);
  if (!context.league || !context.target || !context.status) return false;
  const currentTs = Number((state.rates[category] || {}).created_ts || 0);
  state.isCheckingLatest = true;
  try {
    const data = await fetchLatestStoredRates({ ...context, sinceTs: options.onlyIfNew ? currentTs : 0 });
    if (!data || category !== state.selectedCategory || !ratesContextMatches(data, context)) {
      return false;
    }
    if (options.onlyIfNew && currentTs > 0 && Number(data.created_ts || 0) <= currentTs) return false;
    applyRatesData(data);
    if (!options.silent) {
      const statusEl = byId('rate-status');
      if (statusEl) statusEl.textContent = t('savedSnapshotLoaded');
    }
    return true;
  } catch {
    return false;
  } finally {
    state.isCheckingLatest = false;
  }
}

function scheduleAutoRefresh() {
  if (state.autoRefreshTimer) {
    clearInterval(state.autoRefreshTimer);
    state.autoRefreshTimer = null;
  }
  if (!state.autoRefreshMs) return;
  state.autoRefreshTimer = setInterval(() => {
    if (!document.hidden) {
      if (state.mainView === 'lots' && state.lotSubtab === 'bases') {
        refreshBaseMarket(false);
      } else {
        loadLatestCachedRates({ onlyIfNew: true, silent: true });
      }
    }
  }, state.autoRefreshMs);
}

async function fetchJsonWithTimeout(url, timeoutMs = 0) {
  const controller = timeoutMs > 0 ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const response = await fetch(url, controller ? { signal: controller.signal } : undefined);
    const data = await response.json().catch(() => ({}));
    return { response, data };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function refreshRates(options = {}) {
  if (state.isRefreshing) return;
  state.isRefreshing = true;
  const league = byId('live-league').value;
  const target = byId('target-currency').value;
  const status = byId('live-status').value;
  const statusEl = byId('rate-status');
  setLiveError('');
  if (!options.silent) setLoadingStatus(statusEl, t('updateLong'));
  const params = new URLSearchParams({ league, category: state.selectedCategory, target, status });
  try {
    const response = await fetch(`/api/trade/category-rates?${params.toString()}`);
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || t('tradeError'));
    setText('last-snapshot', formatSnapshotStamp(data));
    applyRatesData(data);
    statusEl.textContent = snapshotLabel(data);
    if (!options.silent) {
      showToast(t('toastRatesUpdated'), { description: snapshotLabel(data), tone: 'ok' });
    }
  } catch (error) {
    const message = error.message || String(error);
    setLiveError(message);
    statusEl.textContent = '';
    if (!options.silent) {
      showToast(message, { tone: 'error' });
    }
  } finally {
    state.isRefreshing = false;
  }
}

async function initLiveTrade(staticFallback = {}) {
  const leagueSelect = byId('live-league');
  if (!leagueSelect) return;
  try {
    setLiveError('');
    byId('lang-ru').addEventListener('click', () => {
      state.lang = 'ru';
      localStorage.setItem('poe2-lang', state.lang);
      applyLanguage();
    });
    byId('lang-en').addEventListener('click', () => {
      state.lang = 'en';
      localStorage.setItem('poe2-lang', state.lang);
      applyLanguage();
    });
    document.querySelectorAll('[data-main-tab]').forEach(button => {
      button.addEventListener('click', () => switchMainView(button.dataset.mainTab));
    });
    const [leaguesResult, staticResult] = await Promise.all([
      fetchJsonWithTimeout('/api/trade/leagues', LEAGUES_REFERENCE_TIMEOUT_MS).catch(error => ({ error })),
      fetchJsonWithTimeout('/api/trade/static', STATIC_REFERENCE_TIMEOUT_MS).catch(error => ({ error })),
    ]);
    const leaguesResponse = leaguesResult.response;
    const leaguesData = leaguesResult.data || {};
    const staticResponse = staticResult.response;
    const staticData = staticResult.data || {};
    const leaguesLoadFailed = Boolean(leaguesResult.error) || !leaguesResponse?.ok || leaguesData.error;
    const staticLoadFailed = Boolean(staticResult.error) || !staticResponse?.ok || staticData.error;
    state.leagues = leaguesLoadFailed ? fallbackTradeLeagues() : (leaguesData.leagues || []);
    if (!state.leagues.length) state.leagues = fallbackTradeLeagues();
    const catalog = staticLoadFailed ? staticFallback : staticData;
    state.categories = catalog.categories || {};
    state.categoryMeta = catalog.category_meta || [];
    if (!state.categories[state.selectedCategory]) state.selectedCategory = state.categoryMeta[0]?.id || 'Currency';

    fillSelect(leagueSelect, state.leagues.map(league => ({ id: league.id, text: league.text })), state.leagues[0]?.id);
    fillStatusSelect();
    fillTargetCurrencySelect();
    fillBaseMarketPriceCurrencySelect();
    fillAutoRefreshSelect();
    fillChartDaysSelects();
    fillDetailTargetSelect();

    setText('category-title', categoryName(state.categoryMeta.find(c => c.id === state.selectedCategory) || { label: state.selectedCategory }));
    byId('refresh-rates').addEventListener('click', refreshRates);
    byId('refresh-static').addEventListener('click', () => window.location.reload());
    byId('category-sidebar-toggle')?.addEventListener('click', () => {
      state.categorySidebarOpen = !isCategorySidebarOpen();
      renderCategorySidebar();
    });
    byId('market-search').addEventListener('input', renderMarket);
    byId('search-lots')?.addEventListener('click', searchSellerLots);
    document.querySelectorAll('[data-lot-tab]').forEach(button => {
      button.addEventListener('click', () => switchLotSubtab(button.dataset.lotTab));
    });
    byId('refresh-base-market')?.addEventListener('click', () => refreshBaseMarket(true));
    byId('base-market-results')?.addEventListener('click', event => {
      const sortTarget = event.target.closest('[data-base-market-sort-key]');
      if (sortTarget) {
        event.preventDefault();
        setBaseMarketSort(sortTarget.dataset.baseMarketSortKey || '');
        return;
      }
      const target = event.target.closest('[data-base-market-focus]');
      if (!target) return;
      event.preventDefault();
      focusBaseMarketRow(target.dataset.baseMarketFocus || '');
    });
    byId('base-market-detail')?.addEventListener('click', event => {
      const refineTarget = event.target.closest('[data-base-refine]');
      if (refineTarget) {
        event.preventDefault();
        refineFocusedBaseMarket();
        return;
      }
      const target = event.target.closest('[data-base-track]');
      if (!target) return;
      event.preventDefault();
      trackFocusedBaseMarket();
    });
    byId('lot-results')?.addEventListener('click', event => {
      const target = event.target.closest('[data-lot-focus]');
      if (!target) return;
      event.preventDefault();
      focusSellerLot(target.dataset.lotId || '');
    });
    byId('lot-results')?.addEventListener('keydown', event => {
      if (!['Enter', ' '].includes(event.key)) return;
      const target = event.target.closest('[data-lot-focus]');
      if (!target) return;
      event.preventDefault();
      focusSellerLot(target.dataset.lotId || '');
    });
    byId('seller-lot-profile-panel')?.addEventListener('change', event => {
      const control = event.target.closest('[data-lot-profile], [data-lot-profile-base], [data-lot-profile-base-only], [data-lot-range]');
      if (!control) return;
      const lotId = control.dataset.lotId || '';
      const statId = control.dataset.statId || '';
      if (control.dataset.lotProfileBaseOnly) {
        updateSellerLotBaseOnlyProfile(lotId, control.checked);
      } else if (control.dataset.lotProfileBase) {
        updateSellerLotBaseProfile(lotId, control.checked);
      } else if (control.dataset.lotProfile) {
        updateSellerLotPropertyProfile(lotId, statId, control.dataset.lotProfile, control.checked);
      } else if (control.dataset.lotRange) {
        updateSellerLotRangeProfile(lotId, statId, control.dataset.lotRange, control.value);
      }
    });
    byId('seller-base-summary-panel')?.addEventListener('click', event => {
      const button = event.target.closest('[data-base-filter]');
      if (!button) return;
      event.preventDefault();
      const input = byId('lot-query');
      if (input) input.value = button.dataset.baseFilter || '';
      state.focusedSellerLotId = '';
      renderSellerLots();
    });
    byId('parse-item-text')?.addEventListener('click', parsePastedItem);
    byId('price-item-text')?.addEventListener('click', pricePastedItem);
    byId('run-ai-analysis')?.addEventListener('click', runAiAnalysis);
    byId('load-ai-history')?.addEventListener('click', loadAiHistory);
    byId('run-currency-analysis')?.addEventListener('click', runCurrencyAnalysis);
    byId('refresh-currency-signals')?.addEventListener('click', () => loadCurrencySignals({ force: true }));
    byId('refresh-position-advice')?.addEventListener('click', () => loadPositionAdvice({ force: true }));
    ['position-advice-capital', 'position-advice-spread', 'position-advice-holding'].forEach(id => {
      byId(id)?.addEventListener('change', schedulePositionAdvice);
      if (id !== 'position-advice-holding') byId(id)?.addEventListener('input', schedulePositionAdvice);
    });
    byId('run-ai-currency-analysis')?.addEventListener('click', runAiCurrencyAnalysis);
    byId('currency-analysis-id')?.addEventListener('change', () => {
      state.currencyAnalysis.context = null;
      state.currencyAnalysis.error = '';
      state.currencyAnalysis.signals = null;
      state.currencyAnalysis.signalsError = '';
      state.currencyAnalysis.signalsLoadedKey = '';
      state.currencyAnalysis.aiJob = null;
      renderCurrencyAnalysisPanel();
    });
    byId('currency-signals-id')?.addEventListener('change', () => {
      state.currencyAnalysis.signals = null;
      state.currencyAnalysis.signalsError = '';
      state.currencyAnalysis.signalsLoadedKey = '';
      renderCurrencySignalsPanel();
    });
    ['currency-horizon-hours', 'currency-forecast-points', 'currency-history-limit', 'currency-refresh-before-analysis'].forEach(id => {
      byId(id)?.addEventListener('change', () => {
        state.currencyAnalysis.error = '';
        state.currencyAnalysis.aiJob = null;
        renderCurrencyAnalysisPanel();
      });
    });
    bindAccountEvents();
    byId('lot-query')?.addEventListener('input', () => {
      state.focusedSellerLotId = '';
      renderSellerLots();
    });
    byId('lot-limit')?.addEventListener('change', renderSellerLots);
    ['lot-seller'].forEach(id => {
      byId(id)?.addEventListener('keydown', event => {
        if (event.key === 'Enter') searchSellerLots();
      });
    });
    byId('base-market-query')?.addEventListener('input', () => {
      if (state.baseMarketFilterTimer) window.clearTimeout(state.baseMarketFilterTimer);
      state.baseMarketFilterTimer = window.setTimeout(() => refreshBaseMarket(false), 350);
    });
    ['base-market-query', 'base-market-min-ilvl', 'base-market-price-value'].forEach(id => {
      byId(id)?.addEventListener('keydown', event => {
        if (event.key === 'Enter') {
          if (id === 'base-market-min-ilvl') persistBaseMarketMinIlvl(true);
          if (id === 'base-market-price-value') persistBaseMarketPriceValue(true);
          refreshBaseMarket(true);
        }
      });
    });
    byId('base-market-min-ilvl')?.addEventListener('input', () => persistBaseMarketMinIlvl(false));
    byId('base-market-min-ilvl')?.addEventListener('change', () => {
      persistBaseMarketMinIlvl(true);
      refreshBaseMarket(false);
    });
    byId('base-market-limit')?.addEventListener('change', () => {
      persistBaseMarketLimit();
      refreshBaseMarket(false);
    });
    byId('base-market-price-trigger')?.addEventListener('change', () => {
      persistBaseMarketPriceTrigger();
      refreshBaseMarket(false);
    });
    byId('base-market-price-value')?.addEventListener('input', () => {
      persistBaseMarketPriceValue(false);
      if (state.baseMarketFilterTimer) window.clearTimeout(state.baseMarketFilterTimer);
      state.baseMarketFilterTimer = window.setTimeout(() => refreshBaseMarket(false), 350);
    });
    byId('base-market-price-value')?.addEventListener('change', () => {
      persistBaseMarketPriceValue(true);
      refreshBaseMarket(false);
    });
    byId('base-market-price-currency')?.addEventListener('change', () => {
      persistBaseMarketPriceCurrency();
      refreshBaseMarket(false);
    });
    byId('base-market-hide-weak-activity')?.addEventListener('change', () => {
      persistBaseMarketHideWeakActivity();
      refreshBaseMarket(false);
    });
    byId('detail-target-currency').addEventListener('change', event => {
      state.detailTarget = event.target.value;
      renderSelectedItemDetail();
    });
    document.querySelectorAll('[data-chart-days-select]').forEach(select => {
      select.addEventListener('change', event => updateChartDays(event.target.value));
    });
    document.querySelectorAll('[data-detail-chart]').forEach(button => {
      button.addEventListener('click', () => {
        state.detailChartMetric = button.dataset.detailChart === 'demand' ? 'demand' : 'price';
        renderSelectedItemDetail();
      });
    });
    document.querySelectorAll('[data-detail-chart-style]').forEach(button => {
      button.addEventListener('click', () => {
        state.detailChartStyle = button.dataset.detailChartStyle === 'area' ? 'area' : 'candles';
        persistDetailChartPreferences();
        renderDetailChartTabs();
        state.detailChartEngine?.redraw();
      });
    });
    document.querySelectorAll('[data-detail-chart-layer]').forEach(button => {
      button.addEventListener('click', () => {
        const layer = button.dataset.detailChartLayer;
        if (!layer) return;
        state.detailChartLayers = {
          ...(state.detailChartLayers || { ema: true, levels: true, volume: true }),
          [layer]: !chartLayerEnabled(layer),
        };
        persistDetailChartPreferences();
        renderDetailChartTabs();
        state.detailChartEngine?.redraw();
      });
    });
    byId('detail-chart-reset-zoom')?.addEventListener('click', () => {
      state.detailChartEngine?.resetZoom();
    });
    bindMiniChartInteractions();
    bindDetailDrawerEvents();
    bindCmdkEvents();
    document.querySelectorAll('[data-advice-tab]').forEach(button => {
      button.addEventListener('click', () => switchAdviceTab(button.dataset.adviceTab));
    });
    byId('chain-max-steps')?.addEventListener('change', () => {
      if (state.activeAdviceTab === 'cross') {
        loadCrossCurrencyDeals(false);
      } else if (state.activeAdviceTab === 'ops') {
        renderOperationSignals();
      }
    });
    byId('auto-refresh-interval').addEventListener('change', event => {
      state.autoRefreshMs = Number(event.target.value || 0);
      localStorage.setItem('poe2-auto-refresh-ms', String(state.autoRefreshMs));
      scheduleAutoRefresh();
    });
    ['live-league', 'target-currency', 'live-status'].forEach(id => {
      byId(id).addEventListener('change', () => {
        state.rates = {};
        state.detailRates = {};
        state.crossDealsAbortController?.abort();
        state.crossDealsAbortController = null;
        state.crossDealsRequestId += 1;
        state.isLoadingCrossDeals = false;
        state.crossDealsLoadingKey = '';
        state.crossDeals = [];
        state.crossNearDeals = [];
        state.crossDealsMeta = null;
        state.crossDealsKey = '';
        state.crossDealsError = '';
        if (state.crossControls.preset !== 'custom') {
          state.crossControls.targets = null;
        }
        state.opsControls.abortController?.abort();
        state.opsControls.abortController = null;
        state.opsControls.requestId += 1;
        state.opsControls.loadingKey = '';
        state.opsControls.isLoadingAll = false;
        state.opsControls.allData = null;
        state.opsControls.allKey = '';
        state.opsControls.allError = '';
        state.activeTrades = [];
        state.activeTradesKey = '';
        state.historyTrends = [];
        state.historyTrendsKey = '';
        state.pendingHistoryTrendsData = null;
        state.isLoadingHistoryTrends = false;
        state.marketDiagnostics = null;
        state.marketDiagnosticsKey = '';
        state.marketDiagnosticsError = '';
        state.isLoadingMarketDiagnostics = false;
        state.currencyAnalysis.context = null;
        state.currencyAnalysis.error = '';
        state.currencyAnalysis.signals = null;
        state.currencyAnalysis.signalsError = '';
        state.currencyAnalysis.signalsLoadedKey = '';
        state.currencyAnalysis.aiJob = null;
        state.rubMarket.context = null;
        state.rubMarket.error = '';
        state.rubMarket.loadedKey = '';
        state.detailSeriesCache = {};
        state.detailSeriesLoading = {};
        state.detailSeriesRetryAt = {};
        state.sellerLots = null;
        state.sellerLotsParams = null;
        state.baseMarket = null;
        state.baseMarketParams = null;
        state.baseMarketHistoryCache = {};
        state.baseMarketHistoryLoading = {};
        state.baseMarketHistoryRetryAt = {};
        state.baseMarketError = '';
        state.focusedBaseMarketId = '';
        setText('last-snapshot', '-');
        setText('rate-source', '-');
        renderTargetCurrencyInfo();
        state.currencyAnalysis.signals = null;
        state.currencyAnalysis.signalsError = '';
        state.currencyAnalysis.signalsLoadedKey = '';
        state.positionAdvice.data = null;
        state.positionAdvice.error = '';
        state.positionAdvice.loadedKey = '';
        renderCurrencySignalsPanel();
        renderAiPanel();
        renderMarket();
        renderAdvice([]);
        renderBaseMarket();
        renderSelectedItemDetail();
        loadLatestCachedRates();
      });
    });
    const requestedView = new URLSearchParams(window.location.search).get('view');
    const requestedAdminView = requestedView === 'admin';
    const requestedAiView = requestedView === 'ai';
    const deferredMainView = requestedAdminView || requestedAiView ? requestedView : '';
    localStorage.removeItem(MAIN_VIEW_STORAGE_KEY);
    if (PUBLIC_MAIN_VIEWS.includes(requestedView)) {
      state.mainView = requestedView;
    }
    document.querySelectorAll('[data-sort-key]').forEach(button => {
      button.addEventListener('click', () => {
        const key = button.dataset.sortKey;
        if (state.sort.key === key) {
          state.sort.direction = state.sort.direction === 'asc' ? 'desc' : 'asc';
        } else {
          state.sort.key = key;
          state.sort.direction = key === 'name' || key === 'id' ? 'asc' : 'desc';
        }
        renderMarket();
      });
    });
    restoreBaseMarketFilters();
    applyLanguage();
    renderCurrencySignalsPanel();
    if (leaguesLoadFailed || staticLoadFailed) {
      setLiveError(t('staticFallbackNotice'));
    }
    loadLatestCachedRates();
    loadAccountState({ deferredMainView }).then(() => {
      showVerificationQueryStatus();
    });
    scheduleAutoRefresh();
  } catch (error) {
    setLiveError(error.message || String(error));
  }
}

window.initLiveTrade = initLiveTrade;
