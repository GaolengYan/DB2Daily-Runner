const $ = (id) => document.getElementById(id);

const usbStates = {
  ready: ["已连接", "USB 调试已开启并授权。", "good"],
  unauthorized: ["等待授权", "请解锁手机，并在手机上允许 USB 调试。", "warn"],
  offline: ["设备离线", "请解锁手机，检查连接或重新插拔数据线。", "warn"],
  disconnected: ["未检测到设备", "请接上 USB 数据线，并检查手机是否开启 USB 调试。", "warn"],
  multiple: ["检测到多台设备", "请只保留一台 USB 调试设备后重试。", "warn"],
  "missing-adb": ["ADB 不可用", "请确认电脑上可以运行 adb 命令。", "bad"],
  error: ["检测失败", "请检查 ADB 和 USB 连接。", "bad"],
};
const gameStates = {
  foreground: ["已打开 · 前台", "good"],
  background: ["已打开 · 后台", "warn"],
  closed: ["未打开", "warn"],
  unknown: ["等待设备", ""],
};
const jobStates = {
  idle: ["待运行", ""], running: ["运行中", "warn"],
  "waiting-wifi": ["等待 Wi-Fi", "warn"],
  success: ["已完成", "good"], failed: ["运行失败", "bad"],
};

let usbReady = false;
let game = "unknown";
let running = false;
let starting = false;
let after = 0;
const sweepNames = ["hunting", "goblin", "slime", "crystal"];
const sweepForm = $("sweep-form");
const sweepInputs = sweepNames.map((name) => sweepForm.elements.namedItem(name));
let sweepLimits;
let savingSweeps = false;

