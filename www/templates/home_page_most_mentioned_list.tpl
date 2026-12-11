<table width="100%" cellspacing="0" cellpadding="0" class="most_mentioned_table">
{section name=c loop=$people}
{strip}
  <tr>
    <td valign="middle" width="26" class="most_mentioned_photo">
      <a href="?name={$people[c].name}">
        <img src="{$people[c].tiny_photo}" width="22" height="30" border="0" alt="">
      </a>
    </td>
    <td valign="middle" class="medium most_mentioned_name">
      <a href="?name={$people[c].name}">
        {$people[c].display_name}
      </a>
      {if $people[c].sentiment_total > 0}
        <div class="most_mentioned_sentiment_bar" title="{$people[c].sentiment_tooltip|escape:'html'}">
          {if $people[c].sentiment_fav_pct > 0}
            <span class="seg_pos" style="width:{$people[c].sentiment_fav_pct}%"></span>
          {/if}
          {if $people[c].sentiment_neu_pct > 0}
            <span class="seg_neu" style="width:{$people[c].sentiment_neu_pct}%"></span>
          {/if}
          {if $people[c].sentiment_unfav_pct > 0}
            <span class="seg_neg" style="width:{$people[c].sentiment_unfav_pct}%"></span>
          {/if}
        </div>
      {/if}
    </td>
    <td valign="middle" align="right" class="small most_mentioned_count"
        title="{$people[c].mentions} articole în ultimele 7 zile">
      <img valign="absmiddle" src="images/transparent.png"
      {if ($people[c].mentions_dif > 0)}
         class="up_arrow"
         title="{$people[c].mentions_dif} articole în plus față de săptămâna anterioară"
      {else}
        class="down_arrow"
        title="{$people[c].mentions_dif*-1} articole în minus față de săptămâna anterioară"
      {/if}
      >&nbsp;{$people[c].mentions}
    </td>
  </tr>
{/strip}
{/section}
</table>