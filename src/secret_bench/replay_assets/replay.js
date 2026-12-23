"use strict";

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

// Inspector snapshots use the acting seat's evidence, never analyst role labels.
const person = value => typeof value === "number" ? publicName(value) : value;
const voteWord = yes => yes ? "Ja!" : "Nein!";
function choiceText(a, hand = []) {
  switch (a.kind) {
    case "vote": return "Voted "+voteWord(a.yes);
    case "nominate": return "Nominated "+person(a.chancellor)+" for Chancellor";
    case "investigate_loyalty": return "Investigated "+person(a.target);
    case "call_special_election": return "Selected "+person(a.target)+" for President";
    case "execute_player": return "Executed "+person(a.target);
    case "post_message": return "Spoke to the table";
    case "pass_discussion": return "Passed";
    case "peek_policies": return "Looked at the top three policies";
    case "request_veto": return "Requested a veto";
    case "respond_to_veto": return a.approve ? "Approved the veto" : "Rejected the veto";
    case "discard_policy":
    case "enact_policy": {
      const policy = hand[a.policy_index];
      return (a.kind === "discard_policy" ? "Discarded " : "Enacted ")+
        (policy ? titleCase(policy)+" · " : "")+"Card "+(a.policy_index+1);
    }
    default: return titleCase(name(a.kind));
  }
}

function fold(label, count) {
  const wrapper = node("details");
  const heading = node("summary",label);
  if (count != null) heading.append(node("b", count));
  wrapper.append(heading);
  return wrapper;
}

function inspectorCards(policies) {
  const row = node("div",null,"mini-hand");
  policies.forEach((p,i)=>{
    const card = node("span",null,p);
    card.append(node("i",p==="liberal"?"⚖":"♜"),node("strong",titleCase(p)),node("small","Card "+(i+1)));
    row.append(card);
  });
  return row;
}

function memoryText(history) {
  let hand = [];
  return history.map(item=>{
    let text;
    if (item.kind === "policies_seen") {
      hand = item.policies;
      text = titleCase(name(item.source))+" · "+hand.map(titleCase).join(", ");
    } else if (item.kind === "loyalty_seen") {
      text = person(item.target)+" · "+titleCase(item.party)+" Party";
    } else text = item.action ? choiceText(item.action,hand) : name(item.kind);
    return node("p","R"+item.round_number+" · "+text);
  });
}

function optionsFor(evidence) {
  const options = evidence.legal_actions;
  const targets = options.map(a=>a.target ?? a.chancellor).filter(v=>v!=null);
  if (targets.length) return targets.map(person).join(" · ");
  if (evidence.can_post_message) return "Speak or pass";
  return options.map(a=>{
    if (a.kind==="vote") return voteWord(a.yes);
    if (a.kind==="respond_to_veto") return a.approve ? "Approve" : "Reject";
    if (a.policy_index != null) return (a.kind==="discard_policy"?"Discard":"Enact")+" card "+(a.policy_index+1);
    return titleCase(name(a.kind));
  }).join("   /   ");
}

function decisionView(pane, frame, index) {
  const {record,evidence:e,history_known:verified,discussion_from_round:cutoff} = frame.decision;
  const a = record.action;
  const before = replay.allFrames[replay.sourceIndex.get(frame)-1].board;
  const prior = replay.frames.slice(0,index).flatMap(f=>f.events);
  const posts = prior.filter(v=>v.kind==="message" && (cutoff==null || v.round_number>=cutoff));
  const facts = prior.filter(v=>v.kind!=="message");
  const knowledge = node("section",null,"intel");
  knowledge.append(node("h4","Before the decision"));
  const scores = node("div",null,"scoreline");
  for (const [label,score] of [["Liberal",before.liberal_policy_count+"/5"],["Fascist",before.fascist_policy_count+"/6"],["Tracker",before.election_tracker+"/3"]]) {
    const tag=node("span",label);
    tag.append(node("b",score));
    scores.append(tag);
  }
  knowledge.append(scores);
  const gov = ["presidential_candidate","chancellor_candidate"].map((key,i)=>
    before[key]==null ? "" : (i?"Chancellor ":"President ")+publicName(before[key])).filter(Boolean);
  if (gov.length) knowledge.append(node("p",gov.join("  ·  "),"gov"));
  const intel = e.known_roles.map(k=>[person(k.player ?? k.seat), titleCase(k.role),"Role"]);
  for (const k of e.private_history.filter(k=>k.kind==="loyalty_seen"))
    intel.push([person(k.target),titleCase(k.party)+" Party","Investigation · R"+k.round_number]);
  knowledge.append(node("small","Private knowledge"));
  if (!intel.length) knowledge.append(node("p","No other roles or parties confirmed privately."));
  for(const [who,what,source] of intel){
    const line=node("div",null,"known");
    line.append(node("strong",who),node("span",what),node("em",source));
    knowledge.append(line);
  }
  if (e.policy_hand.length) knowledge.append(inspectorCards(e.policy_hand));
  if (a.kind==="vote") knowledge.append(node("p","Other ballots were still secret.","note"));
  const memory = fold("Private history",e.private_history.length);
  memory.append(...memoryText(e.private_history).reverse());
  if (e.private_history.length) knowledge.append(memory);
  const windowLabel = verified ? (cutoff==null ? "All earlier rounds" : cutoff===record.round_number ?
    "Round "+cutoff : "Rounds "+cutoff+"–"+record.round_number) : "Reconstructed · cutoff unverified";
  const discussion = fold("Discussion · "+windowLabel,posts.length);
  discussion.append(node("p","Player claims, newest first. These statements may be false.","note"));
  for(const post of posts.reverse()){
    const line=node("p");
    line.append(node("strong","R"+post.round_number+" · "+publicName(post.author)+"  "),post.text);
    discussion.append(line);
  }
  const events = fold("Public events",facts.length);
  for (const event of facts.reverse()) {
    const line=node("p","R"+event.round_number+" · "+summary(event));
    if(event.ballots)line.append(node("span",event.ballots.map(v=>publicName(v.seat)+" "+voteWord(v.yes)).join(" · "),"note"));
    events.append(line);
  }
  knowledge.append(discussion,events);
  const choices = node("section",null,"choices");
  choices.append(node("small",a.target!=null||a.kind==="nominate"?"Eligible players":"Available choices"),node("p",optionsFor(e)));
  if(e.reply_requested_by)choices.append(node("p","Reply requested by "+person(e.reply_requested_by)));
  if(e.eligible_replies?.length)choices.append(node("p","Can invite "+e.eligible_replies.map(person).join(", ")));
  const choice = node("section",null,"choice");
  choice.append(node("small","Decision"),node("h3",choiceText(a,e.policy_hand)));
  if(a.text)choice.append(node("p",a.text));
  if(a.reply_from)choice.append(node("p","Invited "+publicName(a.reply_from)+" to reply."));
  if(a.kind==="investigate_loyalty" && roster.has(a.target)){
    const party=roster.get(a.target).role==="liberal"?"Liberal":"Fascist";
    choice.append(node("small","Learned afterward · Private"),node("p",publicName(a.target)+" belongs to the "+party+" Party."));
  }
  if(frame.private_peek)choice.append(node("small","Learned afterward · Deck order"),inspectorCards(frame.private_peek));
  pane.append(knowledge,choices,choice);
  return details("Raw evidence",{observation:e,public_board:before,events:prior.filter(v=>v.kind!=="message"||cutoff==null||v.round_number>=cutoff)});
}

