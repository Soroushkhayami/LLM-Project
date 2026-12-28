# Agent design: four stages around a small model

Agreed on 2026-12-24 as the basis for the team's VAKRA agent. It keeps the PGV
idea from the guide and changes it where newer results suggest something better.
Nothing here has been measured with our model yet.

**Principle:** the model stays the same. We give it smaller decisions, and plain
code does every check that does not need a model.

| Stage | What it does | Mainly helps | Based on |
|---|---|---|---|
| 1. Policy check | The model reads the policy once and decides whether documents or APIs are forbidden for this question. Code then removes the forbidden tools. | 4 | [Solver-aided policy checks](https://arxiv.org/abs/2603.20449) (we use plain rules, not a solver) |
| 2. Tool search | Split the question into parts, search tools for each part by keyword (BM25) and by meaning, merge the rankings, keep about 25. | 2, 3, 4 | [ToolQP](https://arxiv.org/abs/2601.07782) (we skip its training) |
| 3. Step by step | One tool call per step. Code checks tool name, required inputs and types before the call; on a mistake, the same step is repaired, with a limit on attempts. | 1 (SLOT), 2, 3 | [CUGA on VAKRA](https://huggingface.co/blog/ibm-research/cuga-lessons-from-vakra), [RETO](https://arxiv.org/abs/2602.18968) |
| 4. Final check | Return only the requested value, and check that it came from a tool result. If no allowed tool can answer, say so. | all | CUGA, [Three Roles, One Model](https://arxiv.org/abs/2604.11465) |

Capability 1 has 9 to 26 tools per question, so stage 2 has little to cut there.
SEL questions fail mostly at choosing the tool, so they need separate help, such
as clearer tool descriptions. That part is still open.

## How we measure it

- Daily work uses `mini_dev` (100 questions). Report numbers use `final`
  (200 questions), which we do not look at while developing.
- Runs: baseline, baseline + each stage alone, all stages, all stages minus one.
- The baseline is VAKRA's own ReAct agent and its own tool shortlist, cut to 40
  tools (`--top-k-tools 40`). VAKRA's default of 128 is impossible for us: 128
  tools took about 59,000 tokens, and Qwen2.5 accepts 32,768. Stage 2 has to
  beat VAKRA's shortlist at the same number of tools.
- The sets share no question text, also across capabilities: capabilities 1 and 2
  have 754 questions in common. 39 questions with answers over 5 MB are left out.
- 25 questions per capability is small: one question is 4 points. Treat small
  differences on `mini_dev` as noise.
- Both sets are balanced on purpose, not representative. Questions that must be
  refused are over-represented in capability 4, so report results per type too.

## Not now

Fine-tuning (QLoRA), until we know what the stages achieve without it.

## References

Benchmark:
- A. R. Naik et al., "VAKRA: Evaluating Multi-Hop Reasoning Across APIs and Retrieval Under Tool-Use Policies," 2026. [arXiv:2608.12282](https://arxiv.org/abs/2608.12282)

Stage 1, policy check:
- C. Winston, C. Winston, and R. Just, "Solver-Aided Verification of Policy Compliance in Tool-Augmented LLM Agents," 2026. [arXiv:2603.20449](https://arxiv.org/abs/2603.20449)

Stage 2, tool search:
- W. Fang and J. Glass, "Beyond Single-Shot: Multi-step Tool Retrieval via Query Planning" (ToolQP), 2026. [arXiv:2601.07782](https://arxiv.org/abs/2601.07782)

Stage 3, step by step:
- T. Zhe et al., "Robust and Efficient Tool Orchestration via Layered Execution Structures with Reflective Correction" (RETO), 2026. [arXiv:2602.18968](https://arxiv.org/abs/2602.18968)

Stages 3 and 4:
- IBM Research, "Harness Engineering Through Configuration: What VAKRA Taught CUGA," Hugging Face blog, 2026. [Link](https://huggingface.co/blog/ibm-research/cuga-lessons-from-vakra)

Stage 4, final check:
- S. A. McClendon, J. Gallego-Feliciano, S. Zervoudakis, and A. Saravanos, "Scaffolding a Single Frozen Small Language Model in Three Roles at Inference Time" (cited above as "Three Roles, One Model"), 2026. [arXiv:2604.11465](https://arxiv.org/abs/2604.11465)
