import {createOled} from './oled.js';
import {decode} from './lesson.js';

const $=s=>document.querySelector(s);
const $$=s=>[...document.querySelectorAll(s)];
const tips={
  status:'向 F0 查询主控。掩码 0x1F 表示启用 B0–B4，板卡是否应答还需扫描。',
  scan:'在五条总线上逐个 Ping ID 0–17。试着断开 B3，再比较扫描结果。',
  ping:'向指定 ID 发 Ping，返回型号编号和固件版本。换一个不在该板的 ID 可观察超时。',
  read:'读一个寄存器。比较第 1、2 帧，M55 转发前会去掉通道号，返回时再补回。',
  sync:'一条 Sync Read 请求本板三个位置。注意每个舵机分别返回自己的状态包。',
  stress:'先扫描再同步读取一轮。统计对象只包含扫描发现的舵机，用时为模拟器运行时间。',
  download:'把仓库的演示表下载到模拟主控。A0 配置电机，四条 A1 分别写入姿势。',
  play:'PC 发 A2 后，主控自行读板并每 20 ms 插值。PC 轮询状态，直到动作结束。',
  button:'用 A5 模拟板上按键，重复按同一键会张开。动作时长固定为 1 秒。'
};
const wires=[1,7,3,4,5];

export function createHost(send,viewer) {
  let active=false,state,busy=true,op='read',first=true,tracking=false;
  let frames=[],index=0,timer=null,lastCommand='SimHub / waiting';
  const screen=createOled($('#oled'),execute,()=>{if(active&&state)viewer()?.rigState(state,lastCommand);});
  const channel=$('#pc-board'),motor=$('#pc-mid'),reg=$('#pc-reg'),duration=$('#pc-duration');
  wires.forEach((uart,i)=>channel.add(new Option('B'+i+' · U'+uart,i)));
  for(let i=0;i<=17;i++)motor.add(new Option('ID '+i,i));
  motor.value=8;
  channel.onchange=()=>{if(state)motor.value=state.boards[Number(channel.value)].motors[1].id;};
  duration.innerHTML=$('#duration').innerHTML;
  duration.onchange=()=>{$('#duration').value=duration.value;screen.draw();};
  $('#duration').onchange=()=>{duration.value=$('#duration').value;screen.draw();};
  function choose(cmd) {
    op=cmd;
    for(const b of $$('[data-cmd]'))b.setAttribute('aria-pressed',b.dataset.cmd===cmd);
    channel.hidden=!['read','sync','ping'].includes(op);
    motor.hidden=!['read','ping'].includes(op);
    reg.hidden=op!=='read';
    duration.hidden=$('#pc-pose').hidden=op!=='play';
    $('#pc-button').hidden=op!=='button';
    $('#pc-tip').textContent=tips[op];
  }
  for(const b of $$('[data-cmd]')) b.onclick=()=>choose(b.dataset.cmd);
  choose('read');
  function execute(cmd,arg) {
    if(!state||busy&&!['off','stop'].includes(cmd))return;
    if(cmd==='play'&&arg!==undefined)$('#pc-pose').value=arg;
    if(cmd==='sync'&&arg!==undefined&&Number(channel.value)!==arg){
      channel.value=arg;
      channel.onchange();
    }
    if(cmd in tips)choose(cmd);
    const suffix={
      read:[channel.value,motor.value,reg.value],sync:[channel.value],ping:[channel.value,motor.value],
      play:[$('#pc-pose').value],button:[$('#pc-button').value]
    };
    const action=['pc',cmd,...(suffix[cmd]||[])].join('-');
    send(action,cmd==='play'?Number($('#duration').value):0);
  }
  $('#pc-run').onclick=()=>execute(op);
  $('#pc-stop').onclick=()=>execute('stop');
  $('#pc-fault').onclick=()=>send(state.boards[3].online?'disconnect':'connect');
  $('#see-through').onchange=()=>viewer()?.paint();
  function camera(key) {
    for(const b of $$('[data-camera]'))b.setAttribute('aria-pressed',key===b.dataset.camera);
    viewer()?.rigCamera(key);
  }
  for(const b of $$('[data-camera]'))b.onclick=()=>camera(b.dataset.camera);

  function lock(flag) {
    busy=flag;
    $('#pc-run').disabled=$('#pc-fault').disabled=duration.disabled=busy;
    $('#pc-stop').disabled=!state?.state;
  }
  function stopReplay() {
    clearTimeout(timer);
    timer=null;
    $('#pc-replay').textContent='回放';
  }
  function inspect(i,pulse=true) {
    if(!frames[i])return;
    index=i;
    const raw=frames[i],frame=decode(raw);
    $('#pc-index').textContent=(i+1)+' / '+frames.length;
    $('#pc-seek').max=frames.length-1;
    $('#pc-seek').value=i;
    $('#pc-route').textContent=raw.t+' ms  ·  '+frame.route+'  ·  '+(frame.pc?'115200':'1M')+' bps  ·  CRC '+(frame.valid?'✓':'×');
    $('#pc-explain').textContent=frame.info;
    $('#pc-hex').replaceChildren(...frame.data.map((v,k)=>{
      const b=document.createElement('button');
      b.textContent=v.toString(16).padStart(2,'0').toUpperCase();
      b.title=frame.fields[k];
      const color=raw.dir==='tx'?'active':'active reply';
      if(k===(frame.pc?8:7))b.className=color;
      b.onclick=()=>{
        stopReplay();
        for(const el of $$('#pc-hex button'))el.className='';
        b.className=color;
        const bits=v.toString(2).padStart(8,'0').split('').reverse().join(' ');
        $('#pc-explain').textContent='['+k+'] '+b.title+' · 8N1  0 | '+bits+' | 1';
      };
      return b;
    }));
    if(pulse)viewer()?.pulse(raw,Math.min(780,950/Number($('#pc-rate').value)));
  }
  function replay(start) {
    stopReplay();
    if(!frames.length)return;
    $('#pc-replay').textContent='暂停';
    function next(i) {
      inspect(i);
      if(i>=frames.length-1)stopReplay();
      else timer=setTimeout(()=>next(i+1),1000/Number($('#pc-rate').value));
    }
    next(start);
  }
  $('#pc-replay').onclick=()=>timer?stopReplay():replay(index>=frames.length-1?0:index);
  $('#pc-seek').oninput=e=>{stopReplay();inspect(Number(e.target.value));};
  $('#pc-back').onclick=()=>{stopReplay();inspect(index-1);};
  $('#pc-forward').onclick=()=>{stopReplay();inspect(index+1);};
  function result(ok,text) {
    $('#result').classList.toggle('failed',!ok);
    $('#result').textContent=text;
  }
  function receive(data,action) {
    state=data;
    if(action.startsWith('pc-'))tracking=true;
    if(!active&&!tracking)return;
    $('#pc-stop').disabled=!data.state;
    const dead=!data.boards[3].online;
    $('#pc-fault').textContent=dead?'恢复 B3 供电':'模拟 B3 断电';
    $('#pc-fault').classList.toggle('dead',dead);
    if(action.startsWith('pc-')) {
      first=false;
      stopReplay();
      frames=[];
      lastCommand=data.host.code;
      $('#command-line').textContent='> '+lastCommand;
      $('#pc-log').textContent=data.host.log;
      result(data.host.ok,!data.host.ok?'FAIL':data.state?'RUNNING':'OK');
      $('#terminal').scrollTop=0;
    } else if(data.host) {
      $('#pc-log').textContent+='\n'+data.host.log;
      result(data.host.ok,data.host.ok?'OK':'FAIL');
    } else if(tracking&&['stop','off'].includes(action)) {
      $('#pc-log').textContent+='\n手部结构面板已中止动作';
      result(true,'STOP');
    }
    if(tracking&&data.events.length) {
      const firstPacket=frames.length;
      for(const e of data.events){
        const bytes=e.hex.split(' ');
        if(e.dir==='rx'&&e.ch!==240) {
          for(let k=frames.length-1;k>=0;k--){
            const req=frames[k];
            if(req.ch===e.ch&&req.dir==='tx'&&req.pc===e.pc){
              e.requestOp=req.requestOp;e.addr=req.addr;break;
            }
          }
        } else {
          e.requestOp=parseInt(bytes[7],16);
          e.addr=parseInt(bytes[8],16);
        }
        frames.push(e);
      }
      if(active&&!firstPacket&&frames.length<=12&&!data.state)replay(0);
      else {
        stopReplay();
        // Show one representative wire transfer per route on live updates.
        if(active)for(const event of data.events)viewer()?.pulse(event);
        inspect(frames.length-1,false);
      }
    }
    if(!data.state)tracking=false;
    screen.update(state,busy);
    initial();
  }
  function initial(){
    if(active&&state&&viewer()&&first&&!busy) {
      first=false;
      queueMicrotask(()=>execute('read'));
    }
  }
  function switchView(enabled) {
    active=enabled;
    stopReplay();
    document.body.classList.toggle('system',active);
    $('#pc-layout').hidden=!active;
    $(active?'#pc-stage':'#stage').prepend($('#hand'));
    $(active?'#pc-stage':'#stage').append($('#fallback'));
    viewer()?.system(active,screen.tap);
    if(active) {
      camera('wide');
      duration.value=$('#duration').value;
      if(state)receive({...state,events:[],host:null},'state');
    }
  }
  return {receive,lock,switchView,screen,get active(){return active;}};
}
