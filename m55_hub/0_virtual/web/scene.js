import * as T from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { makeHand } from './hand.js';
import { makeRig } from './rig.js';

export async function createViewer(canvas,onMotor) {
  const renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  renderer.toneMapping=T.ACESFilmicToneMapping;
  renderer.toneMappingExposure=.95;
  renderer.shadowMap.enabled=true;
  renderer.localClippingEnabled=true;
  renderer.shadowMap.type=T.PCFSoftShadowMap;
  const scene=new T.Scene();
  const camera=new T.OrthographicCamera(-150,150,150,-150,.1,1600);
  const controls=new OrbitControls(camera,canvas);
  controls.enablePan=false;
  controls.minZoom=.65;
  controls.maxZoom=2.5;
  controls.target.set(-3,1,2);
  const studio=new RoomEnvironment();
  const generator=new T.PMREMGenerator(renderer);
  scene.environment=generator.fromScene(studio,.045).texture;
  scene.environmentIntensity=.78;
  generator.dispose();
  studio.dispose();
  scene.add(new T.HemisphereLight(0xfafcff,0xccd1db,.72));
  const key=new T.DirectionalLight(0xfff9f0,1.7);
  key.position.set(-140,220,170);
  key.castShadow=true;
  key.shadow.mapSize.set(1024,1024);
  Object.assign(key.shadow.camera,{left:-140,right:140,bottom:-140,top:140,near:10,far:600});
  key.shadow.normalBias=.28; key.shadow.bias=-.00018;
  scene.add(key);
  const rim=new T.DirectionalLight(0xeaf3ff,1.8);
  rim.position.set(110,75,-110);
  scene.add(rim);
  const hand=await makeHand();
  scene.add(hand.root);
  const rig=makeRig(document.querySelector('#oled'));
  rig.root.visible=false;
  scene.add(rig.root);
  let wide=false, rigView='wide', screenTap;
  // x,y,z focus (mm), azimuth, elevation, half-height, half-width.
  const views={
    wide:[-8,111,0,3,32,249,403],
    pc:[-225,86,-17,6,21,155,193],
    display:[-157,45,149,0,31,45,61],
    hub:[44,0,0,1,69,193,159],
    hand:[268,154,-44,25,10,210,121]
  };

  // Soft contact shadow and a fine turntable scale on the horizontal plane.
  const surface=document.createElement('canvas');
  surface.width=surface.height=1024;
  const ctx=surface.getContext('2d');
  ctx.translate(512,512);
  const gradient=ctx.createRadialGradient(0,0,0,0,0,470);
  for(const [t,a] of [[0,.42],[.27,.29],[.53,.095],[1,0]])
    gradient.addColorStop(t,`rgba(28,35,45,${a})`);
  ctx.fillStyle=gradient; ctx.fillRect(-512,-512,1024,1024);
  ctx.strokeStyle='rgba(60,75,91,.25)';
  for (const r of [360,428]) {
    ctx.lineWidth=1.8; ctx.beginPath(); ctx.arc(0,0,r,0,Math.PI*2); ctx.stroke();
  }
  for(let i=0;i<120;i++){
    ctx.lineWidth=i%10===0?4:1.8;
    ctx.beginPath(); ctx.moveTo(432,0); ctx.lineTo(i%10===0?457:443,0);ctx.stroke();
    ctx.rotate(Math.PI/60);
  }
  const floor=new T.Mesh(new T.PlaneGeometry(179,179),
    new T.MeshBasicMaterial({map:new T.CanvasTexture(surface),transparent:true,depthWrite:false}));
  floor.rotation.x=-Math.PI/2;
  floor.position.y=-93;
  scene.add(floor);

  let dirty=true, transition=null, reveal=null;
  let current=Array.from({length:5},()=>[0,0,0]);
  let selected=null, motor=12, mode='xray', amount=.13, solo=false;
  let readings=new Map();
  const paint=()=>{
    const systemMode=document.querySelector('#see-through input').checked?'xray':'solid';
    hand.update(current,readings,motor,wide?systemMode:mode,wide ? .16 : amount,solo);
    dirty=true;
  };
  paint();
  let aspect=1, shortView=false;
  function frame() {
    if(wide) {
      const preset=views[rigView];
      const half=Math.max(preset[5],preset[6]/aspect);
      camera.top=half;camera.bottom=-half;
      camera.left=-half*aspect;camera.right=half*aspect;
      camera.updateProjectionMatrix();
      return;
    }
    // Follow the silhouette as all four fingers curl. A pinch keeps the
    // middle finger extended, so it needs the full vertical frame.
    const closure=Math.min(...current.slice(0,4).map(f=>f[1]));
    const exploded=mode==='explode';
    const reserve=exploded&&window.innerWidth>950?Math.min(240,canvas.clientWidth*.32):0;
    const visible=1-reserve/canvas.clientWidth;
    const half=Math.max((shortView ? 141 : 129)-12*closure,(exploded?135:85)/(aspect*visible));
    const offset=half*aspect*(1-visible);
    const shift=-15*closure;
    camera.top=half+shift; camera.bottom=-half+shift;
    camera.left=-half*aspect-offset; camera.right=half*aspect-offset;
    camera.updateProjectionMatrix();
  }
  function resize() {
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w,h,false);
    aspect=w/h;
    shortView=h<580;
    frame();
    dirty=true;
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  function view(which, instant=false) {
    if(wide) return;
    const azimuth=mode==='solid'?34:(mode==='explode'?-17:19)+(motor<10?180:0);
    const [az,el]={home:[azimuth,9],front:[0,0],back:[180,0],side:[-90,0]}[which];
    const start=controls.getAzimuthalAngle();
    let delta=T.MathUtils.degToRad(az)-start;
    if(Math.abs(delta)>Math.PI) delta-=Math.sign(delta)*Math.PI*2;
    transition={start,delta,from:controls.getPolarAngle(),to:T.MathUtils.degToRad(90-el),
                at:performance.now(),zoom:camera.zoom,instant};
    dirty=true;
  }
  function rigCamera(which) {
    rigView=which;
    document.querySelector('#pc-stage').dataset.view=which;
    transition=reveal=null;
    const [x,y,z,az,el]=views[which];
    controls.target.set(x,y,z);
    camera.position.setFromSphericalCoords(910,T.MathUtils.degToRad(90-el),T.MathUtils.degToRad(az))
      .add(controls.target);
    camera.zoom=1;
    controls.update();
    frame();
    dirty=true;
  }
  function system(enabled,tap) {
    wide=enabled;
    screenTap=tap;
    rig.root.visible=enabled;
    (wide?rig.mount:scene).add(hand.root);
    key.position.set(...(wide?[-350,670,400]:[-140,220,170]));
    const s=wide?495:140;
    Object.assign(key.shadow.camera,{left:-s,right:s,bottom:-s,top:s,far:wide?1550:600});
    key.shadow.camera.updateProjectionMatrix();
    resize();
    if(wide) rigCamera('wide');
    else view('home',true);
    paint();
  }
  function rigState(state,command) {
    rig.update(state,command);
    dirty=true;
  }
  function highlight(ch) {
    if(ch===selected) return;
    selected=ch;
    hand.parts.forEach((part,i)=>part.traverse(obj=>{
      if(!obj.isMesh) return;
      const original=obj.userData.original ??= obj.material;
      if(i===ch) {
        const lit=obj.userData.lit ??= original.clone();
        lit.emissive.setHex(0xff5616);
        lit.emissiveIntensity=.42;
        obj.material=lit;
      } else obj.material=original;
    }));
    dirty=true;
  }
  function update(boards) {
    // No animation clock or easing on the encoders. Stopped motors must
    // remain at the exact step that was last written through SimHub.
    const motors=boards.flatMap(b=>b.motors.map(m=>({...m,online:b.online})));
    if(motors.every(m=>{
      const prev=readings.get(m.id);
      return prev?.pos===m.pos&&prev.torque===m.torque&&prev.online===m.online;
    })) return;
    readings=new Map(motors.map(m=>[m.id,m]));
    current=boards.map(board=>board.motors.map(m=>T.MathUtils.clamp((m.pos-2048)/952,0,1)));
    paint();
    frame();
  }
  function display(nextMode,nextAmount,id,onlyPair,orient=true) {
    const reset=mode!==nextMode||(motor<10)!==(id<10);
    const animate=mode!==nextMode&&['explode','cut'].includes(nextMode)&&
      !matchMedia('(prefers-reduced-motion: reduce)').matches;
    reveal=animate?{at:performance.now(),end:nextAmount}:null;
    mode=nextMode; amount=nextAmount; motor=id; solo=onlyPair;
    if(reveal) amount=0;
    paint();
    frame();
    if(reset&&orient) view('home');
  }
  const ray=new T.Raycaster();
  let down;
  canvas.addEventListener('pointerdown',e=>{down=[e.clientX,e.clientY];});
  canvas.addEventListener('pointerup',e=>{
    if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>4) return;
    const r=canvas.getBoundingClientRect();
    ray.setFromCamera(new T.Vector2(2*(e.clientX-r.left)/r.width-1,1-2*(e.clientY-r.top)/r.height),camera);
    if(wide){
      const hit=ray.intersectObject(rig.oled)[0];
      if(hit)screenTap(hit.uv.x,1-hit.uv.y);
      return;
    }
    if(mode==='solid')return;
    for(const hit of ray.intersectObject(hand.drives.group)) {
      const id=hit.object.parent.userData.drive??hit.object.parent.parent?.userData.drive;
      if(id&&id!==10) {onMotor(id);break;}
    }
  });
  view('home',true);
  controls.addEventListener('change',()=>{dirty=true;});
  controls.addEventListener('start',()=>{transition=null;});
  function draw(now) {
    requestAnimationFrame(draw);
    // Only the disassembly distance or cutting plane is time-animated.
    // The output shafts and tendon travel remain register driven.
    if(reveal) {
      const t=T.MathUtils.smootherstep(now-reveal.at,0,700);
      amount=t*reveal.end;
      paint();
      if(t===1) reveal=null;
    }
    if(transition) {
      const a=transition;
      const t=a.instant?1:T.MathUtils.smootherstep(now-a.at,0,420);
      camera.position.setFromSphericalCoords(450,T.MathUtils.lerp(a.from,a.to,t),a.start+a.delta*t)
        .add(controls.target);
      camera.zoom=T.MathUtils.lerp(a.zoom,1,t);
      camera.updateProjectionMatrix();
      controls.update();
      if(t===1) transition=null;
      dirty=true;
    }
    if(wide&&rig.animate(now))dirty=true;
    floor.visible=!wide&&mode!=='explode'&&camera.position.y>controls.target.y+1;
    if(dirty) renderer.render(scene,camera);
    dirty=false;
  }
  requestAnimationFrame(draw);
  return {view,update,highlight,display,radius:hand.radius,system,rigCamera,rigState,pulse:rig.pulse,paint};
}
