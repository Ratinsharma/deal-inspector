/* Roll-forward for the sample export. Same rules as scripts/inspect_pipeline.py:
   each currency on its own, untouched buckets stay "0", money keeps its cents. */
const ALIASES = {
  id: ["record id", "opportunity id", "deal id", "deal - id", "opp id", "id"],
  name: ["deal name", "opportunity name", "deal - title", "name", "title", "deal", "opportunity"],
  account: ["account name", "associated company (primary)", "associated company", "deal - organization", "company name", "organization", "company", "account"],
  owner: ["deal owner", "opportunity owner", "deal - owner", "owner name", "owner"],
  stage: ["deal stage", "stage", "deal - stage", "stage name"],
  status: ["deal - status", "status"],
  amount: ["amount", "deal - value", "deal value", "value", "acv", "arr"],
  currency: ["currency", "amount currency", "deal currency code", "deal currency", "currency iso code", "deal - currency of value", "opportunity currency"],
  close: ["close date", "expected close date", "deal - expected close date"],
  next_step: ["next step", "next steps"],
  next_date: ["next activity date", "next step date", "deal - next activity date", "next meeting"],
  last_activity: ["last activity date", "last activity", "deal - last activity date", "last contacted"],
  contacts: ["number of associated contacts", "number of contacts", "deal - people", "contact count", "contacts"],
  category: ["forecast category", "forecast category name", "forecast"],
};
const DATE_FIELDS = ["close", "next_date", "last_activity"];
const MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
const COMPARED = ["name", "account", "stage", "status", "amount", "currency", "close", "category", "owner"];
const ROLL_KEYS = ["opening", "new", "reopened", "won", "lost", "gone", "amount_changed", "currency_changed", "closing"];

function zero() {
  return { coef: 0n, exp: 0 };
}

function pow10(n) {
  let out = 1n;
  for (let i = 0; i < n; i += 1) out *= 10n;
  return out;
}

function align(a, b) {
  let ca = a.coef;
  let cb = b.coef;
  let ea = a.exp;
  let eb = b.exp;
  if (ea === eb) return [ca, cb, ea];
  if (ea > eb) return [ca * pow10(ea - eb), cb, eb];
  return [ca, cb * pow10(eb - ea), ea];
}

function add(a, b) {
  const [ca, cb, exp] = align(a, b);
  return { coef: ca + cb, exp };
}

function sub(a, b) {
  return add(a, { coef: -b.coef, exp: b.exp });
}

function fmt(d) {
  const neg = d.coef < 0n;
  const abs = neg ? -d.coef : d.coef;
  const sign = neg ? "-" : "";
  if (d.exp === 0) return sign + abs.toString();
  if (d.exp > 0) return sign + (abs * pow10(d.exp)).toString();
  const scale = -d.exp;
  let digits = abs.toString();
  if (digits.length <= scale) digits = digits.padStart(scale + 1, "0");
  return sign + digits.slice(0, -scale) + "." + digits.slice(-scale);
}

function parseDecimal(text) {
  const neg = text.startsWith("-");
  const body = neg ? text.slice(1) : text;
  if (!/^\d+(\.\d+)?$/.test(body)) return null;
  const sign = neg ? -1n : 1n;
  if (!body.includes(".")) return { coef: BigInt(body) * sign, exp: 0 };
  const [whole, frac] = body.split(".");
  return { coef: BigInt(whole + frac) * sign, exp: -frac.length };
}

function sameAmount(a, b) {
  if (a == null && b == null) return true;
  if (a == null || b == null) return false;
  const [ca, cb] = align(a, b);
  return ca === cb;
}

function worth(deal) {
  if (deal.amount == null || deal.amount.coef === 0n) return zero();
  return deal.amount;
}

function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  const src = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < src.length; i += 1) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"') {
        if (src[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else quoted = false;
      } else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      row.push(cell);
      cell = "";
    } else if (ch === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else if (ch !== "\r") cell += ch;
  }
  if (cell.length || row.length) {
    row.push(cell);
    rows.push(row);
  }
  while (rows.length && !rows[0].some((value) => value.trim())) rows.shift();
  return rows;
}

function decimalMark(values) {
  let comma = false;
  let point = false;
  let unsure = false;
  for (const value of values) {
    const v = value.replace(/[^\d.,]/g, "");
    if (v.includes(",") && v.includes(".")) {
      comma = comma || v.lastIndexOf(",") > v.lastIndexOf(".");
      point = point || v.lastIndexOf(".") > v.lastIndexOf(",");
    } else if (/,\d{1,2}$|\.\d{3}\.\d{3}/.test(v)) comma = true;
    else if (/\.\d{1,2}$|,\d{3},\d{3}/.test(v)) point = true;
    else if (/^\d{1,3}[.,]\d{3}$/.test(v)) unsure = true;
  }
  if (comma && point) throw new Error("The amount column mixes decimal styles.");
  if (comma) return "comma";
  if (point) return "point";
  if (unsure) return "unclear";
  return "point";
}

