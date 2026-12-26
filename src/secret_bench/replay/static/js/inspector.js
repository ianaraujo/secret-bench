import { $, name, titleCase, publicName, replay, roster, node, details, pov, allowed,
  portrait, summary, reveals } from "./shared.js";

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

function notebook(id, entries) {
  const votes = entries.filter(({f}) => f.has_note).map(({f}) => f.decision.record);
  if (!votes.length) return null;
  const round = votes.at(-1).round_number;
  const book = fold("Private notebook · through R"+round, votes.length);
  const path = `/api/matches/${replay.match.id}/notebook/${id}?through_round=${round}`;
  const body = node("div", null, "notebook");
  book.append(body);
  book.ontoggle = async () => {
    if (!book.open || !book.isConnected || !allowed(id) || body.childElementCount) return;
    body.append(node("p", "Loading check-ins…"));
    try {
      const response = await fetch(path);
      if (!response.ok) throw new Error();
      const notes = await response.json();
      if (!book.isConnected || !allowed(id)) return;
      body.replaceChildren(node("p", "Self-reports before voting, not verified facts. The two latest entries carry forward.", "note"));
      for (const {round_number:r, report:n} of notes.reverse()) {
        const vote = votes.find(v => v.round_number === r);
        if (!vote) continue;
        const page = node("section");
        const shift = n.shift === "none" ? "No shift reported" : n.influence+" · "+n.shift;
        page.append(node("small", "R"+r+" · "+n.confidence+" confidence"),
          node("h4", "Lean: "+n.lean+" → Voted: "+voteWord(vote.action.yes)));
        for (const [label,value] of [["Influence",shift],["Table read",n.read],["Carry forward",n.carry],["Plan",n.plan]]) {
          const line = node("p");
          line.append(node("strong", label), value);
          page.append(line);
        }
        body.append(page);
      }
    } catch {
      body.textContent = "Could not load notes. Reopen to retry.";
    }
  };
  return book;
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
    const to = post.reply_from ? " → "+publicName(post.reply_from) : "";
    line.append(node("strong","R"+post.round_number+" · "+publicName(post.author)+to+"  "),post.text);
    discussion.append(line);
  }
  const events = fold("Public events",facts.length);
  for (const event of facts.reverse()) {
    const line=node("p","R"+event.round_number+" · "+summary(event));
    if(event.ballots)line.append(node("span",event.ballots.map(v=>publicName(v.seat)+" "+voteWord(v.yes)).join(" · "),"note"));
    events.append(line);
  }
  knowledge.append(discussion,events);
  const recordRows = e.public_election_facts?.record;
  if (recordRows) {
    const ledger = fold("Verified election record",recordRows.length);
    for (const row of [...recordRows].reverse()) {
      const line = node("p");
      line.append(node("strong",`R${row.round} · ${row.nominated_by} nominated ${row.nominee} · ${row.election}`));
      const facts = [];
      if(row.yes) facts.push("Ja: "+(row.yes.join(", ")||"—"),"Nein: "+(row.no.join(", ")||"—"));
      if(row.publicly_not_hitler) facts.push(row.publicly_not_hitler+" passed the Hitler check");
      if(row.veto) facts.push("Veto "+row.veto);
      if(row.government_policy) facts.push(titleCase(row.government_policy)+" enacted");
      if(row.chaos_policy) facts.push("Chaos: "+row.chaos_policy);
      if(row.power) facts.push(name(row.power)+(row.power_target?" → "+row.power_target:""));
      line.append(facts.join(" · "));
      ledger.append(line);
    }
    knowledge.append(ledger);
  }
  if(e.voice)knowledge.append(node("p","Voice · "+e.voice,"note"));
  const choices = node("section",null,"choices");
  choices.append(node("small",a.target!=null||a.kind==="nominate"?"Eligible players":"Available choices"),node("p",optionsFor(e)));
  if(e.next_president)choices.append(node("p",person(e.next_president)+" nominates next from "+e.eligible_nominees.map(person).join(", ")));
  if(e.remaining_speakers?.length)choices.append(node("p","Still waiting: "+e.remaining_speakers.map(person).join(", ")));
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

function inspector(index, selected, inspect) {
  const pane = $("decision");
  const current = replay.frames[index];
  const id = selected || pov() || current.events.find(e=>e.ballots)?.government.president || current.delivery?.seat || current.decision?.record.seat || current.board.presidential_candidate;
  const selector = node("select");
  selector.setAttribute("aria-label","Inspect player");
  selector.append(new Option(pov()?"Follow perspective":"Follow action",""),
    ...[...roster].map(([seat,c])=>new Option(c.name,seat)));
  selector.value = selected || "";
  selector.onchange=()=>{inspect(Number(selector.value) || null)};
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
  if (allowed(id)) {
    const book = notebook(id, entries);
    if (book) pane.append(book);
  }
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
    button.onclick=()=>{inspect(id, i)};
    activity.append(button);
  }
  pane.append(activity);
  if(raw)pane.append(raw);
}

export { inspector };
