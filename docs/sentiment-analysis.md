# News Sentiment Analysis & TypeSafe AI JEV

This document captures the product definition, architectural decisions, calibration principles, and operational caveats behind Harta Politicii's per-politician news sentiment pipeline. It focuses on the "why" and non-obvious tradeoffs rather than code walkthroughs.

## 1. What We Measure (and What We Don't)

Harta Politicii measures **entity-level political favorability** in Romanian news: whether an article improves or harms a *specific mentioned politician's* public standing. This is deliberately different from generic document-level sentiment analysis.

Key domain rules calibrated for Romanian political journalism:

- **Topic negativity is not politician unfavorability:** An article whose topic is negative (*"X critică risipa bugetară și propune reducerea cheltuielilor"*) uses negative words but does not harm X's standing (`neutral` or mildly `favorable` for X). Conversely, dry, factual prose reporting a DNA indictment of X (*"DNA a deschis dosar penal pe numele lui X"*) is strongly `unfavorable` for X.
- **Routine partisan attacks (`"A îl atacă pe B"`):** Standard political back-and-forth is `neutral` for the attacker (`A`). It is `unfavorable` for the target (`B`) only when the criticism is central and substantive (e.g., headline-level or the main thrust of the piece), not a throwaway remark or a background list of party colleagues.
- **Policy announcements and proposals:** Factual reporting of a politician's policy stance or legislative proposal is `neutral`, even on polarizing topics, unless the article actively frames it around public backlash, failure, or broken promises.
- **Per-politician asymmetry within one article:** A single article routinely produces different labels for different people mentioned in it (for example, `favorable` for a departing figure being praised, `neutral` for the colleague making the statement, and `unfavorable` for the party leader being blamed).
- **Headline and lead weighting:** Romanian political headlines carry outsized framing weight; passing background mentions late in an article should lean `neutral`.
- **Legacy non-person rows in `people`:** Historical imports left a few institutional entries (such as *"Direcţia Naţională Anticorupţie"*) inside the `people` table. Because the rubric evaluates reputational impact on the named entity, JEV naturally scores these `neutral` rather than emitting noisy badges.

## 2. Why TypeSafe AI JEV (`docs.typesafe.ai`)

Instead of prompting a generative chat LLM to emit JSON, classification uses TypeSafe AI's **JEV** ("System One") decision model (`POST https://api.typesafe.ai/v1/systemone`, `jev-latest`):

- **Single-state fan-out:** We send an article once as `state` (`source`, `title`, `body`) and attach one `choice` question per mentioned politician (`favorable`, `neutral`, `unfavorable`). JEV encodes the article once and evaluates all politicians in parallel, returning typed decisions with calibrated per-class probabilities and a confidence score — with zero JSON-parsing fragility or prose drift.
- **Economics that enable iteration:** Self-serve pricing is metered on input tokens (~$0.042 per million input tokens) with free output tokens. Classifying 100 full Romanian articles (~260 mentions) uses ~260k input tokens (~$0.01). Steady-state daily runs cost roughly $0.10–$0.30/month, and re-classifying thousands of archived texts after a rubric or model upgrade costs pennies.
- **Minimal HTTP integration:** The crawler talks to `/v1/systemone` directly over `requests` (already a dependency) rather than pulling in an extra SDK, keeping the `crawler` container small and reusing standard bounded-retry patterns. Articles mentioning more than 20 politicians are chunked into batches of 20 questions so requests stay comfortably inside JEV's context bounds.

## 3. Pipeline Placement & Full-Text Storage Tradeoffs

### Why sentiment is a decoupled second stage inside `crawler`

The production security boundary ([docs/scrapers.md](scrapers.md)) keeps `ingest-api` on an `internal: true` Docker network with zero internet egress because it holds RW MariaDB credentials. Only `crawler` has outbound internet access, so JEV calls must live in `crawler` — never in `ingest-api` or `web`.

Rather than calling JEV inline while parsing each RSS feed, sentiment runs as a separate stage immediately after news ingestion (automatically at the end of `python -m scrapers run --all`, or standalone via `python -m scrapers sentiment`):

- **Fault isolation:** If JEV is temporarily unreachable, rate-limited, or unconfigured (e.g., local development without an API key), RSS ingestion still succeeds and sentiment skips cleanly without failing the daily cron.
- **Deduplication by construction:** RSS feeds overlap across days. Asking `ingest-api` for mentions missing a sentiment row guarantees we never pay to classify the same `(article, politician)` twice.
- **One code path for daily runs and replay:** Backfilling or testing a new rubric uses the exact same pipeline (`--reclassify` / `--dry-run --show-samples`).

### Why we store full plain-text articles separately (`news_article_texts`)

