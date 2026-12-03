<?php
// If you are accessing this page directly, redirect to the front page
if (!$DB_USER) { header('Location: /'); exit; }

include_once('hp-includes/electoral_colleges.php');
include_once('hp-includes/person_class.php');
include_once('hp-includes/news.php');

$college_name_raw = isset($_GET['colegiul']) ? ucwords($_GET['colegiul']) : '';
$college_name = mysql_real_escape_string($college_name_raw);
$college_name_safe = htmlspecialchars($college_name_raw, ENT_QUOTES, 'UTF-8');

$title = "Colegiul uninominal " . $college_name_safe;
include('header.php');

$t = new Smarty();

if ($uid == 0) {
  // Enable caching only for logged out users.
  $t->caching = 1;
}

if (!$t->is_cached("electoral_college.tpl", $college_name)) {

  $t->assign("college_name", $college_name_safe);

  $t->assign("pc_county_short", getCollegeCountyShort($college_name));
  $t->assign("pc_county_id", getCollegeCountyId($college_name));
  $t->assign("pc_number", getCollegeNumber($college_name));
  $t->assign("pc_id", startsWith($college_name, "D") ? 15 : 14);

  $t->assign("descriptions", getDescriptionsForCollege($college_name));
  $t->assign("description_source", getDescriptionSourceForCollege($college_name));

  $t->assign("candidates_2008", getResults2008ForCollege($college_name));
  $t->assign("id_winner_2008", getWinner2008ForCollege($college_name));
  $t->assign("show_minorities_link", strpos($college_name, "D") === 0);

  $collegePeopleIds = getCollegePeopleIds($college_name, "2012");

  $t->assign("compact", false);
  $t->assign("candidates_2012", getCollegeCandidates($college_name, "2012"));
  $t->assign("news", getMostRecentNewsArticles(
                         NULL, NULL, 5, '%', $collegePeopleIds));

  $t->assign("links", getMostRecentUgcLinks(5, $collegePeopleIds));

  if (endsWith(strtolower($college_name_raw), "strainatate") &&
      preg_match('/^[a-zA-Z0-9_ -]+$/', $college_name_raw)) {
    $t->assign("college_image", "/images/" . rawurlencode($college_name_raw) . ".jpg");
  }
}

$t->display("electoral_college.tpl", $college_name);

?>