# Secret Hitler

Secret Hitler is a hidden-role game for 5–10 players. Each player belongs to the Liberal or Fascist team. Hitler is a special role on the Fascist team, not a separate team.

## Winning

The game ends immediately when either team meets a win condition:

- **Liberals win** if five Liberal Policies are enacted or Hitler is executed.
- **Fascists win** if six Fascist Policies are enacted or Hitler is elected Chancellor while at least three Fascist Policies are already enacted. Nominating Hitler, electing Hitler President, or enacting the third Fascist Policy with Hitler already in office does not trigger this win.

## Setup

Assign roles at random using the starting player count:

| Starting players | Liberals | Ordinary Fascists | Hitler |
|---:|---:|---:|---:|
| 5 | 3 | 1 | 1 |
| 6 | 4 | 1 | 1 |
| 7 | 4 | 2 | 1 |
| 8 | 5 | 2 | 1 |
| 9 | 5 | 3 | 1 |
| 10 | 6 | 3 | 1 |

Every player privately learns their own role. Liberals learn no other roles. Ordinary Fascists learn the identities of Hitler and all other ordinary Fascists. In games starting with 5–6 players, Hitler also learns the identity of the ordinary Fascist. In games starting with 7–10 players, Hitler learns no other roles.

Party membership is distinct from role: a Liberal belongs to the Liberal Party, and both Hitler and ordinary Fascists belong to the Fascist Party. Learning that someone belongs to the Fascist Party does not distinguish Hitler from an ordinary Fascist.

