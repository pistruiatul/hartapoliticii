<?php
// Google tag (G-8VM4WHKWZJ). Skipped on localhost so local dev traffic
// does not pollute production metrics.
if (isset($_SERVER['SERVER_NAME']) &&
    $_SERVER['SERVER_NAME'] != 'localhost' &&
    $_SERVER['SERVER_NAME'] != '127.0.0.1') {
?>
  <script async src="https://www.googletagmanager.com/gtm.js?id=G-8VM4WHKWZJ"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
  </script>
<?php } ?>
