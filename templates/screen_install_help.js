function screenInstallCommand(value) {
  const url = new URL(value.trim());
  if (!['http:','https:'].includes(url.protocol) || !url.hostname || url.username || url.password || url.pathname !== '/' || url.search || url.hash) throw new Error('Invalid server URL');
  const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";
  const origin = url.origin;
  return {origin, command:'work_dir="$(mktemp -d)" &&\n' +
    'curl -fsSL -o "$work_dir/install.sh" -- '+quote(origin+'/api/monitor/v1/software/install.sh')+' &&\n' +
    'sudo bash "$work_dir/install.sh" '+quote(origin)};
}
(()=>{
  const dialog=document.getElementById('screen-install-help');
  if(!dialog)return;
  const server=document.getElementById('screen-install-server'),command=document.getElementById('screen-install-command'),copy=document.getElementById('screen-install-copy'),status=document.getElementById('screen-install-status'),error=document.getElementById('screen-install-error'),download=document.getElementById('screen-install-download');
  function update(){
    status.textContent='';
    try {const value=screenInstallCommand(server.value);command.value=value.command;download.href=value.origin+'/api/monitor/v1/software/install.sh';download.hidden=false;copy.disabled=false;error.hidden=true}
    catch(_){command.value='';download.hidden=true;copy.disabled=true;error.textContent={{ t('Vul een geldige http(s)-basis-URL in zonder pad, gebruikersgegevens of query.')|tojson }};error.hidden=false}
  }
  server.value=location.origin;update();server.addEventListener('input',update);
  document.getElementById('screen-install-open').addEventListener('click',()=>dialog.showModal());
  document.getElementById('screen-install-close').addEventListener('click',()=>dialog.close());
  copy.addEventListener('click',async()=>{
    try{await navigator.clipboard.writeText(command.value);status.textContent={{ t('Installatiecommando gekopieerd.')|tojson }}}
    catch(_){command.focus();command.select();command.setSelectionRange(0,command.value.length);status.textContent={{ t('Commando geselecteerd. Kopieer het met Ctrl+C of via het kopieermenu.')|tojson }}}
  });
})();
