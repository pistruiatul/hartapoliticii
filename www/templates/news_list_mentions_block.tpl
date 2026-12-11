{* Smarty *}

<div class="mentions_block">
  {section name=x loop=$people}
  {strip}
    <div class="news_list_mention {if $people[x].following}following{/if}{if $people[x].highlight} highlight{/if}{if $show_sentiment && $people[x].sentiment_display == 'favorable'} sentiment_favorable{elseif $show_sentiment && $people[x].sentiment_display == 'unfavorable'} sentiment_unfavorable{/if}"
         id="mention_{$news_id}_{$smarty.section.x.index}"
         {if $smarty.section.x.index>5}
         style="display:none;"
         {/if}>
      <a href="?name={$people[x].name}">
        {$people[x].display_name}
      </a>
      {if $show_sentiment && $people[x].sentiment_display == 'favorable'}
        <span class="mention_sentiment mention_sentiment_pos" title="Articol favorabil pentru {$people[x].display_name|escape:'html'}">+</span>
      {elseif $show_sentiment && $people[x].sentiment_display == 'unfavorable'}
        <span class="mention_sentiment mention_sentiment_neg" title="Articol defavorabil pentru {$people[x].display_name|escape:'html'}">&minus;</span>
      {/if}
      {if $is_moderator}
        <span style="margin-left: 5px; cursor:pointer; color:lightgray"
              onclick="hpol.removeArticleTag({$news_id}, {$people[x].idperson}, {$smarty.section.x.index})">x</span>
      {/if}
    </div>

  {if $smarty.section.x.index==5}
    <nobr>
    ... <a class="gray" href="javascript:hpol.showAllNewsMentions('{$news_id}', {$people|@count})">plus alți {$above_six}</a>
    </nobr>
  {/if}

  {/strip}
  {/section}
</div>