# AWS Deployment Plan

Status: **Live on AWS** (`eu-central-1` + `us-east-1`, deployed and verified end-to-end).

This document captures the target AWS deployment architecture, security model, Infrastructure-as-Code (`infra/`) layout, required Docker/PHP adjustments, and operational runbook for hosting Harta Politicii (`hartapoliticii.ro`) on a small hobby budget.

## Goals and Constraints

- **Budget and traffic:** Low-traffic hobby site; minimize fixed monthly costs (no NAT Gateway, no ALB, no managed RDS unless opted into later).
- **Read-only public surface:** Public visitors do not log in, register, or post comments. All write/admin/WordPress endpoints are removed from the production image and blocked at the edge.
- **Crawler-ready:** The database and photo directories remain writable from an isolated crawler workflow so `python/` and `java/` crawlers can be revived to populate new data.
- **Public repository hygiene:** This entire repository is public. Zero secrets, AWS account IDs, personal emails, or account-specific resource IDs may ever be committed to git.
- **Legacy runtime constraints:** The web app requires PHP 5.6 (`mysql_*`, `ereg`/`split`), WordPress 3.2.1, Smarty 2.6.26, and MariaDB 10.6 with `sql_mode=""` and `utf8` for the ~750 MB MySQL 5.5-era dump (see [local-setup.md](local-setup.md)).

## Architecture Overview

- **Primary region:** `eu-central-1` (Frankfurt, lowest latency to Romania) for VPC, EC2, EBS, ECR, S3, Secrets Manager, and the CloudFront distribution stack.
- **Global/edge security region:** `us-east-1` (required by AWS for CloudFront ACM certificates and `CLOUDFRONT`-scoped AWS WAFv2 Web ACLs), wired via CDK `crossRegionReferences: true`.

```text
Visitors ──▶ Route 53 (hartapoliticii.ro + www -> 301 to apex)
               │
               ▼
          CloudFront (PriceClass 100: EU + NA, ACM cert in us-east-1)
            ├── AWS WAFv2 Web ACL (us-east-1):
            │     • Rate limit: 200 req/5m on dynamic PHP, 1,500 req/5m overall (static excluded from strict limit)
            │     • AWSManagedRulesAmazonIpReputationList
            │     • AWSManagedRulesSQLiRuleSet (Block mode) + AWSManagedRulesKnownBadInputsRuleSet
            │     • WAF CloudWatch Logs (30d retention, LoggingFilter: DROP ALLOW / KEEP BLOCK+COUNT)
            ├── CloudFront Function (strict path allowlist + URI normalization guard + www->apex 301)
            ├── Response Headers Policy (AWS managed SecurityHeadersPolicy)
            ├── Cache Behaviors: static (30d), read-only /api/* (short TTL), HTML (6h, full query allowlist, 10-30s error TTLs)
            └── Standard Access Logs -> encrypted S3 bucket (S3_MANAGED, BUCKET_OWNER_PREFERRED, 30d lifecycle)
               │  (HTTPS only + X-Origin-Secret header via Secrets Manager dynamic ref)
               ▼
          EC2 t3a.small (eu-central-1, public subnet, Elastic IP, NO NAT GW, NO ALB, NO SSH/port 22)
            SG: TCP 443 inbound ONLY from CloudFront managed prefix list (pl-a3a144ca)
            Root EBS: 20 GB encrypted gp3 | Data EBS: 30 GB encrypted gp3 (RETAIN: MariaDB + images/people*)
            CPU credits: standard | 2 GB swap | IMDSv2 required (HopLimit = 1) | SSM Session Manager
            Host systemd timers (use IMDSv2 cleanly on host):
              • lego / certbot-dns-route53 -> Let's Encrypt cert for origin.hartapoliticii.ro mounted :ro into Caddy
              • nightly flock-serialized mysqldump (0600 defaults-extra-file) -> encrypted S3 backup bucket
              • hourly Smarty 2 cache pruner (`prune-smarty-cache.sh`, deletes expired >25h and 0-byte >5m files)
              • post-crawler S3 photo sync + Smarty cache clear + CloudFront /* invalidation
            Docker Compose (docker/compose.prod.yml):
              ├── caddy   (stock caddy:2-alpine; checks & redacts X-Origin-Secret; mirrors allowlist;
              │            sets Host: hartapoliticii.ro & X-Forwarded-Proto: https; strips Set-Cookie; sets Cache-Control)
              ├── web     (php:5.6-apache pulled from private ECR; internal:true Docker network = ZERO egress/IMDS;
              │            read_only:true; /var/www/html/cache on EBS /data/smarty-cache; 64m tmpfs for templates_c; images/people* :ro; hp_web SELECT-only)
              ├── db      (mariadb:10.6 on internal network only; sql_mode=""; secure_file_priv=/dev/null; tuned for 2 GB RAM)
              └── crawler (profiles: ["crawler"]; RW hp_crawler creds; isolated from web)
```

