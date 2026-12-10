<?php

/**
 * Shared helpers for 2024-2028 Parliament person modules and homepage attendance.
 * Reads 281.ro facts stored in people_facts (PHP 5.6 compatible).
 */

function parl2024FormatPartyLabel($rawName) {
  $labels = array(
    'PUSR' => 'USR',
    'SOS RO' => 'S.O.S. RO',
    'Minoritati' => 'Minorități',
  );
  return isset($labels[$rawName]) ? $labels[$rawName] : $rawName;
}

function parl2024NormalizeProfileUrl($url, $chamber) {
  if (!$url) {
    return '';
  }
  if ($chamber == 'deputies') {
    $url = str_replace('https://281.ro/deputies/', 'https://281.ro/deputati/', $url);
  } else {
    $url = str_replace('https://281.ro/senators/', 'https://281.ro/senatori/', $url);
  }
  return rtrim($url, '/') . '/';
}

/**
 * Renders the 2024-2028 parliamentary summary module for a person page.
 *
 * @param string $chamber 'deputies' or 'senators'
 */
function mod_parliament_2024_summary($chamber) {
  global $person;

  $personId = (int)$person->id;
  $cacheId = $chamber . '_' . $personId;

  $t = new Smarty();
  $t->caching = 1;
  if ($t->is_cached('mod_parliament_2024_summary.tpl', $cacheId)) {
    $t->display('mod_parliament_2024_summary.tpl', $cacheId);
    return;
  }

  $facts = array();
  $sql = mysql_query("
    SELECT attribute, value
    FROM people_facts
    WHERE idperson = {$personId}
      AND (attribute LIKE '281/%' OR attribute = 'party')
    ORDER BY time_ms DESC, id DESC
  ");
  if ($sql) {
    while ($row = mysql_fetch_array($sql)) {
      $attr = $row['attribute'];
      if (!isset($facts[$attr])) {
        $facts[$attr] = $row['value'];
      }
    }
  }

  $partyId = isset($facts['party']) ? (int)$facts['party'] : 0;
  $partyName = '';
  if ($partyId > 0) {
    $ps = mysql_query("SELECT name FROM parties WHERE id = {$partyId} LIMIT 1");
    if ($ps && ($pr = mysql_fetch_array($ps))) {
      $partyName = parl2024FormatPartyLabel($pr['name']);
    }
  }

  $attPct = isset($facts['281/att_pct']) ? (float)$facts['281/att_pct'] : null;
  $attPresent = isset($facts['281/att_present']) ? (int)$facts['281/att_present'] : 0;
  $attTotal = isset($facts['281/att_total']) ? (int)$facts['281/att_total'] : 0;
  $attUnit = isset($facts['281/att_unit']) ? $facts['281/att_unit'] : ($chamber == 'senators' ? 'sessions' : 'votes');
  $hasAttendance = ($attPct !== null && $attTotal > 0);

  $numberClass = 'blacktext';
  if ($hasAttendance) {
    if ($attPct < 30.0) {
      $numberClass = 'brightred';
    } else if ($attPct < 50.0) {
      $numberClass = 'red';
    }
  }

  $hasVotes = isset($facts['281/votes_recorded']);
  $votesRecorded = $hasVotes ? (int)$facts['281/votes_recorded'] : 0;
  $votesFor = isset($facts['281/votes_for']) ? (int)$facts['281/votes_for'] : 0;
  $votesAgainst = isset($facts['281/votes_against']) ? (int)$facts['281/votes_against'] : 0;
  $votesAbstain = isset($facts['281/votes_abstain']) ? (int)$facts['281/votes_abstain'] : 0;
  $votesNotVoted = isset($facts['281/votes_not_voted']) ? (int)$facts['281/votes_not_voted'] : 0;

  $maverickTotal = isset($facts['281/maverick_total']) ? (int)$facts['281/maverick_total'] : 0;
  $hasLoyalty = ($maverickTotal > 0 && isset($facts['281/maverick_pct']));
  $maverickPct = $hasLoyalty ? (float)$facts['281/maverick_pct'] : 0.0;
  $maverickVotes = isset($facts['281/maverick_votes']) ? (int)$facts['281/maverick_votes'] : 0;

  $committees = array();
  if (!empty($facts['281/committees'])) {
    $parts = explode(';', $facts['281/committees']);
    foreach ($parts as $p) {
      $trimmed = trim($p);
      if ($trimmed !== '' && !in_array($trimmed, $committees)) {
        $committees[] = $trimmed;
      }
      if (count($committees) >= 5) {
        break;
      }
    }
  }

  $sourceUrl = isset($facts['281/source_url']) ? $facts['281/source_url'] : '';
  $profileUrl = parl2024NormalizeProfileUrl(
    isset($facts['281/profile_url']) ? $facts['281/profile_url'] : '',
    $chamber
  );
  $votesUrl = $profileUrl ? ($profileUrl . 'voturi/') : '';

  $t->assign('chamber', $chamber);
  $t->assign('chamber_role', $chamber == 'senators' ? 'Senator' : 'Deputat');
  $t->assign('source_host', $chamber == 'senators' ? 'senat.ro' : 'cdep.ro');
  $t->assign('party_id', $partyId);
  $t->assign('party_name', $partyName);
  $t->assign('county', isset($facts['281/county']) ? $facts['281/county'] : '');

  $t->assign('has_attendance', $hasAttendance);
  $t->assign('att_pct', $attPct !== null ? $attPct : 0.0);
  $t->assign('att_present', $attPresent);
  $t->assign('att_total', $attTotal);
  $t->assign('att_unit', $attUnit);
  $t->assign('number_class', $numberClass);

  $t->assign('has_votes', $hasVotes);
  $t->assign('votes_recorded', $votesRecorded);
  $t->assign('votes_for', $votesFor);
  $t->assign('votes_against', $votesAgainst);
  $t->assign('votes_abstain', $votesAbstain);
  $t->assign('votes_not_voted', $votesNotVoted);

  $t->assign('has_loyalty', $hasLoyalty);
  $t->assign('maverick_pct', $maverickPct);
  $t->assign('maverick_votes', $maverickVotes);
  $t->assign('maverick_total', $maverickTotal);

  $t->assign('committees', $committees);
  $t->assign('source_url', $sourceUrl);
  $t->assign('votes_url', $votesUrl);

  $t->display('mod_parliament_2024_summary.tpl', $cacheId);
}

/**
 * Returns top or bottom 2024-2028 MPs sorted by attendance percentage.
 * Output shape matches home_page_summary_presence_list.tpl.
 *
 * @param string $chamber 'senators' or 'deputies'
 * @param string $order   'DESC' or 'ASC'
 * @param int    $count   number of rows to return
 * @return array
 */
function getParliament2024AttendanceSorted($chamber, $order, $count) {
  $chamberSafe = ($chamber == 'senators') ? 'senators' : 'deputies';
  $orderSafe = (strtoupper($order) == 'ASC') ? 'ASC' : 'DESC';
  $countInt = max(1, (int)$count);

  $minPresentClause = ($chamberSafe == 'deputies')
    ? "AND CAST(att_pres.value AS UNSIGNED) >= 100"
    : "AND CAST(att_pres.value AS UNSIGNED) >= 0";

  $sql = mysql_query("
    SELECT
      p.id AS idperson,
      p.name,
      p.display_name,
      CAST(att.value AS DECIMAL(6,2)) AS pct,
      CAST(att_tot.value AS UNSIGNED) AS total_cnt,
      parties.name AS party_name,
      parties.id AS party_id
    FROM people_facts leg
    JOIN people_facts ch
      ON ch.idperson = leg.idperson
     AND ch.attribute = '281/chamber'
     AND ch.value = '{$chamberSafe}'
    JOIN people_facts att
      ON att.idperson = leg.idperson
     AND att.attribute = '281/att_pct'
    JOIN people_facts att_pres
      ON att_pres.idperson = leg.idperson
     AND att_pres.attribute = '281/att_present'
     {$minPresentClause}
    JOIN people_facts att_tot
      ON att_tot.idperson = leg.idperson
     AND att_tot.attribute = '281/att_total'
     AND CAST(att_tot.value AS UNSIGNED) > 0
    JOIN people p
      ON p.id = leg.idperson
    LEFT JOIN (
      SELECT pf.idperson,
             SUBSTRING_INDEX(
               GROUP_CONCAT(pf.value ORDER BY pf.time_ms DESC, pf.id DESC),
               ',', 1
             ) AS party_id
      FROM people_facts pf
      WHERE pf.attribute = 'party'
      GROUP BY pf.idperson
    ) latest_party
      ON latest_party.idperson = p.id
    LEFT JOIN parties
      ON parties.id = CAST(latest_party.party_id AS UNSIGNED)
    WHERE leg.attribute = '281/legislature'
      AND leg.value = '2024'
    GROUP BY p.id
    ORDER BY pct {$orderSafe}, p.display_name ASC
    LIMIT 0, {$countInt}
  ");

  $people = array();
  if (!$sql) {
    return $people;
  }
  while ($r = mysql_fetch_array($sql)) {
    $guy = array();
    $guy['idperson'] = (int)$r['idperson'];
    $guy['name'] = str_replace(' ', '+', $r['name']);
    $guy['display_name'] = $r['display_name'];
    $guy['party_name'] = parl2024FormatPartyLabel($r['party_name'] ? $r['party_name'] : '');
    $guy['party_id'] = (int)$r['party_id'];
    $guy['percent'] = (float)$r['pct'];
    $people[] = $guy;
  }
  return $people;
}

?>
