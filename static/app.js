let launching = false;
const state = {
  status: null,
  profiles: [],
  mods: [],
  jobs: [],
  modFilter: "all",
  profileQuery: "",
  modQuery: "",
  busy: false,
};

const el = (id) => document.getElementById(id);

let modLimit = 60;
let refreshVersion = 0;
let activityId = 0;
let activityTimer;
const modsVisible = () => el("tab-mods").classList.contains("active");
const installedModCount = status => status.active_mods_count + status.disabled_mods_count;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

function beginActivity(label) {
  const id = ++activityId;
  const start = performance.now();
  const section = el("activity");
  clearInterval(activityTimer);
  section.classList.remove("hidden");
  delete section.dataset.result;
  el("activity-label").textContent = label;
  el("activity-bar").hidden = false;
  el("activity-bar").removeAttribute("value");
  const tick = () => { el("activity-time").textContent = Math.floor((performance.now() - start) / 1000) + "s elapsed"; };
  tick();
  activityTimer = setInterval(tick, 500);
  return {
    step(text) { if (id === activityId) el("activity-label").textContent = text; },
    finish(text, kind = "ok") {
      if (id !== activityId) return;
      clearInterval(activityTimer);
      tick();
      el("activity-label").textContent = (kind === "ok" ? "✓ " : "") + text;
      el("activity-bar").hidden = true;
      section.dataset.result = kind;
      if (kind === "ok") setTimeout(() => { if (id === activityId) section.classList.add("hidden"); }, 8000);
    }
  };
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(message, kind = "ok") {
  const container = el("toast-container");
  const node = document.createElement("div");
  node.className = `toast ${kind}`;
  node.textContent = message;
  container.appendChild(node);
  setTimeout(() => node.remove(), 3800);
}

async function api(url, options = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Request failed (${resp.status})`);
  }
  return data;
}

function renderStatus() {
  const s = state.status;
  if (!s) return;

  const pill = el("game-process-pill");
  pill.title = s.process_check_error || "";
  pill.textContent = s.process_check_error ? "Process check unavailable" : s.minecraft_running ? "Game Running" : "Ready";
  pill.className = `status-pill ${(s.minecraft_running || s.process_check_error) ? "busy" : "idle"}`;

  el("stat-ram").textContent = s.total_ram_gb ? `${s.free_ram_gb} / ${s.total_ram_gb} GB` : "--";
  el("stat-disk").textContent = `${s.free_disk_gb} GB`;
  el("stat-mc-root").textContent = s.mc_root;
  el("stat-mc-root").title = s.mc_root;

  el("hero-enabled-count").textContent = s.active_mods_count;
  el("hero-disabled-count").textContent = s.disabled_mods_count;

  if (s.active_profile_name) {
    el("hero-active-name").textContent = s.active_profile_name;
    const pack = state.profiles.find(p => p.id === s.active_profile_id);
    el("hero-active-meta").textContent = pack ? `TLauncher · Minecraft ${pack.mc_version} · ${pack.loader}` : "";
  } else if (installedModCount(s) > 0) {
    el("hero-active-name").textContent = "Existing Minecraft mods";
    el("hero-active-meta").textContent = "Save current setup to keep these mods together as a profile.";
  } else {
    el("hero-active-name").textContent = "No active pack";
    el("hero-active-meta").textContent = "Choose a profile to load its mods.";
  }

  el("recovery-banner").classList.toggle("hidden", !s.recovery_required);
  el("restore-switch").disabled = state.busy || s.minecraft_running || Boolean(s.process_check_error);
  el("btn-turn-off-all").disabled = s.recovery_required || !s.active_profile_id || s.minecraft_running || Boolean(s.process_check_error);
  el("btn-launch").disabled = s.recovery_required || s.minecraft_running || Boolean(s.process_check_error) || launching || state.busy;
  el("btn-open-snapshot").disabled = s.recovery_required || Boolean(s.active_profile_id) || s.minecraft_running || Boolean(s.process_check_error);
  el("badge-profiles").textContent = state.profiles.length;
  el("badge-mods").textContent = installedModCount(s);
  el("btn-view-installed-mods").classList.toggle("hidden", !installedModCount(s) || modsVisible());
}

function profileLaunchStatus(profile) {
  const s = state.status;
  if (!s) return "Checking";
  if (s.recovery_required) return "Restore previous setup";
  if (s.process_check_error) return "Process check unavailable";
  if (s.minecraft_running) return "Close Minecraft";
  if (!s.tlauncher_installed) return "TLauncher missing";
  const loader = profile.loader.toLowerCase();
  const wanted = profile.tlauncher_version ? [profile.tlauncher_version.toLowerCase()]
    : ["forge", "fabric", "neoforge"].includes(loader) ? [loader + " " + profile.mc_version.toLowerCase()]
    : [loader, loader.replaceAll(" ", "-")];
  if (!s.tlauncher_versions?.some(v => wanted.includes(v.toLowerCase()))) return "Missing loader";
  if (!s.tlauncher_configured) return "Set up TLauncher first";
  return "Ready";
}

function renderProfiles() {
  const grid = el("profiles-grid");
  const q = state.profileQuery.trim().toLowerCase();
  const status = state.status;
  const currentName = "Current Minecraft setup";
  const showCurrent = status && !status.active_profile_id && installedModCount(status) > 0 &&
    currentName.toLowerCase().includes(q);
  const canSaveCurrent = status && !state.busy && !status.recovery_required &&
    !status.minecraft_running && !status.process_check_error;
  const filtered = state.profiles.filter(
    (p) =>
      p.name.toLowerCase().includes(q) ||
      p.mc_version.toLowerCase().includes(q) ||
      p.loader.toLowerCase().includes(q)
  );

  if (filtered.length === 0 && !showCurrent) {
    grid.innerHTML = q ? '<div class="glass-panel empty-state">No profiles match your search.</div>' : `
      <div class="glass-panel empty-state">
        <strong>No modpack profiles yet.</strong><br />
        Save your current setup or import a pack.
      </div>`;
    return;
  }

  const currentCard = showCurrent ? `
    <article class="glass-panel profile-card is-active">
      <div class="profile-top">
        <div>
          <h3 class="profile-title">${currentName}</h3>
          <div class="profile-details">Mods already in your Minecraft folder</div>
        </div>
      </div>
      <div class="profile-footer">
        <span>${status.active_mods_count} enabled · ${status.disabled_mods_count} disabled</span>
      </div>
      <div class="profile-launch">
        <button type="button" class="btn btn-ghost" data-current-action="mods">View mods</button>
        <button type="button" class="btn btn-ghost" data-current-action="save" ${canSaveCurrent ? "" : "disabled"}>Save as profile</button>
      </div>
    </article>` : "";

  grid.innerHTML = currentCard + filtered
    .map(
      (p) => {
        const readiness = profileLaunchStatus(p);
        return `
      <article class="glass-panel profile-card ${p.is_active ? "is-active" : ""}" data-profile-id="${escapeHtml(p.id)}">
        <div class="profile-top">
          <div>
            <h3 class="profile-title">${escapeHtml(p.name)}</h3>
            <div class="profile-details">Minecraft ${escapeHtml(p.mc_version)} / ${escapeHtml(p.loader)}</div>
          </div>
          <label class="toggle-switch" title="${p.is_active ? "Deactivate" : "Activate"}">
            <input type="checkbox" class="profile-toggle" data-id="${escapeHtml(p.id)}" aria-label="Activate ${escapeHtml(p.name)}" ${p.is_active ? "checked" : ""} ${state.busy || (state.status?.minecraft_running || state.status?.process_check_error || state.status?.recovery_required) ? "disabled" : ""} />
            <span class="toggle-track"><span class="toggle-thumb"></span></span>
          </label>
        </div>
        <div class="profile-footer">
          <span><strong class="profile-state">${p.is_active ? "Active" : "Stored"}</strong> / ${p.mod_count} mods / ${p.size_mb} MB</span>
          <button class="btn-delete" data-edit-id="${escapeHtml(p.id)}" ${state.busy || state.status?.recovery_required ? "disabled" : ""}>Edit</button>
          <button ${(state.busy || state.status?.minecraft_running || state.status?.process_check_error || state.status?.recovery_required) ? "disabled" : ""} class="btn-delete" data-delete-id="${escapeHtml(p.id)}" data-delete-name="${escapeHtml(p.name)}">Delete</button>
        </div>
        <div class="profile-launch">
          <button class="btn btn-ghost" data-launch-id="${escapeHtml(p.id)}" ${readiness !== "Ready" || state.busy || launching ? "disabled" : ""}>Switch &amp; open TLauncher</button>
          <span class="launch-readiness">${readiness}</span>
        </div>
      </article>`;
      }
    )
    .join("");
}

function renderMods() {
  if (!modsVisible()) return;
  const list = el("mods-list");
  const q = state.modQuery.trim().toLowerCase();
  const filtered = state.mods.filter((m) => {
    if (state.modFilter === "enabled" && !m.enabled) return false;
    if (state.modFilter === "disabled" && m.enabled) return false;
    if (q && !m.filename.toLowerCase().includes(q) && !m.display_name.toLowerCase().includes(q)) return false;
    return true;
  });

  el("more-mods").classList.toggle("hidden", filtered.length <= modLimit);
  el("mod-list-count").textContent = filtered.length > modLimit
    ? `Showing ${modLimit} of ${filtered.length} mods`
    : `${filtered.length} ${filtered.length === 1 ? "mod" : "mods"}`;
  if (filtered.length === 0) {
    const message = state.mods.length ? "No mods match this filter." : "No mod JARs found in this Minecraft folder.";
    list.innerHTML = `<div class="glass-panel empty-state">${message}</div>`;
    return;
  }

  list.innerHTML = filtered.slice(0, modLimit)
    .map(
      (m) => `
      <div class="glass-panel mod-row ${m.enabled ? "" : "disabled-mod"}">
        <div class="mod-info">
          <div class="mod-name" title="${escapeHtml(m.display_name)}">${escapeHtml(m.display_name)}</div>
          <div class="mod-file mono" title="${escapeHtml(m.filename)}">${escapeHtml(m.filename)} &middot; ${m.size_kb} KB</div>
        </div>
        <label class="toggle-switch" title="${m.enabled ? "Disable mod" : "Enable mod"}">
          <input type="checkbox" class="mod-toggle" data-filename="${escapeHtml(m.filename)}" ${m.enabled ? "checked" : ""} ${state.busy || (state.status?.minecraft_running || state.status?.process_check_error || state.status?.recovery_required) ? "disabled" : ""} />
          <span class="toggle-track"><span class="toggle-thumb"></span></span>
        </label>
      </div>`
    )
    .join("");
}

const jobBaselines = new Map();

function renderJobs() {
  const running = state.jobs.filter(j => j.status === "running");
  const banner = el("jobs-banner");
  banner.classList.toggle("hidden", !running.length);
  for (const id of jobBaselines.keys()) {
    if (!running.some(j => j.job_id === id)) jobBaselines.delete(id);
  }
  banner.innerHTML = running.map(j => {
    const now = performance.now();
    let base = jobBaselines.get(j.job_id);
    if (!base || base.total !== j.total || j.progress < base.count) {
      base = {time: now, count: j.progress, total: j.total};
      jobBaselines.set(j.job_id, base);
    }
    const moved = j.progress - base.count;
    const left = j.total - j.progress;
    const eta = moved > 0 && left > 0 && now - base.time >= 2000
      ? " · about " + Math.ceil(left * (now - base.time) / moved / 1000) + "s left in this stage" : "";
    const measurable = j.total > 0 && left > 0;
    const count = j.total > 0 ? ` · ${j.progress}/${j.total}` : "";
    return `<div><strong>${escapeHtml(j.name)}</strong> · ${escapeHtml(j.message)}${count}${eta}
      <progress class="import-progress" aria-label="Import progress" ${measurable ? `value="${j.progress}" max="${j.total}"` : ""}></progress></div>`;
  }).join("");
}

function selectTab(tab) {
  document.querySelectorAll(".nav-btn").forEach(btn => btn.classList.toggle("active", btn.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach(panel => panel.classList.toggle("active", panel.id === `tab-${tab}`));
}

async function refreshAll(profilesFromAction, modsFromAction) {
  const version = ++refreshVersion;
  const [status, profiles, mods, jobs] = await Promise.all([
    api("/api/status"), profilesFromAction ?? api("/api/profiles"),
    modsVisible() ? modsFromAction ?? api("/api/mods") : null, api("/api/jobs"),
  ]);
  if (version !== refreshVersion) return;
  Object.assign(state, {status, profiles, jobs});
  if (mods) state.mods = mods;
  renderStatus();
  renderProfiles();
  renderMods();
  renderJobs();
}

async function handleProfileToggle(id, enabled) {
  if (state.busy) return;
  state.busy = true;
  renderStatus();
  renderMods();
  renderProfiles();
  const activity = beginActivity(enabled ? "Checking Minecraft and switching profiles…" : "Checking Minecraft and storing the active profile…");
  try {
    const profiles = await api(`/api/profiles/${encodeURIComponent(id)}/toggle`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    });
    activity.step("Switch complete · refreshing dashboard…");
    await refreshAll(profiles);
    activity.finish(enabled ? "Profile switched on" : "Profile switched off");
  } catch (err) {
    activity.finish(err.message, "error");
    await refreshAll().catch(() => {});
  } finally {
    state.busy = false;
    renderStatus();
    renderMods();
    renderProfiles();
  }
}

async function handleModToggle(filename, enabled) {
  if (state.busy) return;
  state.busy = true;
  renderStatus();
  renderMods();
  renderProfiles();
  const activity = beginActivity("Updating " + filename + "…");
  try {
    const mods = await api("/api/mods/toggle", {
      method: "POST",
      body: JSON.stringify({ filename, enabled }),
    });
    await refreshAll(undefined, mods);
    activity.finish(`${filename} ${enabled ? "enabled" : "disabled"}`);
  } catch (err) {
    activity.finish(err.message, "error");
    await refreshAll().catch(() => {});
  } finally {
    state.busy = false;
    renderStatus();
    renderProfiles();
    renderMods();
  }
}

async function launchTLauncher(profileId) {
  if (launching || state.busy) return;
  launching = true;
  if (profileId) state.busy = true;
  const activity = beginActivity(profileId ? "Checking the pack and switching if ready…" : "Checking TLauncher…");
  el("btn-launch").textContent = "Checking TLauncher…";
  renderStatus();
  renderProfiles();
  renderMods();
  const query = profileId ? "?" + new URLSearchParams({profile_id: profileId}) : "";
  let launchMessage = "";
  try {
    const options = {method: "POST", headers: {"X-ModSwitch": "1"}};
    if (!profileId) options.signal = AbortSignal.timeout(15000);
    const result = await api("/api/tlauncher/open" + query, options);
    launchMessage = (result.switched ? "Pack switched. " : "") + result.message;
    if (profileId) await refreshAll();
    if (result.visible) {
      activity.finish(launchMessage);
      return;
    }
    const until = performance.now() + 30000;
    el("btn-launch").textContent = "Waiting for window…";
    activity.step(launchMessage + " Watching for its window for up to 30s…");
    let visible = false;
    while (performance.now() < until && !visible) {
      await delay(1000);
      visible = (await api("/api/tlauncher/window", {signal: AbortSignal.timeout(3000)})).visible;
    }
    if (visible) activity.finish(launchMessage + " TLauncher window detected.");
    else activity.finish(launchMessage + " No window detected after 30s. Check the taskbar or system tray.", "notice");
  } catch (err) {
    if (profileId) await refreshAll().catch(() => {});
    activity.finish([launchMessage, err.message].filter(Boolean).join(" "), "error");
  } finally {
    launching = false;
    if (profileId) state.busy = false;
    el("btn-launch").textContent = "Open TLauncher";
    renderStatus();
    renderProfiles();
    renderMods();
  }
}

function bindEvents() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectTab(btn.dataset.tab);
      renderStatus();
      if (modsVisible()) {
        el("mods-list").textContent = "Reading mod files…";
        refreshAll(state.status ? state.profiles : undefined).catch(err => showToast(err.message, "error"));
      }
    });
  });
  el("btn-view-installed-mods").addEventListener("click", () => el("nav-mods").click());

  document.querySelectorAll(".pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".pill-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.modFilter = btn.dataset.filter;
      renderMods();
    });
  });

  el("search-profiles").addEventListener("input", (e) => {
    state.profileQuery = e.target.value;
    renderProfiles();
  });

  el("more-mods").addEventListener("click", () => { modLimit += 60; renderMods(); });
  el("search-mods").addEventListener("input", (e) => {
    modLimit = 60;
    state.modQuery = e.target.value;
    renderMods();
  });

  el("profiles-grid").addEventListener("change", (e) => {
    if (e.target.classList.contains("profile-toggle")) {
      handleProfileToggle(e.target.dataset.id, e.target.checked);
    }
  });

  el("profiles-grid").addEventListener("click", async (e) => {
    const currentAction = e.target.closest("[data-current-action]")?.dataset.currentAction;
    if (currentAction === "mods") return el("nav-mods").click();
    if (currentAction === "save") return el("btn-open-snapshot").click();
    const launchBtn = e.target.closest("[data-launch-id]");
    if (launchBtn) return launchTLauncher(launchBtn.dataset.launchId);
    const editBtn = e.target.closest("[data-edit-id]");
    if (editBtn) {
      const profile = state.profiles.find(p => p.id === editBtn.dataset.editId);
      const dialog = el("edit-profile");
      dialog.dataset.profileId = profile.id;
      el("edit-name").value = profile.name;
      const choices = el("edit-version");
      const current = profile.tlauncher_version || `${profile.loader} / ${profile.mc_version}`;
      choices.replaceChildren(new Option(`Keep current: ${current}`, ""));
      for (const version of state.status?.tlauncher_versions ?? []) choices.add(new Option(version, version));
      el("edit-error").textContent = "";
      dialog.showModal();
      return;
    }
    const delBtn = e.target.closest("[data-delete-id]");
    if (!delBtn) return;
    const { deleteId, deleteName } = delBtn.dataset;
    if (!confirm(`Delete profile "${deleteName}" permanently?`)) return;
    try {
      await api(`/api/profiles/${encodeURIComponent(deleteId)}`, { method: "DELETE" });
      await refreshAll();
      showToast(`Deleted "${deleteName}"`);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  el("mods-list").addEventListener("change", (e) => {
    if (e.target.classList.contains("mod-toggle")) {
      handleModToggle(e.target.dataset.filename, e.target.checked);
    }
  });

  el("btn-turn-off-all").addEventListener("click", async () => {
    if (state.status?.active_profile_id) await handleProfileToggle(state.status.active_profile_id, false);
  });

  el("btn-launch").addEventListener("click", () => launchTLauncher());

  el("restore-switch").addEventListener("click", async () => {
    state.busy = true;
    renderStatus();
    const activity = beginActivity("Restoring the previous setup…");
    try {
      await api("/api/recovery/restore", {method: "POST"});
      await refreshAll();
      activity.finish("Previous setup restored");
    } catch (err) {
      activity.finish(err.message, "error");
    } finally {
      state.busy = false;
      renderStatus();
      renderProfiles();
      renderMods();
    }
  });

  el("cancel-edit").addEventListener("click", () => el("edit-profile").close());
  el("form-edit").addEventListener("submit", async event => {
    event.preventDefault();
    const dialog = el("edit-profile");
    const submit = event.submitter;
    submit.disabled = true;
    el("edit-error").textContent = "";
    try {
      const profiles = await api(`/api/profiles/${encodeURIComponent(dialog.dataset.profileId)}`, {
        method: "PATCH", body: JSON.stringify({
          name: el("edit-name").value,
          ...(el("edit-version").value ? { tlauncher_version: el("edit-version").value } : {}),
        }),
      });
      dialog.close();
      await refreshAll(profiles);
      showToast("Profile saved");
    } catch (err) {
      if (dialog.open) el("edit-error").textContent = err.message;
      else showToast(err.message, "error");
    } finally {
      submit.disabled = false;
    }
  });

  function enablePicker() {
    if (window.pywebview?.api?.choose_pack) el("native-browse").classList.remove("hidden");
  }
  window.addEventListener("pywebviewready", enablePicker);
  enablePicker();
  for (const [button, folder] of [["browse-file", false], ["browse-folder", true]]) {
    el(button).addEventListener("click", async () => {
      try {
        const path = await window.pywebview.api.choose_pack(folder);
        if (path) {
          candidates.value = "";
          el("import-path").value = path;
        }
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }
  const candidates = el("pack-candidates");
  candidates.addEventListener("change", () => { el("import-path").value = candidates.value; });
  el("btn-open-import").addEventListener("click", async () => {
    el("modal-import").classList.remove("hidden");
    candidates.replaceChildren(new Option("Looking for packs…", ""));
    try {
      const packs = await api("/api/import/candidates");
      candidates.replaceChildren(new Option(packs.length ? "Choose a downloaded pack…" : "No packs found in Downloads", ""));
      for (const pack of packs) candidates.add(new Option(pack.name, pack.path));
    } catch {
      candidates.replaceChildren(new Option("Scan unavailable · enter a path below", ""));
    }
  });
  el("btn-open-snapshot").addEventListener("click", async () => {
    const choices = el("snapshot-version");
    const hint = el("snapshot-version-hint");
    const save = el("save-snapshot");
    el("modal-snapshot").classList.remove("hidden");
    choices.replaceChildren(new Option("Checking installed versions…", ""));
    choices.disabled = save.disabled = true;
    hint.textContent = "";
    try {
      const { tlauncher_versions: versions } = await api("/api/status");
      choices.replaceChildren(new Option(versions.length ? "Choose a version" : "No installed versions found", ""));
      for (const version of versions) choices.add(new Option(version, version));
      choices.disabled = save.disabled = !versions.length;
      if (!versions.length) hint.textContent = "Install the version your mods use in TLauncher, then reopen this form.";
    } catch (err) {
      choices.replaceChildren(new Option("Could not load versions", ""));
      hint.textContent = err.message;
    }
  });

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => el(btn.dataset.close).classList.add("hidden"));
  });

  el("form-import").addEventListener("submit", async (e) => {
    e.preventDefault();
    const source_path = el("import-path").value.trim();
    const name = el("import-name").value.trim() || null;
    try {
      const job = await api("/api/import", {
        method: "POST",
        body: JSON.stringify({ source_path, name }),
      });
      el("modal-import").classList.add("hidden");
      el("form-import").reset();
      showToast(`Started importing "${job.name}"...`);
      state.jobs = [...state.jobs.filter(j => j.job_id !== job.job_id), job];
      if (job.status === "done") await refreshAll();
      if (job.status === "failed") showToast(job.error || "Import failed", "error");
      renderJobs();
      schedulePoll(200);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  el("form-snapshot").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/profiles/snapshot", {
        method: "POST",
        body: JSON.stringify({
          name: el("snapshot-name").value.trim(),
          tlauncher_version: el("snapshot-version").value,
        }),
      });
      el("modal-snapshot").classList.add("hidden");
      el("form-snapshot").reset();
      await refreshAll();
      showToast("Current .minecraft saved as toggleable profile");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

let pollTimer;
let pollActive = false;
function schedulePoll(ms) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, ms);
}
async function poll() {
  if (pollActive) return;
  pollActive = true;
  try {
    if (document.hidden || state.busy) return;
    const version = refreshVersion;
    const [status, jobs] = await Promise.all([api("/api/status"), api("/api/jobs")]);
    if (version !== refreshVersion || state.busy) return;
    const old = state.status;
    const ended = jobs.filter(j => j.status !== "running" && !state.jobs.some(prev => prev.job_id === j.job_id && prev.status === j.status));
    if (!old || ended.length || old.active_profile_id !== status.active_profile_id ||
        old.active_mods_count !== status.active_mods_count || old.disabled_mods_count !== status.disabled_mods_count) {
      await refreshAll();
      for (const j of ended) showToast(j.error || `Imported "${j.name}"`, j.error ? "error" : "ok");
    } else {
      state.status = status;
      state.jobs = jobs;
      renderStatus();
      renderJobs();
      if (old.minecraft_running !== status.minecraft_running || old.process_check_error !== status.process_check_error ||
          old.recovery_required !== status.recovery_required || old.tlauncher_installed !== status.tlauncher_installed ||
          old.tlauncher_configured !== status.tlauncher_configured ||
          JSON.stringify(old.tlauncher_versions) !== JSON.stringify(status.tlauncher_versions)) {
        renderProfiles();
        renderMods();
      }
    }
  } catch (err) {
    el("game-process-pill").textContent = "Offline · retrying";
  } finally {
    pollActive = false;
    schedulePoll(state.jobs.some(j => j.status === "running") ? 1000 : 12000);
  }
}

bindEvents();
const startup = beginActivity("Checking Minecraft and reading profiles…");
refreshAll().then(() => startup.finish("Dashboard ready"))
  .catch(err => startup.finish(err.message, "error"))
  .finally(() => schedulePoll(state.jobs.some(j => j.status === "running") ? 1000 : 12000));
document.addEventListener("visibilitychange", () => { if (!document.hidden) schedulePoll(0); });
