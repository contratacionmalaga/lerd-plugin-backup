'use strict';
const $ = id => document.getElementById(id);
const show = (id, yes) => { $(id).hidden = !yes; };
const text = (id, value) => { $(id).textContent = tr(value); };
const el = (kind, content, cls) => {
  const node = document.createElement(kind);
  node.textContent = content;
  if (cls) node.className = cls;
  return node;
};
let info, job, timer, planReady = false, sending = false, revision = 0;
let verified = null, pickerMode, directory, browseId = 0;
const busy = () => sending || job?.state === 'running';
const size = n => new Intl.NumberFormat(spanish?'es-ES':'en', {maximumFractionDigits:1}).format(n / 1048576) + ' MiB';
const error = message => { text('error', message); show('error', !!message); };
const timestamp = () => (spanish?'recuperado-':'restored-') + new Date().toISOString().slice(0,19).replace(/[T:]/g,'-');
async function api(path, body) {
  const result = JSON.parse(await lerd.api(path, body === undefined ? {} : {method:'POST', body:JSON.stringify(body)}));
  if (result.error) throw new Error(tr(result.error));
  return result;
}
function tabs(restore) {
  show('settings',false); $('tabSettings').setAttribute('aria-selected','false');
  clearScheduleKey();
  show('create',!restore); show('restore',restore);
  $('tabCreate').setAttribute('aria-selected', String(!restore));
  $('tabRestore').setAttribute('aria-selected', String(restore));
  error('');
  if (restore) $('pass').value = $('repeat').value = '';
  else $('unlock').value = '';
}
function setOptions(id, names) {
  const previous = $(id).value;
  $(id).replaceChildren(new Option(tr('Todos los proyectos'),''), ...names.map(n=>new Option(n,n)));
  if (names.includes(previous)) $(id).value = previous;
}
let expectedSql = [];
function splitMode() {
  const split=$('pair').checked;
  if (split) $('incremental').checked=false;
  $('incremental').disabled = split || !info.restic;
  text('make',split ? 'Crear y verificar las dos copias' : 'Crear copia cifrada');
  formatMode();
}
$('pair').onchange=splitMode;
function pairOptions(projects) {
  const project=projects[0];
  const active=$('scope').value && projects.length===1 && project.name===$('scope').value
    && project.maria && project.sql?.length && !project.missing.length;
  expectedSql=active ? project.sql.slice() : [];
  show('pairBox',!!active);
  $('pair').checked=!!active;
  splitMode();
}
function renderParts(current) {
  const target=$('pairResults');
  target.replaceChildren();
  show('pairResults',!!current?.parts);
  if (!current?.parts) return;
  for (const kind of ['codigo','mariadb']) {
    const row=el('div','','group');
    const title=kind==='codigo'?tr('Código fuente'):tr('Bases de datos MariaDB');
    const part=current.parts.find(p=>p.kind===kind);
    const state=part ? tr('Verificada') : current.state==='error' ? tr('Sin verificar') :
      current.component!==kind ? tr('Pendiente') : current.phase==='verifying' ? tr('Verificando…') : tr('Preparando…');
    const line=el('div','','row');
    line.append(el('strong',title),el('span',state,'lerd-pill '+(part?'ok':'warn')));
    row.append(line);
    if (part) {
      row.append(el('small',part.count+tr(kind==='codigo'?' archivos':' bases')+' · '+size(part.size)+' · SHA-256','lerd-muted'));
      row.append(el('span',part.path,'lerd-mono'));
      if (part.databases.length) row.append(el('small',part.databases.join(' · '),'lerd-mono'));
      if (current.state!=='running') {
        const actions=el('div','','actions');
        actions.append(button(tr('Elegir'),()=>selectFile(part.path)));
        if (part.download) actions.append(button(tr('Descargar copia'),()=>downloadCopy(part.download)));
        row.append(actions);
      }
    }
    target.append(row);
  }
}
function contents(id, projects) {
  $(id).replaceChildren();
  for (const p of projects) {
    const row = el('div','','lerd-row');
    const details = el('details','','spread');
    const title = p.extra === 'rustrak' ? 'SQLite' : p.extra === 'openship' ? 'PGlite' :
      p.databases.length ? p.databases.length + ' SQL' : tr('Archivos');
    details.append(el('summary',p.name));
    details.append(el('p',tr(p.component==='mariadb'?'Solo bases de datos MariaDB':'Código y configuración') + (p.extra ? tr(' · Datos externos') : ''),'lerd-muted'));
    if (p.databases.length) details.append(el('p',p.databases.join(' · '),'lerd-mono'));
    if (p.missing.length) details.append(el('p',tr('Ausentes: ') + p.missing.join(', ')));
    row.append(details,el('span',title,'lerd-pill' + (p.missing.length?' warn':'')));
    $(id).append(row);
  }
}
function selectedSql() {
  return (verified?.projects || []).filter(p=>!$('which').value || p.name===$('which').value)
    .flatMap(p=>p.sql || []);
}
function controls() {
  $('make').disabled = !!busy() || !planReady || (!$('absent').hidden && !$('missing').checked);
  $('verify').disabled = !!busy();
  $('portable').disabled = !!busy() || !verified;
  show('transfer',!!verified?.file?.endsWith('.lerd-snapshot'));
  show('volumeWarning',(verified?.projects || []).some(p=>p.extra && (!$('which').value || $('which').value===p.name)));
  $('apply').disabled = !!busy() || !accepted();
  $('refresh').disabled = sending;
  for (const field of $('options').querySelectorAll('input,button,select')) field.disabled = !!busy() || !verified;
  show('hint', !verified);
  const items = selectedSql();
  const targets = Array.from($('service').options).slice(1);
  const allowed = !!verified && items.length>0 && targets.length>0;
  if (!allowed) $('sql').checked=false;
  show('sqlOptions',items.length>0);
  show('autoOption',allowed);
  show('serviceOption',$('sql').checked);
  show('mariaHint',!!preset());
  text('restoreNote',!verified?.targets?.length && targets.length ?
    'Elige una versión oficial de MariaDB para instalarla o recupera solo los archivos.' : !targets.length ?
    'Lerd no ofrece servicios SQL activos con creación e importación. Los volcados se extraerán a .lerd-backup.' :
    $('sql').checked ? 'Solo se crearán bases nuevas. Si alguna ya existe, se cancelará la restauración.' :
    'Los volcados SQL se guardarán en .lerd-backup para importarlos desde Lerd.');
}
async function plan() {
  const current = ++revision;
  planReady = false; error(''); show('absent',false); show('warning',false);
  $('missing').checked = false; text('count',tr('Consultando…')); controls();
  $('sites').replaceChildren(el('div',tr('Leyendo inventario…'),'lerd-empty'));
  try {
    const data = await api('plan',{site:$('scope').value,testing:$('testing').checked});
    if (current !== revision) return;
    pairOptions(data.projects);
    contents('sites', data.projects);
    const missing = data.projects.flatMap(p=>p.missing);
    text('absentList',missing.join(', ')); show('absent', missing.length > 0);
    const n = data.projects.length;
    text('count',n === 1 ? tr('1 proyecto') : n + tr(' proyectos'));
    show('warning',!!data.warning); text('warning',data.warning ? tr('Lerd comprobará estas bases al exportar. Si falla, se cancelará la copia. ') + data.warning : '');
    planReady = true;
  } catch(e) {
    if (current !== revision) return;
    text('count',tr('Sin inventario'));
    $('sites').replaceChildren(el('div',e.message,'lerd-empty'));
  }
  controls();
}
function resetVerification() {
  $('sql').checked = $('trusted').checked = false;
  verified = null; show('verified',false); setOptions('which',[]);
  controls();
}
function renderJob(next) {
  clearTimeout(timer);
  job = next;
  show('job',!!job); renderParts(job); controls();
  if (!job) return;
  const running = job.state === 'running';
  const ok = job.state === 'done';
  text('jobTitle', {create:tr('Creación de copia'),portable:tr('Copia portátil'),verify:tr('Verificación'),restore:tr('Restauración')}[job.action] +
    ' · ' + (job.site || tr('Todos los proyectos')));
  text('jobState',running?tr('En curso'):ok?tr('Completada'):tr('No completada'));
  $('jobState').className = 'lerd-pill ' + (running?'accent':ok?'ok':'bad');
  const omissions = (job.projects || []).flatMap(p=>p.missing);
  text('message',tr(job.message)+(job.definers ? tr(' · Cláusulas DEFINER de origen retiradas por Lerd: ')+job.definers : '')+(job.linked?.length ? tr(' · Vinculados: ')+job.linked.join(', ') : '')+(omissions.length ? tr(' · Bases omitidas: ')+omissions.join(', ') : '')); show('progress',running);
  text('resultPath',job.path || ''); show('resultPath', !job.parts && !!job.path);
  const elapsed = Math.max(0, (job.finished || Math.floor(Date.now()/1000))-job.started);
  text('duration', (job.incremental ? tr('Datos nuevos')+' · ' : '') + (job.size ? size(job.size)+' · ' : '') + Math.floor(elapsed/60)+' min '+elapsed%60+
    ' s · ' + (running ? tr('Puedes cambiar de pantalla.') : new Date(job.started*1000).toLocaleString(spanish?'es-ES':'en')));
  show('useCopy',ok && !job.parts && ['create','portable'].includes(job.action));
  show('openResult',ok || (job.state==='error' && !!job.parts?.length));
  show('download',ok && !!job.download);
  show('inactive',ok && (job.projects || []).some(p=>p.inactive));
  show('transferHelp',ok && !job.parts?.[0]?.download && !job.download && (job.path || job.file || '').endsWith('.gpg') && job.action!=='restore');
  const volumes = (job.projects || []).filter(p=>p.extra);
  show('volumes',ok && job.action==='restore' && volumes.length>0);
  text('volumePaths',volumes.map(p=>'.lerd-backup/'+p.name+'/'+p.extra+'/').join(' · '));
  if (running) timer = setTimeout(poll, 1800);
  if (ok && job.action==='verify' && job.file === $('file').value.trim()) {
    verified = job;
    show('linkBox',!job.projects.some(p=>p.component==='mariadb'));
    if (job.projects[0]?.component) $('target').value=info.home+'/'+timestamp()+'-'+job.projects[0].component;
    $('sql').checked = $('trusted').checked = false;
    $('linkSites').checked = false;
    contents('verified',job.projects); show('verified',true);
    setOptions('which',job.projects.map(p=>p.name)); services(); controls();
  }
}
async function poll() {
  try {
    const data = await api('status');
    if (data.recent) recent(data.recent);
    if ($('error').textContent.startsWith(spanish?'Sin conexión':'Reconnecting')) error('');
    renderJob(data.job);
  }
  catch(e) { error(tr('Sin conexión con Lerd. Reintentando…')); timer=setTimeout(poll,4000); }
}
function recent(files) {
  show('recentBox',files.length>0);
  $('recent').replaceChildren();
  for (const [file,bytes,mtime] of files) {
    const row=el('div','','lerd-row');
    const col=el('div','','spread');
    col.append(el('div',file.split('/').pop(),'lerd-mono'),el('small',new Date(mtime*1000).toLocaleString(spanish?'es-ES':'en')+' · '+(file.endsWith('.lerd-snapshot')?'Restic':size(bytes)),'lerd-muted'));
    row.append(col,button(tr('Elegir'),()=>selectFile(file)));
    $('recent').append(row);
  }
}
async function init() {
  try {
    info = await api('state');
    recent(info.recent || []);
    $('out').value ||= info.default;
    loadSettings(info.prefs);
    $('target').value ||= info.home+'/'+timestamp();
    setOptions('scope',info.sites);
    if (info.job?.action === 'verify' && !$('file').value && info.job.file) {
      $('file').value = info.job.file; tabs(true);
    }
    renderJob(info.job);
    if (info.sites.length) await plan();
    else { tabs(true); text('sites',tr('No hay sitios registrados.')); text('count',tr('0 proyectos')); }
  } catch(e) {error(e.message);}
}
async function run(payload) {
  if (busy()) return;
  sending = true; error(''); controls();
  try {
    const result = await api('run',payload);
    if (payload.action==='create') $('pass').value=$('repeat').value='';
    if (['restore','portable'].includes(payload.action)) {
      $('unlock').value=''; resetVerification();
    }
    if (payload.action==='verify') $('file').value=result.job.file;
    renderJob(result.job);
    $('job').scrollIntoView({block:'nearest'});
  } catch(e) {error(e.message);}
  finally {sending=false;controls();}
}
function selectFile(path) {
  $('file').value = path; $('unlock').value = ''; resetVerification();
  tabs(true); $('unlock').focus();
}
$('tabCreate').onclick=()=>tabs(false);
$('tabRestore').onclick=()=>tabs(true);
$('refresh').onclick=init;
$('scope').onchange=$('testing').onchange=plan;
$('missing').onchange=$('sql').onchange=$('trusted').onchange=controls;
$('which').onchange=()=>{ $('sql').checked=$('linkSites').checked=false; services(); controls(); };
$('file').oninput=resetVerification;
$('useCopy').onclick=()=>selectFile(job.path);
async function reveal(reveal) {
  error('');
  try {
    const result=await api('browse',{reveal});
    if (!result.opened) error(tr('Abre esta carpeta manualmente. ')+result.path);
  } catch(e) { error(e.message); }
}
$('download').onclick=()=>downloadCopy(job?.download);
async function downloadCopy(path) {
  if (!path || busy()) return;
  try { error(''); await lerd.download(path); }
  catch { error(tr('Descarga no disponible. Abre la carpeta para copiar el archivo.')); }
};
$('openCopies').onclick=()=>reveal('copies');
$('openResult').onclick=()=>reveal('result');
$('openVolumes').onclick=()=>reveal('volumes');
$('portable').onclick=()=>{
  if (!verified || verified.file!==$('file').value.trim() || !$('restore').reportValidity()) return;
  run({action:'portable',file:verified.file,password:$('unlock').value,whole:true});
};
$('create').onsubmit=e=>{
  e.preventDefault();
  if ($('make').disabled) return;
  if ($('pass').value !== $('repeat').value) return error(tr('Las contraseñas no coinciden.'));
  run({action:'create',site:$('scope').value,out:$('out').value,testing:$('testing').checked,incremental:$('incremental').checked,
    pair:$('pair').checked,expectedSql:$('pair').checked?expectedSql:[],
    missing:$('missing').checked,password:$('pass').value});
};
$('restore').onsubmit=e=>{
  e.preventDefault(); resetVerification();
  run({action:'verify',file:$('file').value,password:$('unlock').value});
};
const chosenSites = () => (verified?.projects || [])
  .filter(p=>!$('which').value || p.name===$('which').value).map(p=>p.name);
