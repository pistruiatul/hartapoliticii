<?php

$pageSize = 10;
$start = isset($_GET['start']) ? (int)$_GET['start'] : 0;
if ($start < 0) {
  $start = 0;
}

$t = new Smarty();
$cacheId = ((int)$person->id) . '_' . $start;
if ($uid == 0 && ($start % $pageSize) == 0 && $start <= 500) {
  $t->caching = 1;
}

if (!$t->is_cached('mod_news_expanded.tpl', $cacheId)) {
  // Fetch one extra item to detect whether a next page exists.
  $news = $person->getMostRecentNewsItems($pageSize + 1, $start);
  $hasNext = count($news) > $pageSize;
  if ($hasNext) {
    array_pop($news);
  }

  $t->assign('next', $start + $pageSize);
  $t->assign('has_next', $hasNext);
  $t->assign('prev', $start > 0 ? max(0, $start - $pageSize) : -1);

  $t->assign('id', $person->id);
  $t->assign('name', $person->getUrlName());
  $t->assign('news', $news);

  // Top associations are supposed to go here.
  $associates = $person->getTopNewsAssociates(7);
  $t->assign('assoc', $associates);
  $t->assign('total_news', count($associates) > 0 ? $associates[0]['cnt'] : 0);
}
$t->display('mod_news_expanded.tpl', $cacheId);

?>
