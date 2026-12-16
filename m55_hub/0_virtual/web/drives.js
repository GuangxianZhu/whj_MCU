import * as T from 'three';

export const radians=pos=>(pos-2048)*Math.PI*2/4096;
const V=T.Vector3;
const steel=new T.MeshStandardMaterial({color:0x9aa8b1,metalness:.8,roughness:.3});
const graphite=new T.MeshStandardMaterial({color:0x252d38,metalness:.3,roughness:.36});
const dark=new T.MeshStandardMaterial({color:0x10151c,metalness:.18,roughness:.44});
const rim=new T.MeshStandardMaterial({color:0x637180,metalness:.7,roughness:.35});
const orange=new T.MeshBasicMaterial({color:0xff5315,toneMapped:false});
const ivory=new T.MeshBasicMaterial({color:0xf7f9fd,toneMapped:false});
const cache=new Map();
function piece(parent,mat,x,y,z,w,h,d) {
  const key=[w,h,d].join();
  if(!cache.has(key)) {
    const geo=d?new T.BoxGeometry(w,h,d):new T.CylinderGeometry(w,w,h,32).rotateX(Math.PI/2);
    cache.set(key,geo);
  }
  const mesh=new T.Mesh(cache.get(key),mat);
  mesh.position.set(x,y,z);
  parent.add(mesh);
  return mesh;
}

function actuator(parent,id,motor) {
  const [x,y,z]=motor.center, [sx,,sz]=motor.spindle;
  const side=Math.sign(z);
  const group=new T.Group(), rotor=new T.Group();
  parent.add(group);
  group.position.set(x+20,y,z);
  piece(group,graphite,0,0,0,31.8,20,23);
  piece(group,dark,0,0,-side*11.5,30,18,.9);
  piece(group,rim,0,0,-side*12,17,10,1);
  for(const dx of [-5,-2.5,0,2.5,5]) piece(group,dark,dx,0,-side*12.6,1,7,.5);
  for(const dx of [-13,13]) for(const dy of [-7,7])
    piece(group,steel,dx,dy,-side*12,1,.6);
  piece(group,dark,0,0,side*10,32.2,20.5,2.4);
  piece(group,rim,0,0,side*11.5,30.8,19.3,.9);
  for(const dx of [-14,14]) for(const dy of [-8,8])
    piece(group,dark,dx,dy,side*12,1.2,.65);
  const axis=piece(group,steel,sx-x,0,side*13,3.1,4);
  group.add(rotor);
  rotor.position.set(sx-x,0,sz-z);
  if(side<0) rotor.rotation.y=Math.PI;
  piece(rotor,dark,0,0,1.4,9,6.6);
  for(const height of [-1.8,1.8,5.2]) piece(rotor,steel,0,0,height,10.2,.8);
  piece(rotor,graphite,0,0,5.8,8.9,1);
  const disc=piece(rotor,rim,0,0,6.42,6.7,.45);
  piece(rotor,dark,0,0,6.76,3.2,.6);
  piece(rotor,steel,0,0,7.15,1.85,.7);
  const pointer=piece(rotor,id===10?dark:ivory,0,6.2,7,1.9,6.1,1);
  for(const dx of [-5,5]) piece(rotor,dark,dx,-1,6.8,1.1,.6);
  group.userData.drive=id;
  return {group,rotor,disc,pointer,axis,x,z,sz,side,id};
}

// A striped tube with UVs in millimetres. A white tracer advances only
// when the encoder changes, with opposite signs on the two winding grooves.
function cable(parent,sign) {
  const canvas=document.createElement('canvas');
  canvas.width=64;canvas.height=4;
  const ctx=canvas.getContext('2d');
  ctx.fillStyle=sign<0?'#ff5108':'#00a4bf';ctx.fillRect(0,0,64,4);
  ctx.fillStyle='#fff';ctx.fillRect(0,0,12,4);
  const map=new T.CanvasTexture(canvas);
  map.colorSpace=T.SRGBColorSpace;
  map.wrapS=T.RepeatWrapping;
  const mat=new T.MeshBasicMaterial({map,toneMapped:false,transparent:true,depthWrite:false});
  const geo=new T.BufferGeometry();
  const faces=[],sides=6,limit=64;
  for(let i=1;i<limit;i++) for(let j=0;j<sides;j++) {
    const a=(i-1)*sides+j,b=(i-1)*sides+(j+1)%sides;
    faces.push(a,b,a+sides,b,b+sides,a+sides);
  }
  geo.setIndex(faces);
  const xyz=new T.BufferAttribute(new Float32Array(limit*sides*3),3);
  const uv=new T.BufferAttribute(new Float32Array(limit*sides*2),2);
  geo.setAttribute('position',xyz);
  geo.setAttribute('uv',uv);
  const tube=new T.Mesh(geo,mat);
  tube.frustumCulled=false;
  mat.side=T.DoubleSide;
  parent.add(tube);
  const dir=new V(),u=new V(),v=new V(),p=new V();
  function draw(points,travel,selected,enabled,coilLength) {
    mat.opacity=selected?1:(enabled ? .23 : .07);
    tube.visible=enabled!==null||selected;
    if(!tube.visible) return;
    if(Boolean(mat.map)!==selected) {
      mat.map=selected?map:null;
      mat.needsUpdate=true;
    }
    mat.color.setHex(selected?0xffffff:0x416578);
    mat.depthTest=!selected;
    tube.renderOrder=selected?9:3;
    const radius=selected?1.12:.4;
    // Keep tracer phase referenced to the tangent point, not frame count.
    map.offset.x=-sign*travel/9;
    let length=-coilLength;
    for(let i=0;i<points.length;i++) {
      if(i) length+=points[i].distanceTo(points[i-1]);
      dir.subVectors(points[Math.min(i+1,points.length-1)],points[Math.max(0,i-1)]).normalize();
      if(i===0) u.set(0,0,1);
      v.crossVectors(dir,u).normalize();
      u.crossVectors(v,dir).normalize();
      for(let j=0;j<sides;j++) {
        const a=j*Math.PI*2/sides;
        p.copy(points[i]).addScaledVector(u,radius*Math.cos(a)).addScaledVector(v,radius*Math.sin(a));
        xyz.setXYZ(i*sides+j,p.x,p.y,p.z);
        uv.setXY(i*sides+j,length/9,.5);
      }
    }
    geo.setDrawRange(0,(points.length-1)*sides*6);
    xyz.needsUpdate=uv.needsUpdate=true;
  }
  return draw;
}

