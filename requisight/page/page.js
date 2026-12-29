import { at, button, make } from "./dom.js";
import { additionsOf, letterOf, linesOf, offerOf, paint, plainOf, questionsOf } from "./paper.js";
import { Report } from "./report.js";
import { evidenceOf, Log, stepText } from "./screen.js";
import { choose, language, t } from "./texts.js";
import { hang, loosen, tie } from "./thread.js";

const LONGEST_OFFER = 20_000;
const LONGEST_LOGIN = 80;
const wide = matchMedia("(min-width: 1000px)");
const names = ["intro", "bench", "sheet", "tabs", "paper", "screen", "action"];
const [intro, bench, sheet, tabs, paper, screen, action] = names.map(at);
const typed = { offer: "", login: "", ...JSON.parse(sessionStorage.getItem("typed") ?? "{}") };

let mode = "example";
let report = new Report();
let current = null;
let tab = "offer";
let log = null;
let running = null;
let problem = "";
let agreed = false;

class Problem extends Error {}

const marks = () => [...paper.querySelectorAll(".mark")];
const stops = () => marks().filter((mark) => !mark.classList.contains("more"));

function enter(next, { asks, answers, lead = "", hint = "", label }) {
  mode = next;
  intro.dataset.mode = next;
  at("asks").textContent = asks;
  at("answers").textContent = answers;
  at("lead").textContent = lead;
  at("hint").textContent = hint;
  action.textContent = label;
}

function dock() {
  if (mode === "running" && !wide.matches) sheet.before(screen);
  else bench.append(screen);
}

function seat(mark) {
  const place = wide.matches ? null : mark.closest("li, p");
  if (!place) dock();
  else if (place.tagName === "LI") place.append(screen);
  else place.after(screen);
}

function select(mark, { quiet = false } = {}) {
  const before = mark.getBoundingClientRect().top;
  current = { mark, point: Number(mark.dataset.point), proof: Number(mark.dataset.proof ?? 0) };
  for (const other of marks()) other.removeAttribute("aria-current");
  mark.setAttribute("aria-current", "true");
  seat(mark);
  showEvidence();
  if (quiet) return;
  const { state, text } = report.points.get(current.point);
  at("spoken").textContent = `${t(state)}: ${text}`;
  if (!wide.matches) scrollBy(0, mark.getBoundingClientRect().top - before);
}

function forget() {
  current?.mark.removeAttribute("aria-current");
  current = null;
  loosen();
  dock();
}

function unselect() {
  const { mark } = current;
  forget();
  if (mode === "running") screen.replaceChildren(log.element);
  else screen.hidden = true;
  mark.focus({ preventScroll: true });
}

function walk(step) {
  const all = stops();
  const next = all[(all.indexOf(current.mark) + step + all.length) % all.length];
  select(next);
  next.scrollIntoView({ block: wide.matches ? "nearest" : "start", behavior: "smooth" });
}

function middle(code, row) {
  const height = code.clientHeight;
  const top = row.offsetTop - (height - row.offsetHeight) / 2;
  const first = [...code.children].find(({ offsetTop }) => offsetTop >= top);
  code.scrollTop = first === code.firstChild ? 0 : first.offsetTop;
}

function showEvidence() {
  const point = report.points.get(current.point);
  const all = stops();
  const held = [...screen.querySelectorAll("button")].indexOf(document.activeElement);
  const pick = (number) => {
    current.proof = number;
    showEvidence();
  };
  const place = { number: Math.max(0, all.indexOf(current.mark)) + 1, total: all.length };
  const evidence = evidenceOf(report, point, current.proof, { pick, walk, close: unselect, place });
  evidence.classList.toggle("over", mode === "running");
  screen.hidden = false;
  screen.replaceChildren(evidence);
  if (held >= 0) screen.querySelectorAll("button")[held]?.focus({ preventScroll: true });
  const [hit, code] = [evidence.querySelector(".hit"), evidence.querySelector(".code")];
  if (hit) middle(code, hit);
  tie(current.mark, hit ?? evidence.querySelector(".trail, .verdict"), point.state);
}

function filter(verdict) {
  const same = paper.dataset.only === verdict;
  if (same) delete paper.dataset.only;
  else paper.dataset.only = verdict;
  for (const choice of paper.querySelectorAll(".legend button")) {
    choice.setAttribute("aria-pressed", String(!same && choice.dataset.verdict === verdict));
  }
  const first = marks().find((mark) => mark.classList.contains(verdict));
  if (!same && first && wide.matches) select(first);
}

