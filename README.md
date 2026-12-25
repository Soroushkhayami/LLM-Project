# Reliable API Chaining and Tool Selection with VAKRA

**Large Language Models — Course Project**  
Politecnico di Torino · Academic Year 2026–2027

[Research Paper](https://arxiv.org/abs/2608.12282) · [Official Benchmark](https://github.com/IBM/vakra) · [Hugging Face Dataset](https://huggingface.co/datasets/ibm-research/VAKRA)

## 1. Overview

Large language model (LLM) agents can interact with external systems through tools and application programming interfaces (APIs). However, reliable tool use remains challenging: agents must identify relevant tools, construct valid arguments, compose dependent operations, and interpret the returned information correctly.

This project investigates these challenges using **VAKRA** (eValuating API and Knowledge Retrieval Agents), an executable benchmark developed by IBM Research. Our focus is on **Subtask 1 — API Chaining** and **Subtask 2 — Tool Selection**.

We aim to establish reproducible baselines using the official ReAct implementation, identify the main causes of failure, and investigate inference-time improvements that make API-based reasoning more accurate and efficient.

The project is an experimental study of tool-using LLM agents, not a standalone chatbot or a new language model. The initial approach does not require model fine-tuning.

## 2. Research objectives

> Can schema-aware tool selection and state-aware API composition improve the reliability of LLM agents on API Chaining and Tool Selection tasks compared with standard ReAct?

Our objectives are to:

1. Reproduce the official baseline for both selected subtasks.
2. Analyze tool-selection errors, incorrect arguments, composition failures, and unsupported responses.
3. Investigate an inference pipeline that improves tool ranking, argument construction, and intermediate-state handling.
4. Evaluate the proposed approach using controlled comparisons and ablation experiments.
5. Assess performance improvements alongside their computational cost and limitations.

## 3. Benchmark scope

VAKRA evaluates tool-grounded reasoning across four capabilities. This project focuses on the first two, which provide complementary tests of structured API interaction.

| Capability | Description | Scope |
| --- | --- | --- |
| **1 — API Chaining** | **Compositional and nested calls over business intelligence APIs (SLOT and SEL)** | **Primary** |
| **2 — Tool Selection** | **Selecting relevant Dashboard APIs from a larger catalog** | **Primary** |
| 3 — Multi-Hop API Reasoning | Dependent reasoning over multiple structured APIs | Out of scope |
| 4 — Multi-Source Reasoning | Joint API and document retrieval with tool-use constraints | Out of scope |

### Subtask 1 — API Chaining

API Chaining evaluates the ability of an agent to compose operations in order to solve a user query. VAKRA provides two business intelligence interface styles:

- **SLOT:** A smaller collection of general-purpose tools with configurable arguments.
- **SEL:** A larger collection of specialized tools representing different operation and parameter choices.

The challenge is to construct a valid sequence of operations, maintain intermediate state, and supply appropriate arguments throughout the chain.

### Subtask 2 — Tool Selection

Tool Selection uses Dashboard APIs that expose relatively specialized operations. The agent must identify the most relevant endpoint from the available catalog, populate its arguments, and extract the correct answer from the returned data.

This setting provides a useful contrast with API Chaining: the main difficulty is often selecting an appropriate tool rather than composing a long sequence of generic operations.

### Illustrative example

A business user asks: *What was the total sales revenue in Turin in 2025?* The same analytical goal can be addressed through different interface abstractions.

```mermaid
flowchart TD
    Q["User query"] --> S["Subtask 1: API Chaining"]
    Q --> D["Subtask 2: Tool Selection"]
    S --> F["Filter by city"]
    F --> Y["Filter by year"]
    Y --> G["Aggregate sales"]
    D --> R["Select specialized sales endpoint"]
    R --> T["Execute with city and year"]
    G --> A["Grounded answer"]
    T --> A
```

This is an illustrative scenario. The actual tools, schemas, and execution semantics are defined by VAKRA.

## 4. Methodology

### 4.1 Baseline — Original ReAct

The baseline will use the ReAct agent supplied by the official VAKRA repository. The agent receives a benchmark query and available tools, iteratively selects and executes operations, observes their outputs, and generates a final response.

We will run the original agent separately for Capability 1 and Capability 2, using the official benchmark environment and evaluation framework. Execution traces will be retained for error analysis before any changes are made to the agent.

### 4.2 Proposed research direction

We intend to investigate a shared **schema-aware inference pipeline** with task-specific refinements. The precise architecture will be selected after analyzing baseline errors.

| Component | Purpose | Target |
| --- | --- | --- |
| Context-aware tool ranking | Rank relevant tools using the query, available schemas, and current execution state | Both subtasks |
| Schema-aware argument construction | Validate argument names, types, required fields, and evidence-supported values | Both subtasks |
| Intermediate-state tracking | Preserve relevant filters, identifiers, and intermediate results while composing operations | API Chaining |
| Candidate refinement | Reconsider tool candidates when a relevant endpoint is missing or the selected call fails | Tool Selection |
| Bounded self-correction | Retry or revise invalid actions within a fixed resource budget | Both subtasks |

The initial implementation will prioritize the components that address the most frequent errors observed in each baseline. We will not assume that all components improve performance.

The official VAKRA implementation already includes optional tool shortlisting. Our evaluation will therefore distinguish a simple static shortlist from any proposed context-aware refinement. Existing functionality will not be presented as a new contribution.

```mermaid
flowchart TD
    Q["Question and tool schemas"] --> R["Rank relevant tools"]
    R --> P["Select tool and construct arguments"]
    P --> V{"Validate against schema and evidence"}
    V -->|"Valid"| E["Execute API"]
    V -->|"Invalid"| C["Correct or reconsider"]
    C -->|"Within retry budget"| R
    C -->|"Budget exhausted"| L["Report unresolved task"]
    E --> M["Update execution state"]
    M --> S{"Sufficient evidence?"}
    S -->|"No"| R
    S -->|"Yes"| A["Generate grounded answer"]
```

The proposed agent will not access reference answers or gold tool trajectories during inference. Argument validation will allow legitimate transformations and will not impose artificial exact-match constraints on valid values.

## 5. Experimental protocol

The experimental protocol is divided into infrastructure validation, development, and final evaluation.

| Phase | Planned experiment |
| --- | --- |
| Smoke test | Run the official baseline on 5 samples per subtask |
| Development | Analyze failures and refine the proposed approach using approximately 50 samples per subtask |
| Final evaluation | Compare baseline and proposed variants on fixed held-out samples from both subtasks |
| Robustness analysis | Evaluate another compatible LLM and inspect performance across interface styles and tool-catalog sizes |

Sample counts and model selection will be adjusted to the available data, runtime, and API budget. Development and final evaluation samples will remain separate.

### Experimental configurations

| ID | Configuration |
| --- | --- |
| E1 | Original ReAct |
| E2 | ReAct with an improved instruction prompt |
| E3 | ReAct with the benchmark's built-in tool shortlisting |
| E4 | ReAct with schema-aware argument verification |
| E5 | Proposed task-specific pipeline |
| E6 | Proposed pipeline without selected components, for ablation analysis |

Final ablations will be defined once the proposed architecture is implemented.

Comparable experiments will use the same sample IDs, benchmark environment, model version, and declared resource budgets. Differences in tool calls, model calls, and computational cost will also be recorded.

### Evaluation metrics

All metrics follow VAKRA's definitions. The main four are the stages of the paper's "sieve of success" (Table 4). Each stage includes the ones before it, so they show where a question fails.

| Metric | Purpose | How it is calculated |
| --- | --- | --- |
| Tool selection accuracy (Tool) | Was the right tool chosen? | Share of questions where every reference tool was called |
| Argument name accuracy (ArgN) | Were the right argument names used? | Tool passes, and each reference call is matched by a call with exactly the same argument names |
| Argument value accuracy (ArgV) | Were the right values supplied? | ArgN passes, and the values match too (`"72"` and `72` are equal) |
| Task completion rate (Gnd) | **Primary metric:** is the final answer correct and grounded? | Share of questions scored 1 by the official VAKRA evaluator |

The remaining metrics support the error analysis:

| Metric | Purpose | How it is calculated |
| --- | --- | --- |
| Answer correctness | Agreement of the final response with the reference answer | Evaluator's judge model; only run when the tool results do not already contain the reference results |
| Groundedness | Support of the response by collected tool evidence | Evaluator's judge model; only the label "yes" counts |
| Composition failure rate | Frequency of incorrect or incomplete operation chains | Share of API Chaining questions where at least one reference call has no match in tool, argument names and values |
| Efficiency | Cost of solving the tasks | Average tool calls, model calls, tokens, latency and API cost per question |

An agent may solve a question with different tools than the reference, so Gnd can pass where Tool fails. Failed runs count as incorrect. Tool, ArgN and ArgV come from VAKRA's `scripts/error_analysis_script.py`, and the judge model is the paper's `gpt-oss-120b`.

Results will be reported separately for **SLOT**, **SEL**, and **Dashboard** interfaces. Where feasible, the analysis will include performance by tool-catalog size or chain complexity, paired completion-rate differences, uncertainty estimates, and an explanation of failure categories.

An execution that completes without errors will not automatically be counted as a correctly solved benchmark task.

## 6. Getting started

The project uses the official IBM benchmark environment. The supported setup procedure is described in the [upstream installation guide](https://github.com/IBM/vakra/blob/main/setup.md).

### Requirements

- Python 3.11 or later
- Git and a Python virtual environment
- Docker Engine with Docker Compose, or a supported Podman configuration
- Sufficient storage and memory for the benchmark environment and data
- Access to a tool-calling LLM (local or hosted)
- Access to the evaluator's configured judge model

A cloud-hosted LLM can be used to avoid running a large model on personal hardware. The benchmark tool environment still requires a compatible runtime. Google Colab may be useful for experimentation and analysis, but the complete container-based setup has not yet been validated there.

### Baseline setup

The commands below illustrate the upstream Linux-shell setup. For Windows or remote computing environments, follow the relevant runtime instructions and confirm Docker compatibility first.

```bash
git clone https://github.com/IBM/vakra.git
cd vakra

python3 -m venv .venv
source .venv/bin/activate

pip install -e ".[init]"
pip install -r requirements_benchmark.txt

make download
make build
docker compose up -d
docker compose ps
```

Before downloading the full benchmark, check storage requirements and determine whether the checked-out version offers a smaller capability-specific setup.

### Dataset access

The [public VAKRA dataset](https://huggingface.co/datasets/ibm-research/VAKRA) is available for initial development. Access to the [restricted test dataset](https://huggingface.co/datasets/ibm-research/VAKRA-GatedTest) can be requested through IBM's [test-access procedure](https://github.com/IBM/vakra/issues/new?template=gated_test_access.yml).

Use a Hugging Face read token when required. Verify that the benchmark runner points to the intended dataset split before starting an experiment.

### Run the baseline

After preparing the environment and configuring a supported LLM provider, use the built-in benchmark runner:

**Subtask 1 — API Chaining**

```bash
python benchmark_runner.py \
    --capability_id 1 \
    --domain <available-bi-domain> \
    --max-samples-per-domain 5 \
    --provider <configured-provider> \
    --model <model-id>
```

**Subtask 2 — Tool Selection**

```bash
python benchmark_runner.py \
    --capability_id 2 \
    --domain <available-dashboard-domain> \
    --max-samples-per-domain 5 \
    --provider <configured-provider> \
    --model <model-id>
```

Replace the placeholders with valid domain names from the selected dataset split and a supported model/provider combination. Refer to `python benchmark_runner.py --help` and the official documentation for the checked-out version.

These commands are adapted from the upstream setup and runner examples. They have not yet been tested for this group's environment. Detailed reproduction instructions will be added after the initial baseline is established.

### Credentials and reproducibility

Store API keys and Hugging Face tokens in environment variables or an ignored local configuration file. Never commit credentials, downloaded databases, or restricted benchmark data.

For each experiment, record the upstream commit, dataset revision and split, sample IDs, model identifier, prompt, decoding settings, iteration budget, environment configuration, and evaluator version.

## 7. Repository organization

The following is the planned repository structure. It will evolve as the implementation progresses.

```text
.
├── configs/                  # Model and experiment configurations
├── src/
│   ├── baseline/             # Official baseline integration
│   ├── api_chaining/          # Subtask 1 improvements
│   ├── tool_selection/        # Subtask 2 improvements
│   ├── common/                # Shared agent and validation components
│   └── evaluation/            # Supplementary metrics and analysis
├── experiments/              # Reproducible experiment entry points
├── notebooks/                # Exploratory analysis and visualization
├── tests/                    # Unit and integration tests
├── results/                  # Permitted traces and aggregate results
├── figures/                  # Final experimental visualizations
├── report/                   # Course report and presentation materials
└── README.md
```

The original IBM source code will be referenced as an upstream dependency. Large or access-controlled benchmark artifacts will not be redistributed.

## 8. Project roadmap

- [ ] Configure the VAKRA environment and select an LLM provider.
- [ ] Execute baseline smoke tests for API Chaining and Tool Selection.
- [ ] Establish reproducible development baselines for SLOT, SEL, and Dashboard APIs.
- [ ] Analyze execution traces and identify recurring errors.
- [ ] Design and implement the proposed inference improvements.
- [ ] Run held-out evaluation and ablation experiments.
- [ ] Analyze robustness, computational cost, and limitations.
- [ ] Prepare the final report, figures, and presentation.

**Current status:** Planning and baseline setup. Experimental results have not yet been established.

## 9. Results

Results will be added once the experiments are completed. The final analysis will compare the baseline and proposed pipeline for each selected subtask, identify the contribution of individual components, and report trade-offs in computational efficiency.

Performance improvements are research hypotheses, not established findings. Negative or inconclusive results will also be reported.

## 10. References and acknowledgements

- IBM Research, *VAKRA: Evaluating Multi-Hop Reasoning Across APIs and Retrieval Under Tool-Use Policies* (2026). [arXiv:2608.12282](https://arxiv.org/abs/2608.12282).
- [VAKRA official implementation](https://github.com/IBM/vakra).
- [VAKRA dataset and dataset card](https://huggingface.co/datasets/ibm-research/VAKRA).
- Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models* (ICLR 2023). [arXiv:2210.03629](https://arxiv.org/abs/2210.03629).

This repository is an independent academic course project based on VAKRA. The original implementation, datasets, and benchmark design are credited to their respective authors. Use and redistribution of upstream resources are subject to their corresponding licenses and access conditions.
