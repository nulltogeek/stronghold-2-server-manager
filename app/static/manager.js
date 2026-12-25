const statusLabel = document.querySelector("#status");
const actionButtons = [...document.querySelectorAll("[data-action]")];
const display = document.querySelector("#display");
const message = document.querySelector("#message");
const logs = document.querySelector("#logs");
const lanOptions = document.querySelector("#lan-options");
const computerLords = document.querySelector("#computer-lords");
const computerLordsNote = document.querySelector("#computer-lords-note");
const measureButton = document.querySelector("#measure");
const measurement = document.querySelector("#measurement");
let busy = false;
let measuring = false;
let gameWasRunning = null;

function render(state) {
  const label = state.running ? "Game running" : "Game stopped";
  statusLabel.textContent = state.filesReady ? label : "Game files missing";
  statusLabel.classList.toggle("running", state.running);
  logs.textContent = state.logs || "No game output yet.";
  if (gameWasRunning === null || gameWasRunning !== state.running) {
    computerLords.checked = state.computerLords;
  }
  gameWasRunning = state.running;
  lanOptions.disabled = busy || state.running || !state.lanToolsAvailable;
  computerLordsNote.textContent = state.lanToolsAvailable
    ? "Choose before starting the game."
    : "Requires the supported ModernDL v1.2 executable.";
  measureButton.disabled = measuring || state.measuring || !state.running || !state.lanToolsAvailable;

  for (const button of actionButtons) {
    button.disabled = busy || (button.dataset.action === "start" ? !state.filesReady || state.running : !state.running);
  }

  const frame = display.querySelector("iframe");
  if (state.running && !frame) {
    const screen = document.createElement("iframe");
    screen.title = "Stronghold 2 host screen";
    screen.src = "/desktop/";
    display.replaceChildren(screen);
  }
  if (!state.running && frame) {
    const placeholder = document.createElement("p");
    placeholder.textContent = "Start the game to open the host screen.";
    display.replaceChildren(placeholder);
  }
}

async function getStatus() {
  const response = await fetch("/api/status");
  if (!response.ok) throw new Error("Unable to read host status.");
  return response.json();
}

async function refresh() {
  if (!busy) {
    try {
      const state = await getStatus();
      if (!busy) render(state);
    } catch (error) {
      statusLabel.textContent = error.message;
      statusLabel.classList.remove("running");
    }
  }
  setTimeout(refresh, 2000);
}

async function control(action) {
  busy = true;
  const actions = {start: "Starting", stop: "Stopping", restart: "Restarting"};
  message.textContent = `${actions[action]} the game…`;
  for (const button of actionButtons) button.disabled = true;
  lanOptions.disabled = true;

  try {
    const headers = {"X-Stronghold-Manager": "1"};
    let body;
    if (action === "start") {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify({computerLords: computerLords.checked});
    }
    const response = await fetch(`/api/game/${action}`, {
      method: "POST",
      headers,
      body,
    });
    const state = await response.json();
    if (!response.ok) throw new Error(state.error || "Unable to control the game.");
    message.textContent = "";
    busy = false;
    render(state);
  } catch (error) {
    message.textContent = error.message;
  } finally {
    busy = false;
  }
}

for (const button of actionButtons) {
  button.addEventListener("click", () => control(button.dataset.action));
}

measureButton.addEventListener("click", async () => {
  measuring = true;
  measureButton.disabled = true;
  measurement.textContent = "Measuring the host over 30 seconds…";
  try {
    const response = await fetch("/api/lan/measure", {
      method: "POST",
      headers: {"X-Stronghold-Manager": "1"},
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Measurement failed.");
    measurement.textContent = [
      `${result.ticksPerSecond} simulation ticks/s · Scheduler setting ${result.lanRate}`,
      `${result.networkJobs} network jobs · ${result.networkWaitSamples}/${result.samples} samples waiting for network · ${result.stalledSeconds}/${result.seconds} seconds without a tick`,
      `${result.meanUpdateGapMs} ms between updates · ${result.meanStepsPerUpdate} steps/update · ${result.meanStepWorkMs} ms of step work`,
    ].join("\n");
  } catch (error) {
    measurement.textContent = error.message;
  } finally {
    measuring = false;
  }
});
refresh();
