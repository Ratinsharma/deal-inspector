(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  };
  const clean = (text) => text.replace(/\*\*/g, "").trim();

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const dates = (text) => text.replace(/\d{4}-(\d\d)-(\d\d)/g, (_, m, d) => Number(d) + " " + MONTHS[m - 1]);

  // ---- The three saved reviews
  const deals = globalThis.EXAMPLES.map((example) => {
    const out = example.output;
    const head = out.match(/^\*\*Recommendation: ([^.]+)\. Product fit: ([^.;]+)([^*]*)\*\*\s*([^\n]+)/);
    const part = (name) => {
      const found = out.match(new RegExp("\\*\\*" + name + ":\\*\\* ([^\\n]+)"));
      return found ? found[1] : "";
    };
    const next = part("Next action").split(/\s*Proposed wording:\s*/);
    const crm = example.input.match(/CRM: ([^/]+) \/ ([^,]+), ([€$£][\d,]+)/);
    return { company: crm[1].trim(), amount: crm[3], call: head[1], fit: head[2], why: head[4], next: next[0], say: (next[1] || "").replace(/^“|”$/g, ""), input: example.input, output: out };
  });
  const HEADLINE = { Advance: "Move it forward", "Resolve a blocker": "Not ready. Fix this first" };

  deals.forEach((deal, i) => {
    const b = el("button", "btn");
    b.type = "button";
    b.id = "tab-" + i;
    b.setAttribute("role", "tab");
    b.setAttribute("aria-controls", "case");
    const words = el("span");
    words.append(el("b", "", deal.company), el("small", "", deal.amount + " a year"));
    b.append(words, el("i", deal.call === "Advance" ? "g" : ""));
    b.addEventListener("click", () => show(i));
    b.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      const to = (i + step + deals.length) % deals.length;
      show(to);
      $("tab-" + to).focus();
    });
    $("tabs").append(b);
  });

  function show(index) {
    const deal = deals[index];
    deals.forEach((_, i) => {
      $("tab-" + i).setAttribute("aria-selected", String(i === index));
      $("tab-" + i).tabIndex = i === index ? 0 : -1;
    });
    $("case").setAttribute("aria-labelledby", "tab-" + index);
    const notes = $("notes");
    notes.replaceChildren();
    deal.input.split("\n").forEach((line) => {
      if (line.startsWith("Inspect this")) return;
      const m = line.match(/^([A-Z][A-Za-z ]*?(?: \d{4}-\d\d-\d\d)?): (.+)$/) || [line, "Emails and notes", line];
      const words = dates(m[2]).replace(/^'|'$/g, "").replace(deal.company + " / ", "");
      const li = el("li");
      li.append(el("b", "", dates(m[1]).replace(/ (\d)/, ", $1")), el("span", "", words[0].toUpperCase() + words.slice(1)));
      notes.append(li);
    });
    $("state").className = "state rise" + (deal.call === "Advance" ? " g" : "");
    $("fit").textContent = "Product fit: " + deal.fit.toLowerCase();
    $("call").textContent = HEADLINE[deal.call] || deal.call;
    $("why").textContent = clean(deal.why);
    $("next").textContent = clean(deal.next).replace(/^Suggested owner (the rep|\w+), ([^:]+): (.)/, (_, who, when, first) => (who === "the rep" ? "The rep" : who) + ", " + when + ": " + first);
    $("say").replaceChildren();
    if (deal.say) $("say").append(el("p", "", "“" + deal.say + "”"));
    const full = $("full");
    full.replaceChildren();
    deal.output.split("\n").filter((line) => line.trim()).forEach((line) => {
      const p = el("p");
      line.replace(/^- /, "").split(/(\*\*[^*]+\*\*)/).forEach((bit) => p.append(bit.startsWith("**") ? el("b", "", clean(bit)) : document.createTextNode(bit)));
      full.append(p);
    });
  }

  // ---- The live pipeline
  const SIGN = { EUR: "€", GBP: "£", USD: "$" };
  const STEPS = [["opening", "Last week"], ["new", "New"], ["reopened", "Reopened"], ["won", "Won"], ["lost", "Lost"], ["gone", "Removed"], ["amount_changed", "Amount changed"], ["closing", "This week"]];
  const csv = globalThis.PIPELINE_CSV;
  const start = globalThis.loadBook(csv.now);
  const biggest = {};
  Object.keys(SIGN).forEach((currency) => {
    biggest[currency] = start.deals.filter((d) => d.currency === currency && d.state === "open" && d.amount)
      .sort((a, b) => Number(globalThis.formatMoney(b.amount)) - Number(globalThis.formatMoney(a.amount)))[0];
  });
  let currency = "EUR";
  const change = { EUR: 0, GBP: 0, USD: 0 };
  const money = (value, sign) => {
    const n = Number(value);
    return (n < 0 ? "−" : sign && n > 0 ? "+" : "") + SIGN[currency] + Math.abs(n).toLocaleString("en-IE", { maximumFractionDigits: 2 });
  };
  const short = (value, sign) => {
    const n = Number(value);
    const a = Math.abs(n);
    return (n < 0 ? "−" : sign && n > 0 ? "+" : "") + SIGN[currency] + (a >= 1e6 ? (a / 1e6).toFixed(2) + "m" : a >= 1e3 ? (a / 1e3).toFixed(1).replace(/\.0$/, "") + "k" : String(a));
  };

  function withChanges() {
    const lines = csv.now.split("\n");
    Object.keys(change).forEach((c) => {
      if (!change[c]) return;
      const deal = biggest[c];
      const at = lines.findIndex((line) => line.startsWith(deal.id + ","));
      const was = globalThis.formatMoney(deal.amount);
      const shown = Number(was).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      const now = (Number(was) + change[c]).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      if (!lines[at].includes(shown)) throw new Error("amount not found in the export");
      lines[at] = lines[at].replace(shown, now);
    });
    return lines.join("\n");
  }

  const wide = window.matchMedia("(min-width:701px)");
  function drawFlow() {
    const report = globalThis.inspectBooks(withChanges(), csv.previous);
    const r = report.roll_forward[currency];
    const steps = STEPS.filter(([key]) => key === "opening" || key === "closing" || Number(r[key]) !== 0);
    let run = 0;
    const spans = steps.map(([key, name]) => {
      const v = Number(r[key]);
      const total = key === "opening" || key === "closing";
      const from = total ? 0 : run;
      const to = total ? v : run + v;
      run = to;
      return { key, name, v, total, lo: Math.min(from, to), hi: Math.max(from, to) };
    });
    const top = Math.max(...spans.map((s) => s.hi));
    const floor = Math.min(...spans.filter((s) => !s.total).map((s) => s.lo), Number(r.opening), Number(r.closing));
    // The totals are far larger than the changes, so the axis is cut and the page says so.
    const base = Math.max(0, floor - (top - floor) * 0.9);
    const pct = (v) => Math.max(0, (v - base) / (top - base)) * 100;
    const chart = $("chart");
    chart.replaceChildren();
    chart.setAttribute("aria-label", "Pipeline change in " + currency + ": " + spans.map((s) => s.name + " " + money(s.v, !s.total)).join(", ") + ".");
    if (wide.matches) {
      const bars = el("div", "bars");
      const labs = el("div", "labs");
      spans.forEach((s) => {
        const col = el("div", s.total ? "tot" : s.key === "won" ? "won" : s.v < 0 ? "neg" : "");
        const bar = el("i");
        const scale = 0.88;
        bar.style.bottom = (s.total ? 0 : pct(s.lo) * scale) + "%";
        bar.style.height = (s.total ? pct(s.hi) * scale : (pct(s.hi) - pct(s.lo)) * scale) + "%";
        const label = el("em", "", short(s.v, !s.total));
        label.style.bottom = "calc(" + pct(s.hi) * scale + "% + 7px)";
        col.append(bar, label);
        bars.append(col);
        labs.append(el("span", "", s.name));
      });
      chart.append(bars, labs);
    } else {
      const list = el("div", "hbar");
      spans.forEach((s) => {
        const row = el("div", s.total ? "tot" : s.key === "won" ? "won" : s.v < 0 ? "neg" : "");
        const track = el("u");
        const bar = el("i");
        bar.style.left = (s.total ? 0 : pct(s.lo)) + "%";
        bar.style.width = (s.total ? pct(s.hi) : pct(s.hi) - pct(s.lo)) + "%";
        track.append(bar);
        row.append(el("span", "soft", s.name), el("b", "num", money(s.v, !s.total)), track);
        list.append(row);
      });
      chart.append(list);
    }
    chart.append(Object.assign(el("p", "small dim", "Bars start above zero, so the changes are easy to see."), { style: "margin-top:16px" }));
    const deal = biggest[currency];
    $("deal-name").textContent = deal.account + ", the largest open " + currency + " deal";
    $("deal-amt").textContent = money(Number(globalThis.formatMoney(deal.amount)) + change[currency]);
    $("less").textContent = "− " + SIGN[currency] + "10,000";
    $("more").textContent = "+ " + SIGN[currency] + "10,000";
    $("less").disabled = Number(globalThis.formatMoney(deal.amount)) + change[currency] <= 10000;
    $("undo").disabled = !change[currency];
    const off = Number(r.difference);
    $("diff").textContent = off === 0 ? "Balanced. Difference: " + SIGN[currency] + "0.00" : "Does not balance: " + money(r.difference);
    $("diff").parentNode.className = off === 0 ? "ok" : "warn";
    $("diff-note").textContent = "Last week plus every change equals this week, across " + report.totals[currency].open_deals + " open deals.";
    $("raw").textContent = JSON.stringify(report, null, 2);
    Array.from($("cur").children).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.c === currency)));
  }
  Object.keys(SIGN).forEach((c) => {
    const b = el("button", "btn", { EUR: "Euro", GBP: "Pound", USD: "Dollar" }[c]);
    b.type = "button";
    b.dataset.c = c;
    b.addEventListener("click", () => { currency = c; drawFlow(); });
    $("cur").append(b);
  });
  $("more").addEventListener("click", () => { change[currency] += 10000; drawFlow(); });
  $("less").addEventListener("click", () => { change[currency] -= 10000; drawFlow(); });
  $("undo").addEventListener("click", () => { change[currency] = 0; drawFlow(); });
  wide.addEventListener("change", drawFlow);
  show(2);
  drawFlow();
})();
