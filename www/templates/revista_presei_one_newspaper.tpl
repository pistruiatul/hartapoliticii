{* Smarty *}

<a name="{$NEWS_CODE}"></a>
<table width=1160 cellspacing=15>
  <tr>
    <td width=350 valign="top">

      <p class="smalltitle">
        {if $HAS_LOGO}
          <img src="{$LOGO_SRC}" align="absmiddle">
        {/if}
        {if $NEWSPAPER_TITLE}
          <strong>{$NEWSPAPER_TITLE}</strong>
        {/if}
      </p>
        {* This section is almost identical to news_buzz_top_people. *}
        {include file="revista_presei_top_mentions_politicians.tpl"}
    </td>

    <td valign="top">
      <p class="smalltitle"><strong>{$MOST_RECENT_NEWS_ABOUT}</strong></p>
      <div class="medium">
        {include file="news_list_wide.tpl" news=$news}
      </div>
    </td>
  </tr>
</table>
