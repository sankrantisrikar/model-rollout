"use strict";
// Draws what the server computed. No decisions happen here.

const $ = (id) => document.getElementById(id);
const REPLAY = document.querySelector('meta[name="page-mode"]').content === "replay";
const STILL = matchMedia("(prefers-reduced-motion: reduce)").matches;
const POLICIES = { guarded: "Guarded (this project)", repeated: "Repeated z-test", fixed: "Fixed schedule, no guard" };
const GUARDS = { unsolved: "Unsolved questions", slow: "Slow or failed answers" };
const PROMOTED = 4, ROLLED_BACK = -1, PLAY_MS = 4500, WINDOW = 20;
const state = { scenario: "large", policy: "guarded", seed: 3, crash: false };
let options, benchmark, recording, result, cursor = 0, latestRequest = 0, animation = 0;

// ---------- data ----------
async function get(path) {
  if (REPLAY && path !== "replay.json") {
    if (!(path in recording.responses)) throw new Error("This recording does not include that rollout.");
    return recording.responses[path];
  }
  const response = await fetch(path);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || `The server answered ${response.status}.`);
  return body;
}

async function load(stopAt) {
  const request = ++latestRequest;
  cancelAnimationFrame(animation);
  document.body.dataset.state = "loading";
  $("problem").hidden = true;
  $("guide-next").disabled = $("play").disabled = true;
  try {
    const next = await get(`api/run?scenario=${state.scenario}&policy=${state.policy}&seed=${state.seed}&crash=${Number(state.crash)}`);
    if (request !== latestRequest) return false; // a newer choice replaced this one
    result = next;
    $("minute").max = lastMinute();
    $("lesson").textContent = scenario().lesson;
    renderLegend();
    renderLanes();
    play(0, stopAt ?? lastMinute());
  } catch (problem) {
    if (request !== latestRequest) return false;
    document.body.dataset.state = "error";
    $("problem").textContent = `${problem.message} Choose a version again, or restart with "make demo" if this continues.`;
    $("problem").hidden = false;
  }
  $("guide-next").disabled = $("play").disabled = false;
  return true;
}

function play(from, to) {
  cancelAnimationFrame(animation);
  if (STILL) return finish(to);
  document.body.dataset.state = "playing";
  $("play").textContent = "Pause";
  const began = performance.now(), length = PLAY_MS * Math.max(0.25, (to - from) / lastMinute());
  const frame = (now) => {
    const done = Math.min(1, Math.max(0, (now - began) / length));
    if (done === 1) return finish(to);
    show(Math.round(from + (to - from) * done));
    animation = requestAnimationFrame(frame);
  };
  animation = requestAnimationFrame(frame);
}

function finish(minute) {
  cancelAnimationFrame(animation);
  $("play").textContent = "Play";
  show(minute);
  document.body.dataset.state = "ready";
}

// ---------- text ----------
const lastMinute = () => result.minutes.share.length - 1;
const scenario = () => options.scenarios.find((s) => s.id === result.scenario);
const percent = (value, digits = 0) => `${(value * 100).toFixed(digits)}%`;
const count = (value) => Math.round(value).toLocaleString("en-US");
const decided = () => result.decisions.filter((d) => d.minute <= cursor);
const boundary = () => Math.log10(options.boundary);
const plural = (n, word) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function why(decision) {
  if (decision.reason.startsWith("worse: ")) {
    const guard = decision.reason.slice(7), { old, fresh } = rates(guard, decision.minute);
    return `${GUARDS[guard]}: ${percent(fresh)} on the new version, ${percent(old)} on the old one. `
      + (result.policy === "repeated" ? `The z-test read p below ${1 / options.boundary}.` : `Evidence passed ${options.boundary}×.`);
  }
  return { "within tolerance": "The new version is not worse by more than the tolerance.",
    "ran out of time": "No proof that it is safe, so the old version stays.", schedule: "The schedule said so. Nobody checked." }[decision.reason];
}

