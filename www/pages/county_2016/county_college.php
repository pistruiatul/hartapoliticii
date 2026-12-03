<?php
// If you are accessing this page directly, redirect to the front page
if (!$DB_USER) { header('Location: /'); exit; }

include_once('hp-includes/elections_2016.php');
include_once('hp-includes/person_class.php');
include_once('hp-includes/party_class.php');
include_once('hp-includes/news.php');

$county_name_raw = isset($_GET['colegiul']) ? ucwords($_GET['colegiul']) : '';
$cam_raw = (isset($_GET['cam']) && strtoupper($_GET['cam']) == 'S') ? 'S' : 'D';
$county_name = mysql_real_escape_string($county_name_raw);
$college_name_raw = $cam_raw . " " . $county_name_raw;
$college_name = mysql_real_escape_string($college_name_raw);

$county_name_safe = htmlspecialchars($county_name_raw, ENT_QUOTES, 'UTF-8');
$college_name_safe = htmlspecialchars($college_name_raw, ENT_QUOTES, 'UTF-8');

$title = "Județul " . $college_name_safe;
include('header.php');

$t = new Smarty();

// $college_name here is something like "D Arad" or "S Cluj" - meaning the chamber and the county
// for which we're trying to display the lists.
$t->assign("college_name", $college_name_safe);
$t->assign("county_name", $county_name_safe);
$t->assign("cam_param", $cam_raw);

$cam = explode(" ", $college_name)[0] == "S" ? "Senat" : "Camera Deputaților";
$t->assign("cam", $cam);

$num_seats = $seats[$county_name][1];
if ($cam == "Senat") {
  $num_seats = $seats[$county_name][0];
  $t->assign("locuri", "{$seats[$county_name][0]} mandate");
} else {
  $num_seats = $seats[$county_name][1];
  $t->assign("locuri", "{$seats[$county_name][1]} mandate");
}

function cmp($a, $b) { return $a->sortIndex < $b->sortIndex; }

$parties = getPartiesOnCountyList($college_name);
if ($_GET['sim'] == "1") {
  mark2016Candidates($num_seats, $college_name, $parties);
  // sort the parties list according to sortIndex;
  usort($parties, "cmp");
  $percentages = getPartyPercentagesFromUrl($parties);
  $t->assign("percentages", $percentages);
}
$t->assign("parties", $parties);

$collegePeopleIds = getPeopleIdsInCountyLists($college_name);
$t->assign("compact", false);
$t->assign("news", getMostRecentNewsArticles(
                       NULL, NULL, 5, '%', $collegePeopleIds));
$t->assign("links", getMostRecentUgcLinks(5, $collegePeopleIds));

if (endsWith(strtolower($college_name_raw), "strainatate") &&
    preg_match('/^[a-zA-Z0-9_ -]+$/', $college_name_raw)) {
  $t->assign("college_image", "/images/" . rawurlencode($college_name_raw) . ".jpg");
}

$t->display("county_college.tpl", $college_name);

?>