const PAGES = {
  offer: () => offerOf(report, filter),
  add: () => additionsOf(report),
  letter: () => letterOf(report),
  questions: () => questionsOf(report),
};

function drawTabs() {
  const present = Object.keys(PAGES).filter((name) => name === "offer" || report.advice?.[name].length);
  tabs.hidden = present.length < 2;
  tabs.setAttribute("aria-label", t("tabs"));
  paper.role = tabs.hidden ? null : "tabpanel";
  const choices = present.map((name) => {
    const choice = button("", t(`tab_${name}`), () => turn(name));
    choice.id = `tab-${name}`;
    choice.role = "tab";
    choice.dataset.tab = name;
    choice.tabIndex = name === tab ? 0 : -1;
    choice.setAttribute("aria-controls", "paper");
    choice.setAttribute("aria-selected", String(name === tab));
    return choice;
  });
  tabs.replaceChildren(...choices);
  paper.setAttribute("aria-labelledby", `tab-${tab}`);
}

function drawPaper(look = "") {
  delete paper.dataset.only;
  paper.className = `paper ${tab} ${look}`;
  paper.replaceChildren(...PAGES[tab]());
  if (tab === "offer" && report.note) paper.querySelector(".legend").after(make("p", "note", t(report.note)));
  marks().forEach((mark, number) => mark.style.setProperty("--turn", number));
}

function drawReport() {
  const kept = marks().find((mark) => Number(mark.dataset.point) === current?.point) && current.point;
  forget();
  drawTabs();
  drawPaper("fresh");
  const again = marks().find((mark) => Number(mark.dataset.point) === kept);
  const first = marks().find((mark) => mark.classList.contains("found")) ?? marks()[0];
  if (again ?? (wide.matches && first)) select(again ?? first, { quiet: true });
  else screen.hidden = true;
}

function turn(name) {
  tab = name;
  forget();
  drawReport();
  const { left, width } = at(`tab-${name}`).getBoundingClientRect();
  tabs.scrollBy({ left: left + width / 2 - innerWidth / 2, behavior: "smooth" });
}

async function showExample() {
  running?.abort();
  enter("example", { asks: t("asks"), answers: t("answers"), lead: t("lead"), label: t("start") });
  tab = "offer";
  const events = await (await fetch(`example-${language()}.json`)).json();
  if (mode !== "example") return;
  report = new Report(events);
  current = null;
  at("hint").textContent = t("hint", report.account);
  drawReport();
}

function named(name, label, input) {
  Object.assign(input, { id: name, name, value: typed[name], required: true });
  input.addEventListener("input", () => {
    typed[name] = input.value;
    sessionStorage.setItem("typed", JSON.stringify(typed));
  });
  const text = make("label", "", label);
  text.htmlFor = name;
  return text;
}

function consent() {
  const box = Object.assign(make("input"), { type: "checkbox", required: true, checked: agreed });
  box.addEventListener("change", () => (agreed = box.checked));
  return make("label", "allowed", box, make("span", "", t("allowed")));
}

function showForm() {
  running?.abort();
  enter("form", { asks: t("form_asks"), answers: t("form_answers"), label: t("to_example") });
  forget();
  tab = "offer";
  tabs.hidden = true;
  paper.role = null;
  paper.removeAttribute("aria-labelledby");
  const offer = Object.assign(make("textarea"), { maxLength: LONGEST_OFFER, placeholder: t("offer_placeholder") });
  paper.className = "paper writing";
  paper.replaceChildren(named("offer", t("offer_label"), offer), offer);
  const login = Object.assign(make("input"), { maxLength: LONGEST_LOGIN, autocomplete: "off", spellcheck: false });
  login.setAttribute("autocapitalize", "none");
  const told = make("p", "problem", problem && t(problem));
  told.role = "alert";
  const more = make("a", "", t("data_link"));
  more.href = "#data";
  more.addEventListener("click", (event) => {
    event.preventDefault();
    at("data").scrollIntoView({ behavior: "smooth" });
  });
  const rows = [
    named("login", t("login_label"), login),
    make("div", "address", make("span", "", "github.com/"), login),
    consent(),
    told,
    Object.assign(make("button", "go", t("submit")), { type: "submit" }),
    make("p", "small", t("duration")),
    make("p", "small", `${t("data_short")} `, more, "."),
  ];
  screen.hidden = false;
  screen.replaceChildren(make("div", "asking", ...rows));
}