- **Re-classification without re-crawling:** `/data/crawler-cache` is pruned after 14 days, and Romanian news URLs eventually rot, move behind paywalls, or change DOM layout. Keeping clean plain text lets us iterate on sentiment rubrics, adopt newer JEV releases, or add future offline NLP (topic tags, better NER/disambiguation) without touching upstream sites.
- **Negligible storage footprint:** Five political RSS feeds add ~15k–25k matched articles/year at ~3–4 KB plain text each (~80–100 MB/year uncompressed on the 30 GiB `/data` EBS volume, ~25–30 MB/year gzipped in nightly S3 backups).
- **Schema and exposure isolation:** Full text lives in a dedicated InnoDB table (`news_article_texts`), never as a column on the legacy MyISAM `news_articles` table, keeping legacy PHP reads fast and untouched. Full article text is strictly internal for NLP and must **never** be exposed publicly by the read-only `web` container.
- **Boilerplate cutoff before persistence:** Text is truncated before Romanian *"Citește și"* ("Read also") link blocks before storage so unrelated teaser headlines do not pollute either entity extraction or JEV sentiment classification.

### Why sentiment lives in `news_people_sentiment` with full probabilities

- Legacy MyISAM `news_people` is never altered; sentiment is stored in an additive InnoDB table (`news_people_sentiment`) created idempotently on `ingest-api` startup (`NewsRepository.ensure_schema()`).
- Storing `confidence` alongside all three class probabilities (`prob_favorable`, `prob_neutral`, `prob_unfavorable`) decouples **classification** from **display thresholding** — we can adjust the UI confidence cutoff in PHP without re-calling JEV.
- Storing `model` and `rubric_version` enables auditing and targeted `--reclassify` passes whenever the rubric evolves.
- PHP read queries fall back gracefully if `news_people_sentiment` does not yet exist, keeping deploys order-independent between `web` and `ingest-api`.

## 4. Confidence Thresholding & Calibration Workflow

- **Display gate (`confidence >= 0.65`):** We intentionally favor **precision over recall**. Only clearly favorable or clearly unfavorable mentions render green `+` or red `−` badges; neutral and low-confidence mentions (`< 0.65`) stay visually neutral. In live calibration on Romanian press, `0.65` cleanly kept strong attacks/praise visible while suppressing borderline PR pieces (0.55–0.64) and secondary co-signers in party press releases (0.40–0.60).
- **Adjusting threshold vs. rubric:**
  - Changing the `0.65` threshold is a PHP-only change (in `www/hp-includes/news.php` for both per-article pills and 7-day aggregates) — no JEV calls needed.
  - Changing classification criteria requires bumping `rubric_version` (e.g., `v1` → `v2`), running `python -m scrapers sentiment --limit 25 --dry-run --show-samples --reclassify --rubric-version v2` against real articles locally to verify calibration, and then running without `--dry-run` to refresh stored rows.

## 5. Frontend Display Conventions & Gotchas

- **Consistent color grammar everywhere news pills appear:** Scoped under `.mentions_block` in `www/styles.css`, neutral/unclassified mentions use soft gray pills so green (`+`, favorable) and red (`−`, unfavorable) pills stand out immediately across the homepage, Person pages (compact and expanded), Revista Presei, per-newspaper pages, electoral colleges, and UGC links. Non-news uses of `.news_list_mention` (e.g., vote tags, declaration attributions) sit outside `.mentions_block` and keep their legacy styling.
- **Person-page `.highlight` interaction:** On a politician's own profile page, their mention pill receives `.highlight` (and is floated first). Legacy CSS painted `.news_list_mention.highlight` bright green (`#ccffcc`), which would falsely signal "favorable" on negative articles. `.mentions_block .news_list_mention.highlight` deliberately uses **bold text + a stronger matching border** instead of forcing a green background, preserving accurate red/gray/green sentiment semantics.
- **7-day stacked sentiment bars (homepage sidebar & `?cid=14&sid=3`):** Rather than collapsing a week of coverage into a single average score (which hides polarization as "neutral"), each politician gets a 3-segment proportional bar (green / gray / red) with an exact Romanian count tooltip. Politicians with zero classified articles in the 7-day window omit the bar completely so unclassified rows are never mistaken for 100% neutral.
- **Smarty & CloudFront cache invalidation:** Homepage and person news views are Smarty-cached and sit behind CloudFront's 6h HTML cache. `scrapers/scrapers/cli.py` adds upserted sentiment rows to `total_inserted` so `infra/scripts/run-crawlers.sh` triggers `post-crawler.sh` (Smarty flush + CloudFront `/*` invalidation) whenever fresh sentiment scores are written.

## 6. Credentials & Operations

- **Local development:** Set `TYPESAFE_API_KEY` in the shell (e.g., `~/.zshrc`) or an untracked `.env`; `docker-compose.yml` forwards it only to `crawler`. Never commit keys.
- **Production (AWS `eu-central-1`):** Stored as a `$0/mo` Standard `SecureString` in AWS SSM Parameter Store at `/hartapoliticii/typesafe-api-key` (readable by the existing EC2 instance role's `hartapoliticii/*` SSM policy). `infra/scripts/fetch-secrets.sh` writes it exclusively into `/run/hartapoliticii/crawler.env` (`0600`), never into `web.env`, `db.env`, or `ingest-api.env`.
