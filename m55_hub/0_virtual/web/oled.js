// One 480 × 320 framebuffer for the physical-size 3D display and its enlarged mirror.
const white='#f1f6fb', grey='#98aabd', cyan='#4ce0c5', orange='#ff7942';
const fingers=['食指','中指','无名指','小指','拇指'];
const poses=['open','grasp','pinch','neutral'];
const labels=['张开','握拳','捏取','中立'];

export function createOled(screen,execute,changed) {
  const ctx=screen.getContext('2d');
  const icons=[...document.querySelectorAll('.poses svg')].map(svg=>
    [...svg.querySelectorAll('path')].map(p=>new Path2D(p.getAttribute('d'))));
  const duration=document.querySelector('#duration'), speed=document.querySelector('#speed');
  let page=0,latest=null,locked=true,regions=[];
  const text=(str,x,y,size,color=white,bold=false,align='left')=>{
    ctx.font=(bold?'600 ':'')+size+'px "Segoe UI","Microsoft YaHei",sans-serif';
    ctx.textAlign=align;ctx.textBaseline='middle';ctx.fillStyle=color;
    ctx.fillText(str,x,y);
  };
  const rect=(x,y,w,h,color,r=9)=>{
    ctx.fillStyle=color;
    ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fill();
  };
  const hit=(x,y,w,h,fn)=>regions.push({x,y,w,h,fn});
  function draw() {
    regions=[];
    rect(0,0,480,320,'#071018',0);
    text('ORCA',18,25,21,white,true);
    text('M55M1',92,26,15,grey);
    if(!latest){text('正在加载 SimHub…',240,148,21,cyan,true,'center');return;}
    const state=latest, motors=state.boards.filter(b=>b.online).flatMap(b=>b.motors);
    const count=motors.length, torque=motors.some(m=>m.torque);
    rect(257,21,9,9,count===15?cyan:orange,5);
    text(count+' / 15',276,26,17,count===15?cyan:orange,true);
    rect(357,9,106,33,torque?'#15443f':'#1b2936');
    text('力矩 '+(torque?'ON':'OFF'),410,26,16,torque?cyan:grey,true,'center');
    if(page===0) {
      const current=state.state?state.target:state.pose||
        (motors.every(m=>m.pos===2048)?'open':null);
      const name=labels[poses.indexOf(current)]||(current==='jog'?'单轴':'停止');
      rect(16,55,160,194,'#122332',12);
      text(state.error?'动作异常':state.state?'执行中':'当前姿势',32,81,17,state.error?orange:grey);
      text(name,32,119,34,white,true);
      const steps=state.state===2?0:state.step;
      text(state.state?steps+' / '+state.steps:'时长 '+Number(duration.value)/1000+' s',32,158,17,cyan);
      state.boards.forEach((board,i)=>{
        const amount=(board.motors[1].pos-2048)/952;
        rect(32+i*27,181,18,48,'#2b4052',4);
        const h=board.online?5+43*amount:4;
        rect(32+i*27,229-h,18,h,board.online?cyan:orange,4);
      });
      poses.forEach((pose,i)=>{
        const x=188+(i%2)*142,y=55+Math.floor(i/2)*102,active=current===pose;
        rect(x,y,132,92,active?'#104b47':'#182735',12);
        const color=active?cyan:white;
        ctx.save();
        ctx.translate(x+14,y+26);ctx.scale(1.26,1.26);
        ctx.lineCap='round';ctx.lineJoin='round';ctx.lineWidth=1.7;ctx.strokeStyle=color;
        for(const path of icons[i])ctx.stroke(path);
        ctx.restore();
        text(labels[i],x+65,y+47,22,color,true);
        if(!locked) hit(x,y,132,92,()=>execute('play',pose));
      });
    } else if(page===1) {
      ['通道','手指','侧摆','近端','远端'].forEach((s,i)=>text(s,[43,115,226,322,417][i],70,16,grey,false,'center'));
      state.boards.forEach((b,i)=>{
        const y=87+i*34;
        rect(16,y,448,31,i%2?'#101e2b':'#172937',5);
        text('B'+i,43,y+16,17,b.online?cyan:orange,true,'center');
        text(fingers[i],115,y+16,17,white,false,'center');
        b.motors.forEach((m,j)=>text(b.online?m.pos:'—',226+j*96,y+16,18,white,true,'center'));
        if(!locked)hit(16,y,448,31,()=>execute('sync',i));
      });
    } else {
      for(const [i,select,title,options] of [
        [0,duration,'动作时长',['500','1000','2000','4000']],
        [1,speed,'教学速度',['0.1','0.5','1','2']]
      ]) {
        const y=56+74*i;
        text(title,18,y+28,18,grey);
        options.forEach((v,j)=>{
          const x=104+91*j;
          rect(x,y,85,56,select.value===v?'#104b47':'#182735');
          text(i?v+'×':Number(v)/1000+'s',x+42,y+29,19,select.value===v?cyan:white,true,'center');
          hit(x,y,85,56,()=>{
            if(select.disabled)return;
            select.value=v;
            select.dispatchEvent(new Event('change'));
            draw();
          });
        });
      }
      rect(16,204,213,45,'#1b2b38');
      text('状态查询',122,227,18,white,true,'center');
      rect(241,204,223,45,'#502e23');
      text('停止动作',352,227,18,orange,true,'center');
      if(!locked)hit(16,204,213,45,()=>execute('status'));
      hit(241,204,223,45,()=>execute('stop'));
    }
    rect(0,263,480,57,'#101e2b',0);
    ['动作','监视','设置'].forEach((name,i)=>{
      text(name,56+i*110,292,19,page===i?cyan:grey,true,'center');
      if(page===i) rect(29+i*110,264,54,3,cyan,1);
      hit(i*110,263,110,57,()=>{page=i;draw();});
    });
    rect(337,271,127,41,'#512821');
    text('释放力矩',400,292,18,'#ff986a',true,'center');
    hit(337,263,143,57,()=>execute('off'));
    changed();
  }
  function tap(u,v) {
    const x=480*u,y=320*v;
    regions.find(r=>x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h)?.fn();
  }
  screen.onclick=e=>{
    const bounds=screen.getBoundingClientRect();
    tap((e.clientX-bounds.left-screen.clientLeft)/screen.clientWidth,
        (e.clientY-bounds.top-screen.clientTop)/screen.clientHeight);
  };
  draw();
  return {tap,draw,update(state,busy){latest=state;locked=busy;draw();}};
}
