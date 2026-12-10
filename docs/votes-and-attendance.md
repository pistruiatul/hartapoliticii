# Parliamentary Votes & Attendance Methodology

This document records the domain model behind Romanian parliamentary electronic votes, how Harta Politicii historically computed attendance percentages (2004–2012), and how modern 2024–2028 attendance is ingested from `281.ro` open data.

## 1. Romanian Parliamentary Votes: High-Level Structure

### What MPs Vote On

Electronic plenary roll-call registries (`cdep.ro` and `senat.ro`, mirrored and normalized by `281.ro`) mix four distinct categories of parliamentary votes:

- **Final votes on laws and resolutions (`Vot final`):** Adopting or rejecting bills (`PL-x` in Camera Deputaților, `L` in Senat), emergency ordinances (OUG), parliamentary resolutions (`Hotărâri`), and simple motions. These are the substantive votes used for party-line and ideological analysis.
- **Amendments and article-by-article votes:** Admitted or rejected amendments (`amr.`, `AMA`), bill titles, or motions to return a bill to committee (`Retrimitere la comisie`). A single bill in Camera Deputaților can produce dozens of roll-call votes.
- **Procedural and housekeeping votes:** Approving the daily agenda (`Ordinea de zi`), work schedule (`Programul de lucru`), debate time limits (`Stabilire timpi dezbatere`), committee parallel-work permissions, and explicit quorum checks (`Verificare prezență` / `Prezență`).
- **Secret / non-nominal votes (excluded from electronic roll calls):** Motions of censure (*moțiuni de cenzură*) and certain appointments use secret ballots and have no official per-MP roll-call record. (Any per-MP breakdown of a secret vote on `281.ro` is a journalistic reconstruction from public statements, not an official roll call.)

### What a Vote Signifies & Absence vs. Present-Not-Voting

Both chambers use desk-mounted electronic terminals activated by each MP's personal card. When an MP's card is logged into the hall for a vote, the official roll-call table records one of four states:

| Official Registry | `281.ro` Label | Legacy HP Code | Meaning |
|---|---|---|---|
| `DA` | `PENTRU` | `DA` | Vote in favor. |
| `NU` | `CONTRA` | `NU` | Vote against. |
| `Ab` / `AB` | `ABȚINERE` | `Ab` | Formal abstention. Counts toward quorum/presence; when an absolute or qualified majority is required, abstaining effectively acts like a "no". |
| `-` / `NU A VOTAT` | `ABSENT` *(on CDEP)* | `-` / `MI` | Present in the chamber (card inserted in desk terminal), did not press `DA`/`NU`/`AB`. Often used tactically to boycott a vote or withhold support without voting against, or when an MP stepped away while leaving their card in the slot. |

Key operational nuances:

- **Can someone be absent and still vote?** Officially no — casting a vote requires inserting the MP's personal card into a desk terminal. The only exception is illicit proxy voting (*"vot la două mâini"*, where a colleague presses an absent MP's card), which is undetectable in digital records.
- **Can someone be present and not vote?** Yes. An MP physically in the hall can either leave their card out (disappearing from the roll call entirely) or insert their card and not press a button (`NU A VOTAT` / `MI`).
- **True absence is never written as an explicit row:** Neither `cdep.ro` nor `senat.ro` emits an `"Absent"` row for MPs who skipped the sitting. Official roll-call pages only list `Prezenți` — MPs whose cards were logged into the system for that vote.

### Senate vs. Camera Deputaților Asymmetry on `281.ro`

`281.ro` does not publish a bulk JSON/CSV endpoint for votes (`/api/votes*.json` and `/api/bulk/votes.csv` do not exist). Instead, vote and attendance data is exposed differently across the two chambers:

- **Senate (`134` senators):** `/api/senators/2024.json` already includes `senat.ro`'s **official plenary sitting attendance** under `stats` (`attendancePresent`, `attendanceTotal`, `attendanceRatio`, e.g., `66 / 86 ședințe = 76.74%`). Meanwhile, per-senator roll-call vote pages (`/senatori/2024/{slug}/voturi/`) list only votes the senator actually cast (`PENTRU`, `CONTRA`, `ABȚINERE`) with zero `ABSENT` rows, plus party-line loyalty counts.
- **Camera Deputaților (`335` deputies):** `/api/deputies/2024.json` has no attendance or vote fields. Per-deputy roll-call totals (`VOTURI ÎNREGISTRATE`, `PENTRU`, `CONTRA`, `ABȚINERE`, `PREZENȚĂ LA VOT`), party-line loyalty counts, and the latest 120 votes live on static HTML pages (`/deputati/2024/{slug}/voturi/`). Crucially, `281.ro`'s own `PREZENȚĂ LA VOT` badge for deputies divides `(PENTRU + CONTRA + ABȚINERE)` by that deputy's `VOTURI ÎNREGISTRATE` (button-press rate when card was logged in), which omits entire sittings the deputy skipped. Also note that `281.ro` retains mid-term departures and replacements in the 2024 roster (`335` records for ~330 seats) without publishing mandate start/end dates in its API.

