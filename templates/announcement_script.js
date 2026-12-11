let announcementKey='';
function fitAnnouncement(){
 const copy=document.getElementById('announcement-copy'),title=document.getElementById('announcement-title'),body=document.getElementById('announcement-body');
 if(!copy || document.getElementById('announcement').hidden)return;
 title.style.fontSize='';body.style.fontSize='';
 let titleSize=parseFloat(getComputedStyle(title).fontSize),bodySize=parseFloat(getComputedStyle(body).fontSize);
 for(let i=0;i<24 && copy.scrollHeight>copy.clientHeight+1;i++){
  titleSize=Math.max(16,titleSize*.9);bodySize=Math.max(12,bodySize*.9);
  title.style.fontSize=titleSize+'px';body.style.fontSize=bodySize+'px';
 }
}
function renderAnnouncement(packet,now,blocked,state){
 const overlay=document.getElementById('announcement');
 const allowed=packet && (!state?.offline || packet.offline) && (state?.online!==false || packet.live);
 const visible=!!(allowed && !blocked && now>=packet.start && now<packet.end);
 overlay.hidden=!visible;document.body.classList.toggle('monitor-announcing',visible);
 if(!allowed)return;
 const message=packet.message,preload=document.getElementById('announcement-preload');
 if(message.image && preload.getAttribute('src')!==message.image)preload.src=message.image;
 if(!visible)return;
 const key=JSON.stringify([packet.start,message]);
 if(announcementKey===key)return;
 announcementKey=key;
 const image=document.getElementById('announcement-image'),copy=document.getElementById('announcement-copy'),title=document.getElementById('announcement-title');
 overlay.style.setProperty('--announcement-background',message.background);overlay.style.setProperty('--announcement-text',message.text);overlay.style.setProperty('--announcement-accent',message.accent);
 title.textContent=message.title;title.hidden=!message.title;document.getElementById('announcement-body').innerHTML=message.html;
 const hasText=!!(message.title || message.html);copy.hidden=!hasText;
 overlay.classList.toggle('has-image',!!message.image);overlay.classList.toggle('image-only',!!message.image && !hasText);
 image.hidden=!message.image;if(message.image)image.src=message.image;else image.removeAttribute('src');
 image.onload=()=>fitAnnouncement();image.onerror=()=>{image.hidden=true;overlay.classList.remove('has-image');fitAnnouncement()};
 requestAnimationFrame(fitAnnouncement);
}
document.defaultView?.addEventListener('resize',()=>{announcementKey='';fitAnnouncement()});
