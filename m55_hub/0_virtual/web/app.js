import {dispatch} from './transport.js';
import {record} from './lesson.js';
import {createHost} from './host.js';
const $=selector=>document.querySelector(selector);
const $$=selector=>[...document.querySelectorAll(selector)];
const names=['食指','中指','无名指','小指','拇指'];
const labels={open:'张开',grasp:'握拳',pinch:'捏取',neutral:'中立'};
const steps=['grasp','open','pinch','open'];
let viewer, latest, selected=null, online=false, pending=false, timer;
let sequence=-1, paused=false, previous=0, fraction=0;
let queued=null;
const teaching=()=>!host.active&&!$('#lesson').hidden;
let mode='xray', motor=12;
const settings={solid:0,xray:87,cut:52,explode:83};
const modes={xray:'外壳透明度',cut:'剖切深度',explode:'拆解距离'};
const motorSelect=$('#motor');
const findMotor=()=>latest?.boards.find(b=>b.motors.some(m=>m.id===motor));

function display(orient=true) {
  const amount=settings[mode]/100;
  viewer?.display(mode,mode==='xray'?1-amount:amount,motor,$('#solo').checked,orient);
}
function setMode(next) {
  mode=next;
  for(const b of $$('[data-mode]')) b.setAttribute('aria-pressed',b.dataset.mode===mode);
  $('#section-control').hidden=mode==='solid';
  $('#isolate').hidden=mode==='solid';
  $('#section-control span').textContent=modes[mode]||'';
  $('#section-slider').value=settings[mode];
  display();
}
for(const b of $$('[data-mode]')) b.onclick=()=>setMode(b.dataset.mode);
$('#solo').onchange=()=>display(false);
$('#section-slider').oninput=e=>{
  settings[mode]=Number(e.target.value);
  display(false);
};
function track(id,orient=true) {
  motor=id;
  motorSelect.value=id;
  selected=findMotor()?.channel??null;
  if(mode==='solid') setMode('xray');
  display(orient);
  viewer?.highlight(selected);
  renderDetail();
  encoder();
}
motorSelect.onchange=()=>track(Number(motorSelect.value));
function encoder() {
  if(!latest) return;
  if(!motorSelect.length) {
    for(const [i,board] of latest.boards.entries()) board.motors.forEach((m,j)=>{
      motorSelect.add(new Option(`ID ${m.id} · ${names[i]}${['侧摆','近端','远端'][j]}`,m.id));
    });
    motorSelect.value=motor;
  }
  const board=findMotor(),m=board.motors.find(m=>m.id===motor);
  const angle=(m.pos-2048)*360/4096;
  const mm=viewer?angle*Math.PI/180*viewer.radius:0;
  $('#goal').textContent=board.online?m.goal:'—';
  $('#actual').textContent=board.online?m.pos:'—';
  $('#wheel').setAttribute('transform',`rotate(${-angle} 93 53)`);
  $('#degrees').textContent=board.online?angle.toFixed(1)+'°':'—';
  $('#travel').textContent=viewer&&board.online?mm.toFixed(2)+' mm':'—';
  $('#lineA').setAttribute('stroke-dashoffset',-angle*Math.PI/6);
  $('#lineB').setAttribute('stroke-dashoffset',angle*Math.PI/6);
  const previous=encoder.last;
  const delta=previous?.id===motor?m.pos-previous.pos:0;
  encoder.last=m;
  const moving=board.online&&m.torque&&!paused&&latest.state===3;
  if(!moving||delta||previous?.id!==motor) {
    $('#ropeA').textContent=moving&&delta?(delta>0?'A 收':'A 放'):'A';
    $('#ropeB').textContent=moving&&delta?(delta>0?'B 放':'B 收'):'B';
  }
  $('#drive-state').textContent=!board.online?'板卡离线':!m.torque?'力矩关闭':paused?'暂停':
    $('#ropeA').textContent.length>1?'线轮转动':'力矩保持';
  $('#drive-state').dataset.live=board.online&&m.torque;
  $('#jog').textContent=m.pos===3000?'单轴回位':'单轴试转';
}
$('#jog').onclick=()=>{
  const m=findMotor().motors.find(m=>m.id===motor);
  if(mode==='solid') setMode('xray');
  request(`jog-${motor}-${m.pos===3000?2048:3000}`);
};

