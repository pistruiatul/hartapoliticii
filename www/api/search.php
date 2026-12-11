<?php
include_once('../_top.php');
include_once('../hp-includes/person_class.php');

header('Content-Type: application/json; charset=utf-8');

/**
 * Normalizes a query or stored name into unique, sorted, lowercase ASCII parts.
 *
 * @param string $raw
 * @return array
 */
function normalizeSearchParts($raw) {
  $trimmed = trim($raw, Person::TRIM_CHARS);
  if ($trimmed === '') {
    return array();
  }
  $tokens = preg_split('/[\s-]+/', $trimmed);
  $parts = array();
  foreach ($tokens as $token) {
    $clean = trim($token, Person::TRIM_CHARS);
    if ($clean === '') {
      continue;
    }
    $clean = strtolower(getStringWithoutDiacritics($clean));
    if ($clean !== '' && !in_array($clean, $parts, true)) {
      $parts[] = $clean;
    }
  }
  sort($parts, SORT_STRING);
  return $parts;
}

/**
 * Escapes a string for use inside a SQL LIKE pattern (default backslash escape).
 *
 * @param string $str
 * @return string
 */
function escapeSqlLike($str) {
  $escaped = str_replace(array('\\', '%', '_'), array('\\\\', '\\%', '\\_'), $str);
  return mysql_real_escape_string($escaped);
}

/**
 * Queries matching people directly in SQL, avoiding full-table PHP loads.
 *
 * @param array $parts Sorted normalized query tokens.
 * @param string $cleanName Space-joined normalized query tokens.
 * @param bool $isAutocomplete Whether prefix/substring autocomplete matching is enabled.
 * @param int $limit Max results to return.
 * @return array List of Person instances.
 */
function searchPeopleSql($parts, $cleanName, $isAutocomplete, $limit) {
  if (count($parts) === 0) {
    return array();
  }

  $cleanNameEsc = mysql_real_escape_string($cleanName);
  $whereClauses = array();
  $prefixClauses = array();

  foreach ($parts as $part) {
    $likeEsc = escapeSqlLike($part);
    if ($isAutocomplete) {
      $whereClauses[] = "name LIKE '%{$likeEsc}%'";
      $prefixClauses[] = "(name LIKE '{$likeEsc}%' OR name LIKE '% {$likeEsc}%')";
    } else {
      $exactPartEsc = mysql_real_escape_string($part);
      $whereClauses[] = "(name = '{$exactPartEsc}' OR name LIKE '{$likeEsc} %' OR name LIKE '% {$likeEsc} %' OR name LIKE '% {$likeEsc}')";
    }
  }

  $whereSql = implode(' AND ', $whereClauses);
  if ($isAutocomplete) {
    $prefixSql = implode(' AND ', $prefixClauses);
    $orderSql =
      "(name = '{$cleanNameEsc}') DESC, " .
      "({$prefixSql}) DESC, " .
      "CHAR_LENGTH(name) ASC, " .
      "id ASC";
  } else {
    $orderSql =
      "(name = '{$cleanNameEsc}') DESC, " .
      "CHAR_LENGTH(name) ASC, " .
      "id ASC";
  }

  $limitInt = (int)$limit;
  $sql =
    "SELECT id, name, display_name " .
    "FROM people " .
    "WHERE {$whereSql} " .
    "ORDER BY {$orderSql} " .
    "LIMIT {$limitInt}";

  $res = mysql_query($sql);
  $persons = array();
  if ($res) {
    while ($row = mysql_fetch_assoc($res)) {
      $persons[] = makePersonFromRow($row);
    }
  }

  // Fallback for non-autocomplete fuzzy/subset queries (edit distance <= 1)
  // when exact/whole-word SQL matching found nothing.
  if (!$isAutocomplete && count($persons) === 0) {
    $persons = searchPeopleFuzzyFallback($parts, $limitInt);
  }

  return $persons;
}

/**
 * Lightweight fuzzy fallback (edit distance <= 1 subset/superset match) used
 * only for non-autocomplete queries that produced zero SQL matches.
 *
 * @param array $parts
 * @param int $limit
 * @return array
 */
function searchPeopleFuzzyFallback($parts, $limit) {
  $res = mysql_query("SELECT id, name, display_name FROM people");
  if (!$res) {
    return array();
  }

  $helper = new Person();
  $partCount = count($parts);
  $matches = array();
  $scores = array();
  $ids = array();

  while ($row = mysql_fetch_assoc($res)) {
    $rowParts = normalizeSearchParts($row['name']);
    $rowCount = count($rowParts);
    $dist = 2;

    if ($partCount >= $rowCount) {
      $d = $helper->getApproxSubsetDistance($rowParts, $parts);
      if ($d <= 1) {
        $dist = $d;
      }
    }
    if ($dist > 1 && $partCount <= $rowCount) {
      $d = $helper->getApproxSubsetDistance($parts, $rowParts);
      if ($d <= 1) {
        $dist = $d;
      }
    }

    if ($dist <= 1) {
      $matches[] = makePersonFromRow($row);
      $scores[] = $dist;
      $ids[] = (int)$row['id'];
    }
  }

  if (count($matches) > 1) {
    array_multisort($scores, SORT_ASC, SORT_NUMERIC, $ids, SORT_ASC, SORT_NUMERIC, $matches);
  }

  return array_slice($matches, 0, $limit);
}