function parseAmount(value, mark) {
  const v = value.replace(/[^\d.,-]/g, "");
  if (!/\d/.test(v)) return null;
  if (mark === "unclear" && /^-?\d{1,3}[.,]\d{3}$/.test(v)) return false;
  const normal = mark === "comma" ? v.replace(/\./g, "").replace(",", ".") : v.replace(/,/g, "");
  return parseDecimal(normal);
}

function dateOrder(values) {
  let dmy = false;
  let mdy = false;
  let seen = false;
  for (const value of values) {
    const m = String(value).match(/^\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b/);
    if (!m) continue;
    seen = true;
    if (Number(m[1]) > 12) dmy = true;
    if (Number(m[2]) > 12) mdy = true;
  }
  if (dmy && mdy) throw new Error("The file mixes day-first and month-first dates.");
  if (dmy) return "dmy";
  if (mdy) return "mdy";
  if (seen) return "unclear";
  return "none";
}

function isoDate(year, month, day) {
  const y = Number(year);
  const m = Number(month);
  const d = Number(day);
  if (!y || m < 1 || m > 12 || d < 1 || d > 31) return false;
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return false;
  return String(y).padStart(4, "0") + "-" + String(m).padStart(2, "0") + "-" + String(d).padStart(2, "0");
}

function parseDate(value, order) {
  const text = value.trim();
  if (!text || text === "-" || text === "—" || text === "N/A" || text === "n/a") return null;
  let m = text.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/);
  if (m) return isoDate(m[1], m[2], m[3]);
  m = text.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b/);
  if (m) {
    if (order !== "dmy" && order !== "mdy") return false;
    const day = order === "dmy" ? m[1] : m[2];
    const month = order === "dmy" ? m[2] : m[1];
    const year = m[3].length === 2 ? String(2000 + Number(m[3])) : m[3];
    return isoDate(year, month, day);
  }
  m = text.match(/^(\d{1,2})[ -]([A-Za-z]{3})[a-z]*\.?,?[ -](\d{4})/);
  if (m) {
    const month = MONTHS.indexOf(m[2].toLowerCase());
    if (month < 0) return false;
    return isoDate(m[3], month + 1, m[1]);
  }
  m = text.match(/^([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})/);
  if (m) {
    const month = MONTHS.indexOf(m[1].toLowerCase());
    if (month < 0) return false;
    return isoDate(m[3], month + 1, m[2]);
  }
  return false;
}

function matchColumns(headers) {
  const lower = headers.map((header) => header.trim().toLowerCase());
  const columns = {};
  for (const [field, names] of Object.entries(ALIASES)) {
    for (const name of names) {
      const index = lower.indexOf(name);
      if (index !== -1) {
        columns[field] = index;
        break;
      }
    }
  }
  return columns;
}

function cell(row, columns, field) {
  if (!(field in columns) || columns[field] >= row.length) return "";
  return row[columns[field]].trim();
}

function comparedString(deal, field) {
  const value = deal[field];
  if (field === "amount") return value == null ? "None" : fmt(value);
  if (field === "close") return value == null ? "None" : String(value);
  return value == null ? "None" : String(value);
}

function removeDuplicates(deals) {
  const groups = new Map();
  for (const deal of deals) {
    if (!groups.has(deal.key)) groups.set(deal.key, []);
    groups.get(deal.key).push(deal);
  }
  const kept = [];
  const duplicates = [];
  for (const group of groups.values()) {
    if (group.length === 1) {
      kept.push(group[0]);
      continue;
    }
    const clash = COMPARED.filter((field) => new Set(group.map((deal) => comparedString(deal, field))).size > 1);
    if (clash.length) duplicates.push({ rule: "duplicate_conflict", deal: group[0].label });
    else {
      duplicates.push({ rule: "duplicate_same", deal: group[0].label });
      kept.push(group[0]);
    }
  }
  return { deals: kept, duplicates };
}