## Security Model and Hardening Decisions

This design accounts for an open-source codebase running EOL PHP 5.6, WordPress 3.2.1, and raw `$_GET` SQL interpolation.

### 1. Public-Repository Secret and Metadata Hygiene

- **Auto-generated secrets in AWS Secrets Manager:** Four independently auto-generated secrets (`origin-secret`, `db-root`, `db-web`, `db-crawler`, each 40 alphanumeric chars with `excludePunctuation: true`, ~$1.60/mo total) live in Secrets Manager, and the 8 WordPress keys/salts are generated once on the encrypted `/data` EBS volume (since WP logins are disabled). Never put secrets in source files, CLI flags, or EC2 `user-data.sh`.
- **CloudFront origin secret:** Reference `X-Origin-Secret` via CloudFormation dynamic reference (`{{resolve:secretsmanager:...}}` emitted by `originSecret.secretValue.unsafeUnwrap()`). Note that CloudFormation resolves this at deploy time, so rotating `X-Origin-Secret` requires re-deploying `HartaPoliticiiEdgeStack` and re-running `fetch-secrets.sh` + reloading Caddy in sync.
- **Per-container runtime secret files:** On boot, a host script fetches the Secrets Manager JSON via the EC2 instance profile and writes separate `0600` root-only env files so `web` only receives `hp_web` + WP salts, `caddy` only receives `X-Origin-Secret`, and `db`/host scripts receive `root`/`hp_crawler`.
- **No AWS account IDs, emails, or resource IDs in git:** `infra/bin/hartapoliticii.ts` resolves the AWS account from `process.env.CDK_DEFAULT_ACCOUNT`. Local settings (such as the AWS Budgets alert email) live in a gitignored `infra/config.local.json` (with a committed placeholder `infra/config.example.json`). `infra/cdk.context.json`, `infra/cdk.out/`, `infra/node_modules/`, `infra/.env*`, and `*.pem`/`*.key` are gitignored, and CDK `fromLookup()` calls are avoided.

### 2. Edge Allowlist, WAF, and Origin Protection

