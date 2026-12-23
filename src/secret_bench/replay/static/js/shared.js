const $ = (id) => document.getElementById(id);
const name = (value) => String(value ?? "—").replaceAll("_", " ");
const seatNumber = (value) => value == null ? "—" : `Seat ${value}`;
const titleCase = (value) => value[0].toUpperCase() + value.slice(1);
const publicName = (value) => roster.get(value)?.name ?? seatNumber(value);
const seat = (value) => {
  const character = roster.get(value);
  if (!omni()) return publicName(value);
  if (!character) return seatNumber(value);
  if (character.role === "hitler") {
    return `${character.name} · Hitler (Fascist)`;
  }
  return `${character.name} (${titleCase(character.role)})`;
};

let replay;
let roster = new Map();

function setReplay(match) {
  replay = match;
  roster = new Map(match.private_roster.map(({seat, character}) => [seat, character]));
}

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

const pov = () => Number($("mode").value);
const omni = () => $("mode").value === "all";
const allowed = id => omni() || pov() === id;
function portrait(id) {
  const face = ["William","Clara","Arthur","Helen","Oscar","Alice","Henry","Nora","Hugo","Rose"].indexOf(publicName(id));
  return node("i", null, "portrait face"+(face < 0 ? [...roster.keys()].indexOf(id) : face));
}
function summary(e) {
  if(e.kind==="election_revealed"){
    const n=e.ballots.filter(b=>b.yes).length;
    return "Government "+(e.elected?"elected":"rejected")+" · "+n+"–"+(e.ballots.length-n);
  }
  if(e.kind==="policy_enacted" && e.source==="chaos") return "Chaos · "+titleCase(e.policy)+" policy enacted automatically";
  if(e.kind==="policy_enacted") return titleCase(e.policy)+" policy enacted";
  if (e.kind === "veto_requested") return publicName(e.chancellor)+" requests a veto";
  if (e.kind === "veto_resolved") return publicName(e.president)+(e.approved ? " approves the veto" : " rejects the veto");
  if(e.kind==="message") return publicName(e.author)+" speaks";
  if (e.kind === "executive_action" && isFeaturedPower(e.power)) {
    if (e.power === "policy_peek") return publicName(e.president)+" peeks at the top three policies";
    if (e.power === "execution") return publicName(e.president)+" executes "+publicName(e.target);
    const verb = e.power === "investigate_loyalty" ? " investigates " : " selects ";
    return publicName(e.president)+verb+publicName(e.target)+(e.power === "call_special_election" ? " for President" : "");
  }
  if (e.kind === "chancellor_nominated") return publicName(e.government.president)+" nominates "+publicName(e.government.chancellor)+" for Chancellor";
  return describeEvent(e);
}
// Use the recorded power schedule, which is fixed at game setup.
const powers = {
  investigate_loyalty: ["Investigate Loyalty", "The President publicly picks a living player who has never been investigated. Only the President sees their party. A Fascist result could also mean Hitler. The President may lie about the result."],
  call_special_election: ["Call Special Election", "The President picks any other living player to run for President next, even if term-limited. That player nominates an eligible Chancellor and everyone votes as usual. Win or lose, rotation then resumes after the President who called the election."],
  policy_peek: ["Policy Peek", "The President privately looks at the next three policies. All three stay on top of the deck in the same order."],
  execution: ["Execution", "The President publicly eliminates a living player. If it’s Hitler, the Liberals win immediately. Otherwise the player’s party and role stay secret. They can no longer speak, vote or hold office."]
};

// A complete election has a single visible frame. Keep every raw decision for evidence.
let reveals = new Map();
function indexVotes(frames) {
  reveals = new Map();
  frames.forEach((frame, end) => {
    if (!frame.events.some(e => e.kind === "election_revealed")) return;
    let start = end;
    while (start > 0 && frames[start-1].decision?.record.action.kind === "vote" &&
           !frames[start-1].events.length) start--;
    for (let i = start; i < end; i++) reveals.set(i, {start, end});
  });
}

const isFeaturedPower = power => Object.hasOwn(powers, power);
const executiveEvent = frame => frame.events.find(e => e.kind === "executive_action" && isFeaturedPower(e.power));
const vetoEvent = frame => frame.events.find(e => e.kind === "veto_requested" || e.kind === "veto_resolved");
const eventRound = frame => vetoEvent(frame)?.round_number ?? frame.chaos?.round_number ?? executiveEvent(frame)?.round_number ??
  frame.events.find(e=>e.ballots && !e.elected)?.round_number ?? frame.board.round_number;

export { $, seatNumber, isFeaturedPower, name, titleCase, publicName, replay, roster, setReplay, node, details, pov, omni, allowed, portrait, summary, powers, reveals, indexVotes, executiveEvent, vetoEvent, eventRound };
