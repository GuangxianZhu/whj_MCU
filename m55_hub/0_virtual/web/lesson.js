const $=selector=>document.querySelector(selector);
const uart=[1,7,3,4,5];
const opNames={0x82:'Sync Read',0x83:'Sync Write',0x55:'Status',0xa2:'PLAY',0xa3:'STOP',0xa4:'力矩关',0xa5:'BUTTON'};
const regs={11:'控制模式',132:'当前位置',102:'目标电流',116:'目标位置',64:'力矩开关'};
Object.assign(opNames,{1:'Ping',2:'Read',0xa0:'SET_MOTORS',0xa1:'SET_POSE'});
const poses=['张开','握拳','捏取','中立','单轴'];
const list=$('#packets');
let frames=[], following=true;
const little=bytes=>bytes.reduceRight((n,b)=>n*256+b,0);

// The teaching table contains only small positive numbers, so no parameter
// here needs Protocol 2.0 byte stuffing. Keep the original CRC-covered bytes.
export function decode(event) {
  const self=event.ch===240,pc=event.pc||self,tx=event.dir==='tx';
  const data=event.hex.split(' ').map(x=>parseInt(x,16));
  const op=data[7], p=data.slice(8,-2), length=little(data.slice(5,7));
  const fields=[];
  function label(start,n,desc) {
    for(let i=start;i<start+n;i++) fields[i]=desc;
  }
  label(0,4,'固定帧头 FF FF FD 和保留位 00');
  label(4,1,self?'设备 ID · M55 自身':data[4]===254?'广播 ID · 本总线上所有舵机':'舵机 ID '+data[4]);
  label(5,2,'长度 '+length+' · 从指令到 CRC 共 '+length+' 字节');
  label(7,1,'指令 · '+opNames[op]);
  label(data.length-2,2,'CRC-16 · 多项式 0x8005，低字节先发');
  let info='', register='';
  if(op===1) {
    info=self?'F0 寻址 M55 自身，查询固件版本、通道掩码和统计计数。':`Ping ID ${data[4]}，请求型号和固件版本。`;
  } else if(op===2) {
    const addr=little(p.slice(0,2)),size=little(p.slice(2,4));
    register=regs[addr];
    label(8,2,'地址 '+addr+' · '+register);
    label(10,2,'读取 '+size+' 字节');
    info=`ID ${data[4]} · 读取 ${addr}（${register}），共 ${size} 字节。`;
  } else if(op===0x82||op===0x83) {
    const addr=little(p.slice(0,2)), size=little(p.slice(2,4));
    register=regs[addr];
    label(8,2,'寄存器地址 '+addr+' · '+register);
    label(10,2,'每个舵机的数据宽度 '+size+' 字节');
    const items=[];
    for(let i=4;i<p.length;) {
      const mid=p[i];
      label(8+i++,1,'舵机 ID '+mid);
      if(op===0x82) items.push(mid);
      else {
        const value=little(p.slice(i,i+size));
        label(8+i,size,'ID '+mid+' · '+register+' = '+value);
        items.push(mid+' → '+value);
        i+=size;
      }
    }
    info=op===0x82?`读 ${addr} · ${register}，向 ID ${items.join('、')} 各读 ${size} 字节。`:
      `写 ${addr} · ${register}（ID → 原值）　${items.join('，')}`;
  } else if(op===0x55) {
    label(8,1,'错误码 '+p[0]);
    if(self&&p.length>1) {
      const at=7+p[2]*10;
      label(9,1,'固件版本 '+p[1]);label(10,1,'总线数量 '+p[2]);
      label(11,2,'PC 杂字节计数');label(13,2,'PC CRC 错误计数');
      for(let i=0;i<p[2];i++) {
        ['发往板卡','返回 PC','杂字节','CRC 错误','丢失'].forEach((name,j)=>{
          const k=7+i*10+j*2;
          label(8+k,2,'B'+i+' '+name+' '+little(p.slice(k,k+2)));
        });
      }
      ['通道掩码','动作状态','动作错误','姿势掩码','电机数量','当前姿势'].forEach((name,i)=>
        label(8+at+i,1,name+' '+p[at+i]));
      label(8+at+6,2,'总线忙时丢弃的 PC 包数');
      info=`M55 固件 v${p[1]} · ${p[2]} 路 UART · 掩码 0x${p[at].toString(16).toUpperCase()} · 表内 ${p[at+4]} 个电机。`;
    } else if(self) info=p[0]?'M55 拒绝指令，错误码 '+p[0]:'M55 已接收。动作完成需另查状态。';
    else if(event.requestOp===1) {
      label(9,2,'型号编号');label(11,1,'固件版本');
      info=`ID ${data[4]} · 型号编号 ${little(p.slice(1,3))} · 固件版本 ${p[3]}。`;
    } else {
      const value=little(p.slice(1));
      register=regs[event.addr]||(p.length===2?'控制模式':'当前位置');
      info=`ID ${data[4]} 返回${register} ${value}，错误码 ${p[0]}。`;
      label(9,p.length-1,register+'原值 '+value);
    }
  } else if(op===0xa0) {
    info=`配置 ${p[0]} 个电机的通道、ID、电流、模式和行程限制。旧姿势表会被清空。`;
    label(8,1,'电机数量 '+p[0]);
    for(let i=0;i<p[0];i++){
      const k=9+i*13;
      label(k,1,'通道 B'+data[k]);label(k+1,1,'舵机 ID '+data[k+1]);
      label(k+2,2,'目标电流');label(k+4,1,'控制模式');label(k+5,4,'下限');label(k+9,4,'上限');
    }
  } else if(op===0xa1) {
    info=p[0]===4?'写入临时姿势 04，保留另外 14 个电机的位置。随后由 PLAY 执行。':
      `写入姿势 ${p[0]} · ${poses[p[0]]}，包含 ${p[1]} 个目标位置。`;
    label(8,1,'姿势编号 '+p[0]);
    label(9,1,'舵机数量 '+p[1]);
    event.ids.forEach((id,i)=>label(10+4*i,4,'ID '+id+' · 目标 '+little(p.slice(2+4*i,6+4*i))));
  } else if(op===0xa2) {
    const duration=little(p.slice(1));
    info=`播放「${poses[p[0]]}」· ${duration} ms ÷ 20 ms = ${duration/20} 个插值步。`;
    label(8,1,'姿势编号 '+p[0]+' · '+poses[p[0]]);
    label(9,2,'动作时长 '+duration+' ms，低字节在前');
  } else if(op===0xa5) {
    info=`按下 BTN${p[0]}，在${p[0]?'捏取':'握拳'}和张开之间切换。`;
    label(8,1,'按键编号 '+p[0]);
  } else info=op===0xa3?'停止插值，保留力矩。':'中止插值，向所有已配置的板写力矩关闭。';
  if(pc) {
    data.unshift(event.ch);
    fields.unshift(self?'通道 F0 · 送往 M55 自身，不计入包长与 CRC':'通道 B'+event.ch+' · 只在 PC 链路携带，不计入 CRC');
    if(!self) info+=(tx?' M55 去掉通道前缀再转发。':' M55 已补回通道前缀。');
  }
  const channel=pc?'PC':'B'+event.ch;
  const route=pc?(tx?'PC → M55':'M55 → PC'):
    (tx?'M55 → ':'M55 ← ')+channel+' · UART'+uart[event.ch];
  return {data,fields,info,route,pc,valid:event.valid,
    title:`${event.t} ms · ${channel} ${tx?'↑':'↓'} ${opNames[op]} ${register}`};
}

