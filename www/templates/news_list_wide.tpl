{* Smarty *}

<div class="medium">
<table cellspacing="0" cellpadding="0" class="recent_news">
  {section name=n loop=$news}
    <tr class="recent_news_row">
    <td valign="top" class="news_date_col">
      <span class="small">
        <em>{$news[n].time|date_format:"%e&nbsp;%b"}</em><br>
        {if $news[n].time|date_format:"%Y" != $smarty.now|date_format:"%Y"}
          <em><span class="news_time_year">{$news[n].time|date_format:"%Y"}</span></em>
        {else}
          <em><span class="news_time_hour">{$news[n].time|date_format:"%H:%M"}</span></em>
        {/if}
      </span>
    </td>

    {if $news[n].photo != ""}
      <td valign="top" class="news_body_col">
    {else}
      <td colspan="2" valign="top" class="news_body_col">
    {/if}

      <div class="recent_news_block">
        <div class="recent_news_title black_link">
          <a href="{$news[n].link}" target="_blank">
            {$news[n].title|stripslashes}
          </a>
        </div>

        <div class="news_source_line">
          <a href="{$news[n].link}" target="_blank" class="news_source_link">
            <img src="images/popout_icon.gif" border="0" width="11"
                 height="11" alt="">
            <span>{$news[n].source}</span>
          </a>
        </div>

        {include file="news_list_mentions_block.tpl"
            people=$news[n].people
            news_id=$news[n].id
            above_six=$news[n].above_six
            show_sentiment=$show_sentiment}

      </div>
    </td>

    {if $news[n].photo != ""}
      {* If this article has a photo, put a div here with that photo *}
      <td valign="top" class="news_photo_col">
        <div class="container">
          <div class="photo">
            <a href="{$news[n].link}" target="_blank">
              <img src="{$news[n].photo}" alt="">
            </a>
          </div>
        </div>
      </td>
    {/if}

    </tr>
  {/section}
</table>
</div>
