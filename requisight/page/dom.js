export const at = (id) => document.getElementById(id);

export function make(tag, name = "", ...content) {
  const element = document.createElement(tag);
  if (name) element.className = name;
  element.append(...content.filter((part) => part !== null && part !== undefined));
  return element;
}

export function button(name, text, action) {
  const element = make("button", name, text);
  element.type = "button";
  element.addEventListener("click", action);
  return element;
}

export function link(url, ...content) {
  const element = make("a", "", ...content);
  Object.assign(element, { href: url, target: "_blank", rel: "noopener" });
  return element;
}

const SHAPES = {
  found: "M3 8.6 6.6 12 13 4.4",
  partly: "M3 8h10",
  missing: "M4 4l8 8M12 4l-8 8",
  possible: "M5.6 6.2a2.4 2.4 0 1 1 3.3 2.2c-.6.3-.9.7-.9 1.4M8 12.6v.1",
  previous: "M10 3 5 8l5 5",
  next: "m6 3 5 5-5 5",
  close: "M4 4l8 8M12 4l-8 8",
  away: "M6 3h7v7M13 3 4 12",
};

export function icon(name) {
  const space = "http://www.w3.org/2000/svg";
  const drawing = document.createElementNS(space, "svg");
  const line = document.createElementNS(space, "path");
  drawing.setAttribute("viewBox", "0 0 16 16");
  drawing.setAttribute("aria-hidden", "true");
  drawing.classList.add("icon");
  line.setAttribute("d", SHAPES[name]);
  drawing.append(line);
  return drawing;
}