for (const input of sweepInputs) {
  const stepper = document.createElement("div");
  stepper.className = "stepper";
  input.before(stepper);
  stepper.append(input);
  for (const delta of [-1, 1]) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.delta = delta;
    button.textContent = delta < 0 ? "−" : "+";
    button.setAttribute("aria-label", `${input.labels[0].textContent}${delta < 0 ? "减少" : "增加"}一次`);
    button.addEventListener("click", () => {
      if (delta < 0) input.stepDown();
      else input.stepUp();
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    if (delta < 0) stepper.prepend(button);
    else stepper.append(button);
  }
}

function buttons() {
  $("launch").disabled = !usbReady || game === "foreground" || running || starting;
  $("run").disabled = !usbReady || running || starting ||
    (game !== "foreground" && !["login", "all", "daily-routine"].includes($("flow").value));
  $("flow").disabled = running || starting;
}

async function request(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}

async function refreshStatus() {
  try {
    const status = await request("/api/status");
    const [label, detail, tone] = usbStates[status.usb] || usbStates.error;
    usbReady = status.usb === "ready";
    game = status.game;
    $("usb-state").textContent = label;
    $("usb-state").dataset.tone = tone;
    $("usb-detail").textContent = detail;
    const [gameLabel, gameTone] = gameStates[game] || gameStates.unknown;
    $("game-state").textContent = gameLabel;
    $("game-state").dataset.tone = gameTone;
  } catch {
    usbReady = false;
    $("usb-state").textContent = "状态不可用";
    $("usb-state").dataset.tone = "bad";
    $("usb-detail").textContent = "正在重新连接本地面板。";
    $("game-state").textContent = "状态不可用";
    $("game-state").dataset.tone = "";
  }
  buttons();
}

function addLines(lines) {
  if (!lines.length) return;
  const log = $("log");
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 22;
  $("empty")?.remove();
  for (const line of lines) {
    const entry = document.createElement("div");
    entry.className = "entry";
    entry.dataset.level = line.level;
    const time = document.createElement("time");
    time.textContent = line.time;
    const message = document.createElement("span");
    message.textContent = line.message;
    entry.append(time, message);
    log.append(entry);
  }
  while (log.children.length > 500) log.firstElementChild.remove();
  if (follow) log.scrollTop = log.scrollHeight;
}

async function pollLogs() {
  try {
    const { job, lines } = await request(`/api/logs?after=${after}`);
    addLines(lines);
    if (lines.length) after = lines[lines.length - 1].id;
    running = job.state === "running";
    const [label, tone] = jobStates[job.state];
    $("job-state").textContent = label;
    $("job-lamp").dataset.tone = tone;
    $("server-state").textContent = "本地服务在线";
    $("server-lamp").dataset.tone = "good";
  } catch {
    after = 0;
    $("log").replaceChildren();
    $("server-state").textContent = "本地服务断开";
    $("server-lamp").dataset.tone = "bad";
  }
  buttons();
  setTimeout(pollLogs, running ? 450 : 900);
}

async function start(action) {
  starting = true;
  buttons();
  try {
    await request(`/api/action/${action}`, { method: "POST" });
    running = true;
  } catch (error) {
    addLines([{ time: new Date().toLocaleTimeString("zh-CN"), message: error.message, level: "error" }]);
  } finally {
    starting = false;
    buttons();
  }
}

async function pollDevice() {
  const now = new Date();
  const today = $("today");
  today.textContent = now.toLocaleDateString("zh-CN", { month: "long", day: "numeric", weekday: "long" });
  today.dateTime = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
  await refreshStatus();
  setTimeout(pollDevice, 2300);
}

function sweepMessage(text, tone = "") {
  $("sweep-message").textContent = text;
  $("sweep-message").dataset.tone = tone;
}

function sweepSettings() {
  if (!sweepLimits) return null;
  const values = sweepInputs.map((input) => input.valueAsNumber);
  const rice = values.slice(0, 3).reduce((sum, value) => sum + value, 0);
  const torch = values[3];
  const { riceLimit, torchLimit, resourcePerSweep } = sweepLimits;
  const fieldsValid = sweepInputs.every((input) => input.validity.valid);
  const valid = fieldsValid && rice <= riceLimit && torch <= torchLimit;
  for (const [group, selected, limit, unit] of [["rice", rice, riceLimit, "米饭"], ["torch", torch, torchLimit, "火把"]]) {
    const budget = $(`${group}-budget`);
    const meter = $(`${group}-meter`);
    const amount = Number.isFinite(selected) ? selected * resourcePerSweep : "—";
    budget.textContent = `${Number.isFinite(selected) ? selected : "—"} / ${limit} 次`;
    budget.title = `每次消耗 ${resourcePerSweep} ${unit}，最多 ${limit} 次。`;
    $(`${group}-cost`).textContent = `${amount} / ${limit * resourcePerSweep}`;
    budget.setAttribute("aria-label", `${unit}扫荡 ${budget.textContent}，用量 ${amount} / ${limit * resourcePerSweep}`);
    meter.max = limit;
    meter.value = Number.isFinite(selected) ? selected : 0;
    meter.dataset.tone = budget.dataset.tone = selected > limit || selected < 0 ? "bad" : "";
  }
  for (const input of sweepInputs) {
    input.previousElementSibling.disabled = input.valueAsNumber <= Number(input.min);
    input.nextElementSibling.disabled = input.valueAsNumber >= Number(input.max);
  }
  $("save-sweep").disabled = savingSweeps || !valid;
  return valid ? Object.fromEntries(sweepNames.map((name, index) => [name, values[index]])) : null;
}

async function loadSweepSettings() {
  try {
    const response = await request("/api/sweep-settings");
    sweepLimits = response;
    for (const input of sweepInputs) {
      input.max = input.name === "crystal" ? response.torchLimit : response.riceLimit;
      input.value = response.settings?.[input.name] ?? 0;
    }
    $("rice-fields").disabled = false;
    $("torch-fields").disabled = false;
    sweepSettings();
    sweepMessage(response.settings ? "已读取保存的次数。" : "尚未保存次数。");
  } catch (error) {
    sweepMessage(error.message, "bad");
  }
}

sweepForm.addEventListener("input", () => {
  const settings = sweepSettings();
  sweepMessage(settings ? "有未保存的更改。" : "请填写整数并检查两组资源上限。", settings ? "" : "bad");
});
sweepForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const settings = sweepSettings();
  if (!settings || savingSweeps) return;
  savingSweeps = true;
  sweepSettings();
  try {
    await request("/api/sweep-settings", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings),
    });
    const unchanged = JSON.stringify(sweepSettings()) === JSON.stringify(settings);
    sweepMessage(unchanged ? "已保存。下次运行每日结算时应用。" : "已保存上一次提交，当前仍有未保存的更改。", "good");
  } catch (error) {
    sweepMessage(error.message, "bad");
  } finally {
    savingSweeps = false;
    sweepSettings();
  }
});

$("launch").addEventListener("click", () => start("launch"));
$("run").addEventListener("click", () => start($("flow").value));
$("flow").addEventListener("change", buttons);
pollDevice();
pollLogs();
loadSweepSettings();
