const select = document.querySelector("#video-select");
const fileInput = document.querySelector("#file-input");
const uploadButton = document.querySelector("#upload-button");
const analyzeButton = document.querySelector("#analyze-button");
const count = document.querySelector("#clip-count");
const player = document.querySelector("#player");
const results = document.querySelector("#results");
const exportButton = document.querySelector("#export-button");
const selectAll = document.querySelector("#select-all");
let clips = [];
let selectedUrls = new Set();
let active = -1;
let busy = false;
let exportBusy = false;
let pollTimer;

const $ = (selector) => document.querySelector(selector);
const formatTime = (seconds) => {
  const s = Math.floor(Number(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};
const formatSize = (bytes) => `${(bytes / 1024 / 1024).toFixed(1)} MB`;

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "请求失败");
  return data;
}

function status(message, kind = "") {
  $("#job-message").textContent = message;
  $("#job-status").className = `job-status ${kind}`;
}

function setBusy(value) {
  busy = value;
  analyzeButton.disabled = value || !select.value;
  uploadButton.disabled = value;
  select.disabled = value;
  count.disabled = value;
  updateAssembly();
}

function showVideo(url, name, detail) {
  if (!url) return;
  player.src = url;
  player.hidden = false;
  $("#empty-player").hidden = true;
  $("#empty-player").style.display = "none";
  $("#playing-name").textContent = name;
  $("#playing-detail").textContent = detail;
  player.load();
}

function chooseClip(index) {
  active = index;
  const clip = clips[index];
  showVideo(clip.url, `镜头 ${String(index + 1).padStart(2, "0")}`, `起点 ${formatTime(clip.start)} · ${Math.round(clip.duration)} 秒`);
  $("#stage-tag").textContent = "候选镜头";
  renderClips();
  player.play().catch(() => {});
}

function updateAssembly() {
  const selected = clips.filter((clip) => selectedUrls.has(clip.url));
  $("#selected-count").textContent = `已选 ${selected.length} 个片段`;
  selectAll.disabled = !clips.length || busy || exportBusy;
  selectAll.checked = !!clips.length && selected.length === clips.length;
  selectAll.indeterminate = selected.length > 0 && selected.length < clips.length;
  exportButton.disabled = !selected.length || busy || exportBusy;
}

function moveClip(index, direction) {
  const next = index + direction;
  if (next < 0 || next >= clips.length || busy) return;
  [clips[index], clips[next]] = [clips[next], clips[index]];
  if (active === index) active = next;
  else if (active === next) active = index;
  renderClips();
}

function resetClips() {
  clips = [];
  selectedUrls = new Set();
  active = -1;
  renderClips();
}

function renderClips() {
  $("#result-count").textContent = clips.length;
  results.replaceChildren();
  if (!clips.length) {
    const empty = document.createElement("div");
    empty.className = "results-empty";
    empty.textContent = "还没有候选镜头。先选择视频开始分析。";
    results.append(empty);
    updateAssembly();
    return;
  }
  clips.forEach((clip, index) => {
    const row = document.createElement("div");
    row.className = `result ${active === index ? "active" : ""}`;
    const number = document.createElement("span");
    number.className = "result-index";
    number.textContent = String(index + 1).padStart(2, "0");
    const checkbox = document.createElement("input");
    checkbox.className = "result-check";
    checkbox.type = "checkbox";
    checkbox.checked = selectedUrls.has(clip.url);
    checkbox.setAttribute("aria-label", `将风景镜头 ${index + 1} 加入成片`);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) selectedUrls.add(clip.url);
      else selectedUrls.delete(clip.url);
      updateAssembly();
    });
    const info = document.createElement("div");
    info.className = "result-main";
    const title = document.createElement("strong");
    title.textContent = `风景镜头 ${String(index + 1).padStart(2, "0")}`;
    const time = document.createElement("small");
    time.textContent = `${formatTime(clip.start)} 开始  ·  ${Math.round(clip.duration)} 秒`;
    info.append(title, time);
    const score = document.createElement("span");
    score.className = "result-score";
    score.textContent = `评分 ${Math.round(clip.score * 100)}`;
    const order = document.createElement("div");
    order.className = "order-actions";
    for (const [direction, symbol, label] of [
      [-1, "↑", "上移"], [1, "↓", "下移"],
    ]) {
      const move = document.createElement("button");
      move.type = "button";
      move.className = "icon-action";
      move.textContent = symbol;
      move.title = `${label}镜头`;
      move.disabled = busy || index + direction < 0 || index + direction >= clips.length;
      move.setAttribute("aria-label", `${label}风景镜头 ${index + 1}`);
      move.addEventListener("click", () => moveClip(index, direction));
      order.append(move);
    }
    const actions = document.createElement("div");
    actions.className = "result-actions";
    const play = document.createElement("button");
    play.type = "button";
    play.className = "icon-action";
    play.textContent = "▶";
    play.title = "预览片段";
    play.setAttribute("aria-label", `预览风景镜头 ${index + 1}`);
    play.addEventListener("click", () => chooseClip(index));
    const download = document.createElement("a");
    download.className = "icon-action";
    download.href = clip.url;
    download.download = `${String(index + 1).padStart(2, "0")}_candidate.mp4`;
    download.textContent = "↓";
    download.title = "下载片段";
    download.setAttribute("aria-label", `下载风景镜头 ${index + 1}`);
    actions.append(play, download);
    row.append(number, checkbox, info, score, order, actions);
    results.append(row);
  });
  updateAssembly();
}

