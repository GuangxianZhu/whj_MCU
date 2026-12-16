import * as T from 'three';
import {makeDrives} from './drives.js';

// Model coordinates are mm. Only the root is scaled to frame the viewport.
// B5 is disabled. The wrist and thumb CMC stay at MJCF reference angles.
const channels=['index','middle','ring','pinky','thumb'];
const contact=(2600-2048)/952;
// Degrees at demo encoder readings 2048, 2600 and 3000. The middle
// keyframe aligns the two MJCF tip sites. These are visual keyframes,
// not an inverse tendon calibration or a conversion for real motors.
const angles=[
  [[0,-1.55,-10],[0,45.88,79],[0,53.53,98]],
  [[0,0,0],[0,46,80],[0,53,99]],
  [[0,5,8],[0,47,81],[0,55,98]],
  [[0,9,15],[0,45,78],[0,52,96]],
  [[0,25.33,10],[0,26.27,47],[0,22.79,34]]
];

function transform(object, {pos,quat}) {
  object.position.fromArray(pos);
  object.quaternion.set(quat[1],quat[2],quat[3],quat[0]).normalize();
}

export async function makeHand() {
  const [model,buffer,config]=await Promise.all([
    fetch('./model/left.json').then(r=>r.json()),
    fetch('./model/left.bin').then(r=>r.arrayBuffer()),
    fetch('./model/drives.json').then(r=>r.json())
  ]);
  const geometry={};
  for(const [name,m] of Object.entries(model.meshes)) {
    const geo=new T.BufferGeometry();
    geo.setAttribute('position',new T.BufferAttribute(new Float32Array(buffer,m.offset,m.vertices*3),3));
    geo.setIndex(new T.BufferAttribute(new Uint32Array(buffer,m.offset+m.vertices*12,m.indices),1));
    geo.computeVertexNormals();
    geometry[name]=geo;
  }
  const materials={
    white:new T.MeshStandardMaterial({color:0xe0e4e7,roughness:.51}),
    black:new T.MeshStandardMaterial({color:0x313842,metalness:.24,roughness:.39}),
    skin:new T.MeshStandardMaterial({color:0x464d57,roughness:.55}),
    logo:new T.MeshStandardMaterial({color:0xff641c,roughness:.4})
  };
  const joints={},parts=[],shells=[];
  function build(node) {
    const base=new T.Group();
    transform(base,node);
    let body=base;
    if(node.joint) {
      const {name,axis,pivot,limits}=node.joint;
      const joint=new T.Group();
      joint.position.fromArray(pivot);
      base.add(joint);
      body=new T.Group();
      body.position.copy(joint.position).negate();
      joint.add(body);
      joints[name]={joint,axis:new T.Vector3(...axis).normalize(),limits};
      const channel=channels.indexOf(name.split('_')[0]);
      if(name.endsWith('_abd')) parts[channel]=body;
    }
    for(const visual of node.visuals) {
      const mat=visual.mesh.endsWith('_Logo')?'logo':
        visual.mesh.includes('Carpals_Skin')?'skin':visual.color;
      const mesh=new T.Mesh(geometry[visual.mesh],materials[mat]);
      mesh.name=visual.mesh;
      mesh.castShadow=mesh.receiveShadow=true;
      transform(mesh,visual);
      // The left STL mirrors the lettering too. Reflect only the logo
      // about its own mid-plane so the word reads correctly.
      if(mat==='logo') {
        mesh.geometry.computeBoundingBox();
        const {min,max}=mesh.geometry.boundingBox;
        mesh.scale.z=-1;
        mesh.position.z+=min.z+max.z;
      }
      if(['forearm','tower','carpals'].includes(node.name)) {
        mesh.material=mesh.material.clone();
        shells.push({mesh,name:node.name,home:mesh.position.clone()});
      }
      body.add(mesh);
    }
    for(const child of node.children) body.add(build(child));
    return base;
  }
  const root=build(model.root);
  root.scale.setScalar(.60);
  root.rotation.y=Math.PI;
  root.position.set(6,-57.6,0);
  const drives=makeDrives(root,joints,config);
  const plane=new T.Plane(new T.Vector3(0,0,-1),0);
  function update(values,readings,selected,mode,amount,solo) {
    values.forEach((finger,ch)=>finger.forEach((v,i)=>{
      const suffix=['abd','mcp',ch===4?'dip':'pip'][i];
      const {joint,axis,limits}=joints[channels[ch]+'_'+suffix];
      const [start,touch,end]=angles[ch][i];
      const angle=v<contact ? T.MathUtils.lerp(start,touch,v/contact)
        : T.MathUtils.lerp(touch,end,(v-contact)/(1-contact));
      joint.quaternion.setFromAxisAngle(axis,T.MathUtils.clamp(T.MathUtils.degToRad(angle),...limits));
    }));
    const explode=mode==='explode'?amount:0;
    const side=selected>=10?-1:1;
    plane.normal.z=side;
    plane.constant=30-60*amount;
    for(const {mesh,name,home} of shells) {
      const mat=mesh.material;
      const ghost=mode==='xray'||(mode==='explode'&&name==='carpals');
      mesh.position.copy(home);
      if(name==='forearm') mesh.position.x-=explode*158;
      if(name==='tower') {
        // Displace in the root frame, independent of the MJCF tower axes.
        mesh.position.add(new T.Vector3(explode*145,0,0).applyQuaternion(mesh.parent.quaternion.clone().invert()));
      }
      mat.transparent=ghost;
      mat.opacity=ghost?(mode==='xray'?amount:.3):1;
      mat.depthWrite=!ghost;
      mat.clippingPlanes=mode==='cut'?[plane]:null;
      mat.clipShadows=mode==='cut';
      mesh.castShadow=!ghost;
    }
    drives.update(readings,selected,explode,mode,solo);
  }
  return {root,parts,update,drives,radius:config.radius};
}