function inspector(index) {
  const pane = $("decision");
  const current = replay.frames[index];
  const id = selected || pov() || current.events.find(e=>e.ballots)?.government.president || current.delivery?.seat || current.decision?.record.seat || current.board.presidential_candidate;
  const selector = node("select");
  selector.setAttribute("aria-label","Inspect player");
  selector.append(new Option(pov()?"Follow perspective":"Follow action",""),
    ...[...roster].map(([seat,c])=>new Option(c.name,seat)));
  selector.value = selected || "";
  selector.onchange=()=>{pause();selected=Number(selector.value)||null;inspector(index)};
  const tools = node("div",null,"inspect-tools");
  tools.append(node("small","Inspect"),selector);
  pane.replaceChildren(tools);
  pane.scrollTop=0;
  if (!id) return;
  const rows=[];
  replay.frames.slice(0,index+1).forEach((f,i)=>{
    const own=f.decision?.record.seat===id;
    const ballot=f.events.find(v=>v.ballots)?.ballots.find(v=>v.seat===id);
    if (ballot || (own && !reveals.has(i) && (allowed(id)||f.events.length))) rows.push({f,i,ballot});
  });
  const entries = replay.frames.slice(0,index+1).map((f,i)=>({f,i})).filter(x=>x.f.decision?.record.seat===id);
  const last = entries.at(-1);
  const delivery=current.delivery?.seat===id;
  const hero=node("div",null,"identity");
  const caption=node("div");
  caption.append(node("h3",publicName(id)),node("small",allowed(id)?titleCase(roster.get(id).role):"Public record"));
  hero.append(portrait(id),caption);
  pane.append(hero);
  let raw;
  if(!allowed(id)) pane.append(node("p","Only public actions are shown in this perspective.","note"));
  else if(delivery){
    pane.append(node("h4","Round "+current.board.round_number+" · Step "+index),node("p",current.delivery.kind==="draw"?"President’s draw":"Chancellor’s hand"),inspectorCards(current.delivery.policies),
      node("p","No choice made yet. Advance one step to inspect the decision.","note"));
  } else if(last){
    const shown = reveals.get(last.i)?.end ?? last.i;
    const record = last.f.decision.record;
    pane.append(node("div","R"+record.round_number+"  ·  "+titleCase(name(record.stage))+"  ·  Step "+shown,"stamp-line"));
    if(shown!==index) pane.append(node("p","Last decision at step "+shown+". The table is at step "+index+".","note"));
    raw=decisionView(pane,last.f,last.i);
  } else pane.append(node("p","No decisions recorded yet.","note"));
  const activity=fold(publicName(id)+"’s actions",rows.length);
  for(const {f,i,ballot} of rows.reverse()){
    const text=ballot?"Voted "+voteWord(ballot.yes):allowed(id)?choiceText(f.decision.record.action,f.decision.evidence.policy_hand):f.events.map(summary).join(" · ");
    const button=node("button","#"+i+" · "+text,"entry");
    button.onclick=()=>{pause();selected=id;move(i)};
    activity.append(button);
  }
  pane.append(activity);
  if(raw)pane.append(raw);
}
function lastStep() {
  return (replay.frames.length-1) + (replay.match.result ? 0 : 1);
}

let panel = "chat", selected, rounds, highlights;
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

