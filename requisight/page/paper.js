import { button, icon, make } from "./dom.js";
import { VERDICTS } from "./report.js";
import { t } from "./texts.js";

const SIGNED = new Set(["found", "partly", "missing", "possible"]);

export function paint(mark, state) {
  mark.classList.remove(...VERDICTS, "waiting", "working");
  mark.classList.add(state);
  mark.querySelector(".sign")?.remove();
  if (SIGNED.has(state)) mark.append(make("span", "sign", "\u2060", icon(state)));
}

export function markOf(point, text, proof = null) {
  const element = make("a", "mark", text);
  paint(element, point.state);
  element.href = `#point-${point.id}`;
  element.dataset.point = point.id;
  if (proof !== null) element.dataset.proof = proof;
  return element;
}

function markFor(report, number, text) {
  const { point, proof } = report.proof(number);
  return markOf(report.points.get(point), text, proof);
}

function legend(report, pick) {
  const present = VERDICTS.filter((verdict) => report.count(verdict));
  const row = make("p", "legend");
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", t("filters"));
  for (const verdict of present) {
    const choice = button(verdict, t(`short_${verdict}`), () => pick(verdict));
    choice.append(make("b", "", String(report.count(verdict))));
    choice.dataset.verdict = verdict;
    choice.setAttribute("aria-pressed", "false");
    row.append(choice);
  }
  return row;
}

function lineOf(report, { kind, parts }) {
  const content = parts.map(([text, id]) => (id === null ? text : markOf(report.points.get(id), text)));
  const quiet = parts.every(([, id]) => id === null);
  if (kind === "head") return make("h3", "", ...content);
  return make(kind === "item" ? "li" : "p", quiet ? "quiet" : "", ...content);
}

export function linesOf(rows) {
  const nodes = [];
  for (const row of rows) {
    if (row.tagName !== "LI") nodes.push(row);
    else if (nodes.at(-1)?.tagName === "UL") nodes.at(-1).append(row);
    else nodes.push(make("ul", "", row));
  }
  return nodes;
}

export function offerOf(report, pick) {
  const rows = report.lines.map((line) => lineOf(report, line));
  const placed = new Set(report.lines.flatMap(({ parts }) => parts.map(([, id]) => id)));
  const loose = [...report.points.values()].filter(({ id }) => !placed.has(id));
  if (loose.length) {
    rows.push(make("h3", "", t("loose")), ...loose.map((point) => make("li", "", markOf(point, point.text))));
  }
  return [make("h2", "", report.title || t("form_asks")), legend(report, pick), ...linesOf(rows)];
}

export function additionsOf(report) {
  const items = report.advice.add.map(({ point, repository, what }) => {
    const wanted = report.points.get(point);
    return make("li", "", markOf(wanted, wanted.text), make("p", "where", repository), make("p", "", what));
  });
  return [make("p", "aside", t("add_note")), make("ol", "additions", ...items)];
}

function addressOf(report, number) {
  const { point, proof } = report.proof(number);
  return report.points.get(point).proofs[proof].url;
}

export function letterOf(report) {
  const { letter } = report.advice;
  const rows = letter.map(({ text, proofs: [first, ...others] }) => {
    if (!first) return make("p", "", text);
    const row = make("p", "", markFor(report, first, text));
    for (const number of others) {
      const more = markFor(report, number, "+");
      more.classList.add("more");
      row.append("\u2060", more);
    }
    return row;
  });
  const plain = letter.map(({ text, proofs }) => {
    const addresses = proofs.map((number) => addressOf(report, number)).join(", ");
    return addresses ? text.replace(/[.!?]?$/, (end) => ` (${addresses})${end}`) : text;
  });
  const copy = button("quiet-button", t("copy"), async () => {
    await navigator.clipboard.writeText(plain.join(" "));
    copy.textContent = t("copied");
    setTimeout(() => (copy.textContent = t("copy")), 2_000);
  });
  return [make("p", "aside", t("letter_note")), ...rows, copy];
}

export function questionsOf(report) {
  const items = report.advice.questions.map(({ question, proof }) => make("li", "", markFor(report, proof, question)));
  return [make("p", "aside", t("questions_note")), make("ol", "questions", ...items)];
}

export function plainOf(text) {
  const rows = text.split("\n").map((row) => row.trim());
  return rows.filter(Boolean).map((row) => make("p", "", row));
}