- **Strict path allowlist (not a blacklist):** Enforced identically at three layers (CloudFront Function, Caddy, and Apache). Rejects any non-`GET`/`HEAD` request and any URI containing `//`, `..`, `\`, null bytes, or encoded slashes (`%2f`/`%5c`) to prevent normalization bypasses. Allows only `/`, `/index.php`, `/api/search.php`, `/api/get_svs.php`, `/api/compass_vote_details.php`, `/eurosim.php` (if kept), and static asset prefixes (`/css/`, `/js/`, `/images/`, `/i/`, `/banner/`, `/styles*.css`, `/favicon.ico`, `/wp-content/themes/pistruiatul/`).
- **WAF anti-bot and SQLi controls:** Uses `AWSManagedRulesAmazonIpReputationList` + rate-based rules (avoiding the ~$10/mo base fee of WAF Bot Control) plus `AWSManagedRulesSQLiRuleSet` (enforced in `Block` mode after verifying live probes were genuine `sqlmap` attacks) and `AWSManagedRulesKnownBadInputsRuleSet`. Rate limiting excludes static extensions (`.css`, `.js`, `.jpg`, `.jpeg`, `.png`, `.gif`, `.ico`) from the strict dynamic cap (200 req / 5 min on dynamic PHP; 1,500 req / 5 min overall) so listing pages with 30+ politician thumbnails don't throttle legitimate users. WAF CloudWatch Logs use a `LoggingFilter` (`DefaultBehavior: DROP`, keeping `BLOCK`, `COUNT`, and `EXCLUDED_AS_COUNT`) with 30-day retention so normal `ALLOW` traffic (already logged to S3 by CloudFront) does not push CloudWatch Logs past the 5 GB/mo Free Tier.
- **Preventing CloudFront bypass:** Because any AWS account can create a CloudFront distribution sharing AWS's managed CloudFront prefix list (`pl-a3a144ca` in `eu-central-1`), Caddy's `X-Origin-Secret` validation is mandatory. Caddy explicitly redacts `request>headers>X-Origin-Secret` from access logs so the shared secret is never written to disk or CloudWatch.

### 3. Container, Network, and IAM Isolation

- **IMDSv2 hop limit = 1 + internal Docker network:** Keeping `HttpPutResponseHopLimit = 1` ensures host services (SSM agent, `lego`/`certbot` TLS renewal, backup timer, post-crawler S3/CloudFront sync) work with the instance profile while bridged containers cannot reach `169.254.169.254`. Placing `web` on an `internal: true` Docker network removes its default route entirely (zero outbound internet and zero IMDS reachability).
- **Host-side TLS instead of custom Caddy builds:** Compiling `caddy-dns/route53` on a 2 GB host risks OOM and breaks under `HopLimit = 1`. Instead, a host-side systemd timer runs `lego` (or `certbot-dns-route53`) to renew the `origin.hartapoliticii.ro` cert and mounts it `:ro` into stock `caddy:2-alpine`.
- **Least-privilege EC2 IAM instance profile:**
  - **Route 53:** Scoped with AWS condition keys `route53:ChangeResourceRecordSetsNormalizedRecordNames = ["_acme-challenge.origin.hartapoliticii.ro"]` and `route53:ChangeResourceRecordSetsRecordTypes = ["TXT"]` — cannot modify apex/site records.
  - **S3 Backups:** `s3:PutObject` only (no `DeleteObject` or `DeleteObjectVersion`), with S3 Versioning and Object Lock (or lifecycle-only expiration) to prevent backup tampering.
  - **ECR:** Read-only pull from the app's private ECR repository.
  - **SSM & CloudFront:** `AmazonSSMManagedInstanceCore` plus `cloudfront:CreateInvalidation` scoped strictly to this distribution ARN.
- **Immutable ECR image:** Build the production PHP 5.6 image locally or in CI from a pinned `linux/amd64` digest of `php:5.6-apache` and push to private ECR (~$0.05/mo). Because `mbstring` and `getimagesize()` are built in and `gd` is unused once `header-img.php` is removed, `Dockerfile.prod` compiles only `mysql` and `mysqli` against built-in `mysqlnd` with zero `apt-get` installs (eliminating `archive.debian.org` supply-chain risk). Add a root `.dockerignore` excluding `www/cache/`, `www/templates_c/`, and `www/secret/db_user.php`.
- **Read-only web container & pruned EBS Smarty cache:** Run `web` with `read_only: true`, mount `/var/www/html/templates_c`, `/tmp`, and `/var/run/apache2` on size-capped `tmpfs`, and bind-mount `/var/www/html/cache` to `/data/smarty-cache` (`33:33`, `0755`) on the 30 GB EBS data volume with an hourly host systemd timer (`prune-smarty-cache.sh`) deleting expired files (>25h, preserving 24h `cache_lifetime = 86400` entries) and any stale 0-byte files (>5m). Earlier testing showed a 64 MB `tmpfs` for `/var/www/html/cache` fills up under crawler traffic (Smarty 2 never evicts old keys), causing `ENOSPC` mid-write truncation of cached templates that CloudFront then caches as `200 OK`. Mount `images/people`, `images/people_medium`, and `images/people_tiny` `:ro` with `php_admin_flag engine off`.

### 4. Database Isolation and PII Scrubbing

- **Privilege split:** `hp_web` has `SELECT` only (no `FILE` privilege), and MariaDB runs with `secure_file_priv=/dev/null` so `SELECT ... INTO OUTFILE` is impossible. `hp_crawler` has read/write access and is never exposed to the `web` container. User provisioning runs via an idempotent script (not only `docker-entrypoint-initdb.d`, which skips non-empty volumes).
- **Post-import PII scrub:** Because `SELECT`-only SQLi could still read sensitive columns, run a post-import scrub script to anonymize/wipe `wp_users` (`user_pass`, `user_email`, `user_activation_key`), `wp_comments` (`comment_author_email`, `comment_author_IP`), unused plugin API keys in `wp_options`, `log_searches`, and `moderation_queue` (or revoke `SELECT` on sensitive tables/columns from `hp_web`; `despre.php` only needs `wp_users.ID`).
- **Separate retained EBS data volume:** Store MariaDB data and `images/people*` on a dedicated 30 GB encrypted `gp3` EBS volume (`RemovalPolicy.RETAIN`) with `userDataCausesReplacement: false` on the EC2 instance so AMI refreshes or user-data updates never wipe data.

## CloudFront Caching Details

- **HTML caching without WordPress interference:** WordPress emits `Cache-Control: no-cache, must-revalidate, max-age=0` on several paths loaded via `index.php` and `person_comments.php`. Caddy strips `Set-Cookie` (`header_down -Set-Cookie`) and emits `Cache-Control: public, max-age=21600` on `200 OK` HTML responses. Configure short CloudFront error TTLs (10–30s) so `4xx`/`5xx` errors are not cached for hours.
- **Host header and canonical domain:** CloudFront sends `Host: origin.hartapoliticii.ro` to Caddy; Caddy rewrites `header_up Host hartapoliticii.ro` and `header_up X-Forwarded-Proto https` for Apache. The CloudFront Function 301-redirects `www.hartapoliticii.ro` to `https://hartapoliticii.ro` to avoid splitting the cache.
- **Cache key query parameters (filtered at the edge):** CloudFront `CachePolicy` caps explicit query-string allowlists at 10 parameters. To support all active site parameters while still preventing cache-busting, `infra/lib/cloudfront-fn/read-only-guard.js` strips unknown query parameters before cache lookup, and the HTML/API cache policies key on `all` surviving query parameters:
  - **Default HTML behavior:** `cid`, `sid`, `name`, `id`, `colegiul`, `cam`, `sim`, `exp`, `p`, `q`, `start`, `sort`, `order`, `maverick`, `showall`, `college_restrict`, `from`, `room`, `year`, `tagid`, `feed`, `paged`, `cat`, `m`, `s`, `dq`, `decl_type`, `decl_id`, `declaration_id`, `text_mode`, `force`.
  - **`/api/*` behavior:** Shorter TTL (5m default), allowing `q`, `term`, `limit`, `autocomplete`, `e`, `w`, `n`, `s`, `z`, `sv`, `tagId`, `personId`, `room`, `year`.
  - **Static behavior:** `/images/*`, `/css/*`, `/js/*`, `/i/*`, `/banner/*`, `/wp-content/themes/pistruiatul/*` cached 30 days, allowing only `?v=` cache-busters.