## 2. Legacy Presence Calculation (2004–2012 Model)

The historical 2004–2008 and 2008–2012 attendance figures were computed offline by the legacy Java pipeline (`java/src/ro/vivi/pistruiatul/VotesImporter.java`, `Deputy.java`, `VotingSession.java`, `DbManager.java`) and stored in per-chamber tables:

- `{cdep,senat}_2008_deputies` / `_senators`: mandate start/end windows (`timein`, `timeout` in ms, `motif`).
- `{cdep,senat}_2008_votes_details`: one row per roll-call session (`link`, `idlaw`, `type`, `description`, `time`, aggregate counts `vda`, `vnu`, `vab`, `vmi`).
- `{cdep,senat}_2008_votes`: one row per MP present in that roll call (`idperson`, `link`, `vote` in `{DA, NU, Ab, -}`, `maverick`, `time`).
- `{cdep,senat}_2008_votes_agg`: precomputed per-MP summary read by PHP (`vda`, `vnu`, `vab`, `vmi`, `possible`, `percent`, `maverick`, `days_in`, `days_possible`).

Because `cdep.ro` and `senat.ro` only listed `Prezenți` on each vote page, the legacy model **inferred absence by omission** against the universe of chamber voting sessions:

- **Numerator (`myVotes.size()` = `vda + vnu + vab + vmi`):** Distinct electronic voting sessions in which the MP appeared in the roll-call table — **including `-` (`MI`, card inserted / present-not-voting)**.
- **Denominator (`possible`):** All non-error electronic voting sessions across the chamber whose timestamp fell inside the MP's active mandate (`startTime <= session.time <= endTime`). All vote types (final, amendments, procedural, `Prezență`) were counted in `possible`, even though the PHP recent-votes table filtered procedural votes out.
- **Presence percentage (`percent`):** `myVotes.size() / possible`, stored as `0.0..1.0` in `*_votes_agg.percent` and multiplied by `100` in PHP.
- **Maverick / rebel rate (`maverick`):** Computed only on votes whose `type` contained `"final"`, where the MP's party had `> 4` voters (`> 3` for UDMR) and `> 80%` voted identically (`DA`/`NU`/`AB`). Stored as `maverickVotes / (maverickVotes + partyLineVotes)`.

## 3. Current 2024–2028 Attendance Model

Harta Politicii's 2024–2028 attendance pipeline (`scrapers/scrapers/parliament_281/` → `ingest_api/` → `people_facts` + `people_history`) preserves the legacy "true chamber presence" definition (Option B) while respecting each chamber's official data source:

- **Senate (`senat/2024`):** Uses `senat.ro`'s official plenary sitting attendance from `https://281.ro/api/senators/2024.json`: `attendance_pct = 100 * attendancePresent / attendanceTotal` (`281/att_unit = 'sessions'`). Also enriches each senator from `/senatori/2024/{slug}/voturi/` with roll-call vote totals (`PENTRU`/`CONTRA`/`ABȚINERE`) and party-line / maverick counts.
- **Camera Deputaților (`cdep/2024`):** Mirrors the 2008 Harta Politicii chamber-wide denominator using `/deputati/2024/{slug}/voturi/`. For each 2024 deputy, `votes_recorded` (`VOTURI ÎNREGISTRATE` = `PENTRU + CONTRA + ABȚINERE + NU A VOTAT`, i.e., every vote where their card was logged in the chamber) is divided by `max_chamber_votes = max(votes_recorded)` across all 2024 deputies: `attendance_pct = 100 * votes_recorded / max_chamber_votes` (`281/att_unit = 'votes'`). This captures whole-sitting absences instead of only card-in non-votes; the known trade-off is that mid-term departures or replacements (for whom `281.ro` does not publish mandate start/end dates) are measured against the full legislature's vote count until mandate dates become available.

All metrics are persisted idempotently in `people_facts` under `281/*` keys (`281/att_pct`, `281/att_present`, `281/att_total`, `281/att_unit`, `281/votes_recorded`, `281/votes_for`, `281/votes_against`, `281/votes_abstain`, `281/votes_not_voted`, `281/loyalty_pct`, `281/maverick_pct`, `281/maverick_votes`, `281/maverick_total`) and linked into `people_history` (`cdep/2024` or `senat/2024`, `time = 1734739200000`) so the 2024–2028 module renders at the top of each MP's page and powers the homepage left-sidebar attendance rankings.
