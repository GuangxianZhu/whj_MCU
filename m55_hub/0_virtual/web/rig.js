import * as T from 'three';
import {RoundedBoxGeometry} from './vendor/RoundedBoxGeometry.js';

const V=T.Vector3;
const metal=(color,metalness=.28,roughness=.4)=>new T.MeshStandardMaterial({color,metalness,roughness});
const flat=color=>new T.MeshBasicMaterial({color,toneMapped:false});
const alu=metal(0x9ba7b6,.65,.31), edge=metal(0x536071,.6);
const dark=metal(0x181f2a),black=metal(0x0b1017),gold=metal(0xdca450,.68);
const green=metal(0x107465),blue=metal(0x165487);
const on=flat(0x31f3af),red=flat(0xff5423),ink=flat(0x9baac0);
const cache=new Map();
function node(parent,x,y,z) {
  const g=new T.Group();g.position.set(x,y,z);parent.add(g);return g;
}
function box(parent,material,x,y,z,w,h,d,r=0) {
  const key=[w,h,d,r].join();
  if(!cache.has(key)) cache.set(key,r?new RoundedBoxGeometry(w,h,d,2,r):new T.BoxGeometry(w,h,d));
  const m=new T.Mesh(cache.get(key),material);
  m.position.set(x,y,z);m.castShadow=m.receiveShadow=w>6&&d>4;
  parent.add(m);return m;
}
function face(parent,surface,x,y,z,w,h,tilt=0) {
  const map=new T.CanvasTexture(surface);
  map.colorSpace=T.SRGBColorSpace;
  map.anisotropy=4;
  const m=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({map,toneMapped:false,transparent:true}));
  parent.add(m);m.position.set(x,y,z);m.rotation.x=tilt;
  return m;
}
function label(parent,name,x,y,z,w,h,color='#ffffff') {
  const surface=document.createElement('canvas');
  surface.width=512;surface.height=128;
  const c=surface.getContext('2d');
  c.textAlign='center';c.textBaseline='middle';
  c.fillStyle=color;c.font='bold 100px Arial';
  c.fillText(name,256,66,500);
  return face(parent,surface,x,y,z,w,h,-Math.PI/2);
}

function computer(root) {
  const base=node(root,-232,0,-14);
  box(base,edge,0,6,0,261,9,168,4);
  box(base,alu,0,11,0,262,5,169,2.4);
  box(base,dark,0,14,-15,235,2,90,1);
  for(let i=0;i<6;i++) for(let j=0;j<15;j++) {
    if(i===5&&j>3&&j<10)continue;
    const space=i===5&&j===3;
    box(base,dark,(j-7+(space?3:0))*15.4,16,-51+i*14.5,space?106:14,3.6,12.7,1.3);
    if(!space&&i<5)box(base,ink,(j-7)*15.4-2,17.85,-53+i*14.5,3,.2,1);
  }
  box(base,edge,0,13.5,56,82,.8,42);
  box(base,alu,0,14,56,80,.8,40);
  const lid=node(base,0,92,-93);
  lid.rotation.x=-.17;
  box(lid,edge,0,0,0,262,164,7,3);
  box(lid,black,0,0,3,259,161,2,.9);
  box(lid,alu,0,77,4,3,2,1);
  const surface=document.createElement('canvas');
  surface.width=1024;surface.height=600;
  const monitor=face(lid,surface,0,0,4.25,247,145);
  const c=surface.getContext('2d');
  function draw(state,command) {
    c.fillStyle='#111d2a';c.fillRect(0,0,1024,600);
    c.fillStyle='#213447';c.fillRect(0,0,1024,83);
    c.font='bold 38px Arial';c.fillStyle='#ff824f';c.fillText('ORCA',38,56);
    c.fillStyle='#dce7f8';c.fillText(' /   M55M1    HOST',165,56);
    c.font='30px Consolas,monospace';c.fillStyle='#8ab1c3';c.fillText('USB   115200',765,54);
    c.fillStyle='#56debe';c.fillText('> '+command.slice(0,50),40,143);
    for(const [i,b] of state.boards.entries()) {
      const y=202+77*i;
      c.font='bold 32px Consolas,monospace';
      c.fillStyle=b.online?'#dfeaf7':'#ff6b51';
      c.fillText('B'+i,42,y+21);
      b.motors.forEach((m,j)=>{
        const x=141+289*j;
        c.fillText(b.online?`#${String(m.id).padStart(2,'0')}  ${m.pos}`:'OFFLINE',x,y+17);
        c.fillStyle='#304258';c.fillRect(x,y+32,245,8);
        c.fillStyle='#ff7e40';c.fillRect(x,y+32,b.online?Math.max(5,(m.pos-2048)/952*245):0,8);
        c.fillStyle=b.online?'#dfeaf7':'#ff6b51';
      });
    }
    monitor.material.map.needsUpdate=true;
  }
  return draw;
}

