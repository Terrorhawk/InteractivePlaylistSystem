
const base={{ ('/'+event.slug)|tojson }};const csrf={{ csrf|tojson }},admin={{ admin|tojson }};const $=id=>document.getElementById(id);const txt=(id,value)=>{if($(id))$(id).textContent=value};let busy=false,adjusting=false;
function element(tag,text,cls){const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e}
function appendTrackDetails(details, track) {
  details.append(element('strong', track.displayTitle || track.title));
  const parts = [track.artist];
  if (Number.isFinite(track.duration) && track.duration >= 0) {
    const seconds = Math.floor(track.duration);
    parts.push(Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0'));
  }
  const metadata = parts.filter(Boolean).join(' · ');
  if (metadata) details.append(element('small', metadata));
}
async function post(url,data){const r=await fetch(base+url,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(data||{})});if(!r.ok){let message={{ t('Actie mislukt (')|tojson }}+r.status+')';try{message=(await r.json()).error||message}catch{}throw Error(message)}return r}
function voteForm(id,direction,label,disabled){const form=document.createElement('form');form.method='post';form.action=base+'/'+direction+'/'+encodeURIComponent(id);for(const [name,value]of Object.entries({csrf})){const i=document.createElement('input');i.type='hidden';i.name=name;i.value=value;form.append(i)}const b=element('button',label);b.disabled=disabled;b.setAttribute('aria-label',direction==='upvote'?{{ t('Stem omhoog')|tojson }}:{{ t('Stem omlaag')|tojson }});form.append(b);return form}
function deviceIcon(kind){if(!['phone','tablet'].includes(kind))return document.createTextNode('');const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),rect=document.createElementNS(ns,'rect'),dot=document.createElementNS(ns,'circle');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','18');svg.setAttribute('height','18');svg.setAttribute('aria-label',kind==='tablet'?'Tablet':{{ t('Telefoon')|tojson }});svg.style.cssText='vertical-align:middle;margin-right:5px';for(const [key,value]of Object.entries(kind==='tablet'?{x:1,y:4,width:22,height:16}:{x:5,y:1,width:14,height:22})){rect.setAttribute(key,value)}rect.setAttribute('rx','2');rect.setAttribute('fill','none');rect.setAttribute('stroke','currentColor');dot.setAttribute('cx','12');dot.setAttribute('cy',kind==='tablet'?'17':'20');dot.setAttribute('r','1');dot.setAttribute('fill','currentColor');svg.append(rect,dot);return svg}
async function refresh(){try{const r=await fetch(base+'/api/modern',{cache:'no-store'});if(!r.ok)throw Error({{ t('Status niet bereikbaar')|tojson }});const d=await r.json();if(!admin){document.documentElement.classList.toggle('visitor-offline',!!d.offline);if(d.offline){if(typeof d.offlineHtml==='string')$('visitor-offline-message').innerHTML='<div class="offline-content">'+d.offlineHtml+'</div>';else txt('visitor-offline-message',d.offlineText||{{ t('Jukebox offline op dit moment')|tojson }});return}}const s=d.player||{};txt('current-title',d.connected?(d.current?.title||{{ t('De player staat klaar')|tojson }}):{{ t('Momenteel is de speler niet bereikbaar')|tojson }});$('connection').hidden=!admin;$('connection').replaceChildren(deviceIcon(s.deviceType),document.createTextNode((s.deviceName||'Device')+(d.connected?{{ t(' verbonden')|tojson }}:{{ t(' niet bereikbaar')|tojson }})));txt('player-label',!d.online?{{ t('Liveshow')|tojson }}:!d.connected?{{ t('Speler niet bereikbaar')|tojson }}:s.playbackState==='paused'?{{ t('Gepauzeerd')|tojson }}:{{ t('Nu aan het spelen')|tojson }});const fmt=n=>Math.floor((n||0)/60)+':'+String(Math.floor((n||0)%60)).padStart(2,'0');txt('player-time',d.connected&&s.duration?fmt(s.position)+' / '+fmt(s.duration):'');$('progress').hidden=!d.connected;$('progress').max=s.duration||1;$('progress').value=s.position||0;$('offline').hidden=d.online;document.querySelectorAll('.request').forEach(b=>{const remaining=Math.max(0,Number(b.dataset.blockedUntil||0)-Date.now());b.disabled=remaining>0;b.textContent=remaining>0?{{ t('Over ')|tojson }}+Math.ceil(remaining/60000)+' min':{{ t('Aanvragen')|tojson }};b.title=remaining>0?{{ t('Dit nummer is recent afgespeeld')|tojson }}:''});document.querySelector('.playing').hidden=!d.online;txt('count',d.queue.length+{{ t(' verzoek')|tojson }}+(d.queue.length===1?'':{{ t('en')|tojson }}));$('next').hidden=!d.next;if(d.next)txt('next',{{ t('Hierna staat vast: ')|tojson }}+d.next.title);const queue=$('queue');queue.replaceChildren();if(d.fallbackActive||!d.queue.length){queue.append(element('p',{{ t('Hierna uit de afspeellijsten:')|tojson }},'muted'));for(const track of d.fallback||[]){const row=element('div','','row');const details=element('div','','details');appendTrackDetails(details,track);row.append(details);queue.append(row)}}d.queue.forEach((q,index)=>{const row=element('div','','row'+(admin?' queue-admin':''));row.append(element('span',String(index+1).padStart(2,'0'),'number'));const details=element('div','','details');appendTrackDetails(details,q);if(q.mine||q.locked)details.append(element('small',q.locked?{{ t('🔒 Staat vast · speelt hierna')|tojson }}:{{ t('Jouw verzoek')|tojson }}));if(q.expiresAt){const remaining=Math.max(0,Math.ceil((q.expiresAt-Date.now())/1000));details.append(element('small',{{ t('Vervalt over ')|tojson }}+Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0')+{{ t(' als de score niet positief wordt')|tojson }}))}row.append(details);const votes=element('div','','votes'),voteGroup=admin?element('div','','queue-vote-group'):votes;if(admin)votes.append(voteGroup);voteGroup.append(voteForm(q.id,'upvote','＋',q.voted||q.locked),element('span',String(q.votes),'score'),voteForm(q.id,'downvote','−',q.voted||q.locked||!d.canDownvote));if(admin){const adminActions=element('div','','queue-admin-actions');adminActions.setAttribute('role','group');adminActions.setAttribute('aria-label',{{ t('Verzoekbeheer')|tojson }});for(const delta of [100,-100]){const bonus=element('button',delta>0?'+100':'−100','secondary');bonus.setAttribute('aria-label',(delta>0?{{ t('Beloon')|tojson }}:{{ t('Bestraf')|tojson }})+{{ t(' dit verzoek met ')|tojson }}+Math.abs(delta)+{{ t(' stemmen')|tojson }});bonus.title=bonus.getAttribute('aria-label');bonus.onclick=async()=>{if(adjusting)return;adjusting=true;bonus.disabled=true;try{await post('/admin/adjust-votes/'+encodeURIComponent(q.id),{delta,operationId:(globalThis.crypto?.randomUUID?.()||('web-'+Date.now()+'-'+Math.random().toString(36).slice(2)))});await refresh()}catch(e){txt('player-error',e.message)}finally{adjusting=false;bonus.disabled=false}};adminActions.append(bonus)}const remove=element('button','×');remove.className='queue-remove';remove.setAttribute('aria-label',{{ t('Verzoek verwijderen')|tojson }});remove.title={{ t('Verzoek verwijderen')|tojson }};remove.onclick=async()=>{try{await post('/admin/remove-queue-item/'+encodeURIComponent(q.id));refresh()}catch(e){txt('player-error',e.message)}};adminActions.append(remove);votes.append(adminActions)}row.append(votes);queue.append(row)});if(admin){txt('player-error',d.error||'');txt('live-toggle',d.online?{{ t('Naar liveshow')|tojson }}:{{ t('Liveshow beëindigen')|tojson }});txt('offline-toggle',d.offline?{{ t('Bezoekerspagina weer openen')|tojson }}:{{ t('Bezoekerspagina offline')|tojson }})}}catch(e){txt('current-title',{{ t('Momenteel is de speler niet bereikbaar')|tojson }});txt('player-label',{{ t('Speler niet bereikbaar')|tojson }});$('progress').hidden=true;txt('player-time','');txt('connection',{{ t('Verbinding onderbroken')|tojson }});if(admin)txt('player-error',e.message)}}
document.querySelectorAll('[data-command]').forEach(b=>b.onclick=async()=>{if(busy)return;busy=true;try{await post('/api/ips/v1/manage/command',{id:(globalThis.crypto?.randomUUID?.()||('web-'+Date.now()+'-'+Math.random().toString(36).slice(2))),action:b.dataset.command});await refresh()}catch(e){txt('player-error',e.message)}finally{busy=false}});
if(admin){const box=document.createElement('section');box.className='admin-tools';box.id='device-pairing';const details=document.createElement('details');details.append(element('summary',{{ t('Device koppelen')|tojson }}));box.append(details);document.querySelector('main').append(box);const pairButton=element('button',{{ t('Player koppelen / vervangen')|tojson }}),pairInfo=element('p','','muted'),pairImage=document.createElement('img');pairImage.hidden=true;pairImage.alt={{ t('Eenmalige QR voor de IPS-player')|tojson }};pairImage.style.cssText='display:block;max-width:100%;width:280px;background:var(--ips-qr_background);margin-top:16px';let pairBlob,pairTimer;pairButton.onclick=async()=>{if(!confirm({{ t('Een ander toestel dat deze QR inwisselt vervangt de huidige player. De oude toegang vervalt en automatisch afspelen stopt. Doorgaan?')|tojson }}))return;pairButton.disabled=true;try{const r=await post('/api/ips/v1/manage/pair',{serverUrl:location.origin}),d=await r.json();if(pairBlob)URL.revokeObjectURL(pairBlob);pairBlob=URL.createObjectURL(new Blob([d.qrSvg],{type:'image/svg+xml'}));pairImage.src=pairBlob;pairImage.hidden=false;pairInfo.textContent={{ t('Scan in IPS Player · event ')|tojson }}+d.eventId+{{ t(' · 2 minuten geldig, één keer te gebruiken. Tik daarna op Bewaar in de app.')|tojson }};clearTimeout(pairTimer);pairTimer=setTimeout(()=>{pairImage.hidden=true;pairInfo.textContent={{ t('QR verlopen. Maak zo nodig een nieuwe.')|tojson }};URL.revokeObjectURL(pairBlob)},120000)}catch(e){pairInfo.textContent=e.message}finally{pairButton.disabled=false}};details.append(pairButton,pairImage,pairInfo);fetch(base+'/api/ips/v1/manage').then(r=>r.json()).then(d=>{for(const [label,value] of [['Server-URL',location.origin+base],['Event-ID',d.eventId],[{{ t('Koppelsleutel')|tojson }},d.pairingToken]]){const l=element('label',label),input=document.createElement('input');input.readOnly=true;input.value=value||'';if(label==={{ t('Koppelsleutel')|tojson }}){input.type='password';const show=element('button',{{ t('Toon / verberg')|tojson }});show.onclick=()=>input.type=input.type==='password'?'text':'password';details.append(l,input,show)}else details.append(l,input)}});$('offline-toggle').onclick=async()=>{try{await post('/admin/toggle-offline');refresh()}catch(e){txt('player-error',e.message)}};$('live-toggle').onclick=async()=>{try{await post('/admin/toggle-status');refresh()}catch(e){txt('player-error',e.message)}};async function playlists(){const r=await fetch(base+'/admin/get-playlists');if(!r.ok)return;const d=await r.json();const songs=Number(d.total_songs)||0,seconds=Math.max(0,Number(d.total_duration)||0);txt('fallback-summary',' · '+songs+{{ t(' nummer')|tojson }}+(songs===1?'':'s')+' · '+Math.floor(seconds/3600)+{{ t(' uur ')|tojson }}+Math.floor(seconds%3600/60)+' min');$('playlists').replaceChildren();for(const p of d.playlists||[]){const row=element('div','','row');row.append(element('span',p.name||p.code,'details'));
const info = element('div', '', 'playlist-info');
const infoButton = element('button', 'ⓘ', 'secondary');
infoButton.type = 'button';
infoButton.setAttribute('aria-label', {{ t('Playlistinformatie')|tojson }} + ' ' + (p.name || p.code));
infoButton.setAttribute('aria-expanded', 'false');
const panel = element('div', '', 'playlist-info-panel');
panel.id = 'playlist-info-' + $('playlists').childElementCount;
panel.hidden = true;
infoButton.setAttribute('aria-controls', panel.id);
panel.append(element('strong', p.name || p.code));
panel.append(element('p', {{ t('Ingeladen nummers')|tojson }} + ': ' + p.track_count));
const minutes = Math.round(p.duration / 60 * 10) / 10;
panel.append(element('p', {{ t('Totale speelduur')|tojson }} + ': ' + minutes.toLocaleString({{ ips_language|tojson }}) + ' min'));
const playlistLink = element('a', {{ t('Open playlist in YouTube Music')|tojson }});
playlistLink.href = p.url;
playlistLink.target = '_blank';
playlistLink.rel = 'noopener noreferrer';
panel.append(playlistLink);
let pinned = false;
function showInfo(show) {
  panel.hidden = !show;
  infoButton.setAttribute('aria-expanded', String(show));
  if (show) {
    const anchor = info.getBoundingClientRect();
    const width = panel.getBoundingClientRect().width;
    const left = Math.max(12, Math.min(anchor.right - width, document.documentElement.clientWidth - width - 12));
    panel.style.right = 'auto';
    panel.style.left = (left - anchor.left) + 'px';
  }
}
info.addEventListener('mouseenter', () => showInfo(true));
info.addEventListener('mouseleave', () => {
  if (!pinned && !info.contains(document.activeElement)) showInfo(false);
});
infoButton.addEventListener('focus', () => showInfo(true));
info.addEventListener('focusout', event => {
  if (!info.contains(event.relatedTarget) && !pinned) showInfo(false);
});
infoButton.addEventListener('click', () => {
  pinned = !pinned;
  showInfo(pinned);
});
info.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    pinned = false;
    showInfo(false);
  }
});
info.append(infoButton, panel);
row.append(info);
const b=element('button',{{ t('Verwijder')|tojson }},'secondary');b.onclick=async()=>{await post('/admin/remove-playlist',{code:p.code});playlists()};const cover = element('button', {{ t('Hoezen ophalen')|tojson }}, 'secondary');
cover.onclick = async () => {
  cover.disabled = true;
  try {
    const response = await post('/admin/refresh-playlist-artwork', {code:p.code});
    const {updated} = await response.json();
    txt('shuffle-info', updated ? updated + {{ t(' nummers met hoesgegevens opgehaald.')|tojson }} : {{ t('Geen hoesgegevens gevonden voor deze afspeellijst.')|tojson }});
  } catch (error) {
    txt('shuffle-info', error.message);
  } finally {
    cover.disabled = false;
  }
};
row.append(cover,b);$('playlists').append(row)}}$('playlist-shuffle').onclick=async()=>{const b=$('playlist-shuffle');b.disabled=true;try{await post('/admin/shuffle-playlists');await refresh();txt('shuffle-info',{{ t(' Volgorde opnieuw geschud.')|tojson }})}catch(e){txt('shuffle-info',e.message)}finally{b.disabled=false}};$('playlist-add').onclick=async()=>{try{await post('/admin/add-playlist',{code:$('playlist-code').value.trim()});$('playlist-code').value='';playlists()}catch(e){txt('player-error',e.message)}};playlists()}
refresh();setInterval(refresh,3000);
