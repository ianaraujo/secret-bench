import { $, name, titleCase, publicName, replay, roster, node, pov, allowed,
  portrait, summary, powers, executiveEvent, vetoEvent, seatNumber, isFeaturedPower } from "./shared.js";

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

function showFinale(frame, render) {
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
function table(f, step, inspect) {
  const b=f.board,r=f.decision?.record;
  const executive = executiveEvent(f);
  const failed = f.events.find(e=>e.ballots && !e.elected);
  const president = f.chaos ? null : f.policyDebate?.president ?? f.vetoView?.president ?? executive?.president ?? failed?.government.president ?? b.presidential_candidate;
  const frameActor = f.delivery?.seat ?? (r?.action.policy_index != null ? r.seat : null);
  const election=f.events.find(e=>e.ballots);
  const known=new Map();
  for(const {decision:d} of replay.frames.slice(1,step+1)){
    if(d?.record.seat===pov())for(const k of d.evidence.known_roles)known.set(k.player??publicName(k.seat),k.role);
  }
  $("players").replaceChildren();
  b.rotation.forEach((id,i)=>{
    const role=allowed(id)?roster.get(id)?.role:known.get(publicName(id));
    const office=!b.living_seats.includes(id)?"Executed":president===id?"President":!executive && (f.policyDebate?.chancellor ?? f.vetoView?.chancellor ?? failed?.government.chancellor ?? b.chancellor_candidate)===id?"Chancellor":"";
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
    if(f.policyDebate?.nextPresident === publicName(id)) {
      const sign = node("b", "Next President", "office next-president");
      if (office) face.append(sign);
      else el.append(sign);
    }
    if(vote)el.append(node("em",vote.yes?"Ja!":"Nein!","ballot"+(vote.yes?"":" no")));
    el.onclick=()=>{inspect(id)};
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

export { ruleTarget, animateEnactment, showFinale, headline, table, chaosBorder };
