const wasm=document.documentElement.dataset.runtime==='wasm';
let worker;

// The controller awaits one call at a time, including pause and stop.
export async function dispatch(action,value=0) {
  if(wasm) {
    worker ??= new Worker('./worker.js');
    return new Promise((resolve,reject)=>{
      worker.onmessage=({data})=>data.error?reject(Error(data.error)):resolve(data.result);
      worker.onerror=reject;
      worker.postMessage({action,value});
    });
  }
  const response=await fetch(`./api/${action}/${value}`,{method:'POST',headers:{'X-ORCA':'demo'}});
  if(!response.ok) throw Error(response.status);
  return response.json();
}
