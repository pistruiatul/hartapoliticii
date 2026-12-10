<title><?php echo htmlspecialchars($title, ENT_QUOTES, 'UTF-8', false) ?> - Harta Politicii din România</title>
<script type="text/javascript">
  var uid = <?php echo (isSet($uid) ? (int)$uid : 0) ?>;
  var personId = <?php echo (isSet($person) ? (int)$person->id : 0) ?>;
</script>
</head>
<body onload="loadHandler();">
<center>
<?php include_once('hp-includes/top_menu.php')?>
<table width="1160" cellspacing=0 cellpadding=0><td>