/**
 * Builds a Person object from a `people` DB row without re-splitting needlessly.
 *
 * @param array $row
 * @return Person
 */
function makePersonFromRow($row) {
  $person = new Person();
  $person->setId($row['id']);
  $person->name = $row['name'];
  $person->setDisplayName($row['display_name']);
  return $person;
}

/**
 * Batch-fetches history snippets for a list of Person IDs in one SQL query.
 *
 * @param array $ids
 * @return array Map of idperson => HTML snippet string.
 */
function fetchHistorySnippetsBatch($ids) {
  $snippets = array();
  if (count($ids) === 0) {
    return $snippets;
  }

  $idList = implode(',', $ids);
  $res = mysql_query(
    "SELECT idperson, what " .
    "FROM people_history " .
    "WHERE idperson IN ({$idList}) " .
    "ORDER BY id DESC"
  );
  if (!$res) {
    return $snippets;
  }

  $helper = new Person();
  $grouped = array();
  while ($row = mysql_fetch_assoc($res)) {
    if ($row['what'] === 'alegeri/2008') {
      continue;
    }
    $pid = (int)$row['idperson'];
    if (!isset($grouped[$pid])) {
      $grouped[$pid] = array();
    }
    $title = $helper->getShortTitleForWhat($row['what']);
    $grouped[$pid][] = "<div class=what>{$title}</div>";
  }

  foreach ($grouped as $pid => $items) {
    $snippets[$pid] = implode(', ', $items);
  }
  return $snippets;
}

/**
 * Batch-fetches latest party id & short name for a list of Person IDs.
 *
 * @param array $ids
 * @return array Map of idperson => array('id' => ..., 'name' => ...).
 */
function fetchLatestPartiesBatch($ids) {
  $result = array();
  if (count($ids) === 0) {
    return $result;
  }

  $idList = implode(',', $ids);
  $res = mysql_query(
    "SELECT pf.idperson, pf.value AS party_id, p.name AS party_name " .
    "FROM people_facts AS pf " .
    "LEFT JOIN parties AS p ON p.id = CAST(pf.value AS UNSIGNED) " .
    "WHERE pf.idperson IN ({$idList}) AND pf.attribute = 'party' " .
    "ORDER BY pf.time_ms DESC, pf.id DESC"
  );
  if (!$res) {
    return $result;
  }

  while ($row = mysql_fetch_assoc($res)) {
    $pid = (int)$row['idperson'];
    if (!isset($result[$pid])) {
      $result[$pid] = array(
        'id' => $row['party_id'],
        'name' => $row['party_name'] !== null ? strtoupper($row['party_name']) : null,
      );
    }
  }
  return $result;
}

/**
 * Batch-fetches 2008 electoral college names for a list of Person IDs.
 *
 * @param array $ids
 * @return array Map of idperson => college string.
 */
function fetchCollegesBatch($ids) {
  $result = array();
  if (count($ids) === 0) {
    return $result;
  }

  $idList = implode(',', $ids);
  $res = mysql_query(
    "SELECT idperson, colegiu " .
    "FROM results_2008 " .
    "WHERE idperson IN ({$idList})"
  );
  if (!$res) {
    return $result;
  }

  while ($row = mysql_fetch_assoc($res)) {
    $pid = (int)$row['idperson'];
    if (!isset($result[$pid])) {
      $result[$pid] = $row['colegiu'];
    }
  }
  return $result;
}

$query = isset($_GET['q']) ? trim($_GET['q']) : '';
if ($query === '' && isset($_GET['term'])) {
  $query = trim($_GET['term']);
}

$parts = normalizeSearchParts($query);
$cleanName = implode(' ', $parts);
if (strlen($cleanName) < 2) {
  echo json_encode(array());
  exit;
}

$limit = isset($_GET['limit']) ? (int)$_GET['limit'] : 20;
if ($limit <= 0 || $limit > 20) {
  $limit = 20;
}

$isAutocomplete = isset($_GET['autocomplete']);
$persons = searchPeopleSql($parts, $cleanName, $isAutocomplete, $limit);

// If the first person is an exact canonical match, return only that match.
if (count($persons) > 0) {
  $firstNormalized = implode(' ', normalizeSearchParts($persons[0]->name));
  if ($firstNormalized === $cleanName) {
    $persons = array($persons[0]);
  }
}

$ids = array();
foreach ($persons as $person) {
  $ids[] = (int)$person->id;
}

$snippets = fetchHistorySnippetsBatch($ids);
$parties = $isAutocomplete ? array() : fetchLatestPartiesBatch($ids);
$colleges = $isAutocomplete ? array() : fetchCollegesBatch($ids);

$output = array();
foreach ($persons as $person) {
  $pid = (int)$person->id;
  $p = array(
    'id' => $person->id,
    'name' => $person->displayName,
    'url_name' => urlencode($person->name),
    'snippet' => isset($snippets[$pid]) ? $snippets[$pid] : '',
    'thumb' => $person->getTinyImgUrl('../'),
  );

  if (!$isAutocomplete) {
    if (isset($parties[$pid])) {
      $p['party'] = $parties[$pid]['id'];
      $p['party_name'] = $parties[$pid]['name'];
    } else {
      $p['party'] = false;
      $p['party_name'] = null;
    }
    $p['college_name'] = isset($colleges[$pid]) ? $colleges[$pid] : null;
  }

  $output[] = $p;
}

echo json_encode($output);
