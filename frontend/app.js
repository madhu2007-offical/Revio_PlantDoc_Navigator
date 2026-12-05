"use strict";

// PlantDoc Navigator — mobile-first client. Plain JS, no framework, no build.
//
// Every write to the DOM uses textContent, not innerHTML — the manual text
// and model-generated content flows through here as untrusted data. There
// is no HTML rendering of anything that came from the API.

const state = {
  jobId: null,
};

// ---------- Theme switch (shared with landing) ---------------------------
(function () {
  var root = document.documentElement;
  var buttons = document.querySelectorAll("[data-theme-set]");
  function activeTheme() {
    var set = root.dataset.theme;
    if (set === "light" || set === "dark") return set;
    try {
      return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    } catch (e) { return "light"; }
  }
  function sync() {
    var cur = activeTheme();
    buttons.forEach(function (b) {
      b.setAttribute("aria-pressed", b.dataset.themeSet === cur ? "true" : "false");
    });
  }
  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      var next = b.dataset.themeSet;
      root.dataset.theme = next;
      try { localStorage.setItem("plantdoc-theme", next); } catch (e) {}
      sync();
    });
  });
  sync();
  try {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", sync);
  } catch (e) {}
})();

// ---------- view helpers ---------------------------------------------------

function show(id) {
  document.querySelectorAll(".screen").forEach(s => s.classList.remove("active"));
  document.getElementById(id).classList.add("active");
  window.scrollTo({ top: 0 });
}

function setStatus(screenId, text, kind = "info") {
  const el = document.querySelector(`#${screenId} .status`);
  if (!el) return;
  el.textContent = text;
  el.dataset.kind = kind;
}

function errText(err) {
  if (!err) return "unknown error";
  if (err.data && typeof err.data.detail === "string") return err.data.detail;
  if (err.data && err.data.detail && err.data.detail.message) return err.data.detail.message;
  if (err.data && err.data.detail) return JSON.stringify(err.data.detail);
  return err.text || err.message || "request failed";
}

async function api(method, path, body = null, isFormData = false) {
  const opts = { method };
  if (body !== null) {
    if (isFormData) {
      opts.body = body;
    } else {
      opts.headers = { "Content-Type": "application/json" };
      opts.body = JSON.stringify(body);
    }
  }
  const resp = await fetch(path, opts);
  const text = await resp.text();
  let data = null;
  try { data = JSON.parse(text); } catch (_) {}
  if (!resp.ok) {
    throw { status: resp.status, data, text };
  }
  return data;
}

// ---------- 1. Nameplate upload --------------------------------------------

document.getElementById("nameplate-file").addEventListener("change", async (e) => {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  setStatus("screen-nameplate", "Creating job…", "pending");
  try {
    if (!state.jobId) {
      const job = await api("POST", "/api/jobs");
      state.jobId = job.job_id;
    }
    setStatus("screen-nameplate", "Sending nameplate to vision model (10–20s)…", "pending");
    const buildForm = () => {
      const fd = new FormData();
      fd.append("file", file);
      return fd;
    };
    let result;
    try {
      result = await api("POST", `/api/jobs/${state.jobId}/nameplate`, buildForm(), true);
    } catch (err) {
      if (err && err.status === 404) {
        // Server restarted or redeployed since this tab opened; create a fresh job and retry once.
        const job = await api("POST", "/api/jobs");
        state.jobId = job.job_id;
        result = await api("POST", `/api/jobs/${state.jobId}/nameplate`, buildForm(), true);
      } else {
        throw err;
      }
    }
    document.getElementById("confirm-model").value = result.model || "";
    document.getElementById("confirm-serial").value = result.serial || "";
    document.getElementById("confirm-year").value = result.year == null ? "" : String(result.year);
    document.getElementById("confirm-confidence").textContent =
      result.confidence == null ? "—" : Number(result.confidence).toFixed(2);
    setStatus("screen-nameplate", "", "info");
    show("screen-confirm");
  } catch (err) {
    setStatus("screen-nameplate", "Nameplate failed: " + errText(err), "error");
  } finally {
    e.target.value = "";
  }
});

// ---------- 2. Confirm and correct -----------------------------------------

document.getElementById("confirm-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const modelVal = document.getElementById("confirm-model").value.trim();
  const serialVal = document.getElementById("confirm-serial").value.trim();
  const yearRaw = document.getElementById("confirm-year").value.trim();
  const yearVal = yearRaw === "" ? null : parseInt(yearRaw, 10);
  const yearOrNull = Number.isNaN(yearVal) ? null : yearVal;

  document.getElementById("confirm-matched").textContent = "";
  setStatus("screen-confirm", "Matching revision…", "pending");

  try {
    const r = await api("POST", `/api/jobs/${state.jobId}/confirm`, {
      model: modelVal || null,
      serial: serialVal || null,
      year: yearOrNull,
    });
    if (r.status === "MATCH") {
      document.getElementById("confirm-matched").textContent =
        `Matched ${r.manual_id} (Rev ${r.revision}).`;
      document.getElementById("fault-revision").textContent =
        `Using ${r.manual_id} Rev ${r.revision}.`;
      setStatus("screen-confirm", "", "info");
      show("screen-fault");
    } else if (r.status === "AMBIGUOUS") {
      setStatus("screen-confirm",
        "AMBIGUOUS — two revisions cover this build year. A supervisor must resolve: " +
        (r.reason || ""), "error");
    } else if (r.status === "ESCALATE") {
      setStatus("screen-confirm",
        "ESCALATED — this job cannot proceed. Reason: " + (r.reason || ""), "error");
    } else {
      setStatus("screen-confirm", "Unexpected status: " + r.status, "error");
    }
  } catch (err) {
    setStatus("screen-confirm", "Confirm failed: " + errText(err), "error");
  }
});

