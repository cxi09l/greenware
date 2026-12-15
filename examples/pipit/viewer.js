import * as T from "three";
import { loadBundle, setJoint } from "/reader/index.js";

const $ = id => document.getElementById(id);
const status = $("status");
function explain(error) {
  status.textContent = error.message;
  status.hidden = false;
}
const orbit = new T.Spherical(8);
const target = new T.Vector3(0, .88, -.1);
const camera = new T.OrthographicCamera(-2, 2, 2, -2, .05, 25);
const holder = new T.Group();
const world = new T.Scene();
const clay = new T.MeshStandardMaterial({color:0xb6babd, roughness:.87, side:T.DoubleSide, shadowSide:T.BackSide});
const keyLight = new T.DirectionalLight(0xfff4df, 2.62);
const rim = new T.DirectionalLight(0xfffbef, 2);
const fill = new T.HemisphereLight(0xf7fcff,0xffebdd,1.88);
const canvas = document.querySelector("canvas");
const deliveries = [...$("build").children];
const axes = [
  ["Cab", 41, 18], ["Side", 90, 0], ["Front", 0, 0],
  ["Back", 180, 0], ["Top", 0, 89.99], ["Bed", -139, 26],
];
const keys = {
  steer:["steer_left", "steer_right"],
  roll:["roll_front_left", "roll_front_right", "roll_rear_left", "roll_rear_right"],
  gate:["tailgate"],
};
// The sidecar records a fleet number. A revised texture can use different lettering.
const fleetLabel = mail => "Fleet " + String(mail.fleet).padStart(3,"0");
const source = name => new URL("./" + name + "/", location.href);
let renderer, truck, selection, preset = 0, distance = 0, plain = false, busy = false;
const finishes = new Map();

function studio() {
  renderer = new T.WebGLRenderer({canvas, antialias:true, alpha:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  renderer.toneMapping = T.NeutralToneMapping;
  const key = keyLight;
  key.position.set(3,7,4);
  key.castShadow = true;
  key.shadow.mapSize.set(2048,2048);
  key.shadow.normalBias = .003;
  key.shadow.bias = -.00004;
  key.shadow.radius = 4;
  Object.assign(key.shadow.camera, {left:-3,right:3,top:3,bottom:-3,near:2,far:16});
  key.shadow.camera.updateProjectionMatrix();
  rim.position.set(-4,3,-3);
  const floor = new T.Mesh(new T.PlaneGeometry(24,24), new T.ShadowMaterial({color:0x223c41,opacity:.22}));
  floor.rotation.x = -Math.PI/2;
  floor.position.y = -.001;
  floor.receiveShadow = true;
  world.add(holder,key,rim,fill,floor);
}

function draw() {
  if (!renderer || !truck || busy) return;
  camera.position.setFromSpherical(orbit).add(target);
  camera.lookAt(target);
  renderer.render(world, camera);
}

function highlight(id, active) {
  for (const button of $(id).children)
    button.setAttribute("aria-pressed", String(button.dataset.choice === String(active)));
}

function frame(reset = false) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!renderer || !w || !h) return;
  if (reset) camera.zoom = 1;
  const aspect = w/h;
  const height = Math.max(preset === 4 ? 5.65 : 3.8, 4.92/aspect);
  camera.top = height/2;
  camera.bottom = -camera.top;
  camera.right = height*aspect/2;
  camera.left = -camera.right;
  camera.updateProjectionMatrix();
  renderer.setSize(w,h,false);
  draw();
}

function angle(i) {
  preset = i;
  const [,yaw,pitch] = axes[i];
  orbit.set(8,T.MathUtils.degToRad(90-pitch),T.MathUtils.degToRad(yaw));
  highlight("angles", i);
  frame(true);
}

function showDetail(index) {
  distance = index;
  truck.autoUpdate = false;
  truck.levels.forEach(({object},i) => { object.visible = i === distance; });
  const side = truck.userData.greenware;
  $("stats").textContent = side.levels[distance].triangles.toLocaleString("en-US") + " triangles";
  highlight("detail",distance);
  draw();
}

// Keep the preview material out of the project overrides used by loadBundle.
function applyFinish() {
  for (const [mesh,material] of finishes) mesh.material = plain ? clay : material;
  keyLight.color.setHex(plain ? 0xffffff : 0xfff4df);
  rim.color.setHex(plain ? 0xffffff : 0xfffbef);
  fill.groundColor.setHex(plain ? 0xe2e5ec : 0xffebdd);
  fill.intensity = plain ? 1.44 : 1.88;
  highlight("finish", plain ? "clay" : "enamel");
  draw();
}

function changePose(id) {
  const input = $(id);
  const value = input.valueAsNumber * (id === "gate" ? -1 : 1);
  for (const key of keys[id]) setJoint(truck,key,value);
  input.previousElementSibling.textContent = value + "°";
  input.setAttribute("aria-valuetext",value + " degrees");
  draw();
}

function dispose(root) {
  const resources = new Set();
  root.traverse(node => {
    if (!node.isMesh) return;
    resources.add(node.geometry);
    resources.add(node.material);
    for (const v of Object.values(node.material)) if (v?.isTexture) resources.add(v);
  });
  for (const item of resources) item.dispose();
}