function rates(guard, minute) {
  const { votes, bad } = result.minutes[guard];
  const rate = (k) => (votes[minute][k] ? bad[minute][k] / votes[minute][k] : 0);
  return { old: rate(0), fresh: rate(1) };
}

// ---------- page ----------
function show(minute) {
  cursor = minute;
  $("minute").value = minute;
  $("minute-text").textContent = minute;
  renderStatus();
  renderVotes();
  renderEvents();
  drawShare();
  drawEvidence();
}

function renderStatus() {
  const last = decided().at(-1), share = result.minutes.share[cursor], exposed = result.minutes.exposed[cursor];
  const crash = result.crashes.find((c) => c.minute <= cursor && cursor <= c.back);
  const set = (word, status, reason) => {
    $("status").dataset.word = word;
    $("status").textContent = status;
    $("reason").textContent = reason;
  };
  const users = `${plural(exposed, "user")} got the new version.`;
  if (crash) return set("attention", `● Controller down. The router still sends ${percent(share)} to the new version`,
    "The rollback is already stored. The restarted controller will apply it.");
  if (last?.stage === ROLLED_BACK) return set("rolled back", `✕ Rolled back at minute ${last.minute}`, `${why(last)} ${users}`);
  if (last?.stage === PROMOTED) return set("promoted", `✓ Promoted at minute ${last.minute}`, why(last));
  if (!last) return set("running", "Shadow mode: nobody sees the new version", "It answers every question in secret. Only its speed and failures are checked, because nobody can rate an answer they never saw.");
  const alert = result.attention.find((a) => a.minute <= cursor);
  set("running", `Canary: ${percent(options.shares[last.stage])} of users on the new version`, alert ? `Attention: the questions have changed. ${users}` : users);
}

function renderLegend() {
  $("evidence-title").textContent = { guarded: "Evidence that the new version is worse",
    repeated: "p-value that the new version is worse, read every minute",
    fixed: "Evidence that the new version is worse (this policy ignores it)" }[result.policy];
  $("legend").replaceChildren(...Object.entries(GUARDS).map(([guard, label]) => {
    const item = element("span"), key = svg("svg", { width: 26, height: 8, "aria-hidden": true });
    key.append(svg("line", { x1: 0, x2: 26, y1: 4, y2: 4, class: `line ${guard}` }));
    item.append(key, label);
    return item;
  }));
}

function renderVotes() {
  const head = element("tr"), rows = [];
  head.append(...["", "Old version", "New version"].map((text) => element("th", text)));
  const row = (label, cells) => {
    const line = element("tr");
    line.append(element("td", label), ...cells.map((cell) => element("td", cell)));
    rows.push(line);
  };
  const cell = (guard, k) => {
    const votes = result.minutes[guard].votes[cursor][k];
    return votes ? `${percent(result.minutes[guard].bad[cursor][k] / votes, 1)} of ${count(votes)}` : "none yet";
  };
  for (const [guard, label] of Object.entries(GUARDS)) row(label, [cell(guard, 0), cell(guard, 1)]);
  $("votes").replaceChildren(head, ...rows);
  $("votes-note").textContent = `Each user votes once, with their first question of the canary. An "unsolved" vote is read ${WINDOW} minutes later, so late reports are treated the same for both versions.`;
}

function renderEvents() {
  const events = result.decisions.map((d) => [d.minute, d.stage === ROLLED_BACK ? "Rolled back" : d.stage === PROMOTED ? "Promoted to 100%"
    : `Share raised to ${percent(options.shares[d.stage])}`]);
  events.push(...result.attention.map((a) => [a.minute, `Attention: input drift ${a.value}, above 0.2. No decision depends on it`]));
  for (const c of result.crashes) events.push([c.minute, "Controller crashed after storing the change"], [c.back, "Controller restarted and applied it"]);
  events.sort((a, b) => a[0] - b[0]);
  const seen = events.filter(([minute]) => minute <= cursor);
  $("events").replaceChildren(...(seen.length ? seen : [[0, "Shadow mode started"]]).map(([minute, text]) => {
    const item = element("li");
    item.append(element("span", `Minute ${minute}`), element("b", text));
    return item;
  }));
}

