{* Smarty *}

<table width="1160" cellspacing="10">
  <tr>
    <td width="260" valign="top">
      {* ------------------------------------------------------------------*}
      {* Show the politicians that are most present in the news. *}
      {if count($followedPeople)>0}
      <p class="smalltitle" style="margin-top: 8px;">
        <strong>Pentru cei ce-i urmărești</strong>
      </p>
      <div class="sidebar_subtitle">în ultimele 7 zile</div>
      {include file="home_page_most_mentioned_list.tpl" people=$followedPeople}
      <div class="small">
        <a href="/?cid=14&sid=1">Vezi toată lista...</a>
      </div>
      {/if}

      <p class="smalltitle" style="margin-top: 8px;">
        <strong>Cei mai mediatizați</strong>
      </p>
      <div class="sidebar_subtitle">în ultimele 7 zile</div>
      {include file="home_page_most_mentioned_list.tpl" people=$topPeople}

      <div class="small">
        <a href="/?cid=14&sid=3">Vezi toată lista...</a>
      </div>
      {* ------------------------------------------------------------------*}
      {* Show the presence for the senate. *}
      <p class="smalltitle">
        <strong>Prezența Senat</strong> <span class="small gray">({$senat_presence_leg})</span>
      </p>

      <table width="260" cellspacing="0" cellpadding="0">
        {include file="home_page_summary_presence_list.tpl"
            people=$top_senators}
        <tr>
          <td colspan="2">...</td>
        </tr>
        {include file="home_page_summary_presence_list.tpl"
            people=$bottom_senators}
      </table>

      {* ------------------------------------------------------------------*}
      {* Show the presence for the house of deputies. *}
      <p class="smalltitle">
        <strong>Prezența Cam. Dep.</strong> <span class="small gray">({$cdep_presence_leg})</span>
      </p>

      <table width="260" cellspacing="0" cellpadding="0">
        {include file="home_page_summary_presence_list.tpl" people=$top_cdep}
        <tr>
          <td colspan="2">...</td>
        </tr>
      {include file="home_page_summary_presence_list.tpl" people=$bottom_cdep}
      </table>

      {* ------------------------------------------------------------------*}
      {* A list of active parties in the current parliament. *}
      {if count($parties) > 0}
      <p class="smalltitle">
        <strong>
          Partide active în parlament
        </strong>
      </p>
      <div class="sidebar_subtitle">legislatura 2024–2028</div>
      <div class="active_parties_list">
        {section name=p loop=$parties}
          <a class="party_badge"
             href="/?cid=17&id={$parties[p].id}"
             title="{$parties[p].long_name|escape:'html'} ({$parties[p].count} parlamentari)"
             style="border-left-color: {$parties[p].color};">
            <span class="party_badge_name">{$parties[p].name}</span>
            <span class="party_badge_count">{$parties[p].count}</span>
          </a>
        {/section}
      </div>
      {/if}

    </td>

    <td valign="top" width="870" style="padding-left:14px">
      {* ------------------------------------------------------------------*}
      {* The main news section from the front page. *}
      <div style="float:right;margin-top:10px;font-size:85%">
        <a href="/?cid=14&sid=0">toate știrile...</a>
        {if $uid > 0}
          | <a href="/?cid=14&sid=1">doar cei ce-i urmărești...</a>
        {/if}
      </div>

      <div class="news_type_menu home_news_heading">
        Știri recente
      </div>

      <div class="home_news_section">
        {include file="news_list_wide.tpl" news=$news show_sentiment=true}
      </div>

      <div class="home_news_more">
        <a href="/?cid=14&sid=0">Vezi toate știrile &rarr;</a>
      </div>

      <div class="news_type_menu">
        <div class="add_link_button" onclick="ec.showAddLinkForm()">
          adaugă link <img src="/images/plus.png" align="absmiddle">
        </div>
        Resurse trimise de utilizatori
      </div>

      {include file="electoral_college_add_link_form.tpl"}

      {include file="news_list_ugc.tpl" news=$links}
      <div style="margin-bottom:12px;font-size:85%">
        <a href="/?cid=comunitate">toate...</a>
      </div>

      {*
      For now the score cards are going to be hard coded because:
        + there aren't that many
        + there need to be some changes to split them on cdep vs. senat tags
      TODO: make the list of public score cards dynamic, not hard coded.
      *}
      <br>
      <p class="smalltitle">
        <strong>
          Busola politică pentru parlamentari
        </strong>
      </p>
      <div class="medium">
        <div class="gray" style="margin-left: 10px;">
          O listă de probleme și cum au votat parlamentarii români pe fiecare
          dintre aceste problematici generale.
        </div>
        <table cellspacing=10 cellpadding=0 class="recent_news">

          <tr>
          <td valign="top" width="200" class="small">
            <a href="/?cid=15&tagid=17&room=senat">
              Drepturi Civile Digitale - Senat
            </a>
          </td>

          <td valign="top">
            <span class="small">
              libertate de exprimare, dreptul la viață privată, open copyright.
              <div class="gray">Tag alcătuit de
                <a href="http://apti.ro">
                  <img src="http://apti.ro/sites/default/files/apti.png"
                     align="absmiddle" vspace=5 hspace=5
                     height="15" border=0></a>
              </div>
            </span>
          </td>
          </tr>

          <tr>
          <td valign="top" width="200" class="small">
            <a href="/?cid=15&tagid=17&room=cdep">
              Drepturi Civile Digitale - Cdep
            </a>
          </td>

          <td valign="top">
            <span class="small">
              libertate de exprimare, dreptul la viață privată, open copyright.
              <div class="gray">Tag alcătuit de
                <a href="http://apti.ro">
                  <img src="http://apti.ro/sites/default/files/apti.png"
                     align="absmiddle" vspace=5 hspace=5
                     height="15" border=0></a>
              </div>
            </span>
          </td>
          </tr>

          <tr>
          <td valign="top" width="200" class="small">
            <a href="/?cid=15&tagid=5&room=cdep">
              Despre Adrian Năstase - Cdep
            </a>
          </td>

          <td valign="top">
            <span class="small">
              votarea trimiterii lui în instanță.
              <div class="gray">Tag alcătuit de Vivi.</div>
            </span>
          </td>
          </tr>

        </table>
        <div class="gray" style="margin-left: 10px;">
         Mai multe detalii despre cum au fost alcătuite aceste clasamente
          <a href="http://www.hartapoliticii.ro/?p=4042">aici</a>.
        </div>
      </div>

      {* ------------------------------------------------------ *}
      {* The most recently highlighted shit *}
      <br>
      <p class="smalltitle">
        <strong>
          Cele mai recente declarații marcate ca importante
        </strong>
      </p>
      <div class="medium">
        <div class="gray" style="margin-left: 10px;">
          {section name=d loop=$declarations}
            <div class="declaration_home_page">
              <div class="content">
                "... {$declarations[d].content|truncate:200}"
              </div>
              <div class="explanation">
                <div class="news_list_mention green_link">
                  <a href="/?cid=9&id={$declarations[d].idperson}">
                    {$declarations[d].display_name}</a>
                </div>:
                <div class="declaration_source_home_page">
                 <span class="medium gray">
                     {$declarations[d].time|date_format:"%d&nbsp;%b"}&nbsp;
                     {$declarations[d].time|date_format:"%Y"}
                 </span>
                 &nbsp;
                 <img src="images/popout_icon.gif" border="0"
                      width="12" height="12">&nbsp;

                 <span>
                   <a href="/?name={$declarations[d].name}&exp=person_declarations&decl_type=important">
                       vezi detalii</a>
                 </span>
               </div>
              </div>
            </div>
          {/section}
        </div>
      </div>

    </td>
  </tr>
</table>