for (const svg of $$('svg:not([viewBox])')) svg.setAttribute('viewBox','0 0 24 24');
import('./scene.js').then(async ({createViewer})=>{
  viewer=await createViewer($('#hand'),id=>track(id,false));
  if(latest) viewer.update(latest.boards);
  display();
  encoder();
  viewer.highlight(selected);
  if(host.active)host.switchView(true);
}).catch(error=>{
  console.error(error);
  if(host.active)$('#pc-stage').append($('#fallback'));
  $('#fallback').hidden=false;
  $('#fallback').textContent='三维视图加载失败，请使用支持 WebGL 2 的浏览器。';
});

const rows=names.map((name,i)=>{
  const row=document.createElement('button');
  row.className='row';
  row.innerHTML=`<span><i></i>B${i}</span><span>${name}</span><output></output><output></output><output></output>`;
  row.onclick=e=>{
    if(!latest) return;
    const index=[...row.querySelectorAll('output')].indexOf(e.target);
    if(index===-1&&selected===i) {
      selected=null;
      viewer?.highlight(null);
      renderDetail();
    } else track(latest.boards[i].motors[index===-1?1:index].id);
  };
  $('#boards').append(row);
  return row;
});

function renderDetail() {
  rows.forEach((row,i)=>row.setAttribute('aria-pressed',selected===i));
  rows.forEach((row,i)=>row.querySelectorAll('output').forEach((o,k)=>
    o.classList.toggle('tracked',latest?.boards[i].motors[k].id===motor)));
  const board=latest?.boards[selected];
  $('#detail').textContent=board?
    `${names[selected]} · 舵机 ID　${board.motors.map(m=>m.id).join('　/　')}${board.online?'':'　离线'}`:
    '点位置数值跟踪对应电机，点通道高亮手指';
}

function controls() {
  const busy=!!latest?.state;
  host.lock(!online||pending||busy||sequence>=0);
  for(const btn of $$('[data-action], #fault, #jog')) btn.disabled=!online||busy||pending||sequence>=0;
  $('#off').disabled=!online||pending;
  $('#auto').disabled=!online||pending||(busy&&sequence<0);
  $('#pause').disabled=!busy;
  $('#pause').textContent=paused?'继续':'暂停';
  $('#step').disabled=!busy||pending;
  $('#duration').disabled=busy||sequence>=0;
  const auto=sequence>=0;
  $('#auto').classList.toggle('playing',auto);
  $('#auto span').textContent=auto?'停止演示':'自动演示';
  $('#auto path').setAttribute('d',auto?'M5 5h14v14H5Z':'M6 4 20 12 6 20Z');
}
function show(message='') {
  $('#notice').hidden=!message;
  $('#notice').textContent=message;
}
function render(state) {
  latest=state;
  online=true;
  if(!$('#connection').classList.contains('online')) {
    $('#connection').className='online';
    $('#connection').innerHTML='<i></i>模拟器在线';
  }
  const {boards,error}=state;
  const motors=boards.flatMap(b=>b.online?b.motors:[]);
  const torque=motors.filter(m=>m.torque).length;
  const pose=state.state?state.target:(state.pose||(
    motors.every(m=>m.pos===2048)?'open':null));
  $('#pose').textContent=pose==='jog'?'单轴':labels[pose]||'已停止';
  $('#motion').textContent=error?'动作失败':paused&&state.state?'已暂停':['待机','等待总线','读取中','运动中'][state.state];
  $('#torque').textContent=torque===0?'力矩关闭':torque===motors.length?'力矩开启':'部分开启';
  $('#torque').classList.toggle('on',!!torque);
  $('#count').textContent=motors.length+' / 15 在线';
  for (const btn of $$('.poses button')) btn.setAttribute('aria-pressed',btn.dataset.action===pose);
  boards.forEach(({online,motors},i)=>{
    rows[i].classList.toggle('dead',!online);
    rows[i].querySelectorAll('output').forEach((elm,j)=>{
      const m=motors[j];
      elm.value=online?m.pos:'—';
      elm.title=`ID ${m.id} · ${m.joint}`;
      elm.style.setProperty('--value',online?((m.pos-2048)/952*100)+'%':'0%');
    });
  });
  const dead=!boards[3].online;
  $('#fault').textContent=dead?'恢复 B3 供电':'模拟 B3 断电';
  $('#fault').classList.toggle('dead',dead);
  if (error||state.rejected) {
    sequence=-1;
    if(error===0x13||error===0x23)
      show(dead?'B3 连续三次未应答，动作已中止。':'B3 已恢复供电，请重新发出动作指令。');
    else show('动作未执行，模拟器错误码 '+(state.rejected||error));
  } else show();
  viewer?.update(boards);
  encoder();
  renderDetail();
  controls();
}


