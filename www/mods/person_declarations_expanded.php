<?php
include_once('hp-includes/url_functions.php');
include_once('hp-includes/declarations.php');

$highlightsPerDeclaration = array();

/**
 * Returns the array of highlights for this declaration. The separate ranges
 * will all be merged together and only continuous disjoint ranges will be
 * returned. So if the real highlights are like this:
 *    +-------+   +---------+     +-----+
 *       +----------+
 * What will be returned will look like this:
 *    +---------------------+     +-----+
 *
 * @param {Number} $declarationId
 * @param {Number} $uid
 * @return {Array}
 */
function getHighlightsForDeclaration($declarationId, $include=0, $exclude=0) {
  global $highlightsPerDeclaration;

  $declarationLink = getDeclarationLink($declarationId);

  if ($include != 0) {
    $sql = "
        SELECT *
        FROM people_declarations_highlights
        WHERE source='{$declarationLink}' AND user_id = {$include}";
  } else if ($exclude != 0) {
    $sql = "
        SELECT *
        FROM people_declarations_highlights
        WHERE source='{$declarationLink}' AND user_id != {$exclude}";
  } else {
    $sql = "
        SELECT *
        FROM people_declarations_highlights
        WHERE source='{$declarationLink}'";
  }

  //echo $sql;
  // Keep it simple and inefficient, that's okay.
  $map = array();

  $maxIndex = 0;
  $s = mysql_query($sql);
  while ($r = mysql_fetch_array($s)) {
    for ($i = $r['start_word']; $i <= $r['end_word']; $i++) {
      $map[$i] = 1;
      $maxIndex = max($maxIndex, $i);
    }
  }

  $map[$maxIndex + 1] = 0;
  $state = 0;
  $start = 0;
  $ranges = array();

  for ($i = 0; $i < sizeof($map); $i++) {
    $map[$i] = $map[$i] ? $map[$i] : 0;
    if ($map[$i] != $state) {
      if ($state != 0) {
        $newRange = array(
          'start' => $start,
          'end' => $i - 1,
          'declarationId' => $declarationId
        );
        $ranges[] = $newRange;
        $highlightsPerDeclaration['declaration-' . $declarationId] = true;
      }
      $start = $i;
      $state = $map[$i];
    }
  }
  return $ranges;
}


/**
 * Returns an array of global ranges for this set of declarations.
 * @param $declarations
 * @return {Array}
 */
function getHighlights($declarations, $include=0, $exclude=0) {
  $ranges = array();
  foreach ($declarations as $declaration) {
    $ranges = array_merge($ranges,
        getHighlightsForDeclaration($declaration['id'], $include, $exclude));
  }
  return $ranges;
}


$title = "Declarații";

$pageSize = 10;
$start = isset($_GET['start']) ? (int)$_GET['start'] : 0;
if ($start < 0) {
  $start = 0;
}
$text_mode = (isset($_GET['text_mode']) && $_GET['text_mode'] == 'full_text') ? 'full_text' : 'snippets';
$decl_type = isset($_GET['decl_type']) && $_GET['decl_type'] ? $_GET['decl_type'] : 'all';

// If this is set, it will only show this declaration. It's a navigational
// link.
$decl_id = isset($_GET['decl_id']) ? (int)$_GET['decl_id'] : 0;

$dq = mysql_real_escape_string(isset($_GET['dq']) && $_GET['dq'] ? $_GET['dq'] : '');

define('FULL_TEXT', true);

// NOTE(vivi): This code supports snippets too, but for now we are always going
// to display full text. We do that so that the marking of important passages
// gets a little easier to implement.
//
// NOTE(vivi): Take the type of declarations I am interested in into
// consideration.

$t = new Smarty();

if ($uid == 0 && $dq == "" && $decl_type == "all" && $decl_id == 0 &&
    $text_mode == "snippets" && ($start % $pageSize) == 0 && $start <= 500) {
  // Only enable caching for anonymous users viewing page-aligned listings
  // of all declarations (not searches or single-declaration links).
  $t->caching = 2;
  $t->cache_lifetime = 86400;

  $cache_key = ((int)$person->id) . "_{$start}_{$pageSize}";
} else {
  $cache_key = NULL;
}

// If cache_key is null it means we don't want to cache this page at all
// and we'll go fetch whatever we need to fetch.
if (!$t->is_cached('mod_person_declarations_expanded.tpl', $cache_key)) {
  // Fetch one extra item to detect whether a next page exists.
  $declarations = $person->searchDeclarations($dq, $start, $pageSize + 1, FULL_TEXT,
                                              $decl_type, $decl_id);
  $hasNext = sizeof($declarations) > $pageSize;
  if ($hasNext) {
    array_pop($declarations);
  }

  $t->assign('id', $person->id);
  $t->assign('name', $person->name);
  $t->assign('dq', $dq);

  $t->assign('logged_in', is_user_logged_in());

  $t->assign('start', $start);

  $t->assign('last_page', !$hasNext);
  $t->assign('first_page', $start == 0);

  $t->assign('text_mode', $text_mode);
  $t->assign('decl_type', $decl_type);
  $t->assign('decl_id', $decl_id);

  $currentParams = array(
    'name' => $person->getNameForUrl(),
    'exp' => 'person_declarations',
    'dq' => $dq,
    'start' => $start,
    'text_mode' => $text_mode,
    'decl_type' => $decl_type
  );

  $prevStart = max(0, $start - $pageSize);
  $t->assign('prev_page_link', constructUrl('/', $currentParams,
                                            array('start' => $prevStart)));

  $nextStart = $start + $pageSize;
  $t->assign('next_page_link', constructUrl('/', $currentParams,
                                            array('start' => $nextStart)));


  $t->assign('full_text_link', constructUrl('/', $currentParams));
  $t->assign('snippets_link', constructUrl('/', $currentParams));

  $t->assign('all_declarations_link', constructUrl('/', $currentParams, array(
    'decl_type' => 'all',
    'start' => 0
  )));
  $t->assign('important_declarations_link',
             constructUrl('/', $currentParams, array(
    'decl_type' => 'important',
    'start' => 0
  )));
  $t->assign('my_declarations_link', constructUrl('/', $currentParams, array(
    'decl_type' => 'mine',
    'start' => 0
  )));

  $ranges = getHighlights($declarations);
  $myRanges = array();

  if (is_user_logged_in()) {
    $ranges = getHighlights($declarations, 0, $uid);

    $uid = is_user_logged_in() ? $current_user->ID : 0;
    $myRanges = getHighlights($declarations, $uid, 0);
  }

  $newDeclarations = array();

  foreach ($declarations as $declaration) {
    if ($decl_type == 'important' || $decl_type == 'mine') {
      $declaration['class'] = 'light_gray';
    } else {
      if ($highlightsPerDeclaration['declaration-' . $declaration['id']]) {
        $declaration['class'] = 'dark_gray';
      }
    }
    $declaration['link_to'] = constructUrl('/', array(), array(
      'name' => $person->getNameForUrl(),
      'exp' => 'person_declarations',
      'decl_id' => $declaration['id']
    ));
    array_push($newDeclarations, $declaration);
  }
  $t->assign('declarations', $newDeclarations);
  $t->assign('person', $person);

  $t->assign('highlights_global_ranges', $ranges);
  $t->assign('highlights_my_ranges', $myRanges);
}
$t->display('mod_person_declarations_expanded.tpl', $cache_key);

?>
