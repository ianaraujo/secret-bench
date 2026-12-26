import { $, name, publicName, replay, roster, setReplay, node, portrait, omni, summary, powers,
  reveals, indexVotes, executiveEvent, vetoEvent, eventRound } from "./shared.js";
import { inspector } from "./inspector.js";
import { ruleTarget, animateEnactment, showFinale, headline, table, chaosBorder } from "./table.js";

let step = 0, timer;
let panel = "chat", selected, rounds, highlights;

function inspect(id, index) {
  pause();
  selected = id;
  panel = "inspect";
  if (index !== undefined) move(index);
  else render();
}

function lastStep() {
  return (replay.frames.length-1) + (replay.match.result ? 0 : 1);
}

// Draw and handoff are display frames, without a decision or any future events.
function presentationFrames(frames) {
  const result = [];
  for (const frame of frames) {
    const previous = result.at(-1);
    const record = frame.decision?.record;
    const kind = record?.action.kind;
    // Keep the outgoing offices through the last post, even when that action
    // advances the board. The engine only previews a settled succession.
    const nextPresident = frame.decision?.evidence.next_president;
    if (nextPresident && previous?.board.phase === "post_policy_discussion") {
      const debate = {
        nextPresident,
        president: previous.board.presidential_candidate,
        chancellor: previous.board.chancellor_candidate,
      };
      previous.policyDebate = frame.policyDebate = debate;
    }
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
        const to = e.reply_from ? " → "+publicName(e.reply_from) : "";
        item.append(portrait(e.author),node("strong",publicName(e.author)+to),node("small","#"+i));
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

function render(){
  const {frames}=replay,index=Math.min(step,frames.length-1);
  const stopped=step>index,f=stopped ? {...frames[index],decision:null,events:[]} : frames[index],b=f.board;
  const isReveal = f.events.some(e=>e.ballots);
  const executive = executiveEvent(f);
  const phase = vetoEvent(f) ? "Legislative session · Veto" : f.chaos ? "Chaos · Top of deck" : f.crisis ? "Election tracker full" : executive ? powers[executive.power][0] : f.delivery ? "Legislative session" : isReveal ? "Election result" : f.decision?.record.action.policy_index != null ? "Legislative session" : name(b.pending_power||b.phase);
  $("phase").textContent="Round "+(isReveal ? f.decision.record.round_number : eventRound(f))+"  •  "+phase;
  $("action").textContent=headline(f,stopped);
  table(f, step, inspect);
  animateEnactment(f);
  chaosBorder(Boolean(f.chaos));
  showFinale(f, render);
  for(const key of ["chat","history","inspect"])$(key).classList.toggle("on",panel===key);
  $("discussion").hidden=panel==="inspect";
  $("decision").hidden=panel!=="inspect";
  if(panel!=="inspect")transcript(index);
  else inspector(index, selected, inspect);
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
    setReplay(await getJson(`/api/matches/${id}`));
    replay.allFrames = presentationFrames(replay.frames);
    replay.sourceIndex = new Map(replay.allFrames.map((frame, i) => [frame, i]));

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