function display(root,screen) {
  // The active area has an 88.9 mm diagonal. Housing and port are illustrative.
  const width=88.9*3/Math.sqrt(13),height=width*2/3;
  const panel=node(root,-157,45,149);
  panel.rotation.x=-.54;
  box(root,edge,-157,3,149,77,6,41,3);
  box(root,dark,-157,20,141,25,37,13,3);
  box(panel,dark,0,0,0,87,62,11,4);
  box(panel,black,0,0,5.5,84,59,2,.9);
  for(const x of [-39,39])for(const y of [-26,26])box(panel,alu,x,y,6.5,2,2,1);
  const target=face(panel,screen,0,0,6.6,width,height);
  target.material.transparent=false;
  return target;
}

function board(parent,x,z,index) {
  const hub=index<0,w=hub?96:68,d=hub?150:43;
  const plate=node(parent,x,8,z);
  box(plate,hub?green:blue,0,0,0,w,3,d,1.4);
  for(const a of [-1,1])for(const b of [-1,1]) {
    box(plate,alu,a*(w/2-5),-3,b*(d/2-5),5.5,11,5.5,2);
    box(plate,dark,a*(w/2-5),2.6,b*(d/2-5),2,1,2);
  }
  const side=hub?32:15;
  const chip=node(plate,0,3,hub?-12:-1);
  chip.rotation.y=hub ? .785 : 0;
  box(chip,black,0,2,0,side,5,side,1);
  label(chip,hub?'M55M1':'M7C',0,4.6,0,side*.89,side*.28);
  for(const s of [-1,1]) {
    for(let k=-4;k<=4;k++) {
      box(chip,alu,s*(side/2+.7),1,k*side/10,2,1,.6);
      box(chip,alu,k*side/10,1,s*(side/2+.7),.6,1,2);
    }
    const n=hub?18:7;
    box(plate,dark,s*(w/2-14),4,0,5,6,n*4);
    for(let i=0;i<n;i++)box(plate,gold,s*(w/2-14),8,(i-(n-1)/2)*4,1.6,3,1.6);
  }
  const led=box(plate,on,hub?23:14,4,hub?38:-13,4,3,4);
  box(plate,alu,-w/2,6,0,13,9,14,1);
  if(hub) {
    for(let n=0;n<5;n++)box(plate,dark,w/2,5,(n-2)*26,10,10,15);
    for(const a of [-1,1]){
      box(plate,alu,a*13,5,36,12,6,12);
      box(plate,dark,a*13,10,36,8,5,8,2);
    }
    box(plate,dark,0,4,-51,35,6,12);
    label(plate,'M55M1',0,2,59,64,18);
  } else {
    box(plate,dark,w/2,5,0,9,9,12);
    label(plate,'B'+index,0,2,13,23,10);
  }
  return led;
}