## Implemented Files and Changes

### 1. `infra/` Directory (AWS CDK v2, TypeScript)

```text
infra/
├── bin/
│   └── hartapoliticii.ts          # CDK app entry (us-east-1 + eu-central-1 stacks, CDK_DEFAULT_ACCOUNT)
├── lib/
│   ├── config.ts                  # Loads defaults + gitignored config.local.json + CDK -c overrides
│   ├── dns-stack.ts               # Stateful (RETAIN, terminationProtection): Route 53 Hosted Zone
│   ├── edge-security-stack.ts     # us-east-1: DNS-validated ACM cert + CLOUDFRONT WAFv2 Web ACL + WAF CW Logs
│   ├── storage-stack.ts           # Stateful (RETAIN, terminationProtection): S3 backups/media/logs, ECR, 4 Secrets Manager secrets
│   ├── compute-stack.ts           # eu-central-1: VPC (public only), EIP, SG (pl-a3a144ca), EC2 t3a.small, retained data EBS, IAM profile, origin DNS A record
│   ├── edge-stack.ts              # eu-central-1: CloudFront distribution + Response Headers Policy + Route 53 A/AAAA aliases + AWS Budget alarm
│   └── cloudfront-fn/
│       └── read-only-guard.js     # Strict allowlist, normalization guard, GET/HEAD-only, www->apex 301, query filtering
├── scripts/
│   ├── user-data.sh               # EC2 bootstrap: mount data EBS, 2 GB swap, Docker, Compose, Certbot venv, systemd timers (no secrets)
│   ├── fetch-secrets.sh           # Pulls Secrets Manager values via IMDSv2 -> per-container 0600 env files in /run/hartapoliticii/
│   ├── renew-origin-cert.sh       # Host Certbot Route 53 DNS-01 cert renewal -> /etc/hartapoliticii/certs + Caddy reload
│   ├── backup-db.sh               # Nightly flock-serialized gzipped mysqldump -> encrypted Object-Locked S3
│   ├── prune-smarty-cache.sh      # Hourly cleanup of expired (>25h) and 0-byte (>5m) Smarty cache files in /data/smarty-cache
│   ├── post-crawler.sh            # Host script after crawler runs: syncs images/people* to S3, clears Smarty cache, invalidates CloudFront /*
│   ├── init-db-users.sh           # Idempotent hp_web (SELECT-only) + hp_crawler (RW) MariaDB user setup
│   └── scrub-prod-db.sql          # Post-import PII scrub, wp_options HTTPS URL update, disable WP comments/registration/plugins
├── config.example.json            # Committed placeholder config (domain, budget amount, optional email key)
├── cdk.json
├── package.json
├── tsconfig.json
├── README.md
└── .gitignore                     # Ignores node_modules/, cdk.out/, cdk.context.json, config.local.json, .env*
```

