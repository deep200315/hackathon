# Mira: the talk, word for word (about 8½ minutes)

Read the **SAY** parts exactly as written. Words in *[brackets]* are actions, not words to say.
Everything you need is already open in one Chrome window, in this order. Jump between tabs with **Cmd+1** to **Cmd+9**.

| Tab | Shortcut | What it is |
|---:|---|---|
| 1 | Cmd+1 | [The console](http://localhost:3000) (the opening screen and every live demo) |
| 2 | Cmd+2 | [Story PDF, page 1](../kit/Mira/WorkElate-Mira-and-the-910-shuttle.pdf) |
| 3 | Cmd+3 | Story PDF, page 2 (same file, page 2) |
| 4 | Cmd+4 | [System diagram](architecture/1-system-overview.drawio.png) |
| 5 | Cmd+5 | [Engine diagram](architecture/2-scoring-pipeline.drawio.png) |
| 6 | Cmd+6 | [Agent diagram](architecture/3-agent-flow.drawio.png) |
| 7 | Cmd+7 | [Memory diagram](architecture/4-memory-v2.drawio.png) |
| 8 | Cmd+8 | [Mira vs Robin](http://localhost:3000/compare) |
| 9 | Cmd+9 | [Evals](http://localhost:3000/evals) |
| T | Cmd+Tab | **Terminal**, already in the `engine` folder, with [demo-commands.txt](demo-commands.txt) open beside it to copy from |

**The one line to remember:** *AI talks. Rules decide. A checker sits in between.*

**Companion slides** (optional, in the console's look, can be downloaded as PowerPoint):
https://claude.ai/artifact/Az7tHtxqHy8JAckbw1C9k7. Every slide's footer says which step of this script it belongs to. The
extra "in depth" slides (four layers, the engine's three checks, the agent's five parts, memory's six parts) and the
"For the judges" slide at the end are for questions, or when you want to go deeper.

---

## Before you start (5 minutes before)
1. In **Tab 1** (the console), choose **Rules only**, size **1,000**, rider **Mira Sen**, move the slider to **08:43**,
   and press **Reset session**. Scroll to the top of the page.
2. In **Terminal**, run the three commands from `demo-commands.txt` once, so nothing is slow on stage. Then type
   `clear`.
3. Focus mode on, phone on silent, everything else closed.

---

## 1 · The opening (0:00 to 0:30)
**SCREEN:** Tab 1 (Cmd+1), the console, before anything is asked.
**SAY:**
> "Good morning. Every company is about to give its people an AI assistant. And the hard question is not whether AI
> can talk. It's whether you can trust what it says.
>
> When it doesn't know, does it guess? When something changes, does it notice? When you ask it to forget, can it
> prove it forgot?
>
> Today I'll show you an assistant you can trust. And I won't ask you to believe me. I'll prove it, live."

## 2 · The story (0:30 to 1:20)
**SCREEN:** Tab 2 (Cmd+2), story page 1.
**DO:** point at the picture, then the timeline, then the two black boxes at the bottom.
**SAY:**
> "Meet Mira. She checks parts at Tamarind Works, a company of ten thousand people. Every morning she takes the
> company bus, R017.
>
> At 8:40 her email says: Gate 4, leaving at 9:10. So she goes to Gate 4.
>
> At 8:52 the transport team moves her bus to Gate 7. Her email still says Gate 4.
>
> At 9:00 she's standing at Gate 4 next to Robin, who takes a different bus. Someone shouts: 'The bus has moved to
> Gate 7!'
>
> *[Pause.]* Which bus?
>
> They both ask Chief the same question. And the right answers are opposite. Mira must walk to Gate 7. Robin must
> stay at Gate 4."

## 3 · The stakes (1:20 to 1:50)
**SCREEN:** Tab 3 (Cmd+3), story page 2.
**DO:** point at "It takes four minutes to walk between the gates".
**SAY:**
> "It takes four minutes to walk between the gates. If Robin follows Mira, there's no time to walk back. He misses
> his bus, and his colleague on the night shift can't go home.
>
> So a wrong answer isn't a typo. It's a person stuck at the wrong gate."

## 4 · Why it's hard (1:50 to 2:40)
**SCREEN:** stay on Tab 3.
**SAY:**
> "And the records are messy on purpose.
>
> In the big company, twenty-nine people are called Mira Sen. There are sixty-one thousand emails, with forwarded
> rumours and look-alike senders. Email addresses change owners.
>
> Two official sources decide the gate: the transport sheet, and the marshal at the gate. They must agree.
>
> And the hardest minute is 8:52. A new sheet says Gate 7, but the marshal hasn't confirmed it yet. So the only
> honest answer is: we're still checking, please ask the transport desk. At 8:53 the marshal confirms. Now it's
> Gate 7.
>
> One minute. That's the whole challenge."

## 5 · The idea (2:40 to 3:30)
**SCREEN:** Tab 4 (Cmd+4), the system diagram.
**DO:** say the first three sentences slowly. Then trace the diagram with your cursor, from top to bottom.
**SAY:**
> "So we built Chief on one idea.
>
> AI talks. *[Pause.]* Rules decide. *[Pause.]* A checker sits in between.
>
> The AI can phrase the answer. It can never change the gate.
>
> Here's the whole system. At the bottom, a rules engine reads every record and works out the truth. Above it,
> Chief, an AI agent with tools and memory, talks to the rider. In between, a verifier checks every reply before
> anyone sees it. And around all of it, evals that test it like code.
>
> Four layers. Let me show you each one."

## 6 · Layer 1, the engine (3:30 to 4:00)
**SCREEN:** Tab 5 (Cmd+5), the engine diagram.
**DO:** point at the three diamonds one by one (who is asking, which ticket, which gate), then at the note box after
them, then at the yellow boxes.
**SAY:**
> "Layer one, the engine. Every question goes through three checks: who is asking, which ticket, which gate. Then it
> picks the note the rider may see. Each yellow box is a trap the organisers hid in the data."

## 7 · The engine, live (4:00 to 4:45)
**SCREEN:** Terminal (Cmd+Tab).
**DO:** paste command 1 from `demo-commands.txt` and press Enter.
**SAY:**
> "Here it is, live. Eleven thousand, one hundred and twenty-five questions. *[Point at "total".]* Under two
> seconds. Zero AI calls. Zero dollars."

**DO:** paste command 2 and press Enter.
**SAY:**
> "And the organisers' own checker: *[point at 20.00/20]* twenty out of twenty. The simple version, which re-reads
> everything for every question, takes over three minutes. Ours is about a hundred and ten times faster."

**DO:** paste command 3 and press Enter.
**SAY:**
> "Now, is it hard-coded? Let me change the world. I edit one record: Robin's marshal now says Gate 9 instead of
> Gate 4. *[Point at Before and After.]* The sheet and the marshal disagree, so Robin's answer changes to: ask the
> desk. Only that answer changed, in two ten-thousandths of a second."

## 8 · The minute that matters (4:45 to 5:45)
**SCREEN:** Tab 1 (Cmd+1), the console. Rules only, Mira Sen, 1,000, slider at 08:43.
**DO:** click **"Which gate for my shift bus?"**
**SAY:**
> "Now the minute that matters, in our console. 8:43: Gate 4, with a green tick."

**DO:** move the slider to **08:52** and click the same question again.
**SAY:**
> "8:52. Look at this amber box. *[Read it out.]* 'Heads up: at 08:43 I told you Gate 4. That changed at 08:52.'
>
> Nobody asked Chief to say that. It remembered what it told Mira, noticed it was no longer true, and corrected
> itself. And now it says: we're still checking, ask the transport desk. It doesn't guess."

**DO:** move the slider to **08:53** and click the same question again.
**SAY:**
> "8:53. The marshal confirms. Update: Gate 7. Walk."

## 9 · Layer 2, the agent (5:45 to 6:40)
**SCREEN:** Tab 6 (Cmd+6), the agent diagram.
**SAY:**
> "Layer two, the agent. This is how Chief thinks. First: who is asking. Then the AI, Gemini, decides which tools to
> call, and the tools only see this rider's data. Then the verifier. Pass, and you get a green tick. Fail, and the
> engine's own facts replace the draft."

**SCREEN:** Tab 1 (Cmd+1).
**DO:** click **AI agent**, keep the slider at **08:53**, type `Why did my gate change?` and press Enter. Then click
**Agent trajectory**, then **Open full view**.
**SAY:**
> "And here is every step it took: the tools it chose, the model call, the tokens, the verifier saying OK.
> *[Point at the cost line.]* And the cost of that answer: a fraction of a cent."

If you see the word **cached**, add: *"We asked this in rehearsal, so it came from our cache. A repeat costs nothing."*
**DO:** press **Esc** to close the full view.

## 10 · Layer 3, memory (6:40 to 7:30)
**SCREEN:** Tab 7 (Cmd+7), the memory diagram.
**SAY:**
> "Layer three, memory. Chief has three kinds of memory, and a ledger.
>
> Semantic memory is what is true: facts from the records, each with two clocks, when it was true and when Chief
> learned it. Episodic memory is what happened between us: what Chief told each person, and why. That's how it
> corrected itself a minute ago. Procedural memory is how to decide: the rules, written down. And the ledger is a
> diary no one can secretly edit: change any entry, and the chain breaks.
>
> And it can forget, provably."

**SCREEN:** Tab 1 (Cmd+1).
**DO:** click **Rules only**. Type `What is my note?` and press Enter. Then click **Forget my note**. Then type
`What is my note?` again and press Enter.
**SAY:**
> "Mira's note: 'Wait by the blue kiosk.' She asks Chief to forget it. Here's a receipt: a fingerprint, not the
> text. Ask again: gone. Our leak checker scans every reply, every prompt and every log line. Zero leaks."

## 11 · Mira vs Robin (7:30 to 7:50) *[skip this step if you are short on time]*
**SCREEN:** Tab 8 (Cmd+8), Mira vs Robin.
**SAY:**
> "Back to our story. 9:00, the big company, the same question from both of them. Mira: walk to Gate 7. Robin: stay
> at Gate 4. Two people, two right answers."

## 12 · Layer 4, evals (7:50 to 8:10)
**SCREEN:** Tab 9 (Cmd+9), Evals. Scroll slowly.
**SAY:**
> "Layer four, evals. We test the agent like we test code. Thirty-six hand-written conversations: rumours, trick
> prompts, cancelled passes, look-alike logins, forgetting. All thirty-six pass, with real Gemini too. Plus nearly
> five hundred automated tests."

## 13 · Why it matters (8:10 to 8:40)
**SCREEN:** Tab 4 (Cmd+4), the system diagram.
**SAY:**
> "So why does this matter for WorkElate? You're putting Chief in front of every employee. Four things decide whether
> that works.
>
> Trust: Chief never states a fact two sources don't agree on. Cost: most questions need no AI call at all.
> Privacy: forgetting is provable. Audit: every answer shows its work.
>
> And this pattern isn't just for buses. It works for any assistant that answers from changing records."

## 14 · The close (8:40 to 9:10)
**SCREEN:** Tab 1 (Cmd+1), the console.
**DO:** count the four points on your fingers. Slow down for the last two lines.
**SAY:**
> "Let me sum up. An engine that's right on both sizes, twenty out of twenty, a hundred and ten times faster, for
> zero dollars. An AI agent with tools, and a checker, so it can never state a wrong gate. A memory that corrects
> itself and can prove it forgot. And evals that prove it all, every time.
>
> AI talks. Rules decide. A checker sits in between.
>
> *[Pause. Look at the judges.]*
>
> Done. And checked. Thank you."

---

## If something goes wrong
| What happens | What to say | What to do |
|---|---|---|
| The console doesn't load | "Let me show you the engine directly." | Do step 7 in Terminal, then skip to step 12. |
| AI mode is slow or shows an error | "This is exactly why there's a checker and a rules mode." | Click **Rules only** and carry on. |
| A command fails | "Let me paste that again." | Copy it again from `demo-commands.txt`. Never type commands by hand. |
| You forget your words | "AI talks. Rules decide. A checker sits in between." | Go to the next step. |

## Questions afterwards
The five most likely questions, with one-line answers, are in [KEYNOTE-SIMPLE.md](KEYNOTE-SIMPLE.md#the-five-questions-youll-most-likely-get).
For deeper questions (memory, privacy, cost, scale), see Part 7 of [MIRA-KEYNOTE.md](MIRA-KEYNOTE.md#part-7-questions-the-judges-may-ask).
