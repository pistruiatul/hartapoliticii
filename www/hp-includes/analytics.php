<?php
// Google Analytics 4 (gtag.js). Skipped on localhost so local dev traffic
// does not pollute production metrics.
if (isset($_SERVER['SERVER_NAME']) &&
    $_SERVER['SERVER_NAME'] != 'localhost' &&
    $_SERVER['SERVER_NAME'] != '127.0.0.1') {
?>
  <!-- Google tag (gtag.js) -->
  <script async src="https://www.googletagmanager.com/gtag/js?id=G-0B2MYK78GG"></script>
  <script type="text/javascript">
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', 'G-0B2MYK78GG');
  </script>
<?php } ?>
