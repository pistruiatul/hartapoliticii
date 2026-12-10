from scrapers.news.rss_base import RssSourceConfig

# db_source values match www/pages/revista_presei/by_source.php so per-newspaper widgets populate automatically.
NEWS_SOURCES: dict[str, RssSourceConfig] = {
    "hotnews": RssSourceConfig(
        cli_name="hotnews",
        db_source="hotnews",
        feed_url="https://hotnews.ro/c/actualitate/politic/feed",
        body_selectors=("div.article-single-content", "article"),
        use_rss_content_encoded=False,
    ),
    "mediafax": RssSourceConfig(
        cli_name="mediafax",
        db_source="mediafax",
        feed_url="https://www.mediafax.ro/politic/feed",
        body_selectors=("div.single__content", "article"),
        use_rss_content_encoded=True,
    ),
    "gandul": RssSourceConfig(
        cli_name="gandul",
        db_source="gandul",
        feed_url="https://www.gandul.ro/politica/feed",
        body_selectors=("div.single__content", "article"),
        use_rss_content_encoded=True,
    ),
    "zf": RssSourceConfig(
        cli_name="zf",
        db_source="ziarul financiar",
        feed_url="https://www.zf.ro/rss/politica/",
        body_selectors=("div.text-content", "div.article"),
        use_rss_content_encoded=False,
    ),
    "adevarul": RssSourceConfig(
        cli_name="adevarul",
        db_source="adevarul",
        feed_url="https://adevarul.ro/rss/politica",
        body_selectors=("main", "article"),
        use_rss_content_encoded=False,
    ),
}