// ---------- 3. Fault: MediaRecorder + text fallback ------------------------

let recorder = null;
let chunks = [];

async function startRecording() {
  const btn = document.getElementById("fault-record");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recorder = new MediaRecorder(stream);
    chunks = [];
    recorder.addEventListener("dataavailable", e => {
      if (e.data && e.data.size > 0) chunks.push(e.data);
    });
    recorder.addEventListener("stop", async () => {
      stream.getTracks().forEach(t => t.stop());
      const type = recorder.mimeType || "audio/webm";
      const blob = new Blob(chunks, { type });
      const ext = type.includes("webm") ? "webm" : (type.includes("ogg") ? "ogg" : "wav");
      await submitFault(blob, `fault.${ext}`, type, null);
    });
    recorder.start();
    btn.textContent = "Stop recording";
    btn.dataset.state = "recording";
    setStatus("screen-fault", "Recording… tap Stop when done.", "pending");
  } catch (err) {
    btn.dataset.state = "idle";
    btn.textContent = "Record fault";
    setStatus("screen-fault",
      "Microphone unavailable. Use the text field below.", "error");
  }
}

function stopRecording() {
  const btn = document.getElementById("fault-record");
  if (recorder && recorder.state === "recording") recorder.stop();
  btn.textContent = "Record fault";
  btn.dataset.state = "idle";
}

document.getElementById("fault-record").addEventListener("click", () => {
  const btn = document.getElementById("fault-record");
  if (btn.dataset.state === "recording") stopRecording();
  else startRecording();
});

document.getElementById("fault-text-submit").addEventListener("click", async () => {
  const text = document.getElementById("fault-text").value.trim();
  if (!text) {
    setStatus("screen-fault", "Type a fault, or press Record.", "error");
    return;
  }
  await submitFault(null, null, null, text);
});

async function submitFault(blob, filename, contentType, text) {
  setStatus("screen-fault",
    "Transcribing (if audio) and building checklist — this can take 20s.",
    "pending");
  try {
    const fd = new FormData();
    if (blob) fd.append("file", blob, filename || "fault.webm");
    if (text) fd.append("text", text);
    const r = await api("POST", `/api/jobs/${state.jobId}/fault`, fd, true);
    document.getElementById("fault-transcript").textContent =
      r.transcript ? `Transcript: ${r.transcript}` : "";
    if (r.checklist_count === 0) {
      setStatus("screen-fault",
        "The manual does not cover this fault. Escalate to a supervisor.",
        "error");
      return;
    }
    setStatus("screen-fault",
      `Checklist built: ${r.checklist_count} step(s). Starting safety gates…`,
      "success");
    await renderNext();
  } catch (err) {
    setStatus("screen-fault", "Fault submission failed: " + errText(err), "error");
  }
}

// ---------- 4 + 5. Gate and Steps rendering --------------------------------

async function renderNext() {
  try {
    const s = await api("GET", `/api/jobs/${state.jobId}/state`);
    const name = s.state;
    if (name === "Gate1Isolate" || name === "Gate2Release" || name === "VerifyZeroEnergy") {
      renderGate(s);
      show("screen-gate");
    } else if (name === "StepsUnlocked") {
      renderSteps(s);
      show("screen-steps");
    } else if (name === "Completed") {
      show("screen-done");
    } else if (name === "Paused") {
      document.getElementById("paused-reason").textContent = s.pause_reason || "unspecified";
      show("screen-paused");
    } else {
      // Locked, or any unexpected state
      setStatus("screen-fault", `Unexpected state after fault: ${name}`, "error");
    }
  } catch (err) {
    alert("Could not fetch /state: " + errText(err));
  }
}

function renderGate(s) {
  // textContent on every field — gate text is plain text, never HTML.
  document.getElementById("gate-name").textContent = s.gate.name;
  document.getElementById("gate-revision").textContent =
    s.manual_id && s.revision ? `${s.manual_id} Rev ${s.revision}` : "";
  document.getElementById("gate-page").textContent = `page ${s.gate.page}`;
  document.getElementById("gate-text").textContent = s.gate.text;
  const btn = document.getElementById("gate-confirm");
  btn.disabled = false;
  btn.textContent = "I have completed this step";
  setStatus("screen-gate", "", "info");
}

