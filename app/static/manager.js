const statusLabel = document.querySelector("#status");
const actionButtons = [...document.querySelectorAll("[data-action]")];
const display = document.querySelector("#display");
const message = document.querySelector("#message");
const logs = document.querySelector("#logs");
let busy = false;

function render(state) {
  const label = state.running ? "Game running" : "Game stopped";
  statusLabel.textContent = state.filesReady ? label : "Game files missing";
  statusLabel.classList.toggle("running", state.running);
  logs.textContent = state.logs || "No game output yet.";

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

  try {
    const response = await fetch(`/api/game/${action}`, {
      method: "POST",
      headers: {"X-Stronghold-Manager": "1"},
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
refresh();
