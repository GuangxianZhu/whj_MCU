import {dispatch} from './transport.js';
import {record} from './lesson.js';
const $=selector=>document.querySelector(selector);
const $$=selector=>[...document.querySelectorAll(selector)];
const names=['食指','中指','无名指','小指','拇指'];
const labels={open:'张开',grasp:'握拳',pinch:'捏取',neutral:'中立'};
const steps=['grasp','open','pinch','open'];
let viewer, latest, selected=null, online=false, pending=false, timer;
let sequence=-1, paused=false, previous=0, fraction=0;
let queued=null;
const teaching=()=>!$('#lesson').hidden;

for (const svg of $$('svg:not([viewBox])')) svg.setAttribute('viewBox','0 0 24 24');
import('./scene.js').then(async ({createViewer})=>{
  viewer=await createViewer($('#hand'));
  if(latest) viewer.update(latest.boards);
  viewer.highlight(selected);
}).catch(error=>{
  console.error(error);
  $('#fallback').hidden=false;
  $('#fallback').textContent='三维视图加载失败，请使用支持 WebGL 2 的浏览器。';
});

const rows=names.map((name,i)=>{
  const row=document.createElement('button');
  row.className='row';
  row.innerHTML=`<span><i></i>B${i}</span><span>${name}</span><output></output><output></output><output></output>`;
  row.onclick=()=>{
    selected=selected===i?null:i;
    viewer?.highlight(selected);
    renderDetail();
  };
  $('#boards').append(row);
  return row;
});

function renderDetail() {
  rows.forEach((row,i)=>row.setAttribute('aria-pressed',selected===i));
  const board=latest?.boards[selected];
  $('#detail').textContent=board?
    `${names[selected]} · 舵机 ID　${board.motors.map(m=>m.id).join('　/　')}${board.online?'':'　离线'}`:
    '选择通道可高亮手指并查看舵机 ID';
}

function controls() {
  const busy=!!latest?.state;
  for(const btn of $$('[data-action], #fault')) btn.disabled=!online||busy||pending||sequence>=0;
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
  $('#pose').textContent=labels[pose]||'已停止';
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
  const move=action in labels||action==='btn0'||action==='btn1';
  if(action in labels) value=Number($('#duration').value);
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
    record(data,move||action==='off'&&!latest?.state,action==='step'||(move&&paused));
    render(data);
  } catch(error) {
    console.error(error);
    sequence=-1;
    online=pending=false;
    $('#connection').className='';
    $('#connection').innerHTML='<i></i>连接中断';
    show('模拟器加载失败，请检查网络或本地启动窗口后刷新。');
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
request('state');