document.getElementById("gate-confirm").addEventListener("click", async () => {
  const btn = document.getElementById("gate-confirm");
  const screen = document.getElementById("screen-gate");
  btn.disabled = true;
  btn.textContent = "Confirming…";
  setStatus("screen-gate", "Recording confirmation…", "pending");
  // Gate release — a human confirmed, so the lock opens. The CSS keyframe
  // runs once; we strip the class after it finishes.
  screen.classList.add("is-releasing");
  try {
    // Attestation: a verbatim excerpt of the gate text the technician read,
    // stored in gate_events for audit.
    const quote = (document.getElementById("gate-text").textContent || "").slice(0, 400);
    await api("POST", `/api/jobs/${state.jobId}/gate`, { attestation: quote });
    await renderNext();
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "I have completed this step";
    setStatus("screen-gate", "Gate confirm failed: " + errText(err), "error");
  } finally {
    setTimeout(() => screen.classList.remove("is-releasing"), 500);
  }
});

function renderSteps(s) {
  document.getElementById("steps-revision").textContent =
    s.manual_id && s.revision ? `${s.manual_id} Rev ${s.revision}` : "";
  document.getElementById("steps-progress").textContent =
    `${s.steps_completed} of ${s.steps_total} confirmed`;

  const ol = document.getElementById("steps-list");
  ol.textContent = "";  // clear
  const steps = s.steps || [];
  steps.forEach((step, i) => {
    const li = document.createElement("li");
    const isCurrent = i === steps.length - 1 && s.steps_completed < s.steps_total;
    li.className = "step " + (isCurrent ? "current" : "done");

    const stepNo = document.createElement("div");
    stepNo.className = "step-page";
    stepNo.textContent = `Step ${i + 1} of ${s.steps_total}`;
    li.appendChild(stepNo);

    const textEl = document.createElement("div");
    textEl.className = "step-text";
    textEl.textContent = step.text;
    li.appendChild(textEl);

    const pageEl = document.createElement("div");
    pageEl.className = "step-page";
    pageEl.textContent = `cites page ${step.page}`;
    li.appendChild(pageEl);

    if (isCurrent) {
      const quote = document.createElement("blockquote");
      quote.className = "step-quote";
      quote.textContent = step.quote;
      li.appendChild(quote);

      const audio = document.createElement("audio");
      audio.src = `/api/jobs/${state.jobId}/audio/${i + 1}`;
      audio.controls = true;
      audio.preload = "none";
      li.appendChild(audio);
    }

    ol.appendChild(li);
  });
  const stepBtn = document.getElementById("step-confirm");
  stepBtn.disabled = false;
  setStatus("screen-steps", "", "info");
}

document.getElementById("step-confirm").addEventListener("click", async () => {
  const btn = document.getElementById("step-confirm");
  btn.disabled = true;
  setStatus("screen-steps", "Marking step done…", "pending");
  try {
    await api("POST", `/api/jobs/${state.jobId}/step`);
    await renderNext();
  } catch (err) {
    btn.disabled = false;
    setStatus("screen-steps", "Could not confirm: " + errText(err), "error");
  }
});

document.getElementById("step-mismatch").addEventListener("click", async () => {
  const reason = window.prompt(
    "Describe how the machine differs from the manual. The job pauses and a supervisor reviews.");
  if (!reason) return;
  try {
    await api("POST", `/api/jobs/${state.jobId}/mismatch`, { reason });
    await renderNext();
  } catch (err) {
    setStatus("screen-steps", "Could not pause: " + errText(err), "error");
  }
});

// ---------- 6. Supervisor --------------------------------------------------

async function openSupervisor() {
  try {
    const r = await api("GET", "/api/supervisor");
    renderSupervisor(r.jobs || []);
    show("screen-supervisor");
  } catch (err) {
    alert("Supervisor fetch failed: " + errText(err));
  }
}

function renderSupervisor(jobs) {
  const tbody = document.getElementById("supervisor-tbody");
  tbody.textContent = "";
  jobs.forEach(j => {
    const tr = document.createElement("tr");
    if ((j.escalations || 0) > 0 || j.status === "escalated") tr.classList.add("escalated");
    const cells = [
      j.job_id || "-",
      j.model || "-",
      j.build_year == null ? "-" : String(j.build_year),
      j.manual_id ? `${j.manual_id} Rev ${j.revision || "?"}` : "-",
      j.state || "-",
      j.status || "-",
      String(j.gate_events ?? 0),
      String(j.escalations ?? 0),
    ];
    cells.forEach(text => {
      const td = document.createElement("td");
      td.textContent = text;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

document.getElementById("nav-supervisor").addEventListener("click", openSupervisor);
document.getElementById("nav-back-from-supervisor").addEventListener("click", () => {
  // If we have an active job, resume where it is; otherwise home.
  if (state.jobId) renderNext().catch(() => show("screen-nameplate"));
  else show("screen-nameplate");
});
document.getElementById("nav-home-from-paused").addEventListener("click", () => {
  state.jobId = null;
  show("screen-nameplate");
});
document.getElementById("nav-home-from-done").addEventListener("click", () => {
  state.jobId = null;
  show("screen-nameplate");
});

// ---------- Boot -----------------------------------------------------------

show("screen-nameplate");