function inspectByte(frame,index) {
  const {data,fields,pc}=frame;
  [...$('#bytes').children].forEach((el,i)=>el.classList.toggle('chosen',i===index));
  $('#field').textContent='['+index+'] '+fields[index];
  const bits=[0,...Array.from({length:8},(_,n)=>(data[index]>>n)&1),1];
  $('#bits').innerHTML=bits.map((b,i)=>`<span class="bit${b}">${b}<small>${i===0?'起':i===9?'止':'D'+(i-1)}</small></span>`).join('');
  const baud=pc?115200:1000000;
  $('#wire').textContent=`8N1 · ${baud} bps · 本帧 ${data.length} 字节 ≈ ${+(data.length*1e7/baud).toFixed(1)} µs`;
}

function inspect(index, follow=false) {
  if(!frames[index]) return;
  following=follow;
  const frame=frames[index];
  list.selectedIndex=index;
  $('#prev').disabled=index===0;
  $('#next').disabled=index===frames.length-1;
  $('#follow').textContent=following?'实时跟随':'跟随最新帧';
  $('#route').textContent=frame.route+(frame.valid?' · CRC ✓':' · CRC 错误');
  $('#meaning').textContent=frame.info;
  $('#bytes').replaceChildren(...frame.data.map((byte,i)=>{
    const btn=document.createElement('button');
    btn.textContent=byte.toString(16).toUpperCase().padStart(2,'0');
    btn.title=frame.fields[i];
    btn.onclick=()=>{following=false;$('#follow').textContent='跟随最新帧';inspectByte(frame,i);};
    return btn;
  }));
  inspectByte(frame,frame.pc?8:7);
}

list.onchange=()=>inspect(list.selectedIndex);
$('#prev').onclick=()=>inspect(list.selectedIndex-1);
$('#next').onclick=()=>inspect(list.selectedIndex+1);
$('#follow').onclick=()=>inspect(frames.length-1,true);

export function record(state,reset,stepping) {
  if(reset) {
    frames=[];
    list.replaceChildren();
    following=true;
  }
  const first=frames.length;
  for(const event of state.events) {
    const frame=decode(event);
    frames.push(frame);
    list.add(new Option(frames.length+' · '+frame.title));
  }
  $('#inspector').hidden=!frames.length;
  $('#guide').hidden=!!frames.length;
  if(frames.length) {
    const step=state.state===2?0:state.step;
    $('#progress').textContent=`${state.elapsed} ms　插值 ${step} / ${state.steps}　已捕获 ${frames.length} 帧`;
    if(state.events.length) {
      if(stepping) inspect(first);
      else if(following) inspect(frames.length-1,true);
      else $('#next').disabled=false;
    }
  }
}