function validate(side) {
  const mail = side.gameplay?.project?.mail;
  const size = v => Number.isFinite(v) && v > 0;
  if (side.asset !== "pipit" || side.levels?.length !== 3 ||
      !side.levels.every(level => Number.isInteger(level.triangles) && level.triangles > 0) ||
      !Number.isInteger(mail?.fleet) || !size(mail.wheelbase_m) ||
      !Array.isArray(mail.load_area_m) || mail.load_area_m.length !== 2 || !mail.load_area_m.every(size) ||
      !Array.isArray(side.materials?.paint?.base_color) || side.materials.paint.base_color.length < 3) {
    throw new Error("Missing truck dimensions, paint or detail levels. Export Pipit with its original mail data.");
  }
  for (const [id,names] of Object.entries(keys)) {
    const from = id === "gate" ? -Number($(id).max) : Number($(id).min);
    const to = id === "gate" ? 0 : Number($(id).max);
    for (const key of names) {
      const joint = side.joints?.find(j => j.key === key);
      if (joint?.kind !== "hinge" || !Number.isFinite(joint.limits?.[0]) || !Number.isFinite(joint.limits?.[1]) ||
          joint.limits[0] > from || joint.limits[1] < to) {
        throw new Error("Restore the hinge " + key + " with travel from " + from + " to " + to + " degrees.");
      }
    }
  }
  return mail;
}

async function swap(name) {
  if (busy || name === selection) return;
  busy = true;
  for (const el of document.querySelectorAll("button,input")) el.disabled = true;
  for (const [mesh,material] of finishes) mesh.material = material;
  try {
    const next = await loadBundle(source(name), "pipit.gw.json", {previous:truck});
    let mail;
    try {
      mail = validate(next.userData.greenware);
      for (const id of Object.keys(keys)) {
        const angle = $(id).valueAsNumber * (id === "gate" ? -1 : 1);
        for (const key of keys[id]) setJoint(next,key,angle);
      }
    } catch (error) {
      dispose(next);
      throw error;
    }
    const old = truck;
    holder.add(next);
    if (old) {
      holder.remove(old);
      dispose(old);
    }
    truck = next;
    finishes.clear();
    truck.traverse(node => {
      if (!node.isMesh) return;
      node.receiveShadow = node.castShadow = true;
      finishes.set(node,node.material);
    });
    selection = name;
    highlight("build",name);
    $("fleet").textContent = fleetLabel(mail);
    $("wheelbase").textContent = mail.wheelbase_m.toFixed(2) + " m";
    $("area").textContent = mail.load_area_m.map(v=>v.toFixed(3)).join(" × ") + " m";
    showDetail(distance);
    status.hidden = true;
  } catch (error) {
    explain(error);
  } finally {
    busy = false;
    for (const el of document.querySelectorAll("button,input")) el.disabled = !truck && !deliveries.includes(el);
    applyFinish();
  }
}

function inputs() {
  for (const [i,[label]] of axes.entries()) {
    const button = document.createElement("button");
    button.textContent = label;
    button.dataset.choice = i;
    button.title = label + " (" + (i+1) + ")";
    button.onclick = () => angle(i);
    $("angles").append(button);
  }
  for (const b of deliveries) b.onclick = () => swap(b.dataset.choice);
  for (const b of $("finish").children) b.onclick = () => {
    plain = b.dataset.choice === "clay";
    applyFinish();
  };
  for (const b of $("detail").children) b.onclick = () => showDetail(Number(b.dataset.choice));
  for (const id of Object.keys(keys)) {
    $(id).previousElementSibling.textContent = "0°";
    $(id).oninput = () => {
      try { changePose(id); } catch (e) { explain(e); }
    };
  }
  $("reset").onclick = () => {
    for (const id of Object.keys(keys)) {
      $(id).value = 0;
      changePose(id);
    }
  };
  $("fit").onclick = () => angle(preset < 0 ? 0 : preset);
  window.addEventListener("keydown",e => {
    if (busy || e.ctrlKey || e.metaKey || e.altKey) return;
    if (/^[1-6]$/.test(e.key)) angle(Number(e.key)-1);
    if (e.key.toLowerCase() === "c") { plain = !plain; applyFinish(); }
  });
  let drag;
  canvas.onpointerdown = e => {
    if (busy || !e.isPrimary) return;
    canvas.setPointerCapture(e.pointerId);
    drag = [e.clientX,e.clientY];
  };
  canvas.onpointermove = e => {
    if (!drag || !e.isPrimary || busy) return;
    const [x,y] = drag;
    orbit.theta -= (e.clientX-x)*.009;
    orbit.phi = T.MathUtils.clamp(orbit.phi-(e.clientY-y)*.009,.001,Math.PI-.001);
    drag = [e.clientX,e.clientY];
    preset = -1;
    highlight("angles",-1);
    draw();
  };
  canvas.onlostpointercapture = () => { drag = null; };
  canvas.onwheel = e => {
    if (e.ctrlKey || busy) return;
    e.preventDefault();
    camera.zoom = T.MathUtils.clamp(camera.zoom * Math.exp(-e.deltaY*.001), .5, 5);
    camera.updateProjectionMatrix();
    draw();
  };
}

try {
  studio();
  for (const button of deliveries) {
    const response = await fetch(new URL("pipit.gw.json",source(button.dataset.choice)));
    if (!response.ok) throw new Error("Export both truck deliveries and reopen the viewer.");
    const side = await response.json();
    const paint = side.materials?.paint?.base_color;
    if (Array.isArray(paint)) button.querySelector("i").style.background = "#" + new T.Color().fromArray(paint).getHexString();
    const mail = side.gameplay?.project?.mail;
    if (Number.isInteger(mail?.fleet)) button.querySelector("small").textContent = fleetLabel(mail);
  }
  inputs();
  angle(0);
  new ResizeObserver(() => frame()).observe($("view"));
  await swap("first");
} catch (error) {
  explain(error);
}