function renderLanes() {
  const ends = Object.values(result.lanes).map((lane) => lane.decisions.at(-1).minute), length = Math.max(...ends) + 30;
  $("lanes").replaceChildren(...Object.keys(POLICIES).map((name) => {
    const lane = result.lanes[name], box = element("div", undefined, "lane"), track = element("div", undefined, "track");
    if (name === result.policy) box.setAttribute("aria-current", "true");
    lane.decisions.forEach((decision, k) => {
      if (decision.stage === ROLLED_BACK) return;
      const bar = element("i"), end = lane.decisions[k + 1]?.minute ?? length, share = options.shares[decision.stage];
      bar.style.left = percent(decision.minute / length, 2);
      bar.style.width = percent((end - decision.minute) / length, 2);
      bar.style.opacity = 0.2 + 0.8 * share;
      track.append(bar);
    });
    box.append(element("p", POLICIES[name], "name"), track, element("p", laneText(lane), "outcome"));
    return box;
  }));
}

function laneText(lane) {
  const end = lane.decisions.at(-1).minute, harmful = scenario().harmful;
  if (lane.ended === "promoted") {
    return harmful ? `✕ Promoted at minute ${end}. ${count(lane.exposed)} users got the worse version by minute 510.` : `✓ Promoted at minute ${end}.`;
  }
  if (lane.ended === "ran out of time") return "● No decision in time. The old version stays.";
  return harmful ? `✓ Rolled back at minute ${end}, after ${count(lane.exposed)} users got the worse version.` : `✕ Rolled back at minute ${end}, although the new version was fine.`;
}

function renderBenchmark() {
  const head = element("tr"), rows = [head], { seeds } = benchmark.settings;
  $("benchmark-title").textContent = `Not just one run: ${count(seeds)} simulated rollouts per row`;
  head.append(...["New version", "Policy", "Rolled back", "Promoted", "Minutes to detect, median (10th to 90th percentile)", "Users on the worse version, average"].map((text) => element("th", text)));
  const share = (r) => `${percent(r.rate, 1)} (${percent(r.low, 1)} to ${percent(r.high, 1)})`;
  for (const { title, harmful, policies } of Object.values(benchmark.scenarios)) {
    Object.keys(POLICIES).forEach((name, k) => {
      const p = policies[name], line = element("tr", undefined, k ? "" : "first"), time = p.minutes_to_detect;
      const wrong = harmful ? p.promoted : p.rolled_back, back = element("td", share(p.rolled_back)), up = element("td", share(p.promoted));
      if (wrong.rate > 0.05) (harmful ? up : back).className = "bad";
      line.append(element("td", title), element("td", POLICIES[name]), back, up,
        element("td", !harmful ? "" : time.median === undefined ? "never" : `${time.median} (${Math.round(time.p10)} to ${Math.round(time.p90)})`),
        element("td", harmful ? count(p.users_on_new.mean) : ""));
      rows.push(line);
    });
  }
  $("benchmark").replaceChildren(...rows);
  $("benchmark-note").textContent = "Saved benchmark on simulated traffic. In brackets after a share: its 95% interval. Bold red: the wrong decision in more than 5% of rollouts. Rollouts that ran out of time are in neither column.";
}

// ---------- charts ----------
const LEFT = 62, RIGHT = 14, TOP = 22, BOTTOM = 22;

