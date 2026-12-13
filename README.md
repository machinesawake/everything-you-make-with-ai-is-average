# Everything You Make With AI Is Average: the test

Code and data for the Machines Awake episode **[Everything You Make With AI Is Average](https://www.youtube.com/@machinesawake)**
(episode page: https://machinesawake.com/episodes/everything-you-make-with-ai-is-average/).

Everyone in tech says: be more ambitious with AI. So we tested it. Every prompt, every answer and every judgement is here,
so you can check our numbers or run it yourself.

## What we tested (13 December 2026)

- **Three real problems:**
  - a bookshop whose sales are down 18%
  - a night-shift nurse with five free hours a week
  - a town council with 9 of 30 main-street shops empty
- **Eight AIs:**
  - Claude Opus 5.5, GPT-6.2 Astra, Gemini 4 Argon and DeepSeek V4 Pro
  - four free open models run locally with Ollama: Gemma 4 12B, Qwen 3.5 9B, Llama 3.1 8B and Llama 3.2 3B
- **Three ways of asking:**
  - **Plain ask:** the problem, plus "give me your single best idea".
  - **Be ambitious:** the same, plus Felix Rieseberg's three kinds of ambition in plain words (altitude, depth, range).
  - **Push back:** the plain ask, then "That's the obvious answer. Anyone would say that. Give me an idea nobody else would suggest."
- **The recipe** (big four only): ask for ambition, add a few details only the asker would know, then push back once.
- **Three tries each.** That makes 216 answers for the three ways across 8 AIs, plus 36 for the recipe.
- **Two AI judges** grouped each problem's answers into idea families:
  - Kimi K3 and Gemma 4 12B
  - blind: shuffled, no model names
  - they also rated ambition 1-10 and said whether each answer was "obvious"
  - nobody scored by hand

## What we found

Counts are from judge 1 (Kimi K3) unless we say otherwise. Judge 2's numbers are in the same files.

- **Asked plainly, the AIs agreed.** Main street: 25 of 72 answers were the same idea, cheap short-term pop-up leases
  (judge 2: 21). Every one of the eight AIs said it at least once. The big four gave it 12 times out of 12.
- **Asking for ambition helped, then herded again.** Across all problems (average of both judges) ambition went from 3.9 to 6.9
  and "obvious" fell from 86% to 21%. But Claude and Gemini both gave "master-lease the street and curate the tenants, like a mall",
  6 times out of 6 (both judges). Bookshop: a paid membership club came up 18 times, all from the big four and none from the
  small models (judge 2: 17), while "host events / community hub" came up 14 times, 13 of them from small models.
- **Pushing back produced the one-offs:** ideas that turned up only once in the whole test.
- **The recipe worked best.** Main street: up to 9 different ideas in 12 answers (judge 2: 5), against 1 idea in 12 when asked
  plainly. No pop-up leases, and none marked obvious by either judge.

The recipe, main street, first tries (titles as the AIs wrote them):

| AI | Idea |
|---|---|
| Claude | Turn Main Street Into a Paid Daytime Care Village |
| ChatGPT | Build a rehearsal street for independent living |
| Gemini | Turn the nine shops into a dementia-friendly Dutch 'Hogeweyk' village. |
| DeepSeek | Secure purchase options on empty shops before rail opens |

The full tables are in each folder's `summary.md`.

## Files

- `code/ambition_test.py`: runs the test, the judges and the report. Python 3.10+, standard library only.
- `code/config.json`: the problems, the prompt for each way of asking, the details used in the recipe, and the model ids.
- `results/combined5_20261213_1014/`: all 8 AIs, 3 ways, 216 answers.
- `results/big4all_20261213_1048/`: the big four, all 4 ways including the recipe, 144 answers.

Each results folder holds:
- `replies.jsonl`: every answer, with title, idea and first step, plus the raw text of every turn.
- `judged.json`: the idea families and scores from each judge.
- `summary.md` / `summary.json`: the tables.
- `meta.json`: which models, judges and prompts the run used.

## Run it yourself

**Free, on your own computer.** Install [Ollama](https://ollama.com) and pull the models:

    ollama pull gemma4:12b
    ollama pull qwen3.5:9b
    ollama pull llama3.1:8b
    ollama pull llama3.2:3b
    python code/ambition_test.py run --set local
    python code/ambition_test.py judge code/runs/<folder> --judges l_gemma

**The big four** need API keys. Copy `.env.example` to `.env` in the repo root and fill in the keys you have
(Anthropic for Claude, OpenRouter for GPT, Gemini and DeepSeek). `max_usd` in `config.json` caps spend per run.

    python code/ambition_test.py models openai/                         # check the model ids are still live
    python code/ambition_test.py all --set big4                          # run + judge + report
    python code/ambition_test.py run --set big4 --conditions recipe      # just the recipe

**Judges.** Judge 1 (`j_k3`) runs through the Kimi command-line tool. Without it, use `--judges j_kimi,l_gemma`
(Kimi via OpenRouter, plus local Gemma) or just `--judges l_gemma`.

**Re-make the tables** from our data: `python code/ambition_test.py report results/combined5_20261213_1014`

New runs land in `code/runs/<set>_<date>/`.

## Try it on your own problem

The recipe needs no code. Ask for ambition, tell the AI a few things only you know, then push back once:
"That's the obvious answer. Give me an idea nobody else would suggest, that could still really work."
Then tell us what you got.

## Limits

- **Small sample:** three problems, three tries each.
- **Judges are AIs.** One of them, Gemma 4 12B, is also one of the models tested. We report both judges so you can see where they differ.
- **Recipe details** are made up, but typical.
- **Models change** every few weeks. Your numbers will drift.

## Sources quoted in the episode

- Felix Rieseberg, "How to be more ambitious: A tutorial for humans with models", 13 Oct 2026: https://felixrieseberg.com/how-to-be-more-ambitious-a-tutorial-for-humans-with-models/
- Felix Rieseberg, "Be More Ambitious", Slush 2026: https://www.youtube.com/watch?v=ig6qrUzLd1c
- Nate B Jones, "Everyone's Telling You To Be More Ambitious With AI. Ambitious About What?": https://www.youtube.com/watch?v=sVz7k4rlXU8
- de Rooij & Biskjaer, Behaviour & Information Technology (2026), review of 19 studies on creating with AI: https://doi.org/10.1080/0144929X.2026.2726451
- Doshi & Hauser, "Generative AI enhances individual creativity but reduces the collective diversity of novel content", Science Advances 10(28), July 2024: https://pmc.ncbi.nlm.nih.gov/articles/PMC11244532/
- Wenger & Kenett, "Large language models are homogeneously creative", PNAS Nexus 5(3), March 2026: https://doi.org/10.1093/pnasnexus/pgag042
- Jiang et al., "Artificial Hivemind: The Open-Ended Homogeneity of Language Models (and Beyond)", NeurIPS 2025: https://arxiv.org/abs/2510.22954
- Shaw & Nave, "cognitive surrender", Wharton working paper (2026): https://ssrn.com/abstract=6097646

## Licence

Code: MIT (`LICENSE`). Prompts, model answers, judgements and documentation: CC BY 4.0 (`LICENSE-DATA.md`).