### 2. Production Docker and Crawler Files (`docker/`)

- **`docker/web/Dockerfile.prod`:** Hardened `linux/amd64` production image built from the repository root (leaving local dev `docker/web/Dockerfile` untouched) that copies `www/`, sets `ServerName hartapoliticii.ro`, installs `docker/web/db_user.prod.php` (reads `getenv()`), and deletes unused/dangerous surfaces: `hp-admin/`, `hp-scripts/`, `clickheat/`, `hooks/`, `wp-admin/`, `wp-login.php`, `wp-comments-post.php`, `xmlrpc.php`, `wp-app.php`, `wp-mail.php`, `wp-cron.php`, `wp-trackback.php`, `wp-register.php`, `wp-pass.php`, `wp-links-opml.php`, `wp-config-sample.php`, `wp-content/plugins/` (including `social-connect`), `wp-includes/js/swfupload/`, `wp-includes/js/tinymce/`, `wp-content/themes/*/images/header-img.php`, `test.html`, `www.iml`, `banner/*.psd`, `banner/*.fla`, and all `www/api/*.php` except `search.php`, `get_svs.php`, and `compass_vote_details.php`.
- **`docker/web/php.prod.ini`:** `display_errors = Off`, `expose_php = Off`, `log_errors = On`, `error_log = /dev/stderr`, `allow_url_fopen = Off`, `allow_url_include = Off`, `open_basedir = /var/www/html:/tmp`, `max_execution_time = 15`, `memory_limit = 128M`, and `disable_functions = exec,passthru,shell_exec,system,proc_open,popen,curl_exec,curl_multi_exec,parse_ini_file,show_source,pcntl_exec,dl,mail,putenv`.
- **`docker/web/apache-prod.conf`:** `ServerTokens Prod`, `ServerSignature Off`, `Options -Indexes`, `mpm_prefork` tuned for 2 GB RAM (`MaxRequestWorkers 15`, `MaxConnectionsPerChild 500`), `php_admin_flag engine off` on `images/`, and HTTP deny rules for `cache/`, `templates_c/`, `templates/`, `smarty/`, `hp-includes/`, `mods/`, `mods_parties/`, `pages/`, and `secret/`.
- **`docker/caddy/Caddyfile`:** Stock `caddy:2-alpine` config reading mounted TLS certs for `origin.hartapoliticii.ro`, enforcing `X-Origin-Secret` and redacting it from logs, mirroring the `GET`/`HEAD` + path allowlist, setting `Host: hartapoliticii.ro` and `X-Forwarded-Proto: https`, stripping `Set-Cookie`, and emitting `Cache-Control: public, max-age=21600` on `200 OK` HTML.
- **`docker/crawler/Dockerfile`:** Modern Python 3 + Java runtime shell for newly ported/modernized crawlers (note: legacy scripts in `python/src/` are Python 2 and will need porting as they are revived).
- **`docker/compose.prod.yml`:** Wires `caddy`, `web` (on `internal: true` network, `read_only: true`, `/data/smarty-cache:/var/www/html/cache:rw` on EBS, `64m` tmpfs for `templates_c`, `:ro` people photo mounts), `db` (tuned `key_buffer_size=128M`, `innodb_buffer_pool_size=256M`, `max_connections=30`, `secure_file_priv=/dev/null`), and `profiles: ["crawler"]`, with explicit memory limits and internal healthchecks.
- **Root `.dockerignore`:** Excludes `.git`, `db/`, `infra/`, `docs/`, `www/cache/`, `www/templates_c/`, and `www/secret/db_user.php`.

