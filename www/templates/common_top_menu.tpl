{* Smarty *}

<table width="1160">
  <td width="250">
    <a href="/" title="Informații obiective despre politicieni și alegeri - Harta Politicii Din România">
      <img itemprop="image" src="images/top_title.png" border=0
           alt="Informații obiective despre politicieni și alegeri - Harta Politicii Din România">
    </a>
  </td>

  <td width="370">
  {* The search form *}
  <form action="" method="get">
    <input type="hidden" name="cid" value="search" />
    <input type="text" size="24" name="q" id="search_form" value="{$escaped_query}" placeholder="Caută un politician..." />
    <input type="submit" value="Caută" id="cauta" />
  </form>
  <div class="small gray">
    ex: "nicusor dan", "ilie bolojan", "psd"
  </div>
  </td>

  <td align="right" valign="top">
    {include file="login_bar.tpl"}
    <div class="title">{$title}</div>
  </td>
</table>

<table class=menu width=1160 cellpadding=0 cellspacing=1>
  <tr class="menu_top_row">
  <td>
    Camera Deputaților
  </td>
  <td>
    Senat
  </td>
  <td>
    Euro-parlamentare
  </td>
  <td>
    Prezidențiale
  </td>
  <td>
    Utile
  </td>
  </tr>
  <tr class="menu_bottom_row">
  <td>
    <div class=submenu>
      <a href="{$site_path}?cid=24&room=camera_deputatilor" class="{if $cid==24}black_link{/if}">
        Alegeri 2016</a> |
      <a href="{$site_path}?cid=11&room=camera_deputatilor" class="{if $cid==11}black_link{/if}">
        2008-2012</a> |
      <a href="{$site_path}?cid=1&room=camera_deputatilor" class="{if $cid==1}black_link{/if}">
        2004-2008</a>
    </div>
  </td>


  <td>
    <div class=submenu>
      <a href="{$site_path}?cid=25&room=senat" class="{if $cid==25}black_link{/if}">
        Alegeri 2016</a> |
      <a href="{$site_path}?cid=12&room=senat" class="{if $cid==12}black_link{/if}">
        2008-2012</a> |
      <a href="{$site_path}?cid=3&room=senat" class="{if $cid==3}black_link{/if}">
        2004-2008</a>
      </div>
  </td>

  <td>
    <div class=submenu>
      <a href="{$site_path}?c=alegeri+europarlamentare+2009&cid=10" class="{if $cid==10}black_link{/if}">
        Alegeri 2009</a></div>
  </td>

  <td>
    <div class=submenu>
      <a href="{$site_path}?c=alegeri+prezidentiale+2009&cid=13" class="{if $cid==13}black_link{/if}">
        Alegeri 2009</a></div>
  </td>

  <td>
    <div class=submenu>
      <a href="{$site_path}?cid=14" class="{if $cid==14}black_link{/if}">Presă</a> |
      <a href="{$site_path}?cid=comunitate" class="{if $cid=='comunitate'}black_link{/if}">Comunitate</a>
    </div>
  </td>
</table>
