<?php
include_once('pages/functions_common.php');

function showIndividualNewspaper($code, $title, $homepage) {
  $t = new Smarty();
  $logo_rel = 'images/logo_news_' . str_replace(' ', '_', $code) . '.jpg';
  $has_logo = file_exists(dirname(__FILE__) . '/../../' . $logo_rel);

  $t->assign('HAS_LOGO', $has_logo);
  $t->assign('LOGO_SRC', $logo_rel);
  if ($title != NULL) {
    $t->assign('NEWSPAPER_TITLE', $title);
  } else if (!$has_logo) {
    $t->assign('NEWSPAPER_TITLE', $code);
  }
  $t->assign('NEWS_CODE', $code);
  $t->assign('MOST_RECENT_NEWS_ABOUT',
             "Cele mai recente știri de pe <a href=".
             "\"https://{$homepage}\" target=\"_blank\">{$homepage}</a>");

  // Show the guys that show up most in the news.
  $list = getMostPresentInNews(10, NULL, NULL, NULL, NULL, $code);
  $list = newsAddPreviousWeekToList($list, NULL, $code);

  $t->assign('numArticles', countAllMostRecentNews(7, $code));
  $t->assign('topPeople', $list);
  $t->assign('SHOW_LATEST_ARTICLE', false);

  $t->assign('news', getMostRecentNewsArticles(NULL, NULL, 4, $code));

  $t->display('revista_presei_one_newspaper.tpl');
}

showIndividualNewspaper('mediafax', NULL, 'mediafax.ro');
showIndividualNewspaper('hotnews', NULL, 'hotnews.ro');
showIndividualNewspaper('gandul', NULL, 'gandul.info');
showIndividualNewspaper('ziarul financiar', NULL, 'zf.ro');
showIndividualNewspaper('adevarul', NULL, 'adevarul.ro');
showIndividualNewspaper('digi24', 'Digi24', 'digi24.ro');
showIndividualNewspaper('Știrile ProTV', 'Știrile ProTV', 'stirileprotv.ro');
showIndividualNewspaper('libertatea', 'Libertatea', 'libertatea.ro');
showIndividualNewspaper('romania libera', NULL, 'romanialibera.ro');
showIndividualNewspaper('evz', NULL, 'evz.ro');

?>