function showWork() {
  problem = "";
  enter("running", { asks: t("form_asks"), answers: t("running_answers"), label: t("stop") });
  report = new Report();
  forget();
  paper.className = "paper reading";
  paper.replaceChildren(...linesOf(plainOf(typed.offer)));
  log = new Log();
  screen.replaceChildren(log.element);
  log.add("told", t("log_offer"));
  log.add("told", t("log_code", { login: typed.login.trim() }));
}

function showReport() {
  const { login } = report.account;
  enter("report", { asks: t("form_asks"), answers: login, hint: t("read", report.account), label: t("again") });
  drawReport();
}

function refresh(id) {
  const point = report.points.get(id);
  for (const mark of paper.querySelectorAll(`[data-point="${id}"]`)) paint(mark, point.state);
  if (current?.point === id) showEvidence();
  return point;
}

const ON = {
  offer({ requirements }) {
    drawPaper();
    log.add("told", t("log_points", { number: requirements.length }));
  },
  account: (event) => log.add("told", t("log_read", event)),
  note: ({ code }) => log.add("told", t(code)),
  step: (event) => log.add("step", refresh(event.id).text, stepText(event)),
  verdict({ id }) {
    const { state, text } = refresh(id);
    log.add(state, text, t(state));
    if ([...report.points.values()].every(({ verdict }) => verdict)) log.add("told", t("log_advice"));
  },
};

function fail(code) {
  throw new Problem(code);
}

async function* events(order, signal) {
  const request = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(order),
    signal,
  };
  const response = await fetch("/api/analyses", request).catch(() => fail("offline"));
  if (!response.ok) fail("failed");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read().catch(() => fail("broken"));
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const line of lines) if (line) yield JSON.parse(line);
  }
}

async function analyse() {
  showWork();
  scrollTo({ top: 0, behavior: "smooth" });
  const stopper = new AbortController();
  running = stopper;
  try {
    for await (const event of events({ ...typed, language: language(), allowed: agreed }, stopper.signal)) {
      if (event.type === "problem") fail(event.code);
      report.take(event);
      ON[event.type]?.(event);
    }
    if (!report.done) fail("broken");
    showReport();
  } catch (error) {
    if (stopper.signal.aborted) return;
    problem = error instanceof Problem ? error.message : "failed";
    showForm();
    if (!(error instanceof Problem)) throw error;
  }
}

function translate() {
  document.documentElement.lang = language();
  document.title = t("page_title");
  document.querySelector('meta[name="description"]').content = t("description");
  at("languages").setAttribute("aria-label", t("language"));
  for (const element of document.querySelectorAll("[data-text]")) element.textContent = t(element.dataset.text);
  for (const choice of at("languages").children) {
    choice.setAttribute("aria-pressed", String(choice.lang === language()));
  }
}

const SHOW = { example: showExample, form: showForm, report: showReport };

const ACTIONS = {
  example: () => (location.hash = "own"),
  form: () => (location.hash = ""),
  running: showForm,
  report: showForm,
};

function route() {
  problem = "";
  if (location.hash === "#own") showForm();
  else showExample();
}

bench.addEventListener("submit", (event) => {
  event.preventDefault();
  analyse();
});

bench.addEventListener("click", (event) => {
  const mark = event.target.closest(".mark");
  if (!mark) return;
  event.preventDefault();
  if (mark === current?.mark && !wide.matches) unselect();
  else select(mark);
});

tabs.addEventListener("keydown", (event) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (!step) return;
  const all = [...tabs.children];
  const place = all.findIndex(({ dataset }) => dataset.tab === tab);
  turn(all[(place + step + all.length) % all.length].dataset.tab);
  at(`tab-${tab}`).focus({ preventScroll: true });
});

for (const choice of at("languages").children) {
  choice.addEventListener("click", () => {
    choose(choice.lang);
    translate();
    SHOW[mode]?.();
  });
}

action.addEventListener("click", () => ACTIONS[mode]());
addEventListener("hashchange", route);
wide.addEventListener("change", () => {
  if (current) select(current.mark, { quiet: true });
  else if (mode === "example" || mode === "report") drawReport();
  else dock();
});

translate();
hang(bench);
route();