function loadBook(text) {
  const table = parseCsv(text);
  if (table.length < 2) throw new Error("no data rows");
  const headers = table[0];
  const columns = matchColumns(headers);
  if (!("stage" in columns) && !("status" in columns)) throw new Error("no stage or status column");
  const body = table.slice(1);
  const rawDateValues = [];
  const rawAmounts = [];
  for (const row of body) {
    for (const field of DATE_FIELDS) rawDateValues.push(cell(row, columns, field));
    rawAmounts.push(cell(row, columns, "amount"));
  }
  const order = dateOrder(rawDateValues);
  const mark = decimalMark(rawAmounts);
  const deals = [];
  body.forEach((row, index) => {
    if (!row.some((value) => value.trim())) return;
    const deal = {};
    for (const field of Object.keys(ALIASES)) deal[field] = cell(row, columns, field);
    deal.row = index + 2;
    for (const field of DATE_FIELDS) {
      const parsed = parseDate(deal[field], order);
      deal[field] = parsed === false ? null : parsed;
    }
    const rawAmount = deal.amount;
    const parsedAmount = parseAmount(rawAmount, mark);
    deal.amount = parsedAmount === false ? null : parsedAmount;
    const symbol = [...rawAmount].map((ch) => ({ "€": "EUR", $: "USD", "£": "GBP", "₹": "INR", "¥": "JPY" }[ch])).find(Boolean) || "";
    deal.currency = (deal.currency || "").toUpperCase() || symbol || "not stated";
    const stageText = deal.status + " " + deal.stage;
    if (/\bwon\b/i.test(stageText)) deal.state = "won";
    else if (/\blost\b/i.test(stageText)) deal.state = "lost";
    else deal.state = "open";
    const fallback = (deal.account + " / " + deal.name).replace(/^[\s/]+|[\s/]+$/g, "");
    deal.key = deal.id || fallback;
    deal.label = deal.id || deal.name || deal.account || "row " + deal.row;
    deals.push(deal);
  });
  return removeDuplicates(deals);
}

function totalAmount(deals) {
  let sum = zero();
  for (const deal of deals) if (deal.amount != null) sum = add(sum, deal.amount);
  return sum;
}

function totals(book) {
  const live = book.deals.filter((deal) => deal.state === "open");
  const currencies = [...new Set(live.map((deal) => deal.currency))].sort();
  const result = {};
  for (const currency of currencies) {
    const group = live.filter((deal) => deal.currency === currency);
    result[currency] = { open_deals: group.length, open_amount: fmt(totalAmount(group)) };
  }
  return result;
}

function movement(before, after) {
  const conflicted = new Set();
  for (const book of [before, after]) {
    for (const finding of book.duplicates) {
      if (finding.rule === "duplicate_conflict") conflicted.add(finding.deal);
    }
  }
  const old = new Map();
  const next = new Map();
  for (const deal of before.deals) if (!conflicted.has(deal.label)) old.set(deal.key, deal);
  for (const deal of after.deals) if (!conflicted.has(deal.label)) next.set(deal.key, deal);
  const lines = new Map();
  function line(currency) {
    if (!lines.has(currency)) {
      const blank = {};
      for (const key of ROLL_KEYS) blank[key] = zero();
      lines.set(currency, blank);
    }
    return lines.get(currency);
  }
  const keys = [...old.keys(), ...[...next.keys()].filter((key) => !old.has(key))];
  for (const key of keys) {
    const a = old.get(key) || null;
    const b = next.get(key) || null;
    if (a && a.state === "open") line(a.currency).opening = add(line(a.currency).opening, worth(a));
    if (b && b.state === "open") line(b.currency).closing = add(line(b.currency).closing, worth(b));
    if (a == null) {
      if (b.state === "open") line(b.currency).new = add(line(b.currency).new, worth(b));
      continue;
    }
    if (a.state === "open" && b == null) line(a.currency).gone = sub(line(a.currency).gone, worth(a));
    else if (a.state === "open" && b.state !== "open") line(a.currency)[b.state] = sub(line(a.currency)[b.state], worth(a));
    else if (a.state !== "open" && b && b.state === "open") line(b.currency).reopened = add(line(b.currency).reopened, worth(b));
    else if (a.state === "open") {
      if (a.currency !== b.currency) {
        line(a.currency).currency_changed = sub(line(a.currency).currency_changed, worth(a));
        line(b.currency).currency_changed = add(line(b.currency).currency_changed, worth(b));
      } else if (!sameAmount(a.amount, b.amount)) {
        line(b.currency).amount_changed = add(line(b.currency).amount_changed, sub(worth(b), worth(a)));
      }
    }
  }
  const forward = {};
  for (const currency of [...lines.keys()].sort()) {
    const src = lines.get(currency);
    const entry = {};
    for (const key of ROLL_KEYS) entry[key] = fmt(src[key]);
    let sum = zero();
    for (const key of ROLL_KEYS.slice(0, -1)) sum = add(sum, src[key]);
    entry.difference = fmt(sub(sum, src.closing));
    forward[currency] = entry;
  }
  return forward;
}

