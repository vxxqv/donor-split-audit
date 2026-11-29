"use strict";

const MAX_BYTES = 32 * 1024 * 1024;
const PAGE_SIZE = 12;
const levels = { donor: "Donor", sample: "Sample", section: "Section", cell: "Cell" };
const roles = { train: "Train", validation: "Validation", test: "Test" };
const verdicts = { blocked: "Blocked", incomplete: "Incomplete", eligible: "Eligible" };
const findings = { crossing_found: "Crossing found", incomplete: "Incomplete", no_crossing_observed: "No crossing observed" };
const metrics = [
  ["resolved_rows", "Resolved rows"],
  ["unresolved_rows", "Unresolved rows"],
  ["distinct_keys", "Distinct identities"],
  ["repeated_keys", "Repeated identities"],
  ["additional_rows_for_repeated_keys", "Extra repeat rows"],
];
const count = new Intl.NumberFormat("en");
const el = (id) => document.getElementById(id);
const tabs = Array.from(document.querySelectorAll("#identity-tabs button"));
let active;
let levelKey = "donor";
let pageIndex = 0;
let loadVersion = 0;

function make(tag, value = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function text(value) {
  if (typeof value !== "string" || !value.trim() || value.length > 4096) {
    throw new Error("The receipt contains an invalid text field.");
  }
  return value;
}

function quantity(value) {
  if (!Number.isSafeInteger(value) || value < 0) throw new Error("The receipt contains an invalid count.");
  return value;
}

function record(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("The receipt contains a missing or malformed record.");
  }
  return value;
}

function readStatus(value, choices) {
  if (!Object.hasOwn(choices, value)) throw new Error("The receipt contains an unknown status.");
  return value;
}

function readCrossing(value) {
  if (!Array.isArray(value?.key) || value.key.length < 2 || !Array.isArray(value.witnesses) ||
      value.witnesses.length < 2 || value.witnesses.length > 3) {
    throw new Error("A crossing is missing its identity key or witnesses.");
  }
  return {
    key: value.key.map(text),
    witnesses: value.witnesses.map((entry) => {
      if (!Object.hasOwn(roles, entry?.role) || quantity(entry.first_line) < 2 || quantity(entry.rows) < 1) {
        throw new Error("A crossing contains an invalid partition or TSV line.");
      }
      return entry;
    }),
  };
}

function readFold(report, detailed) {
  const fold = record(report);
  const partitions = record(fold.partitions);
  const roleKeys = Object.keys(roles).filter((role) => Object.hasOwn(partitions, role));
  if (!roleKeys.includes("train") || !roleKeys.includes("test")) {
    throw new Error("A fold needs train and test partition records.");
  }
  for (const role of roleKeys) {
    const partition = record(partitions[role]);
    quantity(partition.rows);
    quantity(partition.unlabelled_rows);
    if (detailed) {
      for (const [label, rows] of Object.entries(record(partition.label_row_counts))) {
        text(label);
        quantity(rows);
      }
    }
  }
  const detail = record(fold.levels);
  for (const level of Object.keys(levels)) {
    const item = record(detail[level]);
    readStatus(item.status, findings);
    quantity(item.crossing_keys);
    const coverage = record(item.partitions);
    for (const role of roleKeys) {
      for (const [key] of metrics) quantity(coverage[role]?.[key]);
    }
    if (detailed) {
      if (!Array.isArray(item.crossings) || item.crossings.length !== item.crossing_keys) {
        throw new Error("The detailed receipt is missing crossing witnesses.");
      }
      item.crossings = item.crossings.map(readCrossing);
    }
  }
  readStatus(fold.status, verdicts);
  return { fold, roleKeys };
}

function readReport(payload) {
  let value;
  try {
    value = JSON.parse(payload.replace(/^\uFEFF/u, ""));
  } catch {
    throw new Error("This file is not valid JSON.");
  }
  if (value?.format_version !== 1 || !["detailed", "counts_only"].includes(value.mode)) {
    throw new Error("Expected a Donor Split Audit version 1 receipt.");
  }
  const policy = record(value.policy);
  if (!Array.isArray(policy.required_levels) || !policy.required_levels.length ||
      !policy.required_levels.every((level) => Object.hasOwn(levels, level)) ||
      !["study", "sample", "section"].includes(policy.cell_scope)) {
    throw new Error("The split policy is missing a required level or a valid cell scope.");
  }
  readStatus(value.status, verdicts);
  const detailed = value.mode === "detailed";
  const folds = Object.entries(record(value.folds)).map(([name, fold]) => {
    if (!detailed && !/^fold-[1-9][0-9]*$/u.test(name)) {
      throw new Error("Counts-only receipts use numbered fold names.");
    }
    return { name: text(name), ...readFold(fold, detailed) };
  });
  if (!folds.length) throw new Error("The receipt has no fold records.");
  const source = record(value.source);
  if (typeof source.sha256 !== "string" || !/^[0-9a-f]{64}$/u.test(source.sha256)) {
    throw new Error("The receipt is missing its export SHA-256 fingerprint.");
  }
  quantity(source.bytes);
  return { policy, detailed, status: value.status, folds, source };
}