function svg(tag, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function frame(holder, height, low, high, ticks, name) {
  const width = Math.max(280, holder.clientWidth), last = lastMinute();
  // Minute m lasts from m to m + 1. Votes are read and decisions are made at its end.
  const x = (minute) => LEFT + (width - LEFT - RIGHT) * minute / (last + 1);
  const y = (value) => TOP + (height - TOP - BOTTOM) * (high - Math.min(high, Math.max(low, value))) / (high - low);
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, height, role: "img", "aria-label": name });
  for (const [value, label] of ticks) {
    root.append(svg("line", { x1: LEFT, x2: width - RIGHT, y1: y(value), y2: y(value), class: "grid" }),
      svg("text", { x: LEFT - 8, y: y(value) + 4, "text-anchor": "end" }, label));
  }
  const step = last > 260 ? 60 : last > 130 && width < 600 ? 60 : 30;
  for (let minute = 0; minute <= last; minute += step) {
    root.append(svg("text", { x: x(minute), y: height - 5, "text-anchor": "middle" }, minute ? String(minute) : "0 min"));
  }
  holder.replaceChildren(root);
  return { root, x, y, width, bottom: height - BOTTOM };
}

function drawShare() {
  const shares = result.minutes.share, { root, x, y, bottom, width } = frame($("share-plot"), innerWidth < 600 ? 130 : 180, 0, 1,
    [[0, "0%"], [0.25, "25%"], [0.5, "50%"], [1, "100%"]], `Share of users on the new version over time. ${percent(shares[cursor])} at minute ${cursor}.`);
  const steps = (to) => {
    let path = `M${x(0)},${y(0)}`;
    for (let m = 0; m <= to; m++) path += `V${y(shares[m])}H${x(m + 1)}`;
    return `${path}V${y(0)}Z`;
  };
  const shadowEnd = result.decisions[0].minute + 1;
  root.prepend(svg("rect", { x: x(0), y: TOP, width: x(shadowEnd) - x(0), height: bottom - TOP, class: "shadow" }));
  root.append(svg("text", { x: x(shadowEnd / 2), y: y(0.5) + 4, "text-anchor": "middle", class: "strong" }, "Shadow"));
  root.append(svg("path", { d: steps(lastMinute()), class: "ghost" }), svg("path", { d: steps(cursor), class: "traffic" }));
  drawMarks(root, x, bottom, width, true);
}

function drawEvidence() {
  const limit = boundary(), zTest = result.policy === "repeated";
  const ticks = zTest ? [[0, "p = 1"], [1, "p = 0.1"]] : [[-1, "0.1×"], [0, "1×"], [1, "10×"]];
  const stop = Math.min(result.decisions.at(-1).minute, lastMinute()), to = Math.min(cursor, stop);
  const { root, x, y, bottom, width } = frame($("evidence-plot"), innerWidth < 600 ? 190 : 240, zTest ? 0 : -1.4, 2.3, ticks,
    `Evidence at minute ${cursor}: ${Object.keys(GUARDS).map((g) => `${GUARDS[g]} ${evidenceText(result.minutes[g].evidence[to])}`).join(", ")}. The boundary is ${zTest ? "p = 0.025" : "40×"}.`);
  root.append(svg("line", { x1: LEFT, x2: width - RIGHT, y1: y(limit), y2: y(limit), class: "boundary" }),
    svg("text", { x: LEFT + 6, y: y(limit) - 7, class: "end" }, result.policy === "fixed" ? "40× would roll back" : zTest ? "Roll back at p = 0.025" : "Roll back at 40×"));
  for (const guard of Object.keys(GUARDS)) {
    const values = result.minutes[guard].evidence;
    const path = (end) => "M" + values.slice(0, end + 1).map((value, m) => `${x(m + 1)},${y(value)}`).join("L");
    root.append(svg("path", { d: path(stop), class: `line faint ${guard}` }), svg("path", { d: path(to), class: `line ${guard}` }),
      svg("circle", { cx: x(to + 1), cy: y(values[to]), r: 5, class: `dot ${guard}` }));
  }
  drawMarks(root, x, bottom, width, false);
}

