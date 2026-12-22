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
function contents(id, projects) {
  $(id).replaceChildren();
  for (const p of projects) {
    const row = el('div','','lerd-row');
    const details = el('details','','spread');
    const title = p.extra === 'rustrak' ? 'SQLite' : p.extra === 'openship' ? 'PGlite' :
      p.databases.length ? p.databases.length + ' SQL' : tr('Archivos');
    details.append(el('summary',p.name));
    details.append(el('p',tr('Código y configuración') + (p.extra ? tr(' · Datos externos') : ''),'lerd-muted'));
    if (p.databases.length) details.append(el('p',p.databases.join(' · '),'lerd-mono'));
    if (p.admin) details.append(el('p',tr('Revisa las conexiones de aplicación que usan root. El servicio nuevo utiliza una contraseña administrativa diferente.')));
    if(p.php||p.custom) details.append(el('p',tr('PHP personalizado')+(p.php?' ✓':'')));
    const roots=(p.connections || []).filter(c=>c.admin).map(c=>c.database);
    if(roots.length) details.append(el('p',tr('Conexiones root detectadas')+' · '+roots.join(', ')));
    for (const [label,flag] of [['Conexiones incompletas','incomplete'],['Revisión manual','unsupported']]) {
      const names=(p.connections || []).filter(c=>c[flag]).map(c=>c.database);
      if (names.length) details.append(el('p',tr(label)+' · '+names.join(', ')));
    }
    if (p.envWarning) details.append(el('p',tr('Revisa los archivos de entorno activos.')));
    if (p.images?.length) details.append(el('p',tr('Imágenes')+' · '+p.images.join(', ')));
    if (p.users) details.append(el('p',tr('Usuarios de aplicación')+' · '+p.users));
    if (p.missing.length) details.append(el('p',tr('Ausentes: ') + p.missing.join(', ')));
    row.append(details,el('span',title,'lerd-pill' + (p.missing.length?' warn':'')));
    $(id).append(row);
  }
}
function migrationControls(items) {
  const net=verified?.network || '';
  const src=[...new Set(items.filter(p=>p.users).map(p=>p.origin || ''))];
  const sql=$('sql').checked && !$('service').value.trim();
  const candidates=[];
  for (const p of items) {
    for (const c of p.connections || []) {
      if (!c.unsupported && (c.admin || c.incomplete))
        candidates.push({key:[p.name,c.service,c.database].join('/'),mode:c.admin?'replaceRoot':'repair'});
    }
  }
  const eligible = {
    php:items.some(p=>p.php),
    adapt:src.length===1 && !!src[0] && src[0]!==net && !!net,
    replaceRoot:candidates.some(c=>c.mode==='replaceRoot'),
    repair:candidates.some(c=>c.mode==='repair'),
    probe:items.some(p=>p.maria)
  };
  for (const [id,visible] of Object.entries(eligible)) {
    show(id+'Option',visible);
    const needsNet=id==='repair'||id==='replaceRoot';
    const enabled=visible && (id==='php' || (sql && (id!=='adapt' || $('accounts').checked) && (!needsNet||net)));
    $(id).disabled=!!busy()||!enabled;
    if (!enabled) $(id).checked=false;
  }
  text('networks', tr('Subred de Lerd')+' · '+(src.filter(Boolean).join(', ') || '—')+' → '+(net || tr('No disponible')));
  show('networks',!!verified && eligible.probe);
  const old=new Set(selectedWrites());
  $('writeList').replaceChildren();
  const selected=new Map();
  for (const {key,mode} of candidates) {
    if (!$(mode).checked) continue;
    if (!selected.has(key)) selected.set(key,new Set());
    selected.get(key).add(tr(mode==='repair'?'Conexión incompleta':'Sustitución de root'));
  }
  show('writes',selected.size>0);
  for (const [key,reasons] of selected) {
    const row=el('label','','permission');
    const [project,service,db]=key.split('/');
    const name=el('span','','group');
    name.append(el('strong',db),el('small',[project,service,...reasons].join(' · '),'lerd-muted'));
    const choice=el('select','');
    choice.dataset.key=key;
    choice.setAttribute('aria-label',tr('Permisos')+' · '+key);
    choice.append(new Option(tr('Solo lectura'),'read'),new Option(tr('Lectura y escritura'),'write'));
    choice.value=old.has(key)?'write':'read';
    choice.disabled=!!busy();
    row.append(name,choice);
    $('writeList').append(row);
  }
  $('savePHP').disabled=$('incremental').checked || $('savePHPOption').hidden || !!busy();
  if ($('incremental').checked || $('savePHPOption').hidden) $('savePHP').checked=false;
}
function selectedWrites() {
  return Array.from($('writeList').querySelectorAll('select')).filter(s=>s.value==='write').map(s=>s.dataset.key);
}
function controls() {
  $('make').disabled = !!busy() || !planReady || (!$('absent').hidden && !$('missing').checked);
  $('verify').disabled = !!busy();
  $('apply').disabled = !!busy();
  $('refresh').disabled = sending;
  for (const field of $('options').querySelectorAll('input,button,select')) field.disabled = !!busy() || !verified;
  show('hint', !verified);
  const items = (verified?.projects || []).filter(p=>!$('which').value || p.name === $('which').value);
  const sql = items.some(p=>p.databases.length);
  const extras = items.some(p=>p.extra);
  if (!sql) $('sql').checked = false;
  if (!extras) $('extras').checked = false;
  const images=items.some(p=>p.images?.length);
  const accounts=items.some(p=>p.users);
  show('moveHint',images || accounts);
  show('imageOption',images); show('userOption',accounts);
  if (!images || !$('sql').checked) $('images').checked=false;
  if (!accounts || !$('sql').checked) $('accounts').checked=false;
  for (const id of ['images','accounts']) $(id).disabled=!!busy() || !$('sql').checked;
  if ($('images').checked) $('service').value='';
  for (const id of ['saveImages','saveUsers']) {
    $(id).disabled=$('incremental').checked || $('move').hidden || !!busy();
    if ($('incremental').checked || $('move').hidden) $(id).checked=false;
  }
  migrationControls(items);
  show('sqlOption',sql); show('extrasOption',extras); show('serviceOption', $('sql').checked && !$('images').checked);
  text('restoreNote', tr('Los datos se extraen a .lerd-backup. ') + ($('sql').checked || $('extras').checked || $('link').checked ?
    tr('Solo se activarán los destinos seleccionados que estén libres.') : tr('No se modificará ningún servicio.')));
}
async function plan() {
  const current = ++revision;
  planReady = false; error(''); show('absent',false); show('warning',false);
  $('missing').checked = false; text('count',tr('Consultando…')); controls();
  $('sites').replaceChildren(el('div',tr('Leyendo inventario…'),'lerd-empty'));
  try {
    const data = await api('plan',{site:$('scope').value,testing:$('testing').checked});
    if (current !== revision) return;
    contents('sites', data.projects);
    show('move',data.projects.some(p=>p.maria));
    show('savePHPOption',data.projects.some(p=>p.custom));
    const missing = data.projects.flatMap(p=>p.missing);
    text('absentList',missing.join(', ')); show('absent', missing.length > 0);
    const n = data.projects.length;
    text('count',n === 1 ? tr('1 proyecto') : n + tr(' proyectos'));
    show('warning',!!data.warning); text('warning',data.warning || '');
    planReady = true;
  } catch(e) {
    if (current !== revision) return;
    text('count',tr('Sin inventario'));
    $('sites').replaceChildren(el('div',e.message,'lerd-empty'));
  }
  controls();
}
function resetVerification() {
  verified = null; show('verified',false); setOptions('which',[]);
  for (const id of ['php','adapt','replaceRoot','repair','probe']) $(id).checked=false;
  $('link').checked = $('accounts').checked = $('images').checked = $('sql').checked = $('extras').checked = false;
  $('service').value = '';
  controls();
}
function renderJob(next) {
  clearTimeout(timer);
  job = next;
  show('job',!!job); controls();
  if (!job) return;
  const running = job.state === 'running';
  const ok = job.state === 'done';
  text('jobTitle', {create:tr('Creación de copia'),verify:tr('Verificación'),restore:tr('Restauración')}[job.action] +
    ' · ' + (job.site || tr('Todos los proyectos')));
  show('sqlChecks',!!job.replaced || !!job.checks?.length);
  $('sqlChecks').replaceChildren();
  if(job.replaced) $('sqlChecks').append(el('strong',tr('Cuentas locales creadas')+' · '+job.replaced));
  if(job.checks?.length) $('sqlChecks').append(el('strong',tr('Conexiones MariaDB')));
  for (const [label,code] of job.checks || []) {
    const row=el('div','','lerd-row');
    const title={SKIP:'Conexión no comprobada',ROOT:'Se conserva root',PHP:'Revisa la imagen PHP'}[code] || code;
    row.append(el('span',label,'lerd-mono'),el('span',tr(title),'lerd-pill '+(code==='OK'?'ok':'warn')));
    $('sqlChecks').append(row);
  }
  text('jobState',job.warning?tr('Revisar'):running?tr('En curso'):ok?tr('Completada'):tr('No completada'));
  $('jobState').className = 'lerd-pill ' + (job.warning?'warn':running?'accent':ok?'ok':'bad');
  const omissions = (job.projects || []).flatMap(p=>p.missing);
  text('message',tr(job.message)+(omissions.length ? tr(' · Bases omitidas: ')+omissions.join(', ') : '')); show('progress',running);
  text('resultPath',job.path || ''); show('resultPath', !!job.path);
  const elapsed = Math.max(0, (job.finished || Math.floor(Date.now()/1000))-job.started);
  text('duration', (job.incremental ? tr('Datos nuevos')+' · ' : '') + (job.size ? size(job.size)+' · ' : '') + Math.floor(elapsed/60)+' min '+elapsed%60+
    ' s · ' + (running ? tr('Puedes cambiar de pantalla.') : new Date(job.started*1000).toLocaleString(spanish?'es-ES':'en')));
  show('useCopy',ok && job.action==='create');
  if (running) timer = setTimeout(poll, 1800);
  if (ok && job.action==='verify' && job.file === $('file').value.trim()) {
    verified = job;
    contents('verified',job.projects); show('verified',true);
    setOptions('which',job.projects.map(p=>p.name)); controls();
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
    if (payload.action==='restore') $('unlock').value='';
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
$('service').oninput=$('accounts').onchange=$('repair').onchange=$('replaceRoot').onchange=$('link').onchange=$('images').onchange=$('missing').onchange=$('sql').onchange=$('extras').onchange=$('which').onchange=controls;
$('file').oninput=resetVerification;
$('useCopy').onclick=()=>selectFile(job.path);
$('create').onsubmit=e=>{
  e.preventDefault();
  if ($('make').disabled) return;
  if ($('pass').value !== $('repeat').value) return error(tr('Las contraseñas no coinciden.'));
  run({action:'create',site:$('scope').value,out:$('out').value,testing:$('testing').checked,incremental:$('incremental').checked,
    php:$('savePHP').checked,images:$('saveImages').checked,accounts:$('saveUsers').checked,missing:$('missing').checked,password:$('pass').value});
};
$('restore').onsubmit=e=>{
  e.preventDefault(); resetVerification();
  run({action:'verify',file:$('file').value,password:$('unlock').value});
};
$('beginRestore').onclick=()=>{
  if (!verified || !$('restore').reportValidity()) return;
  if (!$('target').value.trim()) return error(tr('Escribe una carpeta de destino nueva.'));
  text('confirmText',tr('Se recuperará el contenido de ') + ($('which').value || tr('todos los proyectos')) + tr(' en'));
  text('confirmPath',$('target').value);
  text('effects', ($('sql').checked ? tr('Se importará el SQL en ')+($('service').value || tr('los servicios originales'))+'. ' :
    tr('No se importará SQL. ')) + ($('extras').checked?tr('Se instalarán los datos externos.'):tr('No se activarán volúmenes externos.')));
  for (const [id,label] of [['images','Se crearán servicios MariaDB locales.'],['accounts','Se crearán usuarios y se concederán permisos.'],['link','Lerd vinculará los proyectos seleccionados.']]) {
    if ($(id).checked) $('effects').append(' '+tr(label));
  }
  if ($('php').checked) $('effects').append(' '+tr('Se cargarán las imágenes PHP incluidas.'));
  if ($('adapt').checked || $('replaceRoot').checked || $('repair').checked) $('effects').append(' '+$('networks').textContent+'. ');
  if (!$('repairOption').hidden) $('effects').append(' '+tr($('repair').checked?
    'Se completarán las conexiones locales sin credenciales.':'Quedan conexiones incompletas sin resolver.'));
  if ($('replaceRoot').checked || $('repair').checked) {
    $('effects').append(' '+tr('Se crearán cuentas por base y se actualizarán los archivos de entorno recuperados.'));
    for (const item of $('writeList').querySelectorAll('select'))
      $('effects').append(el('div',item.dataset.key+' · '+item.selectedOptions[0].textContent));
  }
  if (!$('replaceRoot').checked && $('images').checked && verified.projects.some(p=>p.admin && (!$('which').value || p.name===$('which').value)))
    $('effects').append(' '+tr('Revisa las conexiones de aplicación que usan root. El servicio nuevo utiliza una contraseña administrativa diferente.'));
  show('trust',$('repair').checked || $('php').checked || $('replaceRoot').checked || $('probe').checked || $('images').checked || $('link').checked || $('accounts').checked);
  $('confirm').showModal();
};
$('cancel').onclick=()=>$('confirm').close();
$('apply').onclick=()=>{
  $('confirm').close();
  if (!verified || verified.file !== $('file').value.trim()) return error(tr('Verifica el archivo seleccionado.'));
  run({action:'restore',confirmed:true,site:$('which').value,file:verified.file,to:$('target').value,
    php:$('php').checked,adapt:$('adapt').checked,network:verified.network,replaceRoot:$('replaceRoot').checked,repair:$('repair').checked,write:selectedWrites(),probe:$('probe').checked,
    link:$('link').checked,images:$('images').checked,accounts:$('accounts').checked,sql:$('sql').checked, extras:$('extras').checked,service:$('sql').checked?$('service').value.trim():'',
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
    const d = await api('browse',{path});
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
  places.replaceChildren(button(tr('Inicio'),()=>browse(info.home)));
  if(mode!=='target') {
    places.append(button('Backups',()=>browse(info.default)),button(tr('Copias CLI'),()=>browse(info.cli)));
    for(const drive of info.drives) places.append(button(drive.slice(-1).toUpperCase()+':',()=>browse(drive)));
  }
  show('pick',mode!=='file');
  $('picker').showModal();
  browse(mode==='file' && $('file').value.includes('/')?$('file').value.split('/').slice(0,-1).join('/'):info.home);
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
  text('incNote',!info.restic ? 'Instala Restic 0.17 o superior para habilitar las copias incrementales.' :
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
$('incremental').onchange=()=>{formatMode();controls();};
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