function verdict(node, status, names) {
  node.textContent = names[status];
  node.dataset.status = status;
}

function currentFold() {
  return active?.folds[Number(el("fold-select").value)];
}

function showCoverage(item, roleKeys) {
  const header = make("thead");
  const partitions = make("tr");
  for (const label of ["Metric", ...roleKeys.map((role) => roles[role])]) {
    const cell = make("th", label);
    cell.scope = "col";
    partitions.append(cell);
  }
  header.append(partitions);
  const body = make("tbody");
  for (const [key, label] of metrics) {
    const row = make("tr");
    const heading = make("th", label);
    heading.scope = "row";
    row.append(heading);
    for (const role of roleKeys) {
      const value = item.partitions[role][key];
      row.append(make("td", count.format(value),
        key === "unresolved_rows" && value > 0 ? "unresolved" : ""));
    }
    body.append(row);
  }
  el("coverage").replaceChildren(header, body);
}

function showWitnesses(item) {
  const list = el("witness-list");
  const note = el("witness-note");
  const pages = el("witness-pages");
  const crossingCount = item.crossing_keys;
  const keyLabel = crossingCount === 1 ? "identity crosses" : "identities cross";
  pages.hidden = true;
  list.replaceChildren();
  if (!crossingCount) {
    note.textContent = item.status === "incomplete"
      ? "No crossing was observed among the resolved identities. See the unresolved row counts above."
      : "The receipt shows no crossings for this level.";
    return;
  }
  if (!active.detailed) {
    note.textContent = `${count.format(crossingCount)} ${keyLabel} partitions. Counts-only mode omits identity keys and TSV line witnesses.`;
    return;
  }
  note.textContent = `${count.format(crossingCount)} ${keyLabel} partitions. Each witness shows the first matching input line and the number of matching rows in that partition.`;
  const first = pageIndex * PAGE_SIZE;
  const current = item.crossings.slice(first, first + PAGE_SIZE);
  for (const entry of current) {
    const card = make("li", "", "witness");
    const identity = make("div", "", "identity");
    identity.setAttribute("aria-label", "Identity key");
    entry.key.forEach((piece, index) => {
      if (index) identity.append(make("span", "/"));
      identity.append(make("code", piece));
    });
    const matches = make("ul");
    for (const match of entry.witnesses) {
      const line = make("li");
      line.append(make("strong", roles[match.role]),
        document.createTextNode(` · TSV line ${count.format(match.first_line)} · ${count.format(match.rows)} ${match.rows === 1 ? "row" : "rows"}`));
      matches.append(line);
    }
    card.append(identity, matches);
    list.append(card);
  }
  pages.hidden = crossingCount <= PAGE_SIZE;
  el("witness-range").textContent = `Showing ${count.format(first + 1)}–${count.format(first + current.length)} of ${count.format(crossingCount)}`;
  el("previous").disabled = pageIndex === 0;
  el("next").disabled = first + PAGE_SIZE >= crossingCount;
}

function showLevel() {
  const selected = currentFold();
  if (!selected) return;
  const item = selected.fold.levels[levelKey];
  el("level-heading").textContent = `${levels[levelKey]} coverage`;
  el("level-note").textContent = active.policy.required_levels.includes(levelKey)
    ? "Required by this split policy."
    : "Reported for context.";
  verdict(el("level-status"), item.status, findings);
  showCoverage(item, selected.roleKeys);
  showWitnesses(item);
}

function showLabels(fold, roleKeys) {
  const cards = roleKeys.map((role) => {
    const article = make("article");
    const source = fold.partitions[role];
    article.append(make("h4", roles[role]));
    const items = make("ul");
    if (active.detailed) {
      for (const [name, rows] of Object.entries(source.label_row_counts)) {
        items.append(make("li", `${name} · ${count.format(rows)}`));
      }
    } else {
      items.append(make("li", `Total rows · ${count.format(source.rows)}`));
    }
    items.append(make("li", `Unlabelled rows · ${count.format(source.unlabelled_rows)}`));
    article.append(items);
    return article;
  });
  el("label-coverage").replaceChildren(...cards);
}

