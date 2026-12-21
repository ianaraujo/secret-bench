"use strict";

const $ = (id) => document.getElementById(id);
const name = (value) => String(value ?? "—").replaceAll("_", " ");
const seatNumber = (value) => value == null ? "—" : `Seat ${value}`;
const titleCase = (value) => value[0].toUpperCase() + value.slice(1);
const publicName = (value) => roster.get(value)?.name ?? seatNumber(value);
const seat = (value) => {
  const character = roster.get(value);
  if (!character) return seatNumber(value);
  if (character.role === "hitler") {
    return character.name === "Hitler" ? "Hitler (Fascist)" : `${character.name} · Hitler (Fascist)`;
  }
  return `${character.name} (${titleCase(character.role)})`;
};
let replay, step = 0, timer;
let roster = new Map();
let hasLegacyEvidence = false;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function details(title, data) {
  const element = node("details");
  element.append(node("summary", title), node("pre", JSON.stringify(data, null, 2)));
  return element;
}

function track(label, kind, total, filled, before) {
  const row = node("div", null, "track");
  row.append(node("strong", `${label} ${filled}/${total}`));
  for (let i = 1; i <= total; i++) {
    const on = i <= filled;
    const tile = node("span", on ? "●" : "○", `tile ${kind}${on ? " filled" : ""}`);
    if (on !== (i <= before)) tile.classList.add("changed");
    tile.setAttribute("aria-hidden", "true");
    row.append(tile);
  }
  return row;
}

function describeEvent(event) {
  switch (event.kind) {
    case "chancellor_nominated": return `${seat(event.government.president)} nominated ${seat(event.government.chancellor)}.`;
    case "election_revealed": {
      const votes = event.ballots.map((ballot) => `${seat(ballot.seat)}: ${ballot.yes ? "yes" : "no"}`).join(" · ");
      return `Government ${event.elected ? "elected" : "rejected"} — ${votes}`;
    }
    case "policy_enacted": return `${name(event.policy)} policy enacted (${event.source}).`;
    case "veto_requested": return `${seat(event.chancellor)} requested a veto.`;
    case "veto_resolved": return `Veto ${event.approved ? "approved" : "denied"} by ${seat(event.president)}.`;
    case "executive_action": return `${seat(event.president)}: ${name(event.power)}${event.target == null ? "" : ` → ${seat(event.target)}`}.`;
    default: return name(event.kind);
  }
}

function boardView(frame, previous) {
  const board = frame.board, before = previous.board;
  const pane = $("board");
  const phase = node("strong", `Round ${board.round_number} · ${name(board.phase)}`);
  if (board.phase !== before.phase || board.round_number !== before.round_number) phase.classList.add("changed");
  pane.replaceChildren(phase,
    track("Liberal", "liberal", 5, board.liberal_policy_count, before.liberal_policy_count),
    track("Fascist", "fascist", 6, board.fascist_policy_count, before.fascist_policy_count),
    track("Election tracker", "tracker", 3, board.election_tracker, before.election_tracker));
  const seats = node("div", null, "seats");
  for (const id of board.rotation) {
    const living = board.living_seats.includes(id);
    const office = (b) => b.presidential_candidate === id ? "P" : b.chancellor_candidate === id ? "C" : "";
    const label = `${seat(id)}${office(board) ? ` · ${office(board)}` : ""}${living ? "" : " · executed"}`;
    const card = node("span", label, living ? "seat" : "seat dead");
    if (hasLegacyEvidence) card.title = seatNumber(id);
    if (office(board) !== office(before) || living !== before.living_seats.includes(id)) card.classList.add("changed");
    seats.append(card);
  }
  pane.append(seats, node("p", "P: presidential candidate · C: chancellor candidate", "muted"));
  if (board.pending_power) pane.append(node("p", `Pending power: ${name(board.pending_power)}`));
  if (board.result) pane.append(node("p", `${board.result.winner} win · ${name(board.result.reason)}`));
  for (const event of frame.events.filter((event) => event.kind !== "message")) {
    pane.append(node("p", describeEvent(event)));
  }
}

function messages(pane, events, current = [], authorLabel = publicName) {
  pane.replaceChildren();
  for (const event of events.filter((event) => event.kind === "message")) {
    const message = node("article", null, current.includes(event) ? "message current" : "message");
    const line = node("p");
    line.append(node("strong", `${authorLabel(event.author)}: `), event.text);
    message.append(line, node("small", `Round ${event.round_number} · ${name(event.phase)}`, "muted"));
    pane.append(message);
  }
  if (!pane.childNodes.length) pane.append(node("p", "No public posts yet.", "muted"));
}

function namedEvidence(value) {
  if (Array.isArray(value)) return value.map(namedEvidence);
  if (value == null || typeof value !== "object") return value;
  const fields = ["seat", "president", "chancellor", "presidential_candidate", "chancellor_candidate",
    "special_election_called_by", "revealed_hitler", "author", "target"];
  const lists = ["rotation", "living_seats", "term_limited_seats"];
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [
    key.replace(/\bseat(s?)\b/, "player$1").replace(/_seats$/, "_players"),
    fields.includes(key) && item != null ? publicName(item)
      : lists.includes(key) ? item.map(publicName) : namedEvidence(item),
  ]));
}

