# The Mira talk on one hand

**The slide deck, with the exact words in each slide's speaker notes:** https://claude.ai/artifact/Az7tHtxqHy8JAckbw1C9k7
**Terminal commands to copy:** [demo-commands.txt](demo-commands.txt)

Five fingers, five parts. Touch each finger as you go. If you forget everything, say the one line:

> **"AI talks. Rules decide. A checker sits in between."**

---

## 1. Thumb · THE BUS (the story)
**Show:** the story PDF, page 1 (`kit/Mira/WorkElate-Mira-and-the-910-shuttle.pdf`).
**Say:**
> "Mira and Robin are at Gate 4. Someone shouts: the bus moved to Gate 7! They ask Chief the same question,
> and the right answers are opposite. Mira must walk. Robin must stay. A wrong answer means a missed shift."

**Remember:** *same question, opposite answers.*

## 2. Index finger · THE IDEA
**Show:** `docs/architecture/1-system-overview.drawio.png`.
**Say:**
> "So we built Chief on one idea. AI talks. Rules decide. A checker sits in between. The AI can phrase the
> answer, but it can never change the gate."

**Remember:** *the one line.*

## 3. Middle finger · THE PROOF
**Show:** the terminal (in the `engine/` folder). Paste two commands:
```bash
python3 solve.py ../kit/Mira/data/10000/shuttle -o /tmp/rollout.jsonl --stats
```
```bash
python3 solve.py ../kit/Mira/data/10000/shuttle --update demo/updates/robin-gate9.jsonl --table dispatch --replay x85af90aa8608
```
**Say:**
> "Eleven thousand questions in under two seconds, for zero dollars, and the organisers' checker gives twenty out
> of twenty. And it isn't hard-coded: I change Robin's record, and his answer changes on its own."

**Remember:** *20 out of 20, under 2 seconds, $0.*

## 4. Ring finger · THREE TRICKS (in the console, http://localhost:3000)
Three clicks, three short sentences.

| Trick | Click | Say |
|---|---|---|
| **It corrects itself** | Rules only, Mira. Ask at 08:43, then at 08:52. | "It remembers it said Gate 4, sees that changed, and tells her before she asks." |
| **It shows its work** | Switch to AI agent, ask anything, open **Agent trajectory**. | "You can see every step the AI took, and what it cost: a fraction of a cent." |
| **It proves it forgot** | Ask "What is my note?", click **Forget my note**, ask again. | "Gone. And here's the receipt to prove it." |

**Remember:** *corrects itself, shows its work, proves it forgot.*

## 5. Little finger · WHY IT MATTERS
**Show:** back to the console.
**Say:**
> "For WorkElate, that means three things: people can trust it, it's cheap to run, and private data stays private.
> Done. And checked. Thank you."

**Remember:** *trust, cost, privacy.*

---

## The five questions you'll most likely get
| They ask | You say |
|---|---|
| Why not just use AI for everything? | "A wrong gate means a missed shift. Rules are exact and free, so the AI does the talking." |
| Isn't it hard-coded? | "No. I changed a record and the answer changed. You just saw it." |
| What if the AI makes a mistake? | "The checker compares every reply with the rules engine and replaces anything wrong." |
| What does it cost? | "The scored answers cost zero. Most chat questions cost zero. An AI answer costs a fraction of a cent." |
| How did you build it? | Answer honestly in one line, for example: "I designed it and tested everything, and used Claude Code as a pair programmer." |

If you don't know an answer: **"Good question. I'd want to check that properly before I answer."** That's a
strong answer, not a weak one.

## How to practise (10 minutes)
1. Say the one line out loud five times.
2. Touch each finger and say its one **Remember** phrase. Do it three times.
3. Do the whole talk once with the screens, reading the **Say** parts.
4. Do it once more without reading. Your own words are better than these.

The long version, with every detail, is [MIRA-KEYNOTE.md](MIRA-KEYNOTE.md). You don't need to memorise it. It's
there if a judge asks something deep.