async function refreshVideos(preferred) {
  const { videos } = await api("/api/videos");
  select.replaceChildren();
  if (!videos.length) {
    select.add(new Option("暂无视频，请从电脑添加", ""));
    $("#video-info").textContent = "视频只在这台电脑上处理";
    setBusy(busy);
    return;
  }
  for (const video of videos) {
    const option = new Option(video.name, video.name);
    option.dataset.url = video.url;
    option.dataset.size = video.size;
    select.add(option);
  }
  if (preferred && videos.some((item) => item.name === preferred)) select.value = preferred;
  previewSelected();
}

function previewSelected() {
  const selected = select.selectedOptions[0];
  if (!selected || !selected.value) return;
  $("#video-info").textContent = `${formatSize(Number(selected.dataset.size))} · 视频只在本机处理`;
  if (!clips.length) {
    showVideo(selected.dataset.url, selected.value, "原始录像 · 本地素材");
    $("#stage-tag").textContent = "原始素材";
  }
  setBusy(busy);
}

async function poll(jobId) {
  clearTimeout(pollTimer);
  try {
    const job = await api(`/api/jobs/${jobId}`);
    status(job.stage, job.state === "error" ? "error" : job.state === "running" ? "busy" : "");
    clips = job.clips;
    for (const clip of clips) selectedUrls.add(clip.url);
    renderClips();
    if (job.state === "running") {
      pollTimer = setTimeout(() => poll(jobId), 1200);
    } else {
      setBusy(false);
      if (job.state === "error") status(job.error || "处理失败", "error");
      else {
        $("#results-hint").textContent = "按 ▶ 预览，按 ↓ 保存";
        $("#stage-tag").textContent = "候选镜头";
        if (clips.length) chooseClip(0);
      }
    }
  } catch (error) {
    status(error.message, "error");
    setBusy(false);
  }
}

uploadButton.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];
  if (!file) return;
  if (file.size > 4 * 1024 ** 3) {
    status("视频不能超过 4 GB。", "error");
    return;
  }
  setBusy(true);
  status("正在添加视频，请稍等...", "busy");
  try {
    const data = await api("/api/upload", {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name), "Content-Type": "application/octet-stream" },
      body: file,
    });
    resetClips();
    await refreshVideos(data.name);
    status("视频已加入素材库，可以开始分析。");
  } catch (error) {
    status(error.message, "error");
  } finally {
    fileInput.value = "";
    setBusy(false);
  }
});

select.addEventListener("change", () => {
  resetClips();
  previewSelected();
});
count.addEventListener("input", () => { $("#count-value").value = count.value; });
analyzeButton.addEventListener("click", async () => {
  if (!select.value || busy) return;
  setBusy(true);
  resetClips();
  status("正在启动分析...", "busy");
  try {
    const job = await api("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video: select.value, count: Number(count.value) }),
    });
    poll(job.id);
  } catch (error) {
    status(error.message, "error");
    setBusy(false);
  }
});

selectAll.addEventListener("change", () => {
  selectedUrls = selectAll.checked
    ? new Set(clips.map((clip) => clip.url)) : new Set();
  renderClips();
});

async function pollExport(id) {
  try {
    const result = await api(`/api/exports/${id}`);
    $("#export-status").textContent = result.stage;
    if (result.state === "running") {
      setTimeout(() => pollExport(id), 1200);
    } else {
      exportBusy = false;
      updateAssembly();
      if (result.state === "error") {
        $("#export-status").textContent = result.error || "合成失败，请重试。";
      } else {
        showExport(result.url);
      }
    }
  } catch (error) {
    exportBusy = false;
    updateAssembly();
    $("#export-status").textContent = error.message;
  }
}

function showExport(url) {
  $("#export-result").hidden = false;
  $("#download-export").href = url;
  $("#preview-export").onclick = () => {
    showVideo(url, "GameScape 成片", "已选择片段 · 按设定顺序");
    $("#stage-tag").textContent = "成片预览";
    document.querySelector(".player-frame").scrollIntoView({ behavior: "smooth", block: "center" });
    player.play().catch(() => {});
  };
}

exportButton.addEventListener("click", async () => {
  if (busy || exportBusy) return;
  const selected = clips.filter((clip) => selectedUrls.has(clip.url));
  if (!selected.length) return;
  exportBusy = true;
  updateAssembly();
  $("#export-result").hidden = true;
  $("#export-status").textContent = "正在准备合成...";
  try {
    const result = await api("/api/exports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clips: selected.map((clip) => clip.url) }),
    });
    pollExport(result.id);
  } catch (error) {
    exportBusy = false;
    updateAssembly();
    $("#export-status").textContent = error.message;
  }
});

Promise.all([refreshVideos(), api("/api/recent"), api("/api/latest-export")])
  .then(([, recent, lastExport]) => {
    if (recent.clips.length) {
      clips = recent.clips;
      selectedUrls = new Set(clips.map((clip) => clip.url));
      renderClips();
      $("#results-hint").textContent = "上次分析结果 · 按 ▶ 预览";
    }
    if (lastExport.url) showExport(lastExport.url);
  })
  .catch((error) => status(error.message, "error"));