let approvedImage = null;
const preset = () => $('sql').checked && $('service').value.startsWith('new:')
  ? verified?.maria?.find(p=>p.tag===$('service').value.slice(4)) : null;
const accepted = () => (!$('sql').checked || $('trusted').checked)
  && (!$('linkSites').checked || $('trustedCode').checked)
  && (!preset() || (approvedImage && $('allowInstall').checked));
function services() {
  const values = [new Option(tr('Servicios originales'),'')];
  for (const name of verified?.targets || []) values.push(new Option(name,name));
  const items = selectedSql();
  if (items.length && items.every(pair=>/^mariadb(?:-|\/)/.test(pair))) {
    for (const p of verified?.maria || [])
      values.push(new Option(tr('Instalar MariaDB ') + p.tag + ' · ' + p.name, 'new:'+p.tag));
  }
  $('service').replaceChildren(...values);
  const exact = (verified?.maria || []).find(p=>items.length && items.every(pair=>pair.split('/')[0]===p.name));
  if (exact) $('service').value='new:'+exact.tag;
}
$('service').onchange = controls;
$('trustedCode').onchange = $('allowInstall').onchange = $('linkSites').onchange = controls;
$('beginRestore').onclick=async()=>{
  if (!verified || busy() || !$('restore').reportValidity()) return;
  if (verified.file !== $('file').value.trim()) return error(tr('Verifica el archivo seleccionado.'));
  if (!$('target').value.trim()) return error(tr('Escribe una carpeta de destino nueva.'));
  const sql=$('sql').checked, choice=preset(), target=choice?.name || $('service').value;
  const destinations=selectedSql().map(pair=>target ? target+'/'+pair.split('/')[1] : pair);
  if (sql && !choice && destinations.some(pair=>!verified.targets.includes(pair.split('/')[0]))) {
    return error(tr('El servicio original no está disponible. Elige otro compatible o desactiva la importación.'));
  }
  const changed=sql && target && selectedSql().some(pair=>pair.split('/')[0]!==target);
  if (changed && $('linkSites').checked) return error(tr('El servicio ha cambiado. Revisa las conexiones antes de vincular el proyecto.'));
  error('');
  approvedImage=null;
  $('trusted').checked=$('trustedCode').checked=$('allowInstall').checked=false;
  if (choice) {
    const current=verified;
    sending=true; controls();
    try {
      const result=await api('plan',{mariaTag:choice.tag});
      if (current!==verified || choice!==preset()) return;
      approvedImage=result.estimate;
      if (approvedImage.name!==choice.name || approvedImage.tag!==choice.tag) throw new Error(tr('Revisa la versión de MariaDB.'));
      text('installInfo',choice.name+' · '+approvedImage.image+' · '+(approvedImage.local ? tr('Imagen local') :
        approvedImage.size>0 ? size(approvedImage.size) : tr('Tamaño de descarga desconocido')));
    } catch(e) { error(e.message); return; }
    finally { sending=false; controls(); }
  }
  text('confirmText',tr('Se recuperará el contenido de ') + ($('which').value || tr('todos los proyectos')) + tr(' en'));
  text('confirmPath',$('target').value);
  show('sqlReview',sql);
  show('installReview',!!choice);
  show('connectionWarning',!!changed);
  show('linkReview',$('linkSites').checked);
  text('linkList',chosenSites().join(', '));
  text('sqlList',Array.from(new Set(destinations)).join('\n'));
  text('effects',sql ? 'Se crearán e importarán estas bases en Lerd.' : 'Se extraerán los archivos sin ejecutar SQL.');
  controls();
  $('confirm').showModal();
};
$('cancel').onclick=()=>$('confirm').close();
$('apply').onclick=()=>{
  if (busy() || !accepted()) return;
  $('confirm').close();
  if (!verified || verified.file !== $('file').value.trim()) return error(tr('Verifica el archivo seleccionado.'));
  run({action:'restore',confirmed:true,site:$('which').value,file:verified.file,to:$('target').value,
    sql:$('sql').checked,trusted:$('trusted').checked,confirmedSql:$('sql').checked?selectedSql():[],
    service:$('sql').checked?(preset()?.name || $('service').value):'',
    installMaria:preset()?approvedImage:null, allowInstall:$('allowInstall').checked,
    linkSites:$('linkSites').checked, trustedCode:$('trustedCode').checked, approvedSites:chosenSites(),
    password:$('unlock').value});
};
function button(label, fn) {
  const btn = el('button',label); btn.type='button'; btn.onclick=fn; return btn;
}
async function browse(path) {
  const token=++browseId;
  directory=null; $('pick').disabled=true; $('up').disabled=true;
  $('location').value=path; text('pickError',''); text('entries',tr('Cargando…'));
  try {
    const d = await api('browse',{path,restore:pickerMode==='target'});
    if (token!==browseId) return;
    directory=d; $('location').value=d.path; $('up').disabled=!d.parent; $('pick').disabled=false;
    const entries=$('entries');entries.replaceChildren();
    function entry(label,fn,tag) {
      const row=el('div','','lerd-row');
      row.append(button(label,fn),el('small',tag,'lerd-muted')); entries.append(row);
    }
    if (pickerMode==='file') for (const [file,bytes,mtime] of d.files) {
      entry(file,()=>{$('picker').close();selectFile(d.path+'/'+file);},(file.endsWith('.lerd-snapshot')?'Restic':size(bytes))+' · '+new Date(mtime*1000).toLocaleDateString(spanish?'es-ES':'en'));
    }
    for (const folder of d.folders) entry(folder,()=>browse(d.path+'/'+folder),tr('Carpeta ›'));
    if (!entries.childElementCount) entries.append(el('div',pickerMode==='file'?tr('Sin copias en esta carpeta.'):tr('Carpeta sin subcarpetas.'),'lerd-empty'));
    entries.scrollTop=0;
  } catch(e) { if(token===browseId){text('entries','');text('pickError',e.message);} }
}
function picker(mode) {
  if (!info) return;
  pickerMode=mode;
  text('pickerTitle',{storage:tr('Carpeta de almacenamiento'),file:tr('Seleccionar copia'),out:tr('Guardar copias en'),target:tr('Carpeta para la restauración')}[mode]);
  const places=$('places');
  const base=mode==='target'?info.home:info.cli;
  places.replaceChildren(button(mode==='target'?'restores':'copies',()=>browse(base)));
  if(mode!=='target' && info.default!==base) places.append(button(tr('Carpeta predeterminada'),()=>browse(info.default)));
  show('pick',mode!=='file');
  $('picker').showModal();
  browse(mode==='file' && $('file').value.includes('/')?$('file').value.split('/').slice(0,-1).join('/'):base);
}
$('chooseFile').onclick=()=>picker('file');
$('chooseOut').onclick=()=>picker('out');
$('chooseTarget').onclick=()=>picker('target');
$('up').onclick=()=>browse(directory.parent);
$('go').onclick=()=>browse($('location').value);
$('location').onkeydown=e=>{if(e.key==='Enter') browse($('location').value);};
$('closePick').onclick=()=>$('picker').close();
$('pick').onclick=()=>{
  if (!directory) return;
  $(pickerMode).value=directory.path+(pickerMode==='target'?'/'+timestamp():'');
  $('picker').close();
};
function clearScheduleKey() {
  $('scheduledPass').value = $('scheduledRepeat').value = '';
  $('consent').checked = false;
}
function scheduleMode() {
  const active = Number($('interval').value)>0;
  show('scheduleOptions',active);
  for(const id of ['consent','scheduledPass','scheduledRepeat']) $(id).required = active;
  if (!active) clearScheduleKey();
}
function formatMode() {
  text('format',$('incremental').checked?'Restic':'GPG · AES-256');
  text('incNote',$('pair').checked ? 'Las dos copias son completas e independientes.' : !info.restic ? 'Instala Restic 0.17 o superior para habilitar las copias incrementales.' :
    $('incremental').checked ? 'Conserva el archivo .lerd-snapshot junto a la carpeta lerd-restic.' : 'Copia completa en un archivo .gpg');
}
function loadSettings(pref) {
  $('storage').value=pref.out;
  $('interval').value=String(pref.hours);
  setOptions('scheduledSite',info.sites);
  if(pref.site && !info.sites.includes(pref.site)) $('scheduledSite').add(new Option(pref.site,pref.site));
  $('scheduledSite').value=pref.site;
  $('scheduledTesting').checked=pref.testing;
  $('preferInc').checked=$('incremental').checked=pref.incremental && info.restic;
  $('preferInc').disabled=$('incremental').disabled=!info.restic;
  text('resticNote',info.restic ? '' : 'Instala Restic 0.17 o superior para habilitar las copias incrementales.');
  clearScheduleKey(); scheduleMode(); formatMode();
}
$('tabSettings').onclick=()=>{
  if (!info) return;
  tabs(false); $('unlock').value=''; $('pass').value=$('repeat').value='';
  show('create',false);show('settings',true);
  $('tabCreate').setAttribute('aria-selected','false');
  $('tabSettings').setAttribute('aria-selected','true');
  text('saved','');
};
$('incremental').onchange=formatMode;
$('interval').onchange=scheduleMode;
$('browseStorage').onclick=()=>picker('storage');
$('settings').onsubmit=async e=>{
  e.preventDefault(); error(''); text('saved','');
  if ($('scheduledPass').value!==$('scheduledRepeat').value) return error(tr('Las contraseñas no coinciden.'));
  $('saveSettings').disabled=true;
  try {
    const {prefs}=await api('settings',{out:$('storage').value,site:$('scheduledSite').value,
      testing:$('scheduledTesting').checked,hours:Number($('interval').value),consent:$('consent').checked,
      password:$('scheduledPass').value,incremental:$('preferInc').checked});
    info.prefs=prefs; info.default=prefs.out; $('out').value=prefs.out;
    loadSettings(prefs); text('saved','Ajustes guardados');
    const refreshed=await api('state');recent(refreshed.recent);
  } catch(e) {error(e.message);}
  finally {$('saveSettings').disabled=false;}
};
init();
