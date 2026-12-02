from pathlib import Path
from html.parser import HTMLParser


class _VisibleTemplateTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.values: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in {"placeholder", "aria-label", "title"} and value:
                self.values.append(value)

    def handle_data(self, data: str) -> None:
        value = data.strip()
        if value:
            self.values.append(value)


def test_best_operations_does_not_render_synthetic_market_chains() -> None:
    app_js = (Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")

    assert "buildMarketChains" not in app_js
    assert "renderMarketChain" not in app_js
    assert "marketChains" not in app_js


def test_root_view_does_not_restore_cabinet_from_local_storage() -> None:
    app_js = (Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")

    assert "localStorage.setItem(MAIN_VIEW_STORAGE_KEY" not in app_js
    assert "PUBLIC_MAIN_VIEWS.includes(storedView)" not in app_js
    assert "const storedView = localStorage.getItem(MAIN_VIEW_STORAGE_KEY)" not in app_js


def test_cabinet_view_is_not_persisted_in_url() -> None:
    app_js = (Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")

    assert "state.mainView === 'market' || state.mainView === 'cabinet'" in app_js
    assert "params.delete('verified')" in app_js
    assert "params.delete('verify')" in app_js
    assert "params.delete('view')" in app_js
    assert "state.account.authenticated ? 'cabinet' : 'market'" not in app_js


def test_live_ui_keeps_navigation_when_static_reference_is_unavailable() -> None:
    app_js = (Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")

    assert "LEAGUES_REFERENCE_TIMEOUT_MS" in app_js
    assert "STATIC_REFERENCE_TIMEOUT_MS" in app_js
    assert "fallbackTradeLeagues()" in app_js
    assert "fetchJsonWithTimeout('/api/trade/leagues', LEAGUES_REFERENCE_TIMEOUT_MS)" in app_js
    assert "fetchJsonWithTimeout('/api/trade/static', STATIC_REFERENCE_TIMEOUT_MS)" in app_js
    assert "const leaguesLoadFailed = Boolean(leaguesResult.error) || !leaguesResponse?.ok || leaguesData.error" in app_js
    assert "const staticLoadFailed = Boolean(staticResult.error) || !staticResponse?.ok || staticData.error" in app_js
    assert "state.leagues = leaguesLoadFailed ? fallbackTradeLeagues()" in app_js
    assert "const catalog = staticLoadFailed ? staticFallback : staticData" in app_js
    init = app_js.split("async function initLiveTrade", 1)[1]
    assert init.index("switchMainView(button.dataset.mainTab)") < init.index("await Promise.all([")
    assert "if (leaguesLoadFailed || staticLoadFailed)" in app_js


def test_live_ui_has_separate_base_tracking_surface() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    app_css = (root / "app" / "web" / "static" / "app.css").read_text(encoding="utf-8")
    template = (root / "app" / "web" / "templates" / "live.html").read_text(encoding="utf-8")
    i18n_js = (root / "app" / "web" / "static" / "i18n.js").read_text(encoding="utf-8")

    assert 'data-account-tab="bases"' in template
    assert 'id="base-pins-list"' in template
    assert "isBaseMarketPin" in app_js
    assert "data-base-track" in app_js
    assert "trackFocusedBaseMarket" in app_js
    assert "baseMarketIconMarkup" in app_js
    assert "baseMarketPriceText" in app_js
    assert "nativePriceText(lot?.price_amount, lot?.price_currency)" in app_js
    assert "baseMarketLowPriceMarkup" in app_js
    assert "renderBaseMarketCurrencyGroups" in app_js
    assert "baseMarketExactTotal" in app_js
    assert "refineFocusedBaseMarket" in app_js
    assert "data-base-refine" in app_js
    assert "status: 'securable'" in app_js
    assert "sample_limit: '100'" in app_js
    assert 'value="40" selected' in template
    assert 'value="10"' in template
    assert 'value="0" data-i18n="baseMarketLimitAll"' in template
    assert 'id="base-market-price-trigger"' in template
    assert 'class="form-select base-market-operator-select"' in template
    assert '<option value="above">&gt;</option>' in template
    assert '<option value="below">&lt;</option>' in template
    assert 'id="base-market-price-value"' in template
    assert 'class="form-control base-market-price-value"' in template
    assert 'id="base-market-price-currency"' in template
    assert 'id="base-market-price-currency-icon"' in template
    assert 'id="base-market-price-currency-fallback"' in template
    assert 'id="base-market-hide-weak-activity"' in template
    assert "grid-template-columns: minmax(320px, 1fr) 140px 120px minmax(170px, auto)" in app_css
    assert "grid-template-columns: 36px 68px 42px" in app_css
    assert "color: transparent" in app_css
    assert "BASE_MARKET_LIMIT_STORAGE_KEY = 'poe2-base-market-limit'" in app_js
    assert "BASE_MARKET_MIN_ILVL_STORAGE_KEY = 'poe2-base-market-min-ilvl'" in app_js
    assert "BASE_MARKET_PRICE_TRIGGER_STORAGE_KEY = 'poe2-base-market-price-trigger'" in app_js
    assert "BASE_MARKET_PRICE_VALUE_STORAGE_KEY = 'poe2-base-market-price-value'" in app_js
    assert "BASE_MARKET_PRICE_CURRENCY_STORAGE_KEY = 'poe2-base-market-price-currency'" in app_js
    assert "BASE_MARKET_HIDE_WEAK_ACTIVITY_STORAGE_KEY = 'poe2-base-market-hide-weak-activity'" in app_js
    assert "limit: normalizeBaseMarketLimit(byId('base-market-limit')?.value)" in app_js
    assert "params.price_trigger = priceTrigger" in app_js
    assert "params.price_value = priceValue" in app_js
    assert "params.price_currency = normalizeBaseMarketPriceCurrency(byId('base-market-price-currency')?.value)" in app_js
    assert "params.hide_weak_activity = 'true'" in app_js
    assert "persistBaseMarketMinIlvl(true)" in app_js
    assert "persistBaseMarketLimit();" in app_js
    assert "persistBaseMarketPriceTrigger();" in app_js
    assert "persistBaseMarketPriceValue(true)" in app_js
    assert "persistBaseMarketPriceCurrency();" in app_js
    assert "persistBaseMarketHideWeakActivity();" in app_js
    assert "updateBaseMarketPriceCurrencyIcon();" in app_js
    assert "updateBaseMarketPriceTriggerTitle();" in app_js
    assert "function listingAgeText(lot)" in app_js
    assert "listingAgeText(lot)" in app_js
    assert "function baseMarketDemandBadge(row)" in app_js
    assert "function baseMarketWeakActivityBadge(row)" in app_js
    assert "baseMarketPriorityRecheck" in app_js
    assert "baseMarketCollectingNoMatches" in app_js
    assert "row?.count || row?.clean_count || row?.offers || 0" in app_js
    assert "restoreBaseMarketFilters();" in app_js
    assert "scheduleBaseMarketPoll" in app_js
    assert "baseMarketRefreshJob" in app_js
    assert "baseMarketSort: {" in app_js
    assert "function setBaseMarketSort" in app_js
    assert "data-base-market-sort-key" in app_js
    assert "sortedBaseMarketRows(state.baseMarket.rows || [])" in app_js
    assert "baseMarketSortBase: 'Основа'" in i18n_js
    assert "baseMarketSortLots: 'Лотов'" in i18n_js
    assert "baseMarketConvertedToTarget: 'в валюте оценки'" in i18n_js
    assert "baseMarketCurrencyBreakdown: 'Разбивка по валютам лотов'" in i18n_js
    assert "baseMarketOverviewSampleHint: 'Список основ берется из сохраненного каталога" in i18n_js
    assert "baseMarketRefreshRunning: 'сбор основ идет в фоне'" in i18n_js
    assert "baseMarketRefreshRateLimited: 'trade2 ограничил сбор основ'" in i18n_js
    assert "baseMarketBatchProgress: 'порция'" in i18n_js
    assert "baseMarketCatalogProgress: 'каталог'" in i18n_js
    assert "baseMarketLotsChecked: 'лоты'" in i18n_js
    assert "listedAgeMonthsAgo: 'мес. назад'" in i18n_js
    assert "staleListingsIgnored: 'старых отброшено'" in i18n_js
    assert "baseMarketHighDemand: 'Повышенный спрос'" in i18n_js
    assert "baseMarketRecentDemand: 'Недавний всплеск спроса'" in i18n_js
    assert "baseMarketHideWeakActivity: 'Скрыть слабоактивные'" in i18n_js
    assert "baseMarketWeakActivity: 'Слабоактивная'" in i18n_js
    assert "notificationHighDemand: 'Повышенный спрос по основе'" in i18n_js
    assert "{ id: 'high_demand', text: t('notificationHighDemand') }" in app_js
    assert "baseMarketPriorityRecheck: 'приоритет'" in i18n_js
    assert "baseMarketCollectingNoMatches: 'Сбор идет." in i18n_js
    assert "baseMarketInstantOnly: 'мгновенный выкуп'" in i18n_js
    assert "baseMarketLimitAll: 'Все'" in i18n_js
    assert "baseMarketPriceAbove: 'Больше'" in i18n_js
    assert "baseMarketPriceBelow: 'Меньше'" in i18n_js
    assert "refineBaseMarket: 'Уточнить рынок этой основы'" in i18n_js
    assert "if (event.key === 'Enter') {" in app_js
    assert "base-market-title-line" in app_js
    assert "if (state.mainView === 'lots') {\n    renderLotSubtabs();" in app_js
    assert "state.lotSubtab === 'bases'" in app_js
    assert "refreshBaseMarket(false)" in app_js
    assert "const shouldRetryRefresh = String(job?.status || '') === 'rate_limited' && (!retryAt || Date.now() >= retryAt * 1000);" in app_js
    assert "refreshBaseMarket(shouldRetryRefresh)" in app_js
    assert "isBaseMarketPin(item)" in app_js
    assert "historyCurrent = usesHistory ? values[values.length - 1] : market.price" in app_js
    assert "function formatPriceAmount" in app_js
    assert "`${formatPriceAmount(value)} ${currencyLabel(currency)}`" in app_js
    assert "priceInputValue(priceValue)" in app_js
    assert "sellerLotsTab: 'Предметы'" in i18n_js
    assert "sellerLotsTitle: 'Предметы'" in i18n_js
    assert "baseTrackSaved: 'Основа добавлена в отслеживание.'" in i18n_js
    assert "baseMarketPricesPending: 'цены ожидают ответа trade2'" in i18n_js


def test_russian_ui_translates_internal_risk_flags() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    i18n_js = (root / "app" / "web" / "static" / "i18n.js").read_text(encoding="utf-8")

    assert "riskFlagLabel" in app_js
    assert "executionQualityLabel" in app_js
    assert "/api/trade/market-diagnostics" in app_js
    assert "renderMarketDiagnosticsSection" in app_js
    assert "item.execution.risk_flags.slice(0, 3).join(', ')" not in app_js
    assert "large_move_low_volume: t('riskLargeMoveLowVolume')" in app_js
    assert "low_volume: t('riskLowVolume')" in app_js
    assert "riskLargeMoveLowVolume: 'сильное движение цены при малом объеме'" in i18n_js
    assert "riskLowVolume: 'малый объем'" in i18n_js


def test_russian_ui_translates_internal_ai_enums() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    i18n_js = (root / "app" / "web" / "static" / "i18n.js").read_text(encoding="utf-8")

    assert "riskLevelLabel(summary.overall_risk)" in app_js
    assert "dataQualityLabel(summary.data_quality)" in app_js
    assert "phaseLabel(summary.phase)" in app_js
    assert "confidenceLabel(signal.confidence)" in app_js
    assert "confidenceLabel(forecast.confidence)" in app_js
    assert "dataQualityFull: 'полное'" in i18n_js
    assert "phaseDay27: 'дни 2-7'" in i18n_js
    assert "if (tab === 'ops') loadActiveTrades()" not in app_js


def test_russian_i18n_values_do_not_show_internal_english_terms() -> None:
    i18n_js = (Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "i18n.js").read_text(
        encoding="utf-8"
    )
    russian_block = i18n_js.split("\n  en: {", 1)[0]
    visible_values = "\n".join(part.split("'", 1)[0] for part in russian_block.split(": '")[1:])

    forbidden_fragments = [
        "Email",
        " email",
        "Currency",
        "priced",
        "stackable",
        "pasted",
        "recipe-сигналов",
        "price fixing",
        "rate limit",
        "chat id",
        "bot token",
        "Комиссия/spread",
        "Backend",
        "P/L",
        "JSON-контекст",
        "trade2/exchange",
    ]
    for fragment in forbidden_fragments:
        assert fragment not in visible_values

    assert "Почта подтверждена" in visible_values
    assert "лоты с ценой выкупа" in visible_values
    assert "риск ценовой манипуляции" in visible_values


def test_russian_template_fallback_text_is_readable() -> None:
    template = (Path(__file__).resolve().parents[1] / "app" / "web" / "templates" / "live.html").read_text(
        encoding="utf-8"
    )
    parser = _VisibleTemplateTextParser()
    parser.feed(template)
    visible_values = "\n".join(parser.values)

    forbidden_fragments = [
        "Email",
        "Currency",
        "priced-",
        "build-enabling",
        "price fixing",
        "chat id",
        "Telegram chat",
        "JSON-контекст",
        "SQLite-базе",
        "trader",
        "Rarity: Rare",
        "Chart metric",
        "trade2/exchange",
    ]
    for fragment in forbidden_fragments:
        assert fragment not in visible_values

    assert "Почта" in visible_values
    assert "лоты с ценой выкупа" in visible_values
    assert "структурированный контекст рынка" in visible_values



def test_live_ui_has_interactive_canvas_chart_and_mini_chart_hover() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    app_css = (root / "app" / "web" / "static" / "app.css").read_text(encoding="utf-8")
    template = (root / "app" / "web" / "templates" / "live.html").read_text(encoding="utf-8")
    i18n_js = (root / "app" / "web" / "static" / "i18n.js").read_text(encoding="utf-8")

    assert 'data-detail-chart-style="candles"' in template
    assert 'data-detail-chart-style="area"' in template
    assert 'data-detail-chart-layer="ema"' in template
    assert 'data-detail-chart-layer="levels"' in template
    assert 'data-detail-chart-layer="volume"' in template
    assert 'id="detail-chart-reset-zoom"' in template
    assert 'id="detail-chart-legend"' in template
    assert "function buildDetailChartBars" in app_js
    assert "function openTradeEntryPriceFor" in app_js
    assert "function bindMiniChartInteractions" in app_js
    assert "data-mini-chart=" in app_js
    assert ".detail-chart-canvas" in app_css
    assert ".advice-chart-tooltip" in app_css
    assert "chartStyleCandles: 'Свечи'" in i18n_js
    assert "chartStyleCandles: 'Candles'" in i18n_js



def test_live_ui_has_cmdk_drawer_and_sonner_toasts() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    app_css = (root / "app" / "web" / "static" / "app.css").read_text(encoding="utf-8")
    template = (root / "app" / "web" / "templates" / "live.html").read_text(encoding="utf-8")
    i18n_js = (root / "app" / "web" / "static" / "i18n.js").read_text(encoding="utf-8")

    assert 'id="cmdk-trigger-btn"' in template
    assert 'id="cmdk-modal"' in template
    assert 'id="detail-drawer-backdrop"' in template
    assert 'id="detail-drawer-close"' in template
    assert 'id="toast-stack"' in template
    assert "function showToast" in app_js
    assert "function openCmdk" in app_js
    assert "function closeItemDetail" in app_js
    assert "function stepSelectedMarketRow" in app_js
    assert "function selectCategoryById" in app_js
    assert ".item-detail-panel.detail-drawer" in app_css
    assert ".sonner-stack" in app_css
    assert ".cmdk-modal" in app_css
    assert "cmdkGroupItems: 'Позиции рынка'" in i18n_js
    assert "cmdkGroupItems: 'Market items'" in i18n_js



def test_signals_page_prioritizes_metrics_over_news_and_links() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    template = (root / "app" / "web" / "templates" / "live.html").read_text(encoding="utf-8")

    assert "portfolio-advice-launch" not in template
    assert "portfolio-advice-report" not in template
    assert template.index('id="advice-list-market"') < template.index('class="portfolio-advice-panel"')
    assert "currencySignalsOfficialNews" not in app_js
    assert "eventHotspots" in app_js



def test_mini_charts_use_hidpi_canvas_without_svg_distortion() -> None:
    root = Path(__file__).resolve().parents[1]
    app_js = (root / "app" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    app_css = (root / "app" / "web" / "static" / "app.css").read_text(encoding="utf-8")

    assert "function drawMiniCanvasChart" in app_js
    assert "function hydrateMiniCanvasCharts" in app_js
    assert 'class="mini-chart-canvas"' in app_js
    assert "data-mini-item-id=" in app_js
    assert ".mini-chart-canvas-wrap" in app_css
    assert ".mini-chart-canvas" in app_css



def test_poe2_ru_grammar_and_structured_explicit_mods_are_resolved() -> None:
    from app.trade2 import _clean_trade_text, _item_stat_mods, _normalize_item_listing

    raw_name = (
        "<<set:MS>><<set:M>><<set:S>>"
        "<if:MS>{Вихревой}<elif:FS>{Вихревая}<elif:NS>{Вихревое}"
        "<elif:MP>{Вихревые}<elif:FP>{Вихревые}<elif:NP>{Вихревые} виток"
    )
    assert _clean_trade_text(raw_name) == "Вихревой виток"
    assert _clean_trade_text("+9% к сопротивлению [Resistances|молнии]") == "+9% к сопротивлению молнии"

    raw_entry = {
        "id": "lot-1",
        "listing": {
            "account": {"name": "Seller#1234", "online": True},
            "indexed": "2026-12-01T12:00:00Z",
            "stash": {"name": "~price 1 mirror"},
            "price": {"type": "~price", "amount": 1, "currency": "mirror"},
        },
        "item": {
            "name": raw_name,
            "typeLine": "Кольцо с аметистом",
            "baseType": "Кольцо с аметистом",
            "rarity": "Rare",
            "ilvl": 80,
            "explicitMods": [
                {
                    "description": "+12 к максимуму здоровья",
                    "domain": "explicit",
                    "hash": "stat.explicit.stat_3299347043",
                    "mods": [{"name": "<if:MS>{Крепкий}<elif:FS>{Крепкая}", "tier": "P9", "magnitudes": [{"min": "10", "max": "19"}]}],
                },
                {
                    "description": "+9% к сопротивлению [Resistances|молнии]",
                    "domain": "explicit",
                    "hash": "stat.explicit.stat_1671376347",
                    "mods": [{"name": "облака", "tier": "S8", "magnitudes": [{"min": "6", "max": "11"}]}],
                },
            ],
            "extended": {
                "hashes": {
                    "explicit": [["explicit.stat_3299347043", [0]], ["explicit.stat_1671376347", [1]]],
                }
            },
        },
    }

    stat_mods = _item_stat_mods(raw_entry["item"])
    assert len(stat_mods) == 2
    assert stat_mods[0]["id"] == "explicit.stat_3299347043"
    assert stat_mods[0]["text"] == "+12 к максимуму здоровья"
    assert stat_mods[0]["tier"] == "P9"
    assert stat_mods[0]["min"] == 10.0
    assert stat_mods[0]["max"] == 19.0
    assert stat_mods[1]["text"] == "+9% к сопротивлению молнии"

    lot = _normalize_item_listing(raw_entry)
    assert lot is not None
    assert lot["display_name"] == "Вихревой виток Кольцо с аметистом"
    assert lot["explicit_mods"] == ["+12 к максимуму здоровья", "+9% к сопротивлению молнии"]
    assert all(isinstance(mod, str) for mod in lot["explicit_mods"])
