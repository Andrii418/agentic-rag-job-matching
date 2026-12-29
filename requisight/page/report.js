export const VERDICTS = ["found", "partly", "possible", "missing", "account", "unseen"];

export class Report {
  constructor(events = []) {
    this.title = "";
    this.lines = [];
    this.points = new Map();
    this.account = null;
    this.advice = null;
    this.note = null;
    this.done = false;
    for (const event of events) this.take(event);
  }

  take(event) {
    if (event.type === "offer") {
      Object.assign(this, { title: event.title, lines: event.lines });
      for (const row of event.requirements) {
        this.points.set(row.id, { ...row, state: "waiting", steps: [], proofs: [], seen: [], absent: [], reason: "" });
      }
    } else if (event.type === "step") {
      const point = this.points.get(event.id);
      point.steps.push(event);
      if (point.state === "waiting") point.state = "working";
    } else if (event.type === "verdict") {
      Object.assign(this.points.get(event.id), event, { state: event.verdict });
    } else if (event.type === "note") {
      this.note = event.code;
    } else if (event.type === "done") {
      this.done = true;
    } else {
      this[event.type] = event;
    }
  }

  count(verdict) {
    return [...this.points.values()].filter(({ state }) => state === verdict).length;
  }

  addition(id) {
    return this.advice?.add.find(({ point }) => point === id);
  }

  proof(number) {
    return this.advice.proofs[number - 1];
  }
}