function ruleFor(kind, number, power) {
  if (kind === "tracker") return ["Election tracker", "Chaos at three",
    "A rejected government or an approved veto adds one mark. At three, the top policy takes effect automatically, without a presidential power. Chaos clears term limits. Any enacted policy resets the tracker."];
  const label = titleCase(kind)+" policy "+number;
  if (kind === "liberal") return [label, number === 5 ? "Liberal victory" : "Liberal policy",
    "Five Liberal policies win the game immediately. Liberal policies grant no presidential powers. The Liberals can also win by executing Hitler."];
  if (number === 6) return [label, "Fascist victory", "The sixth Fascist policy wins the game immediately, even if it comes from chaos."];
  const [title, body] = powers[power] || ["Fascist policy", "This space grants no presidential power. Six Fascist policies win the game."];
  const notes = [];
  if (number === 3) notes.push("Once three Fascist policies are in play, the Fascists win if Hitler is elected Chancellor. Nomination alone doesn’t count.");
  if (number === 5) notes.push("After the fifth Fascist policy, the Chancellor can ask to discard both policies. If the President agrees, the election tracker advances. Otherwise one policy must pass.");
  if (power) notes.push("The President must use this power before the next election. Chaos skips the power.");
  return [label, title, body, ...notes];
}

let ruleTarget;
function hideRule() {
  $("rule").hidden = true;
  ruleTarget = null;
}
function showRule(target, [label, title, ...body]) {
  ruleTarget = target;
  const tip = $("rule");
  tip.replaceChildren(node("small", label), node("h3", title), ...body.map(line => node("p", line)));
  tip.hidden = false;
  const rect = target.getBoundingClientRect();
  const center = rect.left + rect.width / 2;
  const x = Math.max(10, Math.min(center - tip.offsetWidth / 2, innerWidth - tip.offsetWidth - 10));
  const above = rect.top > tip.offsetHeight + 18;
  tip.classList.toggle("below", !above);
  tip.style.left = x+"px";
  tip.style.top = (above ? rect.top - tip.offsetHeight - 12 : Math.min(rect.bottom + 12, innerHeight - tip.offsetHeight - 8))+"px";
  tip.style.setProperty("--arrow", center - x + "px");
}
function explain(target, rule) {
  target.setAttribute("aria-label", rule[0]+" · "+rule[1]);
  target.setAttribute("aria-describedby", "rule");
  const open = () => showRule(target, rule);
  target.onmouseenter = open;
  target.onfocus = open;
  target.onclick = open;
  target.onmouseleave = target.onblur = () => { if (ruleTarget === target) hideRule(); };
}
document.addEventListener("keydown", e => { if (e.key === "Escape") hideRule(); });
document.addEventListener("pointerdown", e => { if (e.target !== ruleTarget) hideRule(); });
window.addEventListener("resize", hideRule);
window.addEventListener("scroll", hideRule);

// Draw and handoff are display frames, without a decision or any future events.
function presentationFrames(frames) {
  const result = [];
  for (const frame of frames) {
    const previous = result.at(-1);
    const record = frame.decision?.record;
    const kind = record?.action.kind;
    // A veto response has no policy_hand of its own. Retain the request's
    // hand and offices for presentation without altering either observation.
    const veto = vetoEvent(frame);
    if (veto && previous) {
      const request = veto.kind === "veto_requested" ? frame : previous;
      frame.vetoView = {
        president: previous.board.presidential_candidate,
        chancellor: previous.board.chancellor_candidate,
        policies: request.decision?.evidence.policy_hand ?? []
      };
    }
    const draw = kind === "discard_policy";
    const receive = previous?.decision?.record.action.kind === "discard_policy" &&
      (kind === "enact_policy" || kind === "request_veto");
    if (previous && (draw || receive)) {
      result.push({
        board: previous.board, decision: null, events: [],
        delivery: {seat: record.seat, kind: draw ? "draw" : "receive",
          policies: frame.decision.evidence.policy_hand}
      });
    }
    // A third failure and the forced policy share one engine action. Show
    // the triggering vote/veto before revealing any information about the card.
    const chaos = frame.events.find(e => e.kind === "policy_enacted" && e.source === "chaos");
    if (chaos && previous) {
      result.push({...frame, board:{...previous.board, election_tracker:3},
        events:frame.events.filter(e => e !== chaos), crisis:true});
      result.push({board:frame.board, decision:null, events:[chaos], chaos});
    } else {
      result.push(frame);
    }
  }
  return result;
}

function policyCard(policy, label) {
  const card = node("div", null, "paper "+(policy || "concealed"));
  if (policy) {
    card.append(node("small", "Policy"), node("i", policy === "liberal" ? "⚖" : "♜"),
      node("strong", policy));
  } else {
    card.append(node("i", "◆"));
    card.setAttribute("aria-label", "Face-down policy");
  }
  if (label) card.append(node("b", label));
  return card;
}

