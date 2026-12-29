import { button, icon, link, make } from "./dom.js";
import { t } from "./texts.js";

function reasonOf({ state, reason, seen, absent }) {
  const parts = [reason];
  if (!reason && state !== "possible" && seen.length) parts.push(t("in_code", { names: seen.join(", ") }));
  if (absent.length) parts.push(t("no_trace", { names: absent.join(", ") }));
  const said = parts.filter(Boolean).join(" ");
  return said || (["missing", "possible", "account", "unseen"].includes(state) ? t(`because_${state}`) : "");
}

function codeOf({ code, start, line }) {
  const texts = code.map((row) => row.map(([, text]) => text).join(""));
  const indents = texts.filter((text) => text.trim()).map((text) => text.length - text.trimStart().length);
  const block = make("pre", "code");
  block.tabIndex = 0;
  block.setAttribute("aria-label", t("evidence"));
  code.forEach((row, index) => {
    let extra = Math.min(...indents, texts[index].length);
    const pieces = row.map(([kind, text]) => {
      const kept = text.slice(extra);
      extra = Math.max(0, extra - text.length);
      return kind ? make("span", kind, kept) : kept;
    });
    const element = make("span", start + index === line ? "row hit" : "row", ...pieces);
    element.dataset.line = start + index;
    block.append(element);
  });
  return block;
}

export function stepText({ action, text, found }) {
  const said = t(`step_${action}`, { text });
  return found === null ? said : `${said}, ${t("places", { found })}`;
}

function trailOf(point, account) {
  const rows = point.steps.map(stepText);
  if (point.absent.length) rows.push(t("trail_names", { names: point.absent.join(", ") }));
  if (account) rows.push(t("trail_files", account));
  const list = make("ol", "trail", ...rows.map((row) => make("li", "", row)));
  return [make("h4", "", t("trail")), list];
}

function filesOf(point, chosen, pick) {
  const row = make("div", "files");
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", t("files"));
  point.proofs.forEach(({ path, line }, number) => {
    const choice = button("", `${path.split("/").at(-1)}:${line}`, () => pick(number));
    choice.setAttribute("aria-pressed", String(number === chosen));
    row.append(choice);
  });
  return row;
}

export function evidenceOf(report, point, chosen, { pick, walk, close, place }) {
  const steps = make(
    "div",
    "walk",
    button("", icon("previous"), () => walk(-1)),
    make("span", "", t("position", place)),
    button("", icon("next"), () => walk(1)),
    button("shut", icon("close"), close),
  );
  for (const [child, key] of [[0, "previous"], [2, "next"], [3, "close"]]) {
    steps.children[child].setAttribute("aria-label", t(key));
  }
  const about = make("div", "about", make("p", "verdict", t(point.state)), make("h3", "", point.text));
  const reason = reasonOf(point);
  if (reason) about.append(make("p", "reason", reason));
  const parts = [make("div", "bar", make("span", "login", report.account?.login ?? ""), steps), about];
  const proof = point.proofs[chosen];
  if (proof) {
    const where = make("p", "path", link(proof.url, `${proof.repo}/${proof.path}`, icon("away")));
    where.append(make("span", "", t("line", proof)));
    parts.push(filesOf(point, chosen, pick), codeOf(proof), where);
  } else if (["missing", "working"].includes(point.state)) {
    parts.push(...trailOf(point, report.account));
  }
  const addition = report.addition(point.id);
  if (addition && point.state !== "found") {
    parts.push(make("div", "build", make("h4", "", t("build", addition)), make("p", "", addition.what)));
  }
  return make("div", `evidence ${point.state}`, ...parts);
}

export class Log {
  constructor() {
    this.started = performance.now();
    this.list = make("ol", "log");
    this.element = make("div", "running", this.list);
  }

  add(name, text, detail = null) {
    const seconds = Math.round((performance.now() - this.started) / 1_000);
    const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    this.list.append(make("li", name, make("time", "", time), make("p", "", text, detail && make("small", "", detail))));
    this.list.scrollTop = this.list.scrollHeight;
  }
}
