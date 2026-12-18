// Local, illustrative answers. The demo never opens a shell or uploads files.
const rows = Array.from(document.querySelectorAll(".demo li"));
const advance = document.getElementById("advance");
let current = 0;
let saved = false;
const panel = document.querySelector(".demo");
const notes = document.createElement("div");
notes.className = "ledger";
notes.hidden = true;
for (const row of rows) {
  const note = document.createElement("div");
  note.textContent = row.dataset.answer;
  notes.append(note);
}
panel.insertBefore(notes, advance);

function showTask() {
  const row = rows[current];
  const clears = current === 1 ? "1 clear" : current + " clears";
  const done = current + Number(saved);
  document.getElementById("count").textContent = done + " done · " + clears;
  rows.forEach((item, i) => {
    const active = i === current && !saved;
    item.querySelector("span").textContent = i < done ? "Done" : active ? "Active" : "Pending";
    item.setAttribute("aria-current", active ? "step" : "false");
    item.toggleAttribute("data-done", i < done);
  });
  document.getElementById("file").textContent = row.dataset.file;
  document.getElementById("event").textContent = row.dataset.prompt;
  const answer = document.getElementById("answer");
  answer.textContent = row.dataset.answer;
  answer.hidden = !saved;
  panel.classList.toggle("saved", saved);
  const action = done === rows.length ? "Show all notes" : "Run /clear and continue";
  advance.firstChild.textContent = (saved ? action : "Show example answer") + " ";
}

advance.hidden = false;
advance.addEventListener("click", () => {
  if (saved && current === rows.length - 1 && notes.hidden) {
    panel.classList.add("complete");
    notes.hidden = false;
    advance.firstChild.textContent = "Replay demo ";
    return;
  }
  panel.classList.remove("complete");
  notes.hidden = true;
  if (saved) current = (current + 1) % rows.length;
  saved = !saved;
  showTask();
});
showTask();
for (const install of document.querySelectorAll(".install")) {
  const copy = install.querySelector("button");
  const command = install.querySelector("code");
  copy.hidden = false;
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(command.textContent);
      copy.textContent = "Copied";
    } catch {
      window.getSelection().selectAllChildren(command);
      copy.textContent = "Selected";
    }
    setTimeout(() => { copy.textContent = "Copy"; }, 2000);
  });
}

const tasks = document.getElementById("tasks");
const previous = document.getElementById("previous");
const fresh = document.getElementById("fresh");
const difference = document.getElementById("difference");
const savings = document.getElementById("savings");

function estimate() {
  const n = tasks.valueAsNumber;
  const jobs = n === 1 ? "1 task" : n + " tasks";
  const clears = n === 2 ? "1 automatic clear" : (n - 1) + " automatic clears";
  document.getElementById("total").textContent = jobs + " · " + clears;
  if (!previous.validity.valid || !fresh.validity.valid) {
    difference.textContent = "Enter whole numbers from 0 to 2,000,000.";
    return;
  }
  const delta = (n - 1) * (previous.valueAsNumber - fresh.valueAsNumber);
  const count = Math.abs(delta).toLocaleString("en-US");
  const direction = delta > 0 ? "fewer" : "more";
  const unit = Math.abs(delta) === 1 ? "token" : "tokens";
  difference.textContent = delta === 0 ? "No difference in this example"
    : `${count} ${direction} ${unit} across task starts`;
}
savings.addEventListener("input", estimate);
estimate();
savings.hidden = false;
