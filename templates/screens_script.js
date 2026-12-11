
(()=>{
const locale={{ ips_language|tojson }},relative=new Intl.RelativeTimeFormat(locale,{numeric:'auto'});
function updateSeen(){document.querySelectorAll('[data-seen]').forEach(node=>{const time=node.querySelector('time'),date=new Date(node.dataset.seen);if(!node.dataset.seen||isNaN(date))return;const seconds=Math.max(0,Math.floor((Date.now()-date)/1000));const unit=seconds<60?'second':seconds<3600?'minute':seconds<86400?'hour':'day';const divisor={second:1,minute:60,hour:3600,day:86400}[unit];time.textContent=relative.format(-Math.floor(seconds/divisor),unit);time.title=date.toLocaleString(locale,{dateStyle:'long',timeStyle:'long'});node.querySelector('.seen-date').textContent=date.toLocaleString(locale,{dateStyle:'medium',timeStyle:'short'});node.dataset.online=String(seconds<90)})}
function updateActionTimes(){document.querySelectorAll('.action-time[datetime]').forEach(node=>{const date=new Date(node.dateTime);if(!isNaN(date))node.textContent=date.toLocaleString(locale,{dateStyle:'medium',timeStyle:'short'})})}
updateSeen();updateActionTimes();setInterval(updateSeen,15000);
const refresh=document.getElementById('screen-refresh'),notice=document.getElementById('screen-refresh-status');
try{const saved=localStorage.getItem('ips-screen-refresh');if(['5','10','30','60'].includes(saved))refresh.value=saved}catch(_){}
let timer,busy=false;
const dirty=new Set();
document.addEventListener('input',event=>{const card=event.target.closest('.screen-card');if(card)dirty.add(card.dataset.deviceId)});
async function reloadScreens(){if(busy)return;busy=true;const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),8000);try{
 const response=await fetch({{ url_for('screens_state')|tojson }},{cache:'no-store',signal:controller.signal});if(!response.ok||response.redirected)throw Error();
 const page=new DOMParser().parseFromString(await response.text(),'text/html');const grid=document.querySelector('.screen-grid');
 const previous=new Map([...grid.querySelectorAll('[data-device-id]')].map(card=>[card.dataset.deviceId,card]));
 for(const card of page.querySelectorAll('[data-device-id]')){const old=previous.get(card.dataset.deviceId);if(old){const focused=old.contains(document.activeElement)?document.activeElement:null;
  [...card.querySelectorAll('details')].forEach((details,index)=>details.open=old.querySelectorAll('details')[index]?.open||false);
  if(dirty.has(card.dataset.deviceId)||old.contains(document.activeElement)){const forms=[...old.querySelectorAll('form')];[...card.querySelectorAll('form')].forEach((form,index)=>{if(forms[index])form.replaceWith(forms[index])})}
  old.replaceWith(card);if(focused?.isConnected)focused.focus({preventScroll:true});previous.delete(card.dataset.deviceId)
 }else{grid.append(card)}}
 for(const old of previous.values())old.remove();
 const empty=grid.querySelector(':scope>p');if(empty&&grid.querySelector('article'))empty.remove();if(!grid.querySelector('article')&&!empty){const message=page.querySelector('.screen-grid>p');if(message)grid.append(message)}
 updateSeen();updateActionTimes();notice.textContent={{ t('Bijgewerkt')|tojson }}+' '+new Date().toLocaleTimeString(locale);
}catch(_){notice.textContent={{ t('Vernieuwen mislukt; opnieuw proberen…')|tojson }}}finally{clearTimeout(timeout);busy=false;timer=setTimeout(reloadScreens,Number(refresh.value)*1000)}}
refresh.addEventListener('change',()=>{try{localStorage.setItem('ips-screen-refresh',refresh.value)}catch(_){}clearTimeout(timer);timer=setTimeout(reloadScreens,Number(refresh.value)*1000)});
timer=setTimeout(reloadScreens,Number(refresh.value)*1000);

document.addEventListener('click',event=>{const button=event.target.closest('[data-show-password]');if(!button)return;const input=button.parentElement.querySelector('input');input.type=input.type==='password'?'text':'password'});
})();
{% include 'screen_install_help.js' %}
