(()=>{
const records={{ announcements.messages|tojson }},base={{ ('/'+event.slug+'/messages')|tojson }},csrf={{ csrf|tojson }};
const modal=document.getElementById('message-editor'),form=document.getElementById('message-form'),field=name=>form.elements.namedItem(name),preview=document.getElementById('message-preview');
let selected=null,objectUrl=null,timer=null,sequence=0;
function error(text){const node=document.getElementById('editor-error');node.textContent=text;node.hidden=!text}
function colors(){preview.style.background=field('background').value;preview.style.color=field('text').value;preview.style.setProperty('--announcement-accent',field('accent').value)}
function image(){
 if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=null}
 const file=field('image_file').files[0];
 const src=file?(objectUrl=URL.createObjectURL(file)):field('remove_image').checked?'':field('image_url').value||selected?.image||'';
 const node=document.getElementById('preview-image');
 node.hidden=!src;preview.classList.toggle('has-image',!!src);if(src)node.src=src;else node.removeAttribute('src');
}
async function update(){
 const current=++sequence;colors();document.getElementById('preview-title').textContent=field('title').value;
 preview.classList.toggle('image-only',!document.getElementById('preview-image').hidden && !field('title').value.trim() && !field('body').value.trim());
 try{const response=await fetch(base+'/preview',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf,Accept:'application/json'},body:JSON.stringify({body:field('body').value})});if(!response.ok)throw Error();const data=await response.json();if(current===sequence)document.getElementById('preview-body').innerHTML=data.html}catch(_){if(current===sequence)document.getElementById('preview-body').textContent=field('body').value}
}
function open(record){selected=record||null;form.reset();error('');field('id').value=record?.id||'';field('message_timezone').value=record?.timezone||{{ message_timezone|tojson }};document.getElementById('message-timezone').textContent=field('message_timezone').value;for(const key of ['title','body','visible_from','visible_until'])field(key).value=record?.[key]||'';for(const [key,def]of Object.entries({background:'#101418',text:'#f5f7f8',accent:'#b7f36b'}))field(key).value=record?.[key]||def;field('image_url').value=record?.image?.startsWith('https://')?record.image:'';field('enabled').checked=record?.enabled!==false;document.getElementById('editor-title').textContent=record?{{ t('Bericht bewerken')|tojson }}:{{ t('Nieuw bericht')|tojson }};modal.showModal();image();update();field('title').focus()}
document.getElementById('add-message').addEventListener('click',()=>open());document.querySelectorAll('.edit-message').forEach(button=>button.addEventListener('click',()=>open(records.find(record=>record.id===button.dataset.id))));
document.querySelectorAll('.close-editor').forEach(button=>button.addEventListener('click',()=>modal.close()));modal.addEventListener('close',()=>{++sequence;if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=null}});
document.querySelectorAll('.delete-message').forEach(button=>button.addEventListener('click',event=>{if(!confirm({{ t('Dit bericht verwijderen?')|tojson }}))event.preventDefault()}));
form.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(update,250)});for(const key of ['image_file','image_url','remove_image'])field(key).addEventListener('change',image);
document.getElementById('preview-image').addEventListener('error',()=>{document.getElementById('preview-image').hidden=true;preview.classList.remove('has-image')});
document.querySelectorAll('[data-format]').forEach(button=>button.addEventListener('click',()=>{const area=field('body'),tag=button.dataset.format;const before=tag==='hr'?'\n<hr>\n':tag==='color'?'<span style="color:'+document.getElementById('format-color').value+'">':'<'+tag+'>';const after=tag==='hr'?'':tag==='color'?'</span>':'</'+tag+'>';const text=area.value.slice(area.selectionStart,area.selectionEnd);if(area.value.length+before.length+after.length>2000)return;area.setRangeText(before+text+after,area.selectionStart,area.selectionEnd,'select');area.focus();update()}));
form.addEventListener('submit',async event=>{event.preventDefault();error('');const button=document.getElementById('save-message');button.disabled=true;try{const response=await fetch(base,{method:'POST',headers:{Accept:'application/json'},body:new FormData(form)});const data=await response.json();if(!response.ok)throw Error(data.error||{{ t('Actie mislukt')|tojson }});location.reload()}catch(failure){error(failure.message||{{ t('Actie mislukt')|tojson }})}finally{button.disabled=false}});
})();