### 3. Minimal PHP App Fixes (PHP 5.6 & Local Dev Compatible)

- **SQLi / XSS hardening on kept entrypoints:** Cast `(int)` on `$_GET['id']` in `www/hp-index.php`, `www/person.php`, and `www/pages/rss/rss_person_declarations.php`; cast `(int)` in `www/header.php`; escape `colegiul` with `htmlspecialchars()` in `electoral_college.php` and `county_college.php`; add `(float)`/`(int)` casts in `www/api/get_svs.php`; cap `limit` (e.g., max 20) and enforce minimum query length in `www/api/search.php`.
- **Read-only comments fix:** In `www/person_comments.php`, guard `if ($postid > 0)` (prevents `p=0` dumping the entire blog feed when `INSERT INTO wp_posts` fails under `SELECT`-only `hp_web`) and hide the comment submission form.
- **HTTPS & WordPress proxy config:**
  - `www/hp-includes/url_functions.php`: detect `HTTPS` / `HTTP_X_FORWARDED_PROTO` in `getSiteUrl()`.
  - `www/wp-config.php`: move `require_once(ABSPATH . '/secret/db_user.php')` above line 20; detect `HTTP_X_FORWARDED_PROTO === 'https'`; define `WP_HOME`, `WP_SITEURL`, `DISABLE_WP_CRON`, and all 8 WP keys/salts from `getenv()` (never `$_ENV`, which is empty under PHP 5.6 `GPCS` default) when set.
  - `www/secret/db_user.php` (prod container only, generated/loaded via `getenv()`): never committed.
  - Upgrade mixed-content `http://` references (jQuery in `www/hp-index.php`, `person.php`, `js/mapx.js`, `js/politica.js`) and remove broken ClickHeat snippets in Smarty templates.
  - Add internal-only `www/health.php` (returns `200 OK` + `ok`, blocked at CloudFront and Caddy).

## Estimated Monthly Cost (`eu-central-1`)

