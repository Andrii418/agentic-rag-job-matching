const SPACE = "http://www.w3.org/2000/svg";
const wide = matchMedia("(min-width: 1000px)");
const drawing = document.createElementNS(SPACE, "svg");
const [under, across, start, end] = ["path", "path", "circle", "circle"].map((name) => {
  const shape = document.createElementNS(SPACE, name);
  drawing.append(shape);
  return shape;
});
let bench, mark, goal, waiting;

drawing.classList.add("thread");
drawing.setAttribute("aria-hidden", "true");
under.classList.add("under");
across.classList.add("across");
for (const path of [under, across]) path.setAttribute("pathLength", "1");
for (const dot of [start, end]) dot.setAttribute("r", "4");

function place() {
  waiting = 0;
  const paper = mark?.isConnected && goal?.isConnected && mark.closest(".paper");
  if (!paper || !wide.matches) {
    drawing.classList.add("loose");
    return;
  }
  const frame = bench.getBoundingClientRect();
  const from = [...mark.getClientRects()].at(-1);
  const to = goal.getBoundingClientRect();
  const edge = paper.getBoundingClientRect().right - frame.left;
  const height = Math.min(from.bottom, innerHeight) - frame.top;
  const [x, y] = [from.right - frame.left, from.bottom - frame.top - 1];
  const [goalX, goalY] = [to.left - frame.left, to.top + Math.min(to.height, 26) / 2 - frame.top];
  const bend = (goalX - edge) * 0.55;
  drawing.classList.toggle("loose", from.bottom < 0 || from.top > innerHeight || height < 0);
  under.setAttribute("d", `M${x} ${y}H${edge}`);
  across.setAttribute("d", `M${edge} ${y}C${edge + bend} ${y} ${goalX - bend} ${goalY} ${goalX} ${goalY}`);
  start.setAttribute("cx", edge);
  start.setAttribute("cy", y);
  end.setAttribute("cx", goalX);
  end.setAttribute("cy", goalY);
}

function soon() {
  waiting ||= requestAnimationFrame(place);
}

export function tie(from, to, verdict) {
  [mark, goal] = [from, to];
  drawing.setAttribute("class", `thread ${verdict}`);
  place();
  void drawing.getBoundingClientRect();
  drawing.classList.add("drawn");
}

export function loosen() {
  [mark, goal] = [null, null];
  drawing.setAttribute("class", "thread");
}

export function hang(area) {
  bench = area;
  bench.append(drawing);
  addEventListener("scroll", soon, { passive: true });
  new ResizeObserver(soon).observe(bench);
}