// One request in flight. Small virtual ticks keep interpolation independent
// of frame rate. Pause/stop take priority over scheduling the next tick.
let inFlight=false;
function schedule() {
  clearTimeout(timer);
  if(!online||inFlight) return;
  if(latest.state&&!paused) {
    timer=setTimeout(()=>{
      const now=performance.now();
      fraction+=Math.min(100,now-previous)*Number($('#speed').value);
      previous=now;
      const ms=Math.floor(fraction);
      fraction-=ms;
      if(ms) request('tick',ms);
      else schedule();
    },16);
  } else if(!latest.state&&sequence>=0) {
    timer=setTimeout(()=>{
      sequence=(sequence+1)%steps.length;
      request(steps[sequence]);
    },900);
  }
}
async function request(action,value=0) {
  clearTimeout(timer);
  if(inFlight) { queued=[action,value]; return; }
  inFlight=true;
  const move=action in labels||action==='btn0'||action==='btn1'||action.startsWith('jog-');
  if(action in labels||action.startsWith('jog-')) value=Number($('#duration').value);
  if(move) {
    fraction=0;
    paused=teaching()&&$('#breakpoint').checked&&sequence<0;
  }
  if(action==='step') paused=true;
  pending=action!=='tick';
  controls();
  try {
    const data=await dispatch(action,value);
    if(action!=='tick') previous=performance.now();
    if(!data.state) paused=false;
    pending=false;
    if(!host.active)record(data,move||action==='off'&&!latest?.state,action==='step'||(move&&paused));
    render(data);
    host.receive(data,action);
  } catch(error) {
    console.error(error);
    sequence=-1;
    online=pending=false;
    $('#connection').className='';
    $('#connection').innerHTML='<i></i>连接中断';
    show('模拟器加载失败，请检查网络或本地启动窗口后刷新。');
    $('#pc-log').textContent='模拟器连接失败，请刷新重试。';
    controls();
  } finally {
    inFlight=false;
  }
  if(queued) {
    const next=queued;
    queued=null;
    return request(...next);
  }
  schedule();
}
function pause(flag) {
  paused=flag;
  if(!flag) $('#follow').click();
  previous=performance.now();
  if(latest) render(latest);
  schedule();
}
function tab(showLesson) {
  $('#lesson').hidden=!showLesson;
  $('#readings').hidden=showLesson;
  $('#positions').setAttribute('aria-pressed',!showLesson);
  $('#teach').setAttribute('aria-pressed',showLesson);
  if(!showLesson&&paused) pause(false);
}
$('#positions').onclick=()=>tab(false);
$('#teach').onclick=()=>tab(true);
$('#pause').onclick=()=>pause(!paused);
$('#step').onclick=()=>request('step');
for(const btn of $$('[data-action]')) btn.onclick=()=>request(btn.dataset.action);
for(const btn of $$('[data-view]')) btn.onclick=()=>viewer?.view(btn.dataset.view);
$('#auto').onclick=()=>{
  if(sequence>=0) {
    sequence=-1;
    request('stop');
  } else {
    sequence=0;
    request(steps[0]);
  }
};
$('#off').onclick=()=>{sequence=-1;request('off');};
$('#fault').onclick=()=>request(latest.boards[3].online?'disconnect':'connect');
$('#more').onclick=()=>{
  const tools=$('#tools');
  tools.hidden=!tools.hidden;
  $('#more').setAttribute('aria-expanded',!tools.hidden);
  if(!tools.hidden) tools.scrollIntoView({block:'nearest',behavior:'smooth'});
};
$('#help').onclick=()=>$('dialog').showModal();
$('#full').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen();
if(!document.fullscreenEnabled) $('#full').remove();
const host=createHost(request,()=>viewer);
function navigate() {
  const enabled=location.hash!=='#detail-view';
  if(enabled) {
    sequence=-1;
    if(paused)pause(false);
    else schedule();
  }
  host.switchView(enabled);
  controls();
}
window.addEventListener('hashchange',navigate);
navigate();
request('state');