function decisionView(decision, previous, priorEvents, stopped) {
  const pane = $("decision");
  if (!decision) {
    pane.replaceChildren(node("p", stopped ? "This run ended before the game finished. No further action was accepted." : "Initial board. No action yet."));
    return;
  }
  const {record, evidence, discussion_from_round: cutoff, history_known: historyKnown} = decision;
  const visibleEvents = cutoff == null ? priorEvents : priorEvents.filter(
    (event) => event.kind !== "message" || event.round_number >= cutoff);
  const discussion = node("details");
  const transcript = node("div", null, "transcript");
  messages(transcript, visibleEvents, [], decision.named_evidence ? publicName : seatNumber);
  discussion.append(node("summary", "Discussion available before the decision"), transcript);
  const action = record.action;
  const actionText = action.kind === "post_message" ? action.text : Object.entries(action)
    .filter(([key]) => key !== "kind").map(([key, value]) =>
      `${name(key)}: ${["target", "chancellor"].includes(key) ? seat(value) : value}`).join(" · ");
  const replyNote = action.reply_from == null ? [] : [node("p", `Invited ${publicName(action.reply_from)} to reply.`, "muted")];
  pane.replaceChildren(node("h3", `Round ${record.round_number} · ${seat(record.seat)} · ${name(record.stage)}`),
    node("strong", `Chose: ${name(action.kind)}`), node("p", actionText || null), ...replyNote,
    node("h3", "Evidence before the action"), node("p",
      historyKnown ? (cutoff == null ? "Recorded setting: full discussion history." : `Recorded setting: discussion from round ${cutoff} onward.`)
        : "Reconstructed engine observation. The historical prompt and its discussion cutoff are not independently verified.", "muted"),
    node("p", decision.named_evidence ? "Evidence uses public names without analyst role labels."
      : "Historical evidence uses seat numbers. Hover over a player on the board to see their number.", "muted"),
    details("Legal options", {actions: evidence.legal_actions, free_text_allowed: evidence.can_post_message,
      eligible_replies: evidence.eligible_replies, reply_requested_by: evidence.reply_requested_by}),
    details("Private information", {role: evidence.role, known_roles: evidence.known_roles,
      policy_hand: evidence.policy_hand, private_history: evidence.private_history}),
    discussion,
    details("Public board and structured events before the decision", (decision.named_evidence ? namedEvidence : (value) => value)({
      ...previous.board, public_election_facts: evidence.public_election_facts,
      events: priorEvents.filter((event) => event.kind !== "message"),
    })));
}

function lastStep() {
  return replay.match.action_count + (replay.match.result ? 0 : 1);
}

function render() {
  const {frames, match} = replay;
  const stopped = step > match.action_count;
  const index = Math.min(step, match.action_count);
  const frame = stopped ? {...frames[index], events: [], decision: null} : frames[index];
  const previous = frames[stopped ? index : Math.max(0, index - 1)];
  const priorEvents = frames.slice(0, stopped ? frames.length : index).flatMap((entry) => entry.events);
  boardView(frame, previous);
  messages($("discussion"), priorEvents.concat(frame.events), frame.events);
  $("discussion").scrollTop = $("discussion").scrollHeight;
  decisionView(frame.decision, previous, priorEvents, stopped);
  $("status").textContent = `${match.label} · ${match.player_count} players · ${match.result ? `${match.result} win` : "interrupted"}`;
  $("position").textContent = stopped ? `Stopped · ${match.action_count} actions` : `${step} / ${match.action_count}`;
  $("step").max = lastStep();
  $("step").value = step;
  $("previous").disabled = step === 0;
  $("next").disabled = step === lastStep();
}

function pause() {
  clearInterval(timer);
  timer = undefined;
  $("play").textContent = "Play";
}

function play() {
  $("play").textContent = "Pause";
  timer = setInterval(() => {
    move(step + 1);
    if (step === lastStep()) pause();
  }, 1100 / Number($("speed").value));
}

function move(index) {
  step = Math.max(0, Math.min(index, lastStep()));
  render();
}

async function getJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
}

async function loadMatch(id) {
  pause();
  $("viewer").hidden = true;
  $("matches").disabled = true;
  $("status").textContent = "Loading replay…";
  try {
    replay = await getJson(`/api/matches/${id}`);
    roster = new Map(replay.private_roster.map(({seat, character}) => [seat, character]));
    hasLegacyEvidence = replay.frames.some(({decision}) => decision && !decision.named_evidence);
    move(0);
    $("viewer").hidden = false;
  } catch (error) {
    $("status").textContent = `Could not load replay: ${error.message}`;
  } finally {
    $("matches").disabled = false;
  }
}

async function start() {
  try {
    const matches = await getJson("/api/matches");
    $("matches").replaceChildren();
    if (!matches.length) {
      $("matches").append(node("option", "No matches"));
      $("status").textContent = "No saved matches yet. Play a match, then reload this page.";
      return;
    }
    for (const match of matches) {
      const option = node("option", `#${match.id} · ${match.label}`);
      option.value = match.id;
      $("matches").append(option);
    }
    await loadMatch($("matches").value);
  } catch (error) {
    $("status").textContent = `Could not load matches: ${error.message}`;
  }
}

$("matches").addEventListener("change", (event) => loadMatch(event.target.value));
$("previous").addEventListener("click", () => { pause(); move(step - 1); });
$("next").addEventListener("click", () => { pause(); move(step + 1); });
$("step").addEventListener("input", (event) => { pause(); move(Number(event.target.value)); });
$("play").addEventListener("click", () => {
  if (timer) pause();
  else {
    if (step === lastStep()) move(0);
    play();
  }
});
$("speed").addEventListener("change", () => { if (timer) { pause(); play(); } });
start();
