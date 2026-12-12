from scrapers.news.models import NewsSourceConfig

# db_source values match www/pages/revista_presei/by_source.php so per-newspaper widgets populate automatically.
NEWS_SOURCES: dict[str, NewsSourceConfig] = {
    "hotnews": NewsSourceConfig(
        cli_name="hotnews",
        db_source="hotnews",
        feed_url="https://hotnews.ro/c/actualitate/politic/feed",
        body_selectors=("div.article-single-content", "article"),
        use_rss_content_encoded=False,
    ),
    "mediafax": NewsSourceConfig(
        cli_name="mediafax",
        db_source="mediafax",
        feed_url="https://www.mediafax.ro/politic/feed",
        body_selectors=("div.single__content", "article"),
        use_rss_content_encoded=True,
    ),
    "gandul": NewsSourceConfig(
        cli_name="gandul",
        db_source="gandul",
        feed_url="https://www.gandul.ro/politica/feed",
        body_selectors=("div.single__content", "article"),
        use_rss_content_encoded=True,
    ),
    "zf": NewsSourceConfig(
        cli_name="zf",
        db_source="ziarul financiar",
        feed_url="https://www.zf.ro/rss/politica/",
        body_selectors=("div.text-content", "div.article"),
        use_rss_content_encoded=False,
    ),
    "adevarul": NewsSourceConfig(
        cli_name="adevarul",
        db_source="adevarul",
        feed_url="https://adevarul.ro/rss/politica",
        body_selectors=("main", "article"),
        use_rss_content_encoded=False,
    ),
    "digi24": NewsSourceConfig(
        cli_name="digi24",
        db_source="digi24",
        feed_url="https://www.digi24.ro/rss/stiri/actualitate/politica",
        body_selectors=("div.entry", "main#article-content", "article.article-story"),
        exclude_selectors=(
            "div.swiper-widget-article",
            "div.ad-wrapper",
            "div.video-player",
            "p.skip-count",
        ),
        strip_tail_patterns=(
            r"\bEditor\s*:\s*.*$",
            r"Urm[ăa]re[șş]te\s+[șş]tirile\s+Digi24\.ro.*$",
        ),
        use_rss_content_encoded=False,
    ),
    "stirileprotv": NewsSourceConfig(
        cli_name="stirileprotv",
        db_source="Știrile ProTV",
        feed_url="https://rss.stirileprotv.ro/",
        include_categories=("Știri Politice",),
        include_url_prefixes=("/stiri/politic/",),
        body_selectors=("div.article-text", "article#mainArticle", "main#content"),
        exclude_selectors=(
            "div.ai-summary",
            "section.article-summary",
            "div.banner-outer-wrapper",
        ),
        strip_tail_patterns=(
            r"Urm[ăa]re[șş]te\s+[ȘŞ]tirile\s+PRO\s*TV.*$",
            r"Vezi\s+articolele\s+pe\s+care\s+[țţ]i\s+le-am\s+preg[ăa]tit.*$",
        ),
        use_jsonld_body=True,
        use_rss_content_encoded=False,
    ),
    "libertatea": NewsSourceConfig(
        cli_name="libertatea",
        db_source="libertatea",
        feed_url="https://www.libertatea.ro/feed",
        listing_url="https://www.libertatea.ro/politica",
        listing_link_selectors=(
            "div.gridWidgetTypeGenericList div.linkOverlay a[href]",
            "div.linkOverlay a[href]",
        ),
        listing_url_pattern=r"^https://www\.libertatea\.ro/(stiri|politica)/[a-z0-9-]+-[a-z0-9]+$",
        include_categories=("Politică",),
        exclude_url_prefixes=(
            "/publicitate-advertorial/",
            "/entertainment/",
            "/lifestyle/",
            "/sport/",
        ),
        body_selectors=("div.RroStoryContent", "article"),
        exclude_selectors=(
            "div#commentsList",
            "div.related-articles",
            "div.banner",
        ),
        use_rss_content_encoded=True,
        min_rss_body_chars=600,
        max_items=30,
        delay_seconds=1.0,
        # Opt-in: Ringier's Cloudflare edge returns HTTP 429/CAPTCHA to AWS eu-central-1 IPs;
        # works reliably from residential IPs via `--source libertatea`.
        enabled_in_daily=False,
    ),
}