function deal(frame) {
  const hand = $("hand");
  hand.replaceChildren();
  hand.className = "";
  if (frame.delivery) {
    const {seat, kind, policies} = frame.delivery;
    hand.className = kind;
    for (const policy of policies) hand.append(policyCard(allowed(seat) ? policy : null));
    return publicName(seat)+(kind === "draw" ? " draws three policies" : " receives two policies");
  }
  const record = frame.decision?.record;
  const action = record?.action;
  if (action?.policy_index == null) return;
  const discard = action.kind === "discard_policy";
  const visible = allowed(record.seat);
  const policies = frame.decision.evidence.policy_hand;
  hand.className = discard ? "discard" : "enact";
  policies.forEach((policy, i) => {
    // Never expose the original position of a private choice through the animation.
    const picked = i === (visible ? action.policy_index : 0);
    const removed = discard === picked;
    const label = removed ? "Discarded" : discard ? "Keep" : "Enacted";
    const publicPolicy = !discard && picked ? policies[action.policy_index] : null;
    const card = policyCard(visible ? policy : publicPolicy, label);
    if (removed) card.classList.add("removed");
    if (picked) card.classList.add("picked");
    hand.append(card);
  });
  const policy = policies[action.policy_index];
  return publicName(record.seat)+(discard ? " discards " : " enacts ")+
    (visible || !discard ? "a "+titleCase(policy)+" policy" : "one policy");
}

function animateEnactment(frame) {
  const card = document.querySelector("#hand.enact .picked");
  if (!card || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const policy = frame.events.find(e => e.kind === "policy_enacted")?.policy;
  if (!policy) return;
  const target = $("board").querySelectorAll("."+policy+" .filled");
  const tile = target[target.length - 1];
  if (!tile) return;
  const from = card.getBoundingClientRect(), to = tile.getBoundingClientRect();
  const dx = to.left + to.width/2 - from.left - from.width/2;
  const dy = to.top + to.height/2 - from.top - from.height/2;
  const duration = 1050 / Math.max(1, Number($("speed").value));
  card.animate([
    {transform:"none"}, {transform:"translateY(-5px)", offset:.42},
    {transform:"translate("+dx+"px,"+dy+"px) scale(.33)", opacity:1, offset:.9},
    {transform:"translate("+dx+"px,"+dy+"px) scale(.28)", opacity:0}
  ], {duration, easing:"ease-in-out", fill:"forwards"});
  tile.animate([{opacity:0}, {opacity:0,offset:.76}, {opacity:1,transform:"scale(1.18)",offset:.91},
    {opacity:1,transform:"scale(1)"}], {duration});
}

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

function powerIcon(power) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns,"svg");
  svg.setAttribute("viewBox","0 0 40 40");
  svg.setAttribute("aria-hidden","true");
  const path = document.createElementNS(ns,"path");
  // Solid silhouettes with small cutouts that remain legible on a policy tile.
  const icons = {
    policy_peek: "M1 20 Q20 -6 39 20 Q20 46 1 20Z M12 20a8 8 0 1 0 16 0a8 8 0 1 0 -16 0 M15 20a5 5 0 1 0 10 0a5 5 0 1 0 -10 0",
    execution: "M1 10H4L5 7H8V10H17L19 8H28L31 11L35 7L37 10L34 14Q38 16 35 21Q32 25 39 34L30 37L26 27H21Q15 27 16 20L12 18H4V16H1Z M18 20Q17 26 25 24L26 20H24Q22 21 24 23Q20 23 21 20Z M18 12H26V14H18Z",
    investigate_loyalty: "M29 23L39 33L33 39L23 29A14 14 0 1 1 29 23Z M8 16a8 8 0 1 0 16 0a8 8 0 1 0 -16 0 M10 17Q10 10 17 10L17 13Q13 13 13 17Z",
    call_special_election: "M2 23L8 15H11L12 18H10L8 21H32L30 18H29L28 15H32L38 23V37H2Z M13 26H27V29H13Z M9 6L24 1L29 16L14 20Z M14 11L18 14L24 7L22 5L18 10L16 9Z"
  };
  path.setAttribute("fill-rule","evenodd");
  path.setAttribute("d",icons[power]);
  svg.append(path);
  return svg;
}

function powerSeal(power, used) {
  const seal = node("span",null,"seal"+(used ? " chosen" : ""));
  const title = powers[power][0];
  seal.setAttribute("aria-label", title);
  seal.title = title;
  seal.append(powerIcon(power));
  return seal;
}

function powerResult(event) {
  const investigate = event.power === "investigate_loyalty";
  const file = node("div",null,"warrant"+(investigate ? " inquiry" : " writ"));
  const picture = portrait(event.target);
  const caption = node("div");
  const stamp = node("b");
  if (investigate) {
    const role = roster.get(event.target)?.role;
    // The President learns a party, never the target's exact role.
    const party = role === "liberal" ? "liberal" : "fascist";
    const known = allowed(event.president) && role;
    stamp.textContent = known ? titleCase(party)+" Party" : "Sealed";
    stamp.className = known ? party : "sealed";
  } else {
    stamp.textContent = "Next candidate";
  }
  caption.append(node("small",investigate ? "Loyalty report" : "Special election"),
    node("strong",publicName(event.target)),stamp);
  file.append(picture,caption,powerIcon(event.power));
  $("hand").append(file);
}

function showPeek(frame, event) {
  const cards = frame.private_peek;
  const visible = allowed(event.president) && cards?.length === 3;
  const hand = $("hand");
  hand.className = "peek";
  for (let i=0; i<3; i++) {
    hand.append(policyCard(visible ? cards[i] : null, ["Top", "Second", "Third"][i]));
  }
  if (visible) return publicName(event.president)+" previews the next three policies";
  return publicName(event.president)+(allowed(event.president) ? " peeked · Cards unavailable" : " peeks privately");
}

const winReasons = {
  five_liberal_policies: "Five Liberal policies enacted",
  six_fascist_policies: "Six Fascist policies enacted",
  hitler_executed: "Hitler was executed",
  hitler_elected_chancellor: "Hitler was elected Chancellor"
};