Check current AWS rates on [EC2 pricing](https://aws.amazon.com/ec2/pricing/), [WAF pricing](https://aws.amazon.com/waf/pricing/), [CloudFront pricing](https://aws.amazon.com/cloudfront/pricing/), [Route 53 pricing](https://aws.amazon.com/route53/pricing/), and [S3 pricing](https://aws.amazon.com/s3/pricing/).

| Component | Est. Monthly Cost | Notes |
|---|---|---|
| EC2 `t3a.small` (`x86_64`, `standard` CPU credits) | ~$15.78 (or ~$9.93 w/ 1-yr EC2 Instance SP) | Required `x86_64` for `php:5.6-apache` (`$0.0216/hr` OD; `$0.0136/hr` 1-yr No Upfront EC2 SP) |
| Encrypted `gp3` EBS (20 GB root + 30 GB data) | ~$4.76 | Data volume retained across replacements (`$0.0952/GB-mo` in `eu-central-1`) |
| Public IPv4 / Elastic IP | ~$3.65 | AWS charges $0.005/hr for public IPv4 even when attached |
| AWS WAFv2 (Web ACL + 5 rules + ~48k req/day) | ~$10.88 | 2 rate limits + IP Reputation + SQLi + KnownBadInputs (`$5` ACL + `$5` rules + `$0.60/M` reqs) |
| Secrets Manager (4 secrets) | ~$1.60 | $0.40/secret/mo (`origin`, `db-root`, `db-web`, `db-crawler`) |
| Route 53 Hosted Zone + DNS queries + S3 + ECR | ~$1.25 | Hosted zone `$0.50/mo` + queries; CloudFront & filtered WAF CW Logs stay within Free Tier |
| **Total baseline** | **~$37.92/mo on-demand** (**~$32.09/mo** w/ 1-yr EC2 SP) | Observed steady-state run-rate; optional AWS Budget configured via `infra/config.local.json` |

## Deployment Runbook

1. Install host prerequisites with `brew bundle` (installs `node`, `awscli`, `docker-buildx`, and `session-manager-plugin`), then copy `infra/config.example.json` to `infra/config.local.json` (gitignored) and set your `alertEmail`.
2. Run `cd infra && npm install && npx tsc --noEmit`, then bootstrap CDK in both `eu-central-1` and `us-east-1`.
3. Deploy `HartaPoliticiiDnsStack` first and update the `hartapoliticii.ro` registrar nameservers to the Route 53 NS records so ACM DNS validation and host Certbot DNS-01 succeed automatically.
4. Run `npx cdk diff` and `npx cdk deploy --all` (never use `--hotswap` or `--express` in production).
5. Build and push the `linux/amd64` production web image to the private ECR repository created by `HartaPoliticiiStorageStack`: `docker buildx build --platform linux/amd64 -f docker/web/Dockerfile.prod -t <ecr-uri>:latest --push .`.
6. Connect to EC2 via SSM Session Manager (`aws ssm start-session --target <InstanceId>`), clone the repo to `/opt/hartapoliticii`, run `infra/scripts/fetch-secrets.sh` and `infra/scripts/renew-origin-cert.sh`, log into ECR, start MariaDB (`docker compose -f /opt/hartapoliticii/docker/compose.prod.yml up -d db`), import the ~750 MB DB dump + `images/people*` archives via S3, run `infra/scripts/scrub-prod-db.sql` and `infra/scripts/init-db-users.sh`, and bring up the full stack (`WEB_IMAGE=<ecr-uri>:latest docker compose -f /opt/hartapoliticii/docker/compose.prod.yml up -d`).
7. Verify the site over HTTPS, check CloudWatch `aws-waf-logs-hartapoliticii` while `AWSManagedRulesSQLiRuleSet` is in `Count` mode against Romanian search/politician URLs, then set `"wafSqliBlockMode": true` in `infra/config.local.json` and re-deploy `HartaPoliticiiEdgeSecurityStack`.
8. For future crawler updates, run `flock -w 1800 /run/hartapoliticii/db-job.lock docker compose -f /opt/hartapoliticii/docker/compose.prod.yml --profile crawler run --rm crawler ...` (avoiding overlap with nightly MyISAM `mysqldump`), followed by `/opt/hartapoliticii/infra/scripts/post-crawler.sh` to sync new photos to S3 and invalidate CloudFront (`/*`).

## Routine Deploy (Updating Existing Production)

When shipping changes to `www/`, `ingest_api/`, or `scrapers/` without CDK infrastructure changes:

1. **Authenticate Docker with ECR (`eu-central-1`):**
   ```sh
   aws ecr get-login-password --region eu-central-1 \
     | docker login --username AWS --password-stdin <account-id>.dkr.ecr.eu-central-1.amazonaws.com
   ```
2. **Build and push `linux/amd64` images for whichever services changed:**
   ```sh
   docker buildx build --platform linux/amd64 -f docker/web/Dockerfile.prod \
     -t <account-id>.dkr.ecr.eu-central-1.amazonaws.com/hartapoliticii-web:latest --push .
   docker buildx build --platform linux/amd64 \
     -t <account-id>.dkr.ecr.eu-central-1.amazonaws.com/hartapoliticii-ingest-api:latest --push ./ingest_api
   docker buildx build --platform linux/amd64 \
     -t <account-id>.dkr.ecr.eu-central-1.amazonaws.com/hartapoliticii-crawler:latest --push ./scrapers
   ```
3. **Roll out on EC2 via SSM** (pull `web`, recreate container, flush `/data/smarty-cache`, and invalidate CloudFront `/*`—always run `post-crawler.sh` after `web` template/CSS changes even when no DB rows changed):
   ```sh
   source /etc/hartapoliticii/host.env
   ECR_REGISTRY="${ECR_REPO_URI%/*}"
   export WEB_IMAGE="${ECR_REPO_URI}:latest"
   aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR_REGISTRY"
   docker pull "$WEB_IMAGE"
   docker compose -f /opt/hartapoliticii/docker/compose.prod.yml up -d --no-deps --wait web
   /opt/hartapoliticii/infra/scripts/post-crawler.sh
   ```
4. **One-off production MariaDB commands:** `docker-db-1` does not expose `$MYSQL_ROOT_PASSWORD` inside the container environment. Fetch `$DB_ROOT_SECRET_ARN` from Secrets Manager and pass `-e MYSQL_PWD="$DB_ROOT_PASS"` to `docker exec` (same pattern as `infra/scripts/backup-db.sh`), serializing writes with `/run/hartapoliticii/db-job.lock` when modifying tables.

### CDK & EC2 Update Gotchas

- **`/opt/hartapoliticii` on EC2 is not a git clone:** Only `docker/` and `infra/scripts/` files are synced there (no `.git` directory). Push updated host scripts or `docker/compose.prod.yml` via SSM rather than expecting `git pull` to work.
- **Avoid unintended EC2 stop/replacement in `HartaPoliticiiComputeStack`:** `OriginInstance` pins the public Amazon Linux 2023 `x86_64` AMI (`ami-048afc2da91bc74d1`) so unrelated stack updates do not trigger EC2 replacement when AWS publishes a newer AL2023 AMI. Always inspect `npx cdk diff` before deploying `ComputeStack`.
- **`UserData` drift & `/run` `tmpfs` reboot caveat:** Editing `infra/scripts/user-data.sh` changes `OriginInstance.UserData`, which causes CloudFormation to stop and restart EC2 on the next `ComputeStack` deploy. Because `/run/hartapoliticii/*.env` lives on RAM `tmpfs` (wiped on stop/reboot) and there is no `Before=docker.service` boot unit calling `fetch-secrets.sh` yet, any EC2 stop/start requires re-running `/opt/hartapoliticii/infra/scripts/fetch-secrets.sh` via SSM before `docker compose` can bring containers back up. For zero-downtime live host updates, put new systemd timers in standalone idempotent scripts (such as `infra/scripts/install-crawler-timer.sh`) and attach additive IAM policies on `HartaPoliticiiEdgeStack` (such as `CrawlerEcrPullPolicy`).
