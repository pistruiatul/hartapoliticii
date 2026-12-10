<?php
// If you are accessing this page directly, redirect to the front page
if (!$DB_USER) header('Location: http://www.hartapoliticii.ro');

include('hp-includes/party_class.php');

// -------------------------- Initialization stuff --------------------
$id = $_GET['id'] ? (int)$_GET['id'] : 0;
if ($id == 0) return;

$party = new Party($id);

// --------------------------- Display Header ---------------------
$title = $party->longName;
include('header.php');

// ---------------------------- Display Breadcrumbs ---------------
$t = new Smarty();
$t->assign('name', $party->longName);

$crumbs = array();
$crumbs[] = array(
  'name' => 'Sumar',
  'href' => '?cid={$cid}&id={$party->id}'
);
$t->assign('crumbs', $crumbs);
$t->display('person_top_bar.tpl');

// ----------------------------- Left sidebar----------- ----------
echo '<table width=1160><td valign=top width=340>';
$t = new Smarty();

$logo = $party->getLogo();
$logoFile = ltrim($logo, '/');
$logoWidth = 160;
if (file_exists($logoFile)) {
  $imgSize = @getimagesize($logoFile);
  if ($imgSize && isset($imgSize[0])) {
    $logoWidth = min(250, (int)$imgSize[0]);
  }
}
$t->assign('logo', $logo);
$t->assign('logo_width', $logoWidth);

$t->display('party_left_sidebar.tpl');


// ----------------------------- Display Actual Content ----------
echo '</td><td valign="top">';

// Show current 2024-2028 parliament members for this party (from 281.ro data).
$membersSql = mysql_query("
  SELECT p.id, p.name, p.display_name, ch.value AS chamber, co.value AS county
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
  JOIN people p ON p.id = latest.idperson
  LEFT JOIN people_facts ch
    ON ch.idperson = p.id AND ch.attribute = '281/chamber'
  LEFT JOIN people_facts co
    ON co.idperson = p.id AND co.attribute = '281/county'
  WHERE CAST(latest.party_id AS UNSIGNED) = {$party->id}
  GROUP BY p.id
  ORDER BY ch.value ASC, p.display_name ASC
");
if ($membersSql && mysql_num_rows($membersSql) > 0) {
  $deputies = array();
  $senators = array();
  while ($mr = mysql_fetch_array($membersSql)) {
    if ($mr['chamber'] == 'senators') {
      $senators[] = $mr;
    } else {
      $deputies[] = $mr;
    }
  }
  echo '<div class="module">';
  echo '<div class="moduletitle">Parlamentari 2024–2028 (' . (count($deputies) + count($senators)) . ')</div>';
  echo '<div class="modulecontent">';
  if (count($deputies) > 0) {
    echo '<p><strong>Camera Deputaților (' . count($deputies) . ')</strong></p><div class="party_members_list">';
    foreach ($deputies as $m) {
      echo '<div class="party_member_item"><a href="/?name=' . urlencode($m['name']) . '">'
         . htmlspecialchars($m['display_name'], ENT_QUOTES, 'UTF-8') . '</a>';
      if (!empty($m['county'])) {
        echo ' <span class="small gray">(' . htmlspecialchars($m['county'], ENT_QUOTES, 'UTF-8') . ')</span>';
      }
      echo '</div>';
    }
    echo '</div>';
  }
  if (count($senators) > 0) {
    echo '<p style="margin-top:16px;"><strong>Senat (' . count($senators) . ')</strong></p><div class="party_members_list">';
    foreach ($senators as $m) {
      echo '<div class="party_member_item"><a href="/?name=' . urlencode($m['name']) . '">'
         . htmlspecialchars($m['display_name'], ENT_QUOTES, 'UTF-8') . '</a>';
      if (!empty($m['county'])) {
        echo ' <span class="small gray">(' . htmlspecialchars($m['county'], ENT_QUOTES, 'UTF-8') . ')</span>';
      }
      echo '</div>';
    }
    echo '</div>';
  }
  echo '</div></div>';
}

// Grab the list of mods to display from the party_history database and locate
// those mods.
$history = $party->getHistory();
foreach ($history as $item) {
  if (file_exists("mods_parties/{$item}/mod_compact.php")) {
    $moduleTitle = $party->getLongTitleForWhat($item);

    echo "<div class=module>";
    echo "<div class=moduletitle>$moduleTitle</div>";

    echo "<div class=modulecontent>";
    include("mods_parties/{$item}/mod_compact.php");
    echo "</div>";
    echo "</div>";
  }
}

// ----------------------------- Comments ----------

echo '</td></table>';
?>