function showFinale(frame) {
  const arena = document.querySelector(".arena");
  arena.querySelector(".finale")?.remove();
  const result = frame.board.result;
  if (!result) return;
  const side = result.winner;
  const ending = node("section", null, "finale "+side);
  const emblem = node("div", null, "emblem");
  const rays = node("div", null, "rays");
  const crest = node("div", side === "liberal" ? "⚖" : "♜", "crest");
  crest.setAttribute("aria-hidden","true");
  const title = node("h2", side === "liberal" ? "Liberals win" : "Fascists win");
  const reason = node("p", winReasons[result.reason] || name(result.reason));
  const ribbon = node("div", null, "ribbon");
  ribbon.append(node("small","★   Victory   ★"),title,reason);
  emblem.append(crest,ribbon);
  const controls = node("div",null,"end-controls");
  const replayButton = node("button","↻  Replay ending");
  const close = node("button","View board");
  close.onclick = () => ending.remove();
  replayButton.onclick = () => render();
  controls.append(replayButton,close);
  ending.append(rays,emblem,controls);
  ending.style.setProperty("--delay", executiveEvent(frame)?.power === "execution" ? "2.45s" : "1.5s");
  arena.append(ending);
}

function showExecution(event) {
  const hand = $("hand");
  hand.className = "execution";
  const documentCard = node("div",null,"sentence");
  const identity = node("div");
  identity.append(node("small","Executive order"),node("strong",publicName(event.target)));
  documentCard.append(portrait(event.target),identity,node("b","Executed"));
  hand.append(documentCard);
}

function showVeto(frame, event) {
  const {president, chancellor, policies} = frame.vetoView;
  const pending = event.kind === "veto_requested";
  const state = pending ? "requested" : event.approved ? "approved" : "rejected";
  const hand = $("hand");
  hand.className = "veto "+state;
  const visible = allowed(chancellor) || allowed(president);
  for (const policy of policies) {
    const card = policyCard(visible ? policy : null, event.approved ? "Discarded" : null);
    hand.append(card);
  }
  const order = node("div", null, "veto-order");
  const detail = pending ? "Awaiting "+publicName(president)+"’s decision"
    : event.approved ? (frame.crisis ? "Tracker full · Chaos follows" : "Both discarded · Tracker +1")
    : publicName(chancellor)+" must enact one";
  order.append(node("small", "Veto motion"), node("b", state), node("span", detail));
  hand.append(order);
}