const evidenceText = (value) => (result.policy === "repeated" ? `p = ${(10 ** -value).toPrecision(2)}` : `${(10 ** value).toPrecision(2)}×`);

function drawMarks(root, x, bottom, width, named) {
  const last = decided().at(-1), alert = result.attention.find((a) => a.minute <= cursor);
  const crash = result.crashes.find((c) => c.minute <= cursor);
  const mark = (minute, className, textClass, text, anchor) => {
    root.append(svg("line", { x1: x(minute + 1), x2: x(minute + 1), y1: TOP - 4, y2: bottom, class: className }));
    if (named) root.append(svg("text", { x: x(minute + 1), y: TOP - 9, class: textClass, "text-anchor": anchor || (x(minute + 1) > width - 90 ? "end" : "middle") }, text));
  };
  if (alert) mark(alert.minute, "waitmark", "wait", "Drift: attention");
  if (last && (last.stage === ROLLED_BACK || last.stage === PROMOTED)) {
    const good = last.stage === PROMOTED ? " good" : "";
    mark(last.minute, `endmark${good}`, `end${good}`, crash ? "Stored, then crash" : good ? "Promoted" : "Rolled back", crash && "end");
    if (crash && crash.back <= cursor) mark(crash.back, "waitmark", "wait", "Restart", "start");
  }
  if (cursor < lastMinute()) root.append(svg("line", { x1: x(cursor + 1), x2: x(cursor + 1), y1: TOP, y2: bottom, class: "marker" }));
}

// ---------- guided demo ----------
const STEPS = [
  { set: { scenario: "healthy", seed: 43 }, stop: 28, title: "First, the new version answers in secret",
    text: "In shadow mode it sees every question, but users only get the old version's answer. That can reveal slow or failed answers. It cannot reveal wrong ones, because only an article that was shown gets feedback." },
  { set: { scenario: "healthy", seed: 43 }, title: "A good version earns its way to 100%",
    text: "It gets 5%, then 25%, then 50% of users. The evidence that it is worse never reaches the red line. It is promoted only when the votes show it is not worse by more than 3 points." },
  { set: { scenario: "healthy", seed: 43, policy: "repeated" }, title: "The common shortcut stops the same good version",
    text: () => `Same traffic, but an ordinary z-test read every minute. One unlucky dip below p = 0.025 is enough. We picked this run to show the mistake. It happens in ${percent(benchmark.scenarios.healthy.policies.repeated.rolled_back.rate)} of good rollouts, against ${percent(benchmark.scenarios.healthy.policies.guarded.rolled_back.rate, 1)} with our test.` },
  { set: { scenario: "large" }, title: "A bad version is stopped",
    text: () => `Two articles were mixed up in its training data. Reports take up to 20 minutes, so the evidence starts late, then climbs to the red line. ${count(result.lanes.guarded.exposed)} users got the bad version. On a fixed schedule it would have been ${count(result.lanes.fixed.exposed)}.` },
  { set: { scenario: "spike" }, title: "A slow version is caught faster",
    text: "The new version becomes slow at minute 70, in the middle of the canary. Slowness needs no user report, so the second guard sees it at once." },
  { set: { scenario: "drift" }, title: "Harder questions are not the new version's fault",
    text: "From minute 70 the questions change and both versions do worse. The page asks for attention, but nothing is rolled back. Users are compared with others from the same minute, so a hard hour hits both sides." },
  { set: { scenario: "large", crash: true }, title: "The controller crashes during the rollback",
    text: "The decision was stored, then the controller died before telling the router. For five minutes users still got the bad version. The restart reads the stored decision and finishes it." },
];
let step = 0;

