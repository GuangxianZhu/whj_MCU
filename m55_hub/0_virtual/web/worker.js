// Run the repository's original Python simulator off the render thread.
importScripts('./runtime/pyodide.js');

async function boot() {
  const [py, archive]=await Promise.all([
    loadPyodide({indexURL:new URL('./runtime/',self.location).href}),
    fetch('./sim.zip').then(response=>response.arrayBuffer())
  ]);
  py.unpackArchive(archive,'zip');
  return py.runPython(`
import sys, types
# m55hub saves serial.Serial at import time. Browser sessions have no
# pyserial or hardware. A port open must never succeed in this worker.
sys.modules["serial"] = types.SimpleNamespace(Serial=None)
from web_sim import Demo
Demo().dispatch
`);
}

const ready=boot();
self.onmessage=async ({data:{action,value}})=>{
  try {
    const dispatch=await ready;
    self.postMessage({result:JSON.parse(dispatch(action,value))});
  } catch(error) {
    self.postMessage({error:String(error)});
  }
};
