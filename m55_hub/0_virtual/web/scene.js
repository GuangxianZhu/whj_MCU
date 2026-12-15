import * as T from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import { makeHand } from './hand.js';

export async function createViewer(canvas) {
  const renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  renderer.toneMapping=T.ACESFilmicToneMapping;
  renderer.toneMappingExposure=.95;
  renderer.shadowMap.enabled=true;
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

  let dirty=true, transition=null;
  const current=Array.from({length:5},()=>[0,0,0]);
  let target=current, selected=null;
  hand.update(current);
  let aspect=1, shortView=false;
  function frame() {
    // Follow the silhouette as all four fingers curl. A pinch keeps the
    // middle finger extended, so it needs the full vertical frame.
    const closure=Math.min(...current.slice(0,4).map(f=>f[1]));
    const half=Math.max((shortView ? 141 : 129)-12*closure,85/aspect);
    const shift=-15*closure;
    camera.top=half+shift; camera.bottom=-half+shift;
    camera.left=-half*aspect; camera.right=half*aspect;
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
    const [az,el]={home:[34,11],front:[0,0],back:[180,0],side:[-90,0]}[which];
    const start=controls.getAzimuthalAngle();
    let delta=T.MathUtils.degToRad(az)-start;
    if(Math.abs(delta)>Math.PI) delta-=Math.sign(delta)*Math.PI*2;
    transition={start,delta,from:controls.getPolarAngle(),to:T.MathUtils.degToRad(90-el),
                at:performance.now(),zoom:camera.zoom,instant};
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
    // The order on each board follows dxl_sim.SIX_BOARDS (ABD, MCP, PIP/DIP).
    target=boards.map(board=>board.motors.map(m=>T.MathUtils.clamp((m.pos-2048)/952,0,1)));
  }
  view('home',true);
  controls.addEventListener('change',()=>{dirty=true;});
  controls.addEventListener('start',()=>{transition=null;});
  function draw(now) {
    requestAnimationFrame(draw);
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
    let moving=false;
    current.forEach((finger,i)=>finger.forEach((v,j)=>{
      const diff=target[i][j]-v;
      if(!diff) return;
      finger[j]=Math.abs(diff)<.001?target[i][j]:v+.52*diff;
      moving=true;
    }));
    if(moving) {
      hand.update(current);
      frame();
    }
    floor.visible=camera.position.y>controls.target.y+1;
    if(dirty||moving) renderer.render(scene,camera);
    dirty=false;
  }
  requestAnimationFrame(draw);
  return {view,update,highlight};
}