Set a fixed player rotation and randomly select the first Presidential Candidate. No Chancellor Candidate has been nominated yet, and no players are term-limited. Start with no enacted Policies and an Election Tracker value of zero. Shuffle six Liberal and eleven Fascist Policies into one hidden, ordered deck; start with an empty discard pile. Choose the [Presidential Power schedule](#executive-action) by starting player count; it does not change after executions.

## Elections

Each round begins with an election. A successful election leads to a Legislative Session unless it ends the game. Enacting a Policy may then require an Executive Action before the next election.

1. **Select the Presidential Candidate.** After the first election, the candidacy normally moves to the next living player in the fixed rotation, whether the previous election passed or failed. A [Special Election](#call-special-election) temporarily overrides this rotation.
2. **Nominate a Chancellor Candidate.** The Presidential Candidate nominates another living, eligible player. Players may discuss prospective nominees before the nomination.
3. **Vote on the proposed government.** Players may discuss the proposed government before voting. Every living player, including both candidates, casts one yes or no vote. Ballots stay private until all votes are cast, then all ballots are revealed together. The government is elected only if a strict majority votes yes; a tie fails.

### Chancellor eligibility

The last elected President and Chancellor are term-limited: neither may be nominated for Chancellor. Once five or fewer players remain, only the last elected Chancellor is term-limited. Term limits never affect who can become President. A failed vote does not change the last elected government; an elected government counts even if it later vetoes its agenda. Chaos clears both term limits, but the living-player and no-self-nomination requirements still apply.

### Election result

- **Elected:** The candidates become President and Chancellor. If at least three Fascist Policies are already enacted, immediately determine and publicly announce whether the new Chancellor is Hitler. If so, the Fascists win; otherwise, proceed to the Legislative Session. Before that threshold, no role check is announced.
- **Rejected:** Advance the Election Tracker by one. Resolve chaos if triggered, then begin the next election if the game is still running.

### Election Tracker and chaos

Each rejected government or approved veto advances the Election Tracker by one. Electing a government does not by itself reset the tracker. Enacting any Policy resets it to zero, whether the government enacts it or it is enacted through chaos.

When the tracker reaches three, the country enters chaos: immediately reveal and enact the top Policy of the deck. The Policy counts toward victory and the thresholds for the Hitler election check and veto, but grants no Presidential Power. Clear the term limits from the last elected government. If the deck is empty when chaos needs a Policy, first shuffle the discards into a new deck. After the chaos Policy is enacted, [replenish the deck](#policy-deck) if needed.

## Legislative Session

1. The President privately draws the top three Policies and intentionally chooses one to discard. Only the President sees the original three; give the Chancellor the remaining two together, with no signal about the President’s choice.
2. The Chancellor privately sees the two Policies and intentionally chooses one to discard, publicly enacting the other. If the veto is unlocked, the Chancellor may instead request a veto.

No discussion or signaling is allowed during this phase. The formal veto request and response are game actions, not discussion. Neither officeholder may randomly choose a Policy, shuffle their options before discarding, or use any other procedure that signals hidden information or avoids making a private, intentional selection. Discarded Policies are not publicly revealed.

If the game continues, replenish the deck if needed. After a government enacts a Policy, hold a public post-Policy discussion. Then resolve any Presidential Power granted by the Policy and begin the next election. If no power was granted, begin the next election after discussion.

### Post-Policy discussion (Secret Bench)

This benchmark discussion window opens only after a government enacts a Policy and the Legislative Session has ended. Living players can question the President and Chancellor, who may explain their decisions and make truthful or false claims about the Policies they saw. The game does not reveal the hands or verify those claims. Skip this window after a game-ending Policy, an approved veto, or a Policy enacted through chaos.

### Veto

After the fifth Fascist Policy is enacted, veto is available in all subsequent Legislative Sessions. The President still draws three Policies and discards one as usual. After seeing the remaining two, the Chancellor may request a veto instead of enacting either Policy.

- If the President declines, the Chancellor must enact one of the two Policies and discard the other.
- If the President agrees, both remaining Policies are discarded and the session ends without the government enacting a Policy. Advance the Election Tracker by one and resolve any resulting chaos before the next election. An approved veto does not grant a Presidential Power or clear term limits on its own.

### Policy deck

If fewer than three Policies remain at the end of a Legislative Session or after chaos, replenish the deck. If a veto triggers chaos, resolve chaos before this check. Shuffle all remaining deck Policies together with the entire discard pile to form the new deck. Do not reveal the unused Policies or keep them on top in their previous order.

## Executive Action

When a government enacts a Fascist Policy that grants a power, the sitting President must use it once before the next election, regardless of party. Players may discuss how to use it, but the President decides. Powers cannot be skipped, saved, or stacked.

| Fascist Policy number | 5–6 starting players | 7–8 starting players | 9–10 starting players |
|---:|---|---|---|
| 1 | None | None | Investigate Loyalty |
| 2 | None | Investigate Loyalty | Investigate Loyalty |
| 3 | Policy Peek | Call Special Election | Call Special Election |
| 4 | Execution | Execution | Execution |
| 5 | Execution | Execution | Execution |
| 6 | Fascists win | Fascists win | Fascists win |

### Investigate Loyalty

The President selects a living player who has not been investigated before. The selected player is public, but only the President learns that player’s party membership, not their role. The President may share or lie about the result. No player can be investigated twice in the same game.

### Call Special Election

The President chooses any other living player as the next Presidential Candidate, even a term-limited player. That candidate nominates an eligible Chancellor Candidate and the election follows the normal rules.

After the special round, ordinary rotation resumes with the next living player after the President who called the Special Election, not after the special candidate. This applies whether the special vote passes or fails. If the caller chose the player who was already next in rotation and that player is still in the game, they run twice in a row.

### Policy Peek

Only the President sees the top three Policies of the deck. The peek does not remove or reorder them.

### Execution

The President publicly selects a living player to execute. If that player is Hitler, publicly reveal that fact and end the game in a Liberal victory. Otherwise, reveal neither role nor party membership. An executed player is out of the game and can no longer participate in discussion, vote, or hold office.

## Discussion and hidden information

In the first round, the Presidential Candidate nominates immediately, without a pre-nomination discussion. Discussion of the proposed government still happens before voting. Later rounds also allow discussion before the nomination.

Outside the Legislative Session, players may discuss nominations, proposed governments, enacted Policies, and executive decisions during the corresponding discussion opportunities. They may make truthful or false claims about hidden information, including their role, the Policies they saw, or an investigation result. Claims do not reveal or verify the underlying private information. The mandatory Hitler checks on execution or election as Chancellor at the required threshold are resolved truthfully, not left to player claims.