function showStep(index) {
  step = index;
  const { set, stop, title, text } = STEPS[index];
  Object.assign(state, { policy: "guarded", seed: 3, crash: false }, set);
  $("guide").hidden = false;
  $("guide-count").textContent = `${REPLAY ? "Recorded replay. " : ""}Step ${index + 1} of ${STEPS.length}`;
  $("guide-title").textContent = title;
  $("guide-text").textContent = typeof text === "function" ? "" : text;
  $("guide-next").textContent = index + 1 < STEPS.length ? "Next" : "Finish";
  syncControls();
  load(stop).then((loaded) => { if (loaded && result && typeof text === "function") $("guide-text").textContent = text(); });
  const top = $("rollout").getBoundingClientRect().top + scrollY - (REPLAY ? $("replay-notice").offsetHeight : 0) - 8;
  scrollTo({ top, behavior: STILL ? "auto" : "smooth" });
  $("guide-title").focus({ preventScroll: true });
}

function closeGuide() {
  $("guide").hidden = true;
  $("guide-start").focus();
}

// ---------- controls ----------
function syncControls() {
  $("scenario").value = state.scenario;
  $("policy").value = state.policy;
  $("crash").checked = state.crash;
}

function option(value, text) {
  const node = element("option", text);
  node.value = value;
  return node;
}

function fillControls() {
  $("scenario").replaceChildren(...options.scenarios.map((s) => option(s.id, s.title)));
  $("policy").replaceChildren(...Object.entries(POLICIES).map(([key, name]) => option(key, name)));
  if (REPLAY) {
    $("redraw").disabled = true;
    $("redraw").title = "Not available in the recording. Run the app to draw new traffic.";
  }
}

function listen() {
  const change = (id, read) => $(id).addEventListener("change", (event) => {
    read(event.target);
    if (REPLAY) state.seed = 3; // the only seed recorded for every choice
    load();
  });
  $("controls").addEventListener("submit", (event) => event.preventDefault());
  change("scenario", (field) => { state.scenario = field.value; });
  change("policy", (field) => { state.policy = field.value; });
  change("crash", (field) => { state.crash = field.checked; });
  $("redraw").addEventListener("click", () => { state.seed = (state.seed + 1) % (options.max_seed + 1); load(); });
  $("minute").addEventListener("input", (event) => { if (result) finish(Number(event.target.value)); });
  $("play").addEventListener("click", () => {
    if (document.body.dataset.state === "playing") return finish(cursor);
    play(cursor >= lastMinute() ? 0 : cursor, lastMinute());
  });
  $("guide-start").addEventListener("click", () => showStep(0));
  $("guide-next").addEventListener("click", () => (step + 1 < STEPS.length ? showStep(step + 1) : closeGuide()));
  $("guide-close").addEventListener("click", closeGuide);
  for (const plot of document.querySelectorAll(".plot")) {
    const move = (event) => {
      if (!result) return;
      const box = plot.getBoundingClientRect(), place = (event.clientX - box.left - LEFT) / (box.width - LEFT - RIGHT);
      finish(Math.max(0, Math.round(Math.min(1, Math.max(0, place)) * (lastMinute() + 1)) - 1));
    };
    plot.addEventListener("pointerdown", (event) => { plot.setPointerCapture(event.pointerId); move(event); });
    plot.addEventListener("pointermove", (event) => { if (event.buttons) move(event); });
  }
  let resized;
  addEventListener("resize", () => { clearTimeout(resized); resized = setTimeout(() => result && show(cursor), 100); });
}

async function start() {
  try {
    if (REPLAY) {
      recording = await get("replay.json");
      $("replay-notice").textContent = `Recorded replay: a real run saved on ${recording.recorded_at.slice(0, 10)} at commit ${recording.commit}. No server is running.`;
      $("replay-notice").hidden = false;
    }
    [options, benchmark] = await Promise.all([get("api/options"), get("api/benchmark")]);
    fillControls();
    syncControls();
    renderBenchmark();
    listen();
    await load();
  } catch (problem) {
    document.body.dataset.state = "error";
    $("problem").textContent = `${problem.message} Restart with "make demo" and reload this page.`;
    $("problem").hidden = false;
  }
}

start();
