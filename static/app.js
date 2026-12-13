const $ = selector => document.querySelector(selector);
const video = $("video"), overlay = $("canvas"), dialog = $("dialog");
const capture = document.createElement("canvas");
const hosted = document.body.dataset.hosted === "yes";
let data, active;

async function api(url, body, token = "") {
  const jpeg = body instanceof Blob;
  const response = await fetch(url, body ? {
    method: "POST",
    headers: {"X-Campus":"1", "X-Token":token, "Content-Type":jpeg ? "image/jpeg" : "application/json"},
    body: jpeg ? body : JSON.stringify(body)
  } : {});
  if (hosted && response.status === 401) {
    location.replace("/login");
    throw Error("Session expired.");
  }
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("Server error. Check the Python terminal.");
  const result = await response.json();
  if (!response.ok) throw Error(result.error);
  return result;
}

function render() {
  if (!data) return;
  const times = new Map(data.records.map(([roll,,time]) => [roll,time]));
  const query = $("#search").value.trim().toLowerCase();
  const rows = $("tbody");
  rows.replaceChildren();
  for (const [roll,name] of data.students) {
    const status = times.has(roll) ? "Present" : "Pending";
    if ($("#filter").selectedIndex && $("#filter").value !== status) continue;
    if (!(roll+" "+name).toLowerCase().includes(query)) continue;
    const row = rows.insertRow();
    const student = row.insertCell();
    student.textContent = name;
    const id = document.createElement("span");
    id.textContent = roll;
    student.append(id);
    const badge = document.createElement("small");
    badge.textContent = status;
    badge.className = status.toLowerCase();
    row.insertCell().append(badge);
    row.insertCell().textContent = times.get(roll) || "—";
  }
  $("#empty").hidden = !!rows.children.length;
  $("#empty h3").textContent = data.students.length ? "No matching students" : "No students yet";
  $("#empty p").textContent = data.students.length ? "Try a different name or filter." : "Register your first student to get started.";
}

async function refresh() {
  try {
    data = await api("/data");
    $("#connection").textContent = hosted ? "Online demo" : "Local server";
    $("#connection").className = "online";
    $("#date").textContent = new Date(data.day+"T12:00:00").toLocaleDateString("en-IN",{dateStyle:"full"});
    $("#total").textContent = data.students.length;
    $("#present").textContent = data.records.length;
    $("#pending").textContent = data.students.length - data.records.length;
    $("#start").disabled = !active && !data.students.length;
    render();
  } catch {
    $("#connection").textContent = "Disconnected";
    $("#connection").className = "";
  }
}

function stop(message = "Camera stopped") {
  const old = active;
  active = null;
  old?.stream?.getTracks().forEach(track => track.stop());
  if (old?.token) api("/stop", {}, old.token).catch(()=>{});
  video.srcObject = null;
  video.hidden = overlay.hidden = true;
  $("#illustration").style.display = "";
  $("#start").textContent = "Start attendance";
  $("#start").className = "";
  $("#start").disabled = !data?.students.length;
  $("#add").disabled = false;
  $("#mode").textContent = "Face check-in";
  $("#state").textContent = "Camera off";
  $("#state").className = "";
  $("#status").textContent = message;
}

async function begin(info) {
  if (active) return;
  if (hosted) {
    info.cloudConsent = confirm("Camera frames will be sent to Render for face recognition. Does everyone in view agree to this processing?");
    if (!info.cloudConsent) return;
  }
  const run = active = {};
  $("#start").disabled = false;
  $("#start").textContent = "Stop camera";
  $("#start").className = "running";
  $("#add").disabled = true;
  $("#status").textContent = "Waiting for camera permission…";
  try {
    const {token} = await api("/start", info);
    if (active !== run) return api("/stop", {}, token);
    run.token = token;
    const stream = await navigator.mediaDevices.getUserMedia({video:{width:640,height:480},audio:false});
    if (active !== run) return stream.getTracks().forEach(track => track.stop());
    run.stream = video.srcObject = stream;
    stream.getVideoTracks()[0].onended = () => { if (active === run) stop("Camera disconnected"); };
    await video.play();
    if (active !== run) return;
    $("#mode").textContent = info.mode === "register" ? "Registering " + info.roll : "Face check-in";
    $("#state").textContent = "Live";
    $("#state").className = "online";
    $("#illustration").style.display = "none";
    video.hidden = overlay.hidden = false;
    overlay.width = capture.width = 640;
    overlay.height = capture.height = Math.round(640 * video.videoHeight / video.videoWidth);
    const ctx = overlay.getContext("2d");
    while (active === run) {
      capture.getContext("2d").drawImage(video,0,0,capture.width,capture.height);
      const jpeg = await new Promise(resolve => capture.toBlob(resolve,"image/jpeg",0.9));
      if (active !== run) return;
      const result = await api("/frame",jpeg,token);
      if (active !== run) return;
      ctx.clearRect(0,0,overlay.width,overlay.height);
      if (result.box) {
        ctx.strokeStyle = "#54ffd0";
        ctx.lineWidth = 3;
        ctx.strokeRect(...result.box);
      }
      $("#status").textContent = result.message;
      if (result.done) {
        stop(result.message);
        $("dialog form").reset();
        return refresh();
      }
      if (result.refresh) await refresh();
      await new Promise(resolve => setTimeout(resolve,130));
    }
  } catch(error) {
    if (active === run) stop(error.name === "NotAllowedError" ? "Allow camera access in your browser, then try again." : error.message);
  }
}

$("#add").onclick = () => dialog.showModal();
$("#cancel").onclick = () => dialog.close();
$("dialog form").onsubmit = event => {
  event.preventDefault();
  dialog.close();
  begin({mode:"register",roll:$("#roll").value,name:$("#name").value,consent:$("#consent").checked});
  $("#consent").checked = false;
};
$("#start").onclick = () => active ? stop() : begin({mode:"attendance"});
$("#search").oninput = $("#filter").onchange = render;
window.addEventListener("pagehide", () => stop());
document.addEventListener("visibilitychange", () => {
  if (document.hidden && active) stop("Camera stopped while the tab was hidden.");
});
refresh().then(() => stop(data?.students.length ? "Show one face at a time." : "Register a student before starting attendance."));
setInterval(refresh,15000);