function showFold() {
  const selected = currentFold();
  if (!selected) return;
  const { fold, roleKeys } = selected;
  const summary = make("span", "", "verdict");
  verdict(summary, fold.status, verdicts);
  el("fold-verdict").replaceChildren(summary, document.createTextNode("Under the required levels"));
  showLabels(fold, roleKeys);
  selectLevel(levelKey);
}

function selectLevel(key, focus = false) {
  levelKey = key;
  for (const tab of tabs) {
    const selected = key === tab.dataset.level;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    if (selected) {
      el("level-details").setAttribute("aria-labelledby", tab.id);
      if (focus) tab.focus();
    }
  }
  pageIndex = 0;
  showLevel();
}

function showReport(report, source) {
  active = report;
  el("viewer-source").textContent = source;
  el("report-status").hidden = false;
  verdict(el("report-status"), report.status, verdicts);
  el("required-levels").textContent = report.policy.required_levels.map((key) => levels[key]).join(", ");
  el("cell-scope").textContent = report.policy.cell_scope === "study" ? "Study" : levels[report.policy.cell_scope];
  el("report-mode").textContent = report.detailed ? "Detailed" : "Counts only";
  el("counts-note").hidden = report.detailed;
  const options = report.folds.map(({ name }, index) => {
    const option = make("option", name);
    option.value = String(index);
    return option;
  });
  const select = el("fold-select");
  select.replaceChildren(...options);
  const matchingVerdict = report.folds.findIndex(({ fold }) => fold.status === report.status);
  select.selectedIndex = Math.max(0, matchingVerdict);
  const evidence = [["SHA-256", report.source.sha256], ["Bytes", count.format(report.source.bytes)]];
  if (report.detailed && typeof report.source.filename === "string") evidence.unshift(["Export", report.source.filename]);
  el("fingerprint").replaceChildren(...evidence.flatMap(([key, value]) => [make("dt", key), make("dd", value)]));
  for (const details of document.querySelectorAll(".footnote")) details.open = false;
  el("report").hidden = false;
  el("viewer-empty").hidden = true;
  levelKey = report.policy.required_levels[0];
  showFold();
}

function notice(message = "", error = false) {
  el("notice").textContent = message;
  el("notice").toggleAttribute("data-error", error);
}

el("open-report").addEventListener("click", () => el("receipt-file").click());
el("receipt-file").addEventListener("change", async (event) => {
  const input = event.currentTarget;
  const [file] = input.files;
  input.value = "";
  if (!file) return;
  const request = ++loadVersion;
  notice();
  try {
    if (file.size > MAX_BYTES) throw new Error("Choose a JSON receipt up to 32 MiB.");
    const report = readReport(await file.text());
    if (request === loadVersion) showReport(report, `Local receipt · ${file.name}`);
  } catch (error) {
    if (request === loadVersion) notice(error.message, true);
  }
});

async function loadExample(initial = false) {
  const request = ++loadVersion;
  el("open-example").disabled = true;
  notice();
  try {
    const response = await fetch("./examples/report.json", { credentials: "omit" });
    if (!response.ok) throw new Error("Example unavailable");
    const report = readReport(await response.text());
    if (request === loadVersion) showReport(report, "Worked example · synthetic benchmark splits");
  } catch {
    if (request === loadVersion && !initial) notice("The worked example could not be opened. Choose a local receipt to continue.", true);
  } finally {
    el("open-example").disabled = false;
  }
}

el("open-example").addEventListener("click", () => loadExample());
el("fold-select").addEventListener("change", showFold);
for (const tab of tabs) tab.addEventListener("click", () => selectLevel(tab.dataset.level));
el("identity-tabs").addEventListener("keydown", (event) => {
  const index = tabs.indexOf(event.target);
  if (index < 0) return;
  const keys = { ArrowLeft: -1, ArrowRight: 1, Home: -index, End: tabs.length - index - 1 };
  if (!Object.hasOwn(keys, event.key)) return;
  event.preventDefault();
  const next = (index + keys[event.key] + tabs.length) % tabs.length;
  selectLevel(tabs[next].dataset.level, true);
});
el("previous").addEventListener("click", () => { pageIndex -= 1; showLevel(); });
el("next").addEventListener("click", () => { pageIndex += 1; showLevel(); });
if (["http:", "https:"].includes(location.protocol)) loadExample(true);