function headline(f, stopped){
  const b=f.board,d=f.decision,r=d?.record,a=r?.action;
  const actor=publicName(r?.seat);
  const description = deal(f);
  if(stopped) return "Replay interrupted";
  const veto = vetoEvent(f);
  if (veto && f.vetoView) {
    showVeto(f, veto);
    return summary(veto);
  }
  if (f.crisis) return f.events.map(summary).join(" · ")+" · Chaos!";
  if (f.chaos) {
    const hand = $("hand");
    hand.className = "enact chaos";
    const card = policyCard(f.chaos.policy, "Top card");
    card.classList.add("picked");
    const notice = node("div", null, "chaos-note");
    notice.append(node("strong", "Chaos"));
    hand.append(card, notice);
    return titleCase(f.chaos.policy)+" policy enacted automatically";
  }
  const executive = executiveEvent(f);
  if (executive?.power === "policy_peek") return showPeek(f, executive);
  if (executive?.power === "execution") {
    showExecution(executive);
    return summary(executive);
  }
  if (b.result && !description) return winReasons[b.result.reason] || name(b.result.reason);
  if (executive) powerResult(executive);
  if(description) return description;
  if(f.events.length)return f.events.map(summary).join(" · ");
  if(!a)return publicName(b.presidential_candidate)+" is choosing a Chancellor";
  if(a.kind==="vote")return allowed(r.seat)?actor+" voted "+(a.yes?"Ja!":"Nein!"):"Voting in progress";
  if(a.kind==="pass_discussion")return actor+" passed";
  return allowed(r.seat)?actor+" · "+name(a.kind):"Legislative session in progress";
}
function table(f){
  const b=f.board,r=f.decision?.record;
  const executive = executiveEvent(f);
  const failed = f.events.find(e=>e.ballots && !e.elected);
  const president = f.chaos ? null : f.vetoView?.president ?? executive?.president ?? failed?.government.president ?? b.presidential_candidate;
  const frameActor = f.delivery?.seat ?? (r?.action.policy_index != null ? r.seat : null);
  const election=f.events.find(e=>e.ballots);
  const known=new Map();
  for(const {decision:d} of replay.frames.slice(1,step+1)){
    if(d?.record.seat===pov())for(const k of d.evidence.known_roles)known.set(k.player??publicName(k.seat),k.role);
  }
  $("players").replaceChildren();
  b.rotation.forEach((id,i)=>{
    const role=allowed(id)?roster.get(id)?.role:known.get(publicName(id));
    const office=!b.living_seats.includes(id)?"Executed":president===id?"President":!executive && (f.vetoView?.chancellor ?? failed?.government.chancellor ?? b.chancellor_candidate)===id?"Chancellor":"";
    const vote=election?.ballots.find(v=>v.seat===id);
    const active=f.chaos ? false : frameActor != null ? frameActor===id : r ? !election && r.seat===id && (allowed(id)||f.events.some(e=>!e.ballots)||r.action.kind==="pass_discussion") : id===b.presidential_candidate;
    const speaking = f.events.some(e => e.kind === "message" && e.author === id);
    const el=node("button",null,"player place"+i+(speaking?" speaking":active?" active":"")+(office==="Executed"?" dead":""));
    if(active) el.setAttribute("aria-current","step");
    el.title=seatNumber(id)+" · Inspect "+publicName(id);
    const face = portrait(id);
    if (speaking) {
      const bubble = node("span", null, "speech");
      bubble.setAttribute("aria-hidden", "true");
      bubble.append(node("b"), node("b"), node("b"));
      face.append(bubble);
    }
    if (id === president && isFeaturedPower(b.pending_power)) face.append(powerSeal(b.pending_power, false));
    if (executive?.power === "execution" && id === executive.target) {
      el.classList.add("struck");
    } else if (id === executive?.target) {
      el.classList.add("recipient");
      face.append(powerSeal(executive.power, true));
    }
    el.append(face,node("strong",publicName(id)));
    if(role) el.append(node("small",role,"role "+role));
    if(office)el.append(node("b",office,"office "+office.toLowerCase()));
    if(vote)el.append(node("em",vote.yes?"Ja!":"Nein!","ballot"+(vote.yes?"":" no")));
    el.onclick=()=>{pause();selected=id;panel="inspect";render()};
    $("players").append(el);
  });
  $("players").className="n"+b.rotation.length;
  hideRule();
  $("board").replaceChildren();
  for(const [kind,total] of [["liberal",5],["fascist",6],["tracker",3]]){
    const n=kind==="tracker"?b.election_tracker:b[kind+"_policy_count"];
    const row=node("div",null,"track "+kind);
    if (kind === "tracker") row.classList.toggle("critical",n === 3);
    const label = node("strong",kind==="tracker"?"Election tracker":kind);
    label.tabIndex = 0;
    explain(label,kind==="tracker" ? ruleFor(kind,0) : kind==="liberal"
      ? ["Liberal track","Five to win","Enact five Liberal policies or execute Hitler to win. Every enacted policy resets the election tracker."]
      : ["Fascist track","Six to win","Six Fascist policies win outright. Once three are in play, electing Hitler as Chancellor also wins. Hover over each space to learn its power."]);
    row.append(label);
    for(let i=0;i<total;i++){
      const power=kind==="fascist"?b.fascist_power_schedule[i]:null;
      const tile=node("button",i<n?"★":i===total-1&&kind!=="tracker"?"⚑":({investigate_loyalty:"⚲",call_special_election:"♜",execution:"×",policy_peek:"◉"})[power]||"","tile"+(i<n?" filled":""));
      if (isFeaturedPower(power) && (i>=n || power===b.pending_power && i===n-1)) {
        tile.replaceChildren(powerIcon(power));
        if (i<n) tile.classList.add("granted");
      }
      explain(tile, ruleFor(kind, i+1, power));
      row.append(tile);
    }
    row.append(node("b",n+"/"+total));
    $("board").append(row);
  }
}
function jump(i){pause();move(i)}
function transcript(index){
  const box=$("discussion");
  box.replaceChildren();
  let round;
  replay.frames.slice(0,index+1).forEach((f,i)=>{
    for(const e of f.events){
      if(panel==="history"&&e.kind==="message")continue;
      if(round!==e.round_number){
        round=e.round_number;
        box.append(node("small","Round "+round,"divider"));
      }
      const item=node("button",null,(e.kind==="message"?"post":"event")+(i===index?" current":""));
      item.onclick=()=>jump(i);
      if(e.kind==="message"){
        item.append(portrait(e.author),node("strong",publicName(e.author)),node("small","#"+i));
        const p=node("p");
        for(const word of e.text.split(/(\b\w+\b)/))p.append([...roster.values()].some(c=>c.name===word)?node("mark",word):word);
        item.append(p);
      }else{
        item.append(node("strong",summary(e)));
        if (e.kind === "veto_resolved") {
          item.classList.add(e.approved ? "approved" : "rejected");
          item.append(node("small", e.approved ? "Both policies discarded · Tracker +1" : "Chancellor must enact one policy"));
        }
        if (e.ballots) {
          item.classList.add("election");
          for (const yes of [true, false]) {
            const votes = e.ballots.filter(v => v.yes === yes);
            if (!votes.length) continue;
            const group = node("span", null, "votes "+(yes ? "ja" : "nein"));
            group.append(node("b", yes ? "Ja!" : "Nein!"));
            for (const v of votes) group.append(node("span", publicName(v.seat)));
            item.append(group);
          }
        }
      }
      box.append(item);
    }
  });
  if(!box.children.length)box.append(node("p",panel==="chat"?"Discussion opens after the nomination.":"Public events will appear here.","empty"));
  box.scrollTop=box.scrollHeight;
}