function inspectBooks(nowText, previousText) {
  const now = loadBook(nowText);
  const previous = loadBook(previousText);
  return { totals: totals(now), roll_forward: movement(previous, now) };
}

globalThis.inspectBooks = inspectBooks;

function esc(text) {
  return text.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

function inline(text) {
  return esc(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function renderRich(text) {
  const lines = text.split(/\r?\n/);
  let html = "";
  let list = [];
  let para = [];
  function flushList() {
    if (!list.length) return;
    html += "<ul>" + list.map((item) => "<li>" + inline(item) + "</li>").join("") + "</ul>";
    list = [];
  }
  function flushPara() {
    if (!para.length) return;
    html += "<p>" + inline(para.join(" ")) + "</p>";
    para = [];
  }
  for (const line of lines) {
    if (line.startsWith("- ")) {
      flushPara();
      list.push(line.slice(2));
    } else if (!line.trim()) {
      flushList();
      flushPara();
    } else {
      flushList();
      para.push(line);
    }
  }
  flushList();
  flushPara();
  return html;
}

function showExample(index) {
  const example = globalThis.EXAMPLES[index];
  document.getElementById("note-title").textContent = example.title;
  document.getElementById("note-file").textContent = example.file;
  document.getElementById("note-blurb").textContent = example.blurb;
  document.getElementById("note-body").textContent = example.input;
  document.getElementById("result-body").innerHTML = renderRich(example.output);
  document.querySelectorAll("[data-example]").forEach((button) => {
    const on = Number(button.dataset.example) === index;
    button.setAttribute("aria-selected", on ? "true" : "false");
  });
}

const ROLL_LABELS = {
  opening: "opening",
  new: "new",
  reopened: "reopened",
  won: "won",
  lost: "lost",
  gone: "gone",
  amount_changed: "amount changed",
  currency_changed: "currency changed",
  closing: "closing",
  difference: "difference",
};

function paint(report) {
  const currencies = Object.keys(report.roll_forward);
  const head = document.getElementById("roll-head");
  const body = document.getElementById("roll-body");
  head.replaceChildren();
  body.replaceChildren();
  const hr = document.createElement("tr");
  const corner = document.createElement("th");
  corner.scope = "col";
  corner.textContent = "";
  hr.append(corner);
  for (const currency of currencies) {
    const th = document.createElement("th");
    th.scope = "col";
    th.className = "num";
    th.textContent = currency;
    hr.append(th);
  }
  head.append(hr);
  for (const key of [...ROLL_KEYS, "difference"]) {
    const tr = document.createElement("tr");
    if (key === "difference") tr.className = "difference";
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = ROLL_LABELS[key];
    tr.append(th);
    for (const currency of currencies) {
      const td = document.createElement("td");
      td.className = "num";
      td.textContent = report.roll_forward[currency][key];
      tr.append(td);
    }
    body.append(tr);
  }
  const opens = document.getElementById("open-totals");
  opens.replaceChildren();
  for (const currency of Object.keys(report.totals)) {
    const card = document.createElement("article");
    const name = document.createElement("h3");
    name.textContent = currency;
    const amount = document.createElement("p");
    amount.className = "amount";
    amount.textContent = report.totals[currency].open_amount;
    const deals = document.createElement("p");
    deals.className = "deals";
    deals.textContent = report.totals[currency].open_deals + " open deals";
    card.append(name, amount, deals);
    opens.append(card);
  }
  const reconciled = currencies.every((currency) => report.roll_forward[currency].difference === "0.00");
  const stamp = document.getElementById("reconcile-stamp");
  stamp.textContent = reconciled ? "Each column reconciles. Difference 0.00." : "A column does not reconcile. Difference is not 0.00.";
  stamp.className = reconciled ? "stamp ok" : "stamp bad";
}

async function readExport(name, embedded) {
  try {
    const response = await fetch("data/" + name);
    if (response.ok) return await response.text();
  } catch (error) {
    /* file:// and a blocked fetch keep the embedded export */
  }
  return embedded;
}

async function start() {
  showExample(0);
  document.querySelectorAll("[data-example]").forEach((button) => {
    button.addEventListener("click", () => showExample(Number(button.dataset.example)));
  });
  const embedded = globalThis.PIPELINE_CSV;
  if (!embedded) return;
  paint(inspectBooks(embedded.now, embedded.previous));
  const now = await readExport("pipeline-2026-10-13.csv", embedded.now);
  const previous = await readExport("pipeline-2026-10-06.csv", embedded.previous);
  if (now !== embedded.now || previous !== embedded.previous) paint(inspectBooks(now, previous));
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
}
