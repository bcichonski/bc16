// CPU window (#271). Only an open window receives state and snapshot messages.
"use strict";

function createCpuWindow() {
  const panel = $("cpu-panel");
  const values = $("cpu-values");
  const step = $("cpu-step");
  const run = $("cpu-run");
  const address = $("cpu-address");
  const error = $("cpu-error");
  let pendingRun = false;

  function requestSnapshot() {
    send({ type: "snapshot", view: "cpu" });
  }

  function showState(state) {
    const running = state.status === "running";
    $("cpu-running").hidden = !running;
    values.classList.toggle("dimmed", running);
    // Keep keyboard focus even during the running state between Run to and a stop.
    const disabled = state.status !== "paused" && state.status !== "wait";
    step.setAttribute("aria-disabled", String(disabled));
    run.setAttribute("aria-disabled", String(disabled));
    $("cpu-target").hidden = state.run_to == null;
    if (state.run_to != null) {
      pendingRun = false;
      $("cpu-stop").textContent = hex(state.run_to);
    }
  }

  function byte(value) {
    return value.toString(16).toUpperCase().padStart(2, "0");
  }

  function snapshot({ cpu, registers, flags, instruction }) {
    $("cpu-name").textContent = cpu;
    $("cpu-registers").replaceChildren(...Object.entries(registers).map(([name, value]) => {
      const field = document.createElement("span");
      field.textContent = name.toUpperCase().padEnd(3) + (name === "pc" ? hex(value) : byte(value));
      return field;
    }));
    $("cpu-flags").textContent = ["Z", "C", "N", "O"].map(name => name + "=" + flags[name]).join("  ");
    $("cpu-bytes").textContent = hex(instruction.address) + "  " + instruction.bytes.map(byte).join(" ");
    $("cpu-instruction").textContent = instruction.text;
    values.hidden = false;
  }

  function cancel() {
    pendingRun = false;
    if (!panel.hidden) send({ type: "run_to", address: null });
  }

  $("cpu-cancel").addEventListener("click", cancel);
  step.addEventListener("click", () => {
    if (!panel.hidden && step.ariaDisabled === "false") send({ type: "step" });
  });
  address.addEventListener("input", () => {
    error.hidden = true;
    address.removeAttribute("aria-invalid");
  });
  $("cpu-controls").addEventListener("submit", (event) => {
    event.preventDefault();
    if (panel.hidden || run.ariaDisabled !== "false") return;
    if (!/^(?:0x)?[0-9a-f]{1,4}$/i.test(address.value)) {
      error.hidden = false;
      address.setAttribute("aria-invalid", "true");
      return;
    }
    pendingRun = true;
    send({ type: "run_to", address: parseInt(address.value, 16) });
  });

  return {
    snapshot,
    open(state) {
      values.hidden = true;
      showState(state);
      requestSnapshot();
    },
    state(state) {
      showState(state);
      if (state.status !== "running") requestSnapshot();
    },
    close(state) {
      // The user can close before the worker acknowledges Run to.
      if (pendingRun || state.run_to != null) cancel();
    },
  };
}