function timeline(){
  rounds=[];highlights=[];
  $("rounds").replaceChildren();$("markers").replaceChildren();
  replay.frames.forEach((f,i)=>{
    if(!i||eventRound(f)!==eventRound(replay.frames[i-1])){
      rounds.push(i);
      const btn=node("button","R"+eventRound(f));
      btn.onclick=()=>jump(i);
      $("rounds").append(btn);
    }
    const events=f.events.filter(e=>e.kind!=="message");
    if(events.length){
      highlights.push(i);
      const btn=node("button","◆");
      btn.setAttribute("aria-label","Event at step "+i);btn.title=omni()?events.map(summary).join(" · "):"Public event · Step "+i;
      btn.onclick=()=>jump(i);
      $("markers").append(btn);
    }
  });
  for(const [key,items] of [["rounds",rounds],["markers",highlights]]){
    const container=$(key);
    const end=Math.max(lastStep(),1);
    if(key==="markers")container.prepend(node("span"));
    [...container.children].forEach((child,i)=>{
      const start=key==="markers"?(items[i-1]||0):items[i];
      const stop=items[key==="markers"?i:i+1]??end;
      child.style.flexGrow=stop-start;
    });
  }
}
// Layered flames rise from the foot of the table. Only draw on the chaos frame.
function chaosBorder(enabled) {
  const stage = document.querySelector(".stage");
  const existing = stage.querySelector(".fire");
  if (!enabled) { existing?.remove(); return; }
  if (existing) return;
  const canvas = node("canvas", null, "fire");
  canvas.setAttribute("aria-hidden","true");
  stage.append(canvas);
  const ctx = canvas.getContext("2d");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const start = performance.now();
  let last = -Infinity;

  function draw(now) {
    if (!canvas.isConnected) return;
    if (!reduced.matches) requestAnimationFrame(draw);
    if (now - last < 40) return;
    last = now;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const ratio = Math.min(2, devicePixelRatio);
    if (!w || !h) return;
    if (canvas.width !== Math.round(w*ratio) || canvas.height !== Math.round(h*ratio)) {
      canvas.width = Math.round(w*ratio);
      canvas.height = Math.round(h*ratio);
    }
    ctx.setTransform(ratio,0,0,ratio,0,0);
    ctx.clearRect(0,0,w,h);
    const t = reduced.matches ? 1 : (now-start)/1000;
    const size = Math.min(w,h);
    const rise = Math.min(1, t*3.5);
    const reach = size * .103 * rise;
    const {sin,cos} = Math;

    function bottomFire(length,depth) {
      ctx.save();
      ctx.translate(0,h);
      const n = Math.ceil(length/(size*.046));
      const pitch = length/n;
      const glow = ctx.createLinearGradient(0,0,0,-depth*1.85);
      glow.addColorStop(0,"#f64a14a0");
      glow.addColorStop(1,"#e9420b00");
      ctx.fillStyle = glow;
      ctx.fillRect(0,0,length,-depth*1.85);
      for (const [scale,color] of [[1,"#992e1e"],[.77,"#e45027"],[.47,"#ff962e"],[.2,"#ffdb83"]]) {
        ctx.fillStyle = color;
        ctx.beginPath();
        for (let i=0;i<=n;i++) {
          const phase = i*17.3+scale;
          const beat = t*(4+sin(phase))+phase;
          const a = i*pitch;
          const b = pitch*(.75+.14*sin(beat));
          // Keep the nearest seat clear and concentrate tall flames at the corners.
          const side = Math.abs(2*i/n - 1);
          const clearance = .28 + .68*Math.min(1, Math.max(0,side-.14)*5) + 1.25*side**5;
          const height = clearance*depth*scale*(.82+.31*sin(phase*2)+.22*sin(beat)+.11*cos(beat*1.7));
          const lean = pitch*(.48*sin(beat*.7)+.2);
          ctx.moveTo(a-b,1);
          ctx.quadraticCurveTo(a-b*.95,-height*.39,a-b*.25,-height*.63);
          ctx.lineTo(a-b*.34,-height*.36);
          ctx.quadraticCurveTo(a+b*.26,-height*.6,a+lean,-height);
          ctx.quadraticCurveTo(a+b+lean,-height*.53,a+b*.42,-height*.21);
          ctx.lineTo(a+b,-height*.44);
          ctx.lineTo(a+b,1);
          ctx.closePath();
        }
        ctx.fill();
      }
      ctx.restore();
    }
    bottomFire(w,reach);
    for(let i=0;i<90;i++){
      const life = (i*.618+t*(.33+.09*sin(i)))%1;
      const x = w*((i*.38197)%1) + 13*sin(i+life*6);
      const y = h-life*reach*(1.5+2.6*(1+cos(i*41)));
      ctx.fillStyle = i%2 ? "#ffd274" : "#ff6e2b";
      ctx.globalAlpha = (1-life)*rise;
      ctx.fillRect(x,y,1.5+i%2,2+i%5);
    }
    ctx.globalAlpha = 1;
  }
  draw(start);
}