export function makeRig(screen) {
  const root=new T.Group(),drawScreen=computer(root),oled=display(root,screen);
  const mount=node(root,268,154,-44);
  mount.scale.setScalar(1/.60);
  mount.rotation.y=.24;
  const ground=new T.Mesh(new T.PlaneGeometry(1400,1050),
    new T.ShadowMaterial({opacity:.095,transparent:true,depthWrite:false}));
  ground.rotation.x=-Math.PI/2;ground.receiveShadow=true;root.add(ground);
  const links=[],leds=[],paths={};
  function cable(points,color,radius=2.6) {
    const path=new T.CatmullRomCurve3(points.map(p=>new V(...p)));
    const material=metal(color,.12);
    const mesh=new T.Mesh(new T.TubeGeometry(path,48,radius,8),material);
    mesh.castShadow=true;root.add(mesh);links.push(mesh);
    return {path,material};
  }
  board(root,-28,0,-1);
  box(root,edge,-102,8,-34,13,8,13,1);
  box(root,dark,-349,7,74,12,7,15,2);
  box(root,dark,-204,44,149,12,8,10,2);
  // Strain relief on the forearm. Keep the five leads separate to the sockets.
  box(root,edge,235,53,-35,21,56,42,4);
  paths.pc=[cable([[-105,9,-34],[-90,9,-34],[-87,12,-12],[-75,14,0]],0xe8551a,3.6)];
  cable([[-349,7,70],[-341,5,150],[-251,4,163],[-200,44,149]],0x344152,2.5);
  for(let i=0;i<5;i++){
    const z=(i-2)*65;
    leds.push(board(root,103,z,i));
    const socketY=73-i*10;
    box(root,dark,224,socketY,-47+i*6,14,8,10,1);
    paths[i]=[
      cable([[20,13,(i-2)*26],[37,12,(i-2)*28],[54,12,z],[70,13,z]],0x344358),
      cable([[137,13,z],[161,11,z],[179,14,z*.76],[202,socketY-7,-47+i*9],[223,socketY,-47+i*6]],0x275068)
    ];
  }
  label(root,'PC   /   USB',-269,1,108,99,20,'#435165');
  label(root,'OLED  3.5"',-157,1,187,96,19,'#435165');
  label(root,'M55M1',-28,1,103,88,21,'#355266');
  label(root,'5 × M7C',103,1,174,89,20,'#355266');
  label(root,'ORCA   V2',268,1,49,107,22,'#355266');
  let pulses=[];
  const dotGeo=new T.SphereGeometry(5.4,12,8);
  const tx=flat(0xff520b),rx=flat(0x00afa7);
  function pulse(event,duration=420) {
    const key=event.pc?'pc':event.ch;
    const bank=paths[key];
    if(!bank)return;
    const outbound=event.dir==='tx';
    const route=!event.pc&&leds[key].material===red?[bank[0]]:bank;
    let p=pulses.find(v=>v.key===key&&v.outbound===outbound);
    if(!p) {
      const dot=new T.Mesh(dotGeo,outbound?tx:rx);
      root.add(dot);
      p={key,outbound,dot};
      pulses.push(p);
    } else if(performance.now()-p.start<Math.min(110,p.duration))return;
    Object.assign(p,{start:performance.now(),duration,route});
  }
  function animate(now) {
    if(!pulses.length)return false;
    for(const m of links)m.material.emissive.setHex(0);
    pulses=pulses.filter(p=>{
      const t=Math.min(1,Math.max(0,(now-p.start)/p.duration));
      if(t===1){root.remove(p.dot);return false;}
      const at=(p.outbound?t:1-t)*p.route.length;
      const i=Math.min(p.route.length-1,Math.floor(at));
      const {path,material}=p.route[i];
      material.emissive.setHex(p.outbound?0xd93700:0x00877e);
      path.getPointAt(at-i,p.dot.position);
      return true;
    });
    return true;
  }
  function update(state,command) {
    drawScreen(state,command);
    state.boards.forEach((b,i)=>leds[i].material=b.online?on:red);
    oled.material.map.needsUpdate=true;
  }
  return {root,mount,oled,pulse,animate,update};
}
