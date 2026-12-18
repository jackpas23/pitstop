// The browser walkthrough and the README recording use the same scenes.
const story = document.querySelector(".story");
const scenes = [...story.querySelectorAll(".scene")];
const back = story.querySelector("#back");
const next = story.querySelector("#next");
let index = 0;

function show(i) {
  index = i;
  scenes.forEach((scene, j) => { scene.hidden = i !== j; });
  const number = value => String(value).padStart(2, "0");
  story.querySelector("#frame").textContent = number(i + 1) + " / " + number(scenes.length);
  story.style.setProperty("--position", i / (scenes.length - 1));
  back.disabled = i === 0;
  next.textContent = i === scenes.length - 1 ? "Replay ↺" : "Next →";
}

story.querySelector(".story-controls").hidden = false;
back.addEventListener("click", () => show(Math.max(0, index - 1)));
next.addEventListener("click", () => show((index + 1) % scenes.length));
show(0);