function render(){
  const {frames}=replay,index=Math.min(step,frames.length-1);
  const stopped=step>index,f=stopped ? {...frames[index],decision:null,events:[]} : frames[index],b=f.board;
  const isReveal = f.events.some(e=>e.ballots);
  const executive = executiveEvent(f);
  const phase = vetoEvent(f) ? "Legislative session · Veto" : f.chaos ? "Chaos · Top of deck" : f.crisis ? "Election tracker full" : executive ? powers[executive.power][0] : f.delivery ? "Legislative session" : isReveal ? "Election result" : f.decision?.record.action.policy_index != null ? "Legislative session" : name(b.pending_power||b.phase);
  $("phase").textContent="Round "+(isReveal ? f.decision.record.round_number : eventRound(f))+"  •  "+phase;
  $("action").textContent=headline(f,stopped);
  table(f);
  animateEnactment(f);
  chaosBorder(Boolean(f.chaos));
  showFinale(f);
  for(const key of ["chat","history","inspect"])$(key).classList.toggle("on",panel===key);
  $("discussion").hidden=panel==="inspect";
  $("decision").hidden=panel!=="inspect";
  if(panel!=="inspect")transcript(index);
  else inspector(index);
  $("position").textContent="Step "+step+" / "+lastStep();
  $("step").max=lastStep();$("step").value=step;
  $("previous").disabled=!step;$("next").disabled=step===lastStep();
  [...$("rounds").children].forEach((btn,i)=>btn.classList.toggle("on",step>=rounds[i]&&step<(rounds[i+1]??Infinity)));
  [...$("markers").children].forEach((btn,i)=>btn.classList.toggle("past",step>=highlights[i]));
}
function pause(){
  clearTimeout(timer);timer=undefined;$("play").textContent="▶";
}
function play(){
  $("play").textContent="Ⅱ";
  const text=replay.frames[step]?.events.find(e=>e.kind==="message")?.text;
  timer=setTimeout(()=>{
    if (ruleTarget) { play(); return; }
    move(step+1);
    if(step===lastStep())pause();else play();
  },(text?Math.min(16000,1800+text.length*33):$("hand").classList.contains("execution") ? 4500 : replay.frames[step]?.events.some(e=>e.ballots)||$("hand").children.length?3200:1700)/Number($("speed").value));
}
function navigate(dir,list){
  const i=dir>0?list.find(n=>n>step):list.findLast(n=>n<step);
  jump(i??(dir>0?lastStep():0));
}
$("backRound").onclick=()=>navigate(-1,rounds);
$("forwardRound").onclick=()=>navigate(1,rounds);
$("mode").onchange=()=>{selected=null;timeline();render()};
for(const key of ["chat","history","inspect"])$(key).onclick=()=>{panel=key;selected=null;render()};
document.addEventListener("keydown",e=>{
  if(!replay||e.target.matches("select,input,summary")||e.altKey||e.ctrlKey||e.metaKey)return;
  if(e.code==="Space"){e.preventDefault();$("play").click()}
  if(["ArrowLeft","ArrowRight"].includes(e.key)){
    e.preventDefault();
    const dir=e.key==="ArrowLeft"?-1:1;
    if(e.shiftKey)navigate(dir,rounds);else jump(step+dir);
  }
});
function move(index, scrub = false) {
  const group = reveals.get(index);
  if (group) index = !scrub && index < step ? group.start - 1 : group.end;
  step = Math.max(0, Math.min(index, lastStep()));
  render();
}

async function getJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
}

// Apply the filter once for every navigation path, including scrubbing and history.
function rebuildSteps(sourceIndex) {
  const all = replay.allFrames;
  replay.frames = document.getElementById("skip").checked
    ? all.filter(f => f.decision?.record.action.kind !== "pass_discussion" || f.events.length)
    : all;
  indexVotes(replay.frames);
  timeline();
  // Keep the current action, or advance to the next visible one if it was hidden.
  const visible = replay.frames.findIndex(f => replay.sourceIndex.get(f) >= sourceIndex);
  move(visible < 0 ? lastStep() : visible, true);
}

document.getElementById("skip").addEventListener("change", () => {
  if (!replay || document.getElementById("viewer").hidden) return;
  const current = replay.frames[step];
  const playing = Boolean(timer);
  pause();
  rebuildSteps(current ? replay.allFrames.indexOf(current) : replay.allFrames.length);
  if (playing && step < lastStep()) play();
});

async function loadMatch(id) {
  pause();
  $("viewer").hidden = true;
  $("matches").disabled = true;
  $("status").textContent = "Loading replay…";
  try {
    replay = await getJson(`/api/matches/${id}`);
    replay.allFrames = presentationFrames(replay.frames);
    replay.sourceIndex = new Map(replay.allFrames.map((frame, i) => [frame, i]));
    roster = new Map(replay.private_roster.map(({seat, character}) => [seat, character]));
    hasLegacyEvidence = replay.frames.some(({decision}) => decision && !decision.named_evidence);
    $("mode").replaceChildren(new Option("Omniscient","all"),new Option("Spectator","public"),
      ...[...roster].map(([id,c])=>new Option(c.name+" · POV",id)));
    $("status").textContent="";
    $("count").textContent=roster.size+" players";
    selected=null;panel="chat";
    rebuildSteps(0);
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
      const option = node("option", `Game #${match.id}${match.label === "runs/scripted-veto" ? " · Veto demo" : match.label === "runs/scripted-chaos" ? " · Chaos demo" : match.label.startsWith("runs/scripted-") ? " · Scripted" : ""}`);
      option.value = match.id;
      $("matches").append(option);
    }
    const params = new URLSearchParams(location.search);
    if (matches.some(m => String(m.id) === params.get("game"))) $("matches").value = params.get("game");
    await loadMatch($("matches").value);
    const initial = Number(params.get("step"));
    if (replay && Number.isInteger(initial) && initial > 0) move(initial, true);
  } catch (error) {
    $("status").textContent = `Could not load matches: ${error.message}`;
  }
}

$("matches").addEventListener("change", (event) => loadMatch(event.target.value));
$("previous").addEventListener("click", () => { pause(); move(step - 1); });
$("next").addEventListener("click", () => { pause(); move(step + 1); });
$("step").addEventListener("input", (event) => { pause(); move(Number(event.target.value), event.target.matches(":active")); });
$("play").addEventListener("click", () => {
  if (timer) pause();
  else {
    if (step === lastStep()) move(0);
    play();
  }
});
$("speed").addEventListener("change", () => { if (timer) { pause(); play(); } });
start();
