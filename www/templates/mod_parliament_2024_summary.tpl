{* Smarty *}

{if $has_attendance}
<div class="parl_summary_panel">
  Prezența:
  <div class="parl_presence_number">
    {$att_pct|string_format:"%.2f"}%
  </div>
</div>
{/if}

{$chamber_role} din <b>Dec 2024</b> până în <b>prezent</b>{if $party_name}, din partea
{if $party_id > 0}<a href="/?cid=17&id={$party_id}"><b>{$party_name|escape:'html'}</b></a>{else}<b>{$party_name|escape:'html'}</b>{/if}{/if}{if $county} ({$county|escape:'html'}){/if}.

{if $has_attendance}
<br>
{if $att_unit == 'sessions'}
Prezent la <b><span class="{$number_class}">{$att_pct|string_format:"%.2f"}%</span></b> din ședințele de plen ale legislaturii 2024–2028 ({$att_present} din {$att_total} ședințe).
{else}
Prezent la <b><span class="{$number_class}">{$att_pct|string_format:"%.2f"}%</span></b> din voturile electronice ale legislaturii 2024–2028 ({$att_present} din {$att_total} voturi).
{/if}
{/if}

{if $has_votes}
<p style="margin:8px 0 4px 0;">
  Voturi nominale înregistrate: <b>{$votes_recorded}</b>
  (<span class="gray"><b>{$votes_for}</b> Pentru, <b>{$votes_against}</b> Contra, <b>{$votes_abstain}</b> Abțineri{if $votes_not_voted > 0}, <b>{$votes_not_voted}</b> prezent fără vot{/if}</span>).
</p>
{/if}

{if $has_loyalty}
<p style="margin:4px 0 8px 0;">
  A votat diferit de linia partidului în <b>{$maverick_pct|string_format:"%.2f"}%</b> din voturi ({$maverick_votes} din {$maverick_total}).
</p>
{/if}

{if count($committees) > 0}
<div class="small gray" style="margin:8px 0;">
  <b>Comisii:</b>
  {section name=c loop=$committees}{$committees[c]|escape:'html'}{if !$smarty.section.c.last}; {/if}{/section}
</div>
{/if}

<div class="small" style="margin-top:8px;">
  {if $source_url}
    Profil oficial: <a href="{$source_url|escape:'html'}" target="_blank" rel="noopener">{$source_host}</a>
  {/if}
  {if $votes_url}
    {if $source_url} &middot; {/if}
    Istoric voturi: <a href="{$votes_url|escape:'html'}" target="_blank" rel="noopener">281.ro</a>
  {/if}
</div>
<div style="clear:both;"></div>