function makeRoute(parent,route,motor,joints,radius) {
  const [letter,segment,kind]=route.label.split('-');
  const finger=({I:'index',M:'middle',R:'ring',P:'pinky',T:'thumb'})[letter];
  const path=route.path.map(([x,y,z])=>new V(x+20,y,z));
  const out=Math.sign(path[0].x-(motor.spindle[0]+20));
  const side=Math.sign(motor.center[2]);
  const sign=out*side;
  const draw=cable(parent,sign);
  const attach=[];
  // The wrist and palm paths are measured channels. Beyond the palm use
  // guide points in each moving link's local frame, not rigid world points.
  if(segment!=='TP') {
    const edge=(kind==='p'||kind==='ext')?-1:1;
    const guide=(joint,x,y,z)=>attach.push([joints[finger+'_'+joint].joint,new V(x,y,z)]);
    guide('abd',0,edge*3.2,0);
    if(segment==='AP') guide('abd',3,edge*5,5);
    else {
      guide('mcp',edge*5,segment==='PP'?2:-2,7);
      guide('mcp',edge*5,segment==='PP'?2:-2,19);
      if(segment==='DP') {
        const tip=letter==='T'?'dip':'pip';
        guide(tip,edge*5,-2,0);
        guide(tip,edge*5,-2,13);
      }
    }
  } else attach.push([joints.thumb_cmc.joint,new V(0,0,0)]);
  return (origin,travel,selected,enabled,inverse)=>{
    const dx=path[0].x-origin.x,dy=path[0].y-origin.y;
    const angle=Math.atan2(dy,dx)-out*Math.acos(radius/Math.max(radius,Math.hypot(dx,dy)));
    const tangent=new V(origin.x+radius*Math.cos(angle),origin.y+radius*Math.sin(angle),
      origin.z+side*(Math.abs(path[0].z)>36?3.5:0));
    const pts=[];
    // The cable starts on the rotor and leaves the groove tangentially.
    // As the shaft turns one side gains exactly the arc the other loses.
    const sweep=Math.PI*1.5-sign*travel/radius;
    const segments=24;
    for(let i=0;i<segments;i++) {
      const phi=angle-out*sweep*(1-i/segments);
      pts.push(new V(origin.x+radius*Math.cos(phi),origin.y+radius*Math.sin(phi),tangent.z));
    }
    pts.push(tangent,...path);
    for(const [joint,local] of attach) pts.push(local.clone().applyMatrix4(joint.matrixWorld).applyMatrix4(inverse));
    draw(pts,travel,selected,enabled,segments*2*radius*Math.sin(sweep/(2*segments)));
  };
}

export function makeDrives(root,joints,config) {
  const group=new T.Group();
  root.add(group);
  const motors=Object.entries(config.motors).map(([id,m])=>{
    const drive=actuator(group,Number(id),m);
    drive.routes=m.pair.map(route=>makeRoute(group,route,m,joints,config.radius));
    return drive;
  });
  const [x,y,z]=config.wrist;
  piece(group,graphite,x+20,y,z,40,25,30);
  piece(group,steel,x+42,y,z,4,20,20);
  const inv=new T.Matrix4(),origin=new V();
  function update(readings,selected,explode,mode,solo) {
    group.visible=mode!=='solid';
    if(!group.visible) return;
    root.updateMatrixWorld(true);
    inv.copy(root.matrixWorld).invert();
    for(const drive of motors) {
      const {id,rotor,disc,pointer,group,axis,side,x,z,sz}=drive;
      const reading=readings.get(id), focus=id===selected;
      // Opposite banks have opposite output-axis normals. Each rotor is
      // built in shaft-local coordinates so positive counts always mean +Z.
      const angle=radians(reading?.pos??2048);
      group.position.x=x+20+side*explode*43;
      group.position.z=z+side*explode*14;
      rotor.position.z=sz-z+side*explode*26;
      rotor.rotation.z=angle;
      const extension=explode*26;
      axis.scale.z=1+extension/4;
      axis.position.z=side*(13+extension/2);
      disc.material=focus?orange:id===10?dark:rim;
      pointer.material=focus?ivory:reading?.torque?orange:id===10?dark:ivory;
      origin.copy(group.position).add(rotor.position);
      for(const route of drive.routes)
        route(origin,config.radius*angle,focus,solo?null:!!reading?.online,inv);
    }
  }
  return {update,group};
}
