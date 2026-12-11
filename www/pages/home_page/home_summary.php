<?php
include_once('pages/functions_common.php');
include_once('pages/cdep_2008/functions.php');
include_once('pages/senat_2008/functions.php');
include_once('mods/parliament_2024_functions.php');

if ($uid > 0) {
  include_once('hp-includes/follow_graph.php');
}
include_once('hp-includes/declarations.php');

include_once('hp-includes/news.php');

$t = new Smarty();
$t->caching = 1;

if ($uid > 0 || !$t->is_cached('home_page_summary.tpl', $uid)) {
  $t->assign('uid', $uid);

  // Show the guys that show up most in the news.
  $list = getMostPresentInNews(10, NULL, NULL, NULL, NULL, NULL);
  $list = newsAddPreviousWeekToList($list, NULL, '%');
  $list = newsAddSentimentSummaryToList($list);
  $t->assign('topPeople', $list);

  if ($uid > 0) {
    // Show the guys that show up most in the news.
    $followList = getMostPresentInNews(10, NULL, NULL, NULL,
                                       followedPeopleIdsAsArray(), NULL);
    $followList = newsAddPreviousWeekToList($followList, NULL, '%');
    $followList = newsAddSentimentSummaryToList($followList);
  } else {
    $followList = array();
  }
  $t->assign('followedPeople', $followList);

  $t->assign('news', getMostRecentNewsArticles(NULL, NULL, 12, '%'));

  $t->assign("links", getMostRecentUgcLinks(3, NULL, 0, time() - 3 * 86400));

  // Get top/bottom 3 senators for 2024-2028 (fallback to 2008-2012 if not yet ingested).
  $topSenators = getParliament2024AttendanceSorted('senators', 'DESC', 3);
  if (count($topSenators) > 0) {
    $t->assign('senat_presence_leg', '2024–2028');
    $t->assign('top_senators', $topSenators);
    $t->assign('bottom_senators', array_reverse(getParliament2024AttendanceSorted('senators', 'ASC', 3)));
  } else {
    $t->assign('senat_presence_leg', '2008–2012');
    $t->assign('top_senators', getSenatSorted(3, 'DESC', 3));
    $t->assign('bottom_senators', array_reverse(getSenatSorted(3, 'ASC', 3)));
  }

  // Get top/bottom 3 deputies for 2024-2028 (fallback to 2008-2012 if not yet ingested).
  $topCdep = getParliament2024AttendanceSorted('deputies', 'DESC', 3);
  if (count($topCdep) > 0) {
    $t->assign('cdep_presence_leg', '2024–2028');
    $t->assign('top_cdep', $topCdep);
    $t->assign('bottom_cdep', array_reverse(getParliament2024AttendanceSorted('deputies', 'ASC', 3)));
  } else {
    $t->assign('cdep_presence_leg', '2008–2012');
    $t->assign('top_cdep', getCdepSorted(3, 'DESC', 3));
    $t->assign('bottom_cdep', array_reverse(getCdepSorted(3, 'ASC', 3)));
  }

  // Active parties in the latest parliament legislature (from 281.ro roster).
  $parties = array();
  $partyLabels = array(
    'PUSR' => 'USR',
    'SOS RO' => 'S.O.S. RO',
    'Minoritati' => 'Minorități',
  );
  $partyColors = array(
    'PSD' => '#cc2929',
    'AUR' => '#c89200',
    'PNL' => '#0056a6',
    'USR' => '#0096d6',
    'UDMR' => '#007a3d',
    'S.O.S. RO' => '#6b4c9a',
    'Minorități' => '#5c7080',
    'UPR' => '#4a6b5d',
    'PACE' => '#7a5c3e',
  );
  $partySql = mysql_query("
    SELECT latest.party_id, p.name, p.long_name, COUNT(*) AS cnt
    FROM (
      SELECT pf.idperson,
             SUBSTRING_INDEX(
               GROUP_CONCAT(pf.value ORDER BY pf.time_ms DESC, pf.id DESC),
               ',', 1
             ) AS party_id
      FROM people_facts pf
      JOIN people_facts leg
        ON leg.idperson = pf.idperson
       AND leg.attribute = '281/legislature'
       AND leg.value = '2024'
      WHERE pf.attribute = 'party'
      GROUP BY pf.idperson
    ) latest
    JOIN parties p ON p.id = CAST(latest.party_id AS UNSIGNED)
    WHERE p.name NOT IN ('Independent', '-')
      AND p.name NOT LIKE '%afiliat%'
    GROUP BY latest.party_id
    HAVING cnt >= 3
    ORDER BY cnt DESC
  ");
  if ($partySql) {
    while ($pr = mysql_fetch_array($partySql)) {
      $rawName = $pr['name'];
      $label = isset($partyLabels[$rawName]) ? $partyLabels[$rawName] : $rawName;
      $color = isset($partyColors[$label]) ? $partyColors[$label] : '#556677';
      $parties[] = array(
        'id' => (int)$pr['party_id'],
        'name' => $label,
        'long_name' => $pr['long_name'],
        'count' => (int)$pr['cnt'],
        'color' => $color,
      );
    }
  }
  $t->assign('parties', $parties);

  $t->assign('declarations', getMostRecentDeclarations());
}
$t->display('home_page_summary.tpl', $uid);

?>
