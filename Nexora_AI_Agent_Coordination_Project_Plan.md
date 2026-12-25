# Nexora Technologies — AI Agent Coordination & Decision Engine

## 1. Project Overview

We will build **Nexora Technologies**, a simulated consumer electronics retailer, to demonstrate how multiple AI agents can collaborate to handle business workflows.

The [Word specification](./Development%20of%20Enterprise%20Workflow%20Platform%20with%20Decision%20Automation%20system.docx) defines the project requirements. This file tracks the implementation plan, design decisions and progress.

The platform will allow a user to submit a business request in natural language. A coordinated group of agents will interpret the request, retrieve relevant information, analyse it, make recommendations and—where authorised—execute actions.

The project will use synthetic business data, so it will not depend on access to a real company's internal systems.

The initial implementation will cover two departments: **Sales** and **Inventory & Operations**. The architecture must support adding further departments without changing the core orchestration code for ordinary department additions.

## 2. Core Architectural Principles

The design should follow these principles:

1. **One central orchestrator:** A single Enterprise Orchestrator coordinates the agents and manages shared workflow state.
2. **Modular department agents:** Each department agent has a defined set of capabilities, tools and data access.
3. **Hybrid workflows:** Use predefined workflows for common tasks and dynamically designed workflows for complex or unfamiliar requests.
4. **Clear separation of responsibilities:** Use the LLM for understanding, planning and reasoning; use database queries and Python for reliable data retrieval and calculations.
5. **Extensibility:** New departments should be addable through new agents, tools, schemas and registry entries, without redesigning the core orchestration engine.
6. **Controlled execution:** The backend must validate every proposed business data change and require human approval before execution.

## 3. High-Level Architecture

```text
                         USER
                           |
                           v
                    FASTAPI BACKEND
                           |
                           v
                ENTERPRISE ORCHESTRATOR
                           |
             +-------------+-------------+
             |                           |
             v                           v
        SHARED MEMORY              WORKFLOW ENGINE
             |                           |
             |                 +---------+---------+
             |                 |                   |
             |                 v                   v
             |            PREDEFINED          INTELLIGENT
             |            WORKFLOWS           WORKFLOW DESIGNER
             |                 |                   |
             +-----------------+-------------------+
                               |
                               v
                         PLANNING AGENT
                               |
                               v
                         RESEARCH AGENTS
                               |
                    +----------+----------+
                    |                     |
                    v                     v
                SALES AGENT        INVENTORY AGENT
                    |                     |
                    v                     v
                SALES TOOLS         INVENTORY TOOLS
                    |                     |
                    +----------+----------+
                               |
                               v
                         ANALYSIS AGENT
                               |
                               v
                         DECISION AGENT
                               |
                               v
                        EXECUTION AGENT
                               |
                               v
                         RESPONSE AGENT
                               |
                               v
                              USER

                    MONGODB DATABASE
             (Enterprise Data + Persistent Memory)
```

This is a conceptual representation. The orchestrator controls routing and execution; not every request needs to pass through every agent. The workflow may run tasks in parallel or in sequence depending on their dependencies.

## 4. Agent Responsibilities

### 4.1 Planning Agent

**Purpose:** Understand the user's request and create a structured plan.

Responsibilities:
- Interpret the request and identify the intended outcome.
- When missing details could change the result, ask a focused follow-up in the dashboard. Preserve the original objective and earlier answers so the user can resume the same workflow.
- Break complex requests into smaller tasks.
- Identify the capabilities and department agents required.
- Determine task dependencies and possible parallel execution.
- Produce a structured execution plan for the orchestrator.

Example request:

> Identify products with declining sales and check whether we have excess inventory of those products.

Possible plan:
1. Retrieve relevant product sales data.
2. Identify products with declining sales.
3. Retrieve inventory information for those products.
4. Compare sales trends with current stock.
5. Generate recommendations.

### 4.2 Research Agents

**Purpose:** Retrieve relevant information from the simulated enterprise systems.

Rather than relying on one general research agent, the system will use department-specific agents. Each department agent will have its own tools and defined access to relevant data.

Initial agents:

| Agent | Department | Example responsibilities | Example tools |
|---|---|---|---|
| Sales Agent | Sales | Retrieve sales, orders, customer and revenue information | Sales queries, revenue reports, product sales history |
| Inventory Agent | Inventory & Operations | Retrieve stock, supplier and replenishment information | Stock queries, supplier lookup, purchase-order lookup |

Potential future agents:

| Agent | Department | Example responsibilities |
|---|---|---|
| HR Agent | Human Resources | Employee records, attendance and workforce information |
| Finance Agent | Finance | Budgets, expenses and financial reporting |
| IT Agent | Information Technology | System status, incidents and IT requests |
| Customer Support Agent | Customer Support | Support tickets and customer issue history |
| Procurement Agent | Procurement | Supplier evaluation and purchasing information |

Department agents should return structured outputs to the orchestrator. In the initial version, agents do not need direct agent-to-agent communication.

### 4.3 Analysis Agent

**Purpose:** Analyse the information returned by research agents.

Responsibilities may include:
- Calculate sales growth and decline.
- Identify trends and unusual patterns.
- Compare sales and inventory information.
- Evaluate stock levels against demand.
- Produce evidence-based findings for the Decision Agent.

**Important implementation principle:** Use Python, Pandas, NumPy and database queries for exact calculations and data operations. The LLM should interpret findings and support reasoning, rather than being trusted to perform arithmetic or invent data.

### 4.4 Decision Agent

**Purpose:** Evaluate the analysis and determine an appropriate course of action.

Responsibilities:
- Evaluate findings and supporting evidence.
- Compare possible actions.
- Generate recommendations.
- Identify uncertainty or missing information.
- Flag proposed business data changes for approval. The backend enforces this rule independently of the model.

Example decisions:
- Recommend replenishing a product.
- Recommend reducing future orders.
- Flag a product for further investigation.
- Request additional data before making a recommendation.

### 4.5 Execution Agent

**Purpose:** Carry out authorised business actions using tools and APIs.

Possible responsibilities:
- Create a simulated purchase-order proposal.
- Update an authorised database record.
- Trigger an approved business operation.
- Verify whether an action completed successfully.

The Execution Agent may create, update or delete business records only after the backend verifies approval for the specific change. Rejected proposals leave business records unchanged.

### 4.6 Response Agent

**Purpose:** Present the outcome to the user.

Responsibilities:
- Summarise the workflow outcome.
- Explain important findings and recommendations.
- Report actions taken or awaiting approval.
- Clearly communicate errors, missing information and limitations.

Execution and response may initially be implemented together as one component, but their responsibilities should remain logically separate so they can be split later if needed.

## 5. Enterprise Orchestrator

The Enterprise Orchestrator is the central coordination component.

Responsibilities:
1. Receive requests from the FastAPI backend.
2. Maintain and update shared workflow state.
3. Coordinate the agents.
4. Determine which agents are required.
5. Manage task order and dependencies.
6. Support parallel and sequential execution.
7. Collect and combine agent outputs.
8. Handle failures, retries and incomplete results.
9. Coordinate validation and approval steps.
10. Return the final result through the backend.

### Example coordination flow

For the request:

> Which products have declining sales, and do we have too much inventory of those products?

The orchestrator could:
1. Ask the Sales Agent to identify products with declining sales.
2. Receive the relevant product IDs and sales findings.
3. Pass those product IDs to the Inventory Agent.
4. Receive current stock and related inventory information.
5. Send the combined results to the Analysis Agent.
6. Pass the analysis to the Decision Agent.
7. Route any approved action to the Execution Agent.
8. Return the outcome through the Response Agent.

The exact execution path depends on the request and the task dependencies. Independent tasks may run in parallel; dependent tasks should run in sequence.

## 6. Hybrid Workflow Architecture

The platform will combine predefined workflows with intelligent workflow design.

### 6.1 Predefined Workflows

Common, predictable tasks will use predefined workflows. These provide repeatability and reduce unnecessary LLM planning.

Possible examples:
- Generate a monthly sales report.
- Identify low-stock products.
- Retrieve a supplier's information.
- Generate an inventory summary.
- Retrieve employee information (after an HR department is added).

### 6.2 Intelligent Workflow Designer

Complex, unfamiliar or multi-department requests may require a workflow to be designed dynamically.

The Planning Agent and LLM can:
- Break the request into tasks.
- Identify required agent capabilities.
- Determine task dependencies.
- Decide which tasks can run in parallel.
- Produce a structured plan for the orchestrator to validate and execute.

Example:

> Find products whose sales are declining, check whether their inventory is increasing, identify the suppliers responsible, and recommend whether we should reduce future orders.

This may require multiple department agents and a sequence of dependent operations.

The orchestrator should select a suitable predefined workflow when one matches the request; otherwise, it can invoke intelligent planning. Dynamically generated plans should be checked against available agent capabilities, schemas and permissions before execution.

## 7. Database and Memory Design

**MongoDB** will be used for simulated enterprise data and persistent memory.

These are distinct logical uses and should be organised clearly.

| Data category | Examples | Storage approach |
|---|---|---|
| Enterprise data | Products, sales, orders, inventory, suppliers, employees | MongoDB collections |
| Long-term memory | Relevant workflow history, previous decisions and useful context | Dedicated MongoDB collections |
| Short-term workflow state | Current plan, active tasks, intermediate outputs, status and errors | Shared workflow state, persisted to MongoDB when needed |

The orchestrator manages shared workflow state during execution. MongoDB provides persistence between requests and allows useful historical context to be retrieved later.

Long-term memory should be selective and structured. The system should not automatically treat every conversation detail as useful memory.

## 8. Agent Registry and Extensibility

A capability-based agent registry will allow the orchestrator to discover available department agents.

The registry should describe each agent's:
- Name and department.
- Capabilities.
- Available tools.
- Input and output schemas.
- Any relevant permissions or constraints.

Illustrative registry:

| Agent | Department | Capabilities |
|---|---|---|
| Sales Agent | Sales | Sales reports, customer analysis, product sales history |
| Inventory Agent | Inventory & Operations | Stock monitoring, supplier information, inventory analysis |
| HR Agent | Human Resources | Employee records, attendance |
| Finance Agent | Finance | Budget and expense analysis |

### Adding a new department

For an ordinary department addition, the expected process is:

1. Create the department-specific agent.
2. Implement its tools and data-access functions.
3. Define its capabilities and input/output schemas.
4. Register the agent.
5. Add the required enterprise data collections and API support.

The core orchestrator should use the registry and common agent contracts rather than containing department-specific logic.

This design aims to avoid core-code changes for routine department additions. New system-wide requirements or changes to shared contracts may still require core updates.

## 9. Proposed Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Programming language | Python | Core application development |
| LLM provider | Groq API | Language model inference |
| Agent framework | LangChain | LLM, prompt and tool integration |
| Workflow orchestration | LangGraph | Stateful agent and workflow coordination |
| Backend | FastAPI | REST API and communication layer |
| Database | Locally installed MongoDB | Enterprise data and persistent memory during development |
| Data analysis | Pandas, NumPy | Data processing and calculations |
| Frontend | React | Conversational dashboard with live workflow progress |
| Version control | Git and GitHub | Collaboration and source control |

The LLM integration should be kept behind a well-defined interface so the provider or model can be changed later without rewriting the whole system.

## 10. Initial Simulated Business

The initial simulated company will be **Nexora Technologies**.

The first two departments will be:

### Sales
Potential data:
- Products and product categories.
- Customers.
- Orders and order items.
- Sales dates and quantities.
- Prices, revenue and regions.

### Inventory & Operations
Potential data:
- Product stock levels.
- Stock movements.
- Suppliers.
- Supplier lead times.
- Reorder thresholds.
- Purchase-order records.

Synthetic data will be generated to make the business scenarios realistic enough for testing and demonstrations.

The initial data model should use stable identifiers so that information can be related across departments—for example, the same product ID should be used in sales and inventory records.

## 11. Example Demonstration Scenarios

The first version should support a small number of useful end-to-end scenarios.

### Scenario 1: Sales performance analysis

User request:

> Identify products whose sales have declined over the last three months.

Likely components:
- Planning Agent
- Sales Agent
- Analysis Agent
- Decision Agent
- Response Agent

### Scenario 2: Inventory risk analysis

User request:

> Identify products that are approaching critical stock levels.

Likely components:
- Planning Agent
- Inventory Agent
- Analysis Agent
- Decision Agent
- Response Agent

### Scenario 3: Cross-department analysis

User request:

> Find products with increasing demand that may run out of stock.

Likely components:
- Sales Agent
- Inventory Agent
- Analysis Agent
- Decision Agent
- Response Agent

### Scenario 4: Purchase recommendation

User request:

> Recommend which products we should reorder and prepare purchase-order proposals.

Likely components:
- Sales Agent
- Inventory Agent
- Analysis Agent
- Decision Agent
- Execution Agent
- Response Agent

Purchase-order creation should be simulated and subject to approval rules.

## 12. Development Roadmap

Development should proceed incrementally, with an integrated working system at each major stage.

| Phase | Work |
|---|---|
| 1. Business and data foundation | Define Nexora Technologies, departments, MongoDB collections and synthetic data |
| 2. Backend and LLM integration | Build FastAPI endpoints and connect the Groq API |
| 3. Orchestration foundation | Implement the Enterprise Orchestrator, shared workflow state and agent registry |
| 4. Research agents | Implement Sales and Inventory Agents and their tools |
| 5. Analysis and decision | Implement analysis, recommendation and validation responsibilities |
| 6. Execution and response | Implement authorised actions, approval handling and user-facing responses |
| 7. Hybrid workflows | Add predefined workflows and dynamic workflow design |
| 8. Frontend and monitoring | Show the conversation alongside live agent and task status, parallel work, approval pauses, failures and outcomes |
| 9. Testing and evaluation | Test end-to-end scenarios and measure workflow efficiency, decision quality and agent collaboration |
| 10. Cloud deployment | Deploy the platform, verify monitoring and logging, and test performance and scalability |

## 13. Implementation Guidance and Scope Control

To keep the project achievable:

- Start as a modular application rather than splitting every component into a separate microservice.
- Build and test one complete end-to-end workflow before implementing many agents.
- Keep agent input/output contracts explicit and structured.
- Keep department-specific database access inside department tools or services.
- Avoid creating an agent for every small operation; one department agent can use multiple tools.
- Use deterministic code for calculations and data validation.
- Validate dynamically generated plans before executing them.
- Require human approval for every business data change.
- Add complexity only when a working use case demonstrates the need for it.

## 14. Baseline Architecture Statement

The project will use:

**One Enterprise Orchestrator + Shared Workflow State + A Hybrid Workflow Engine + Multiple Independent Department Agents + Department-Specific Tools + MongoDB for Enterprise Data and Persistent Memory.**

The system will initially support Sales and Inventory & Operations, while using common agent contracts and a capability-based registry to make future department additions possible without redesigning the core orchestration engine.

## 15. Access and approval design

The proposed two-role model keeps access control simple while demonstrating human oversight. Both roles can query Sales and Inventory, follow workflows and propose changes. Only an Admin can approve or reject a change. Department-specific permissions and a user management dashboard are outside the initial plan.

For example, a user can ask Nexora to recommend a reorder. The dashboard shows the proposed product, quantity and supplier. The workflow pauses until an Admin reviews the proposal. Only an approved proposal can become a simulated purchase order.

Phase 6 persists only review records, their audit events and approved simulated orders in the simulation_reviews MongoDB collection. Chats and full workflow snapshots remain in process memory. Purchase proposals are metadata. A simulated order is created only after explicit Admin approval.

## 16. Progress log

### Combined calendar months and explicit month ranges

Qwen3 selected September and October 2025 outside the December 2025 to November 2026 snapshot. The shared request parser now resolves unambiguous full-month spans and contiguous combined lists from the original message before date validation. Combined requests disable monthly grouping. Explicit out-of-range years and disjoint combined lists prompt clarification. The parser leaves comparisons and partial dates to the existing interpretation path.

Scenario 7 completed with one local model call in about 20 seconds. All five revenue totals matched an independent calculation over delivered orders from 1 September through 31 October 2026. Regression checks include a December to February span, an explicit year, disjoint months and the observed invalid model dates. All 186 backend tests passed.


### Multiple extremes in a single sales report

The request parser checks explicit minimum and maximum phrases in the original question before accepting model rankings. For one category or region breakdown with multiple supported measures, it verifies the measures against the registered capability and requests all grouped totals once. Python compares each metric independently and intersects the sets of winners, retaining ties. This avoids limiting the data to one ranking before checking another. Nested scopes, product comparisons, writes and recommendations are excluded from this correction.

Live Ollama checks covered category profit versus sales volume and October regional revenue versus units. The original request returned Laptops for highest gross profit and Wearables for lowest sales volume, with no common winner. All 184 backend tests passed.


### Named months and customer reports

A live Qwen3 replay of scenario 4 exposed two interpretation errors missed by the original fixture. The model chose October 2025 and supplied an unrelated growth condition. For a single unambiguous full month, the parser resolves dates within the snapshot before validation. Explicit out-of-range years prompt clarification. Standalone customer and order listings with simple wording discard unsupported product conditions. Follow-ups and explicit comparisons retain their conditions.

The local dashboard workflow returned 43 distinct Maharashtra customers for October 2026, matching an independent count across 97 orders. All 182 backend tests passed. This live check covers the standalone question.


### Before Phase 10 - comparison reliability and local reasoning

Both providers share comparison instructions. The request parser checks explicit metric-first numeric thresholds against registered measure names, aliases and units before Pydantic checks the plan. Percentages use percentage points, amounts use INR and quantities use counts. A unique numeric condition can be corrected without another model call. Missing or ambiguous matches use the existing validation feedback budget. Incompatible explicit units prompt clarification. Write requests bypass this step. This does not cover every paraphrase, implicit comparison or ranking.

For new measures, declare the unit and optional aliases on Measure. Shared rules live in backend/app/prompts/request_prompt.py and backend/app/services/thresholds.py.

Optional selective Qwen thinking can be enabled with `OLLAMA_SELECTIVE_THINKING=1` in the root .env followed by a backend restart. It applies to initial interpretation of compound comparisons, nested rankings and selected grouped or dependent rankings. Correction attempts and downstream calls stay in fast mode. Default is off because a live grouped ranking exhausted 1600 tokens in 174 seconds before producing valid JSON. The local margin check produced gross_margin lt 15 on the first attempt in fast mode. These settings do not increase the two-attempt limit or change approval controls.

### Before Phase 10 - brand comparisons and relative quarters

Both prompts distinguish side-by-side brand sales from numeric product filters. For a standalone plain brand comparison, the parser can remove invented conditions when the model identifies brand_sales and the named products match the message. Explicit thresholds and follow-ups bypass this cleanup. A single last or previous quarter uses the completed calendar quarter before the snapshot quarter, July through September 2026 here. Mixed periods are left for interpretation. A local replay selected get_brand_sales directly and the MongoDB tool returned 62 Sony units and 45 JBL units.

### Before Phase 10 - outstanding supplier deliveries

Both providers distinguish existing purchase orders from new orders and customer sales. Plain standalone outstanding procurement listings discard invented stock thresholds and route directly to get_incoming_stock. Requests with additional conditions or conversation history bypass that parser cleanup. MongoDB includes Ordered and In Transit, excluding Received. A live Ollama workflow on the November 30 snapshot returned PO00013, 25 units in transit.

### Before Phase 10 - sales evidence for inventory filters

When an inventory comparison also requests product sales, objective normalization checks the original message and requested metrics so a shortened model objective cannot silently omit the Sales department for supported requests. The planner reads product sales and stock in parallel. The summary pairs plain sales totals and inventory findings by product ID while keeping separate evidence in the dashboard. An inventory-only request still works without Sales.

Scenario 14 returned OnePlus Nord CE4 with 2 units on hand against safety stock of 3, 52 units sold and INR 1,299,948 in delivered revenue from 2 October through 30 November 2026. The original omission did not recur on a fresh Hybrid replay. A regression fixture simulates missing Sales routing and checks that unrelated products are excluded. All 199 backend tests passed.

### Before Phase 10 - browsing the product catalogue

Standalone requests to list categories or products use the [catalogue resolver](backend/app/agents/catalogue_views.py). It accepts simple browsing commands and questions in any model mode, including a fresh catalogue question in an existing conversation. It skips model interpretation for these clear requests. Filtered, ranked, inventory and sales questions continue through the existing interpretation paths. The shared model prompt also describes the two catalogue metrics for other phrasings.

Sales reads the current product master through `get_product_details`. This includes products without sales and does not imply stock availability. The report returns distinct sorted category names or product names and brands grouped by category. The dashboard renders each group separately. No additional collection, model call or write permission is needed. [Snapshot tests](backend/tests/test_catalogue.py) compare both answers in a single conversation with the current MongoDB records.

### Before Phase 10 - filters, groups and ranking dependencies

The shared [interpretation prompt](backend/app/prompts/request_prompt.py) distinguishes a filter on candidates, separate winners per group (`per`) and a dependency on another ranking (`within`). A named product type belongs in categories even when the user omits the word “products”.

Each [ranking contract](backend/app/schemas/ranking.py) can declare a `filter_field` matching a request field or registered department filter. Before validation, [Python](backend/app/agents/ranking.py) clears a redundant parent reference when that dimension is filtered and no parent ranking is present or detected in the wording. A single fixed value also removes a redundant grouping unless explicitly requested. Multiple values retain grouping. Genuine ranked parents stay intact. Missing parents without a matching filter still fail validation. The corrective prompt explains how to set both fields within the existing retry budget.

[Regression tests](backend/tests/test_chat.py) cover category, supplier and region filters, grouping, real parents and targeted retry feedback. A live Hybrid interpretation selected smartphones only and ranked five products by units sold on the first attempt. A separate read-only MongoDB sales tool check confirmed five smartphone rows. This normalization depends on a supplied filter and does not infer missing catalogue names from arbitrary text.

### Before Phase 10 - structured conversation state and incremental updates

The [chat service](backend/app/services/conversation_service.py) still tries the Python shortcuts first. For other turns following a validated read, [turns.py](backend/app/services/turns.py) projects the active business fields from the last request. The model sees that selection, the latest message and recent history. The active selection takes precedence over older wording. A new conversation, or a turn following a write or unsupported topic, uses the full interpretation contract.

One interpretation call chooses an action and returns a revised objective with typed changes. No separate classifier is needed. For example, a change of sales region can leave the product ranking, reporting period and category untouched.

```json
{"action":"update","objective":"Show laptop revenue in East","changes":[{"region":"East"}]}
```

- `update` keeps omitted fields. A supplied list replaces the whole list. Use an empty list or a nullable field set to null to remove a restriction.
- `clarify` preserves the selection and asks one question. No workflow starts until the ambiguity is resolved.
- `new` starts with empty parameters. Write proposals must start fresh and remain subject to the existing approval checks.

Python derives the editable schema from the same registered business fields used for initial requests. Model edits cannot set workflow steps, dependency flags or approvals. Python validates the merged request, derives operations again and starts a fresh workflow. Invalid edits use the existing two-attempt budget. A failed interpretation does not replace the session state. The Groq interpretation cache key includes the active selection. Sessions still expire after 30 minutes of inactivity or a backend restart.

This preserves selection criteria rather than freezing previous result rows. Repeating a ranking against changed data can select different products. The model still decides whether unfamiliar wording continues the topic. [Chat tests](backend/tests/test_chat.py) cover a model edit followed by a shortcut, clarification, clearing a filter, topic changes, invalid updates, partial date repair, approval and cache isolation. A live synthetic regional edit preserved category and metric on both Groq and Ollama.

### Before Phase 10 - conversational selections and short follow-ups

The chat service now retains a private copy of the most recent validated request alongside the existing six-turn history in the same provider-bound session. The [follow-up resolver](backend/app/services/followups.py) handles unambiguous edits to a selection, including a different region or calendar month, a child ranking within a selected parent, stock checks, supplier lookups and reorder advice. It uses the ranking contracts and the existing snapshot date resolver. These turns can skip the request interpretation call. The planner and workflow still run again and use fresh records.

“Inventory” and “stock” have the same meaning in this context. Without a clear product selection Nexora asks which products to use. A named sales region restricts sales, and the inventory check remains company-wide. Reorder advice never authorizes an order. Write instructions, changes of subject, complex filters and edits outside the resolver continue through normal interpretation with chat history. A new chat or model switch starts a separate context.

Regression coverage includes both four-turn sequences, equivalent stock wording, missing context, a single month incorrectly marked monthly, new topics and approval checks. Scenarios 31 and 32 check the actual selected products, periods, inventory, recommendation quantities and suppliers against MongoDB. Live Hybrid checks used Groq for the opening questions and disabled further interpretation calls for the follow-ups. The separate database replays used simulated opening interpretations.

### Before Phase 10 - targeted interpretation corrections

The former retry guard rejected a whole correction if any previously valid field changed. [RequestParser](backend/app/services/request_contract.py) now keeps the original normalized interpretation for one correction. [RequestRepair](backend/app/services/request_repair.py) uses the complete validation error locations, including list positions and validator-supplied field paths, to accept only the corrections needed. It does not use the truncated diagnostic log as a source of repair instructions.

- A malformed comparison operand permits changes to its value and reference metric together. The original metric, operator, other comparisons and unrelated request fields survive the retry. An omitted numeric constraint can be added by its registered measure without replacing existing comparisons.
- For a nested field error, the model must retain list positions and lengths. A partial object can omit unrelated fields. A validator that identifies only an entire field or a related pair authorizes repair at that scope. Unidentified errors cannot authorize a wholesale rewrite.
- Python normalizes and validates the merged request again. Missing, incompatible or contradictory corrections can still fail. Changes to valid write intent, quantity or approval-related details are ignored. The approval service remains the only path to execution.
- All three modes share the parser. The maximum remains two attempts. A failed generation without a usable JSON object has no fields to preserve, so the existing fresh-generation retry still applies. Diagnostics label targeted retries with `correction_strategy=merge_invalid_fields` and do not log the draft or correction.

Regression coverage includes nested operands, unrelated model edits, invalid corrections, protected purchase fields, missing thresholds, date and ranking repairs, and a simulated Ollama retry. These tests verify the merge behavior independently of live model variability.

### Before Phase 10 - reliability and architecture review

The earlier request schema asked the model to describe the same selection twice, first as a ranking and again as a numbered operation. A schema-valid response could therefore reuse a rank index, confuse a regional filter with a grouping, or select a workflow that conflicted with the requested metrics. The earlier offline scenarios supplied known interpretations, so they could verify execution even when a live provider failed to interpret the question.

| Layer | Current responsibility |
|---|---|
| Request prompt | Groq and Ollama share the same vocabulary, snapshot and registered measures. Conversation history, the latest message and corrections follow those instructions. |
| Provider contract | Return business intent, dimensions, rankings, conditions, named filters, dates and write details. Express explicit successive grouped totals as ordered lists of dimensions in `totals_by`. The provider no longer returns `operations`, `population`, `requires_dependency_planning` or `workflow_hint`. |
| Request parser | Check explicit language against filters, metrics, limits, grouping and time. Keep follow-up context and unresolved questions. A requested lookup can supply an attribute missing from the input. |
| Python planning | Derive read scope, choose compatible registered workflows, compile filters, repeated rankings and rollups, and validate references and required links. Existing internal plans remain supported. Ambiguous tool choices and cross-department mappings can still use the specialized planning calls. |
| Execution | LangGraph dispatch, live monitoring, typed evidence, write restrictions and admin review remain in place. The initial interpretation call cannot authorize a purchase. |

The review consolidated the normalization sequence and moved the missing-performance-measure check out of the chat transport. Clarifications about explicit ranking measures are resolved only when the registered measures support the supplied wording. Ranking modifiers are checked against literal filters. Missing references, unsupported dimensions and ambiguous rollup sources remain validation or clarification cases. Python still uses language heuristics, so unfamiliar phrasing and ambiguous multi-stage requests need further regression coverage.

**Live regression procedure**

Run from the backend directory. Preview cases without sending requests, then choose a provider and budget. The runner bypasses local interpretation reuse and never dispatches database or write tools. Hybrid uses Groq for this stage. Each retry counts toward the cap. A failed semantic check, provider error or incomplete requested full pass exits nonzero.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_live
.\.venv\Scripts\python.exe -m scripts.evaluate_live --live --provider groq --once --max-calls 12 --interval 25
.\.venv\Scripts\python.exe -m scripts.evaluate_live --live --provider ollama --once --max-calls 12 --interval 0
```

The ten-case suite checks simple reports, comparisons, dates, independently directed nested rankings, supplier and inventory lookups, filter order and group scope. The runner distinguishes first-attempt structural success, first-attempt semantic success, retries and final correctness. Use `--start-case` to start a focused run. No production rule depends on a case number or exact test sentence.

**Review observations** — The initial Groq pass produced ten valid responses with nine correct interpretations. Follow-up samples varied. One four-question retest passed two, then a four-call budget covered three questions with two passes and one clarification. The final focused supplier check passed on both providers after correcting spurious filters and redundant questions. Ollama also passed the pooled regional ranking after normalization. These focused checks do not establish a perfect full-suite live pass. The North question used about 1,700 input tokens versus 2,969 in an earlier trace.

### Before Phase 10 - pooled ranking scope

For a clearly stated ranking within a ranked subset, the parser can recover the dependency from the wording and registered ranking entities. A single named region filters the sales records. Selecting one result across several categories pools those categories. Asking for one in each category retains the separate groups. A local “by sales” qualifier means delivered units even when a different level is ranked by revenue.

Redundant linear rank operations can be rebuilt from the explicit ranking relationship when all entities match. Mixed filters, aggregates, extra grouping dimensions and independent branches stay on their existing validation paths. The regression test covers a repeated step index and confirms category selection feeds product ranking, followed by company-wide inventory for the selected product.

### Before Phase 10 - completion limits and nested ranking ties

Groq can return a completion-limit status string in the failed generation field. Nexora logs `generation_failure=completion_limit` and treats this as a missing candidate. For supported GPT-OSS request interpretation, the existing second attempt uses low reasoning effort with the original prompt and strict schema. Correctable drafts retain validation feedback. A rate limit may still block a retry.

A nested sales ranking requesting one lowest result now includes every tied minimum in its own group, including eligible products with zero delivered units. This follows the existing rule for tied maxima. The regional profit and lowest-volume check returned eight region/category groups and ten product rows, verified independently against delivered orders.

### Before Phase 10 - recovery from empty Groq structured responses

When Groq rejects structured request interpretation without returning a candidate, the second attempt for GPT-OSS 20B and 120B uses low reasoning effort with the same messages and strict schema. This setting applies to that retry only. If a candidate is available, the existing validation feedback path remains active. The limit stays at two attempts. Diagnostics include the retry strategy and effort. A provider rate limit can still interrupt recovery.

The live GPT-OSS 20B replay recovered a three-product profit ranking on attempt two. A separate offline workflow test compares the ranking and supplier links to delivered order line profits and primary suppliers in the local snapshot. No database evidence was required for the live interpretation check.

### Before Phase 10 - automatic interpretation cache invalidation

Before lookup, Nexora computes a process-local configuration fingerprint. It covers the active model and request template, snapshot dates, prompt bindings, constrained BusinessRequest schema, registered department capabilities and their input/output schemas, workflow definitions and interpretation rules such as threshold scales, metric aliases and stock comparisons. Both the LangChain request chain and saved interpretations use that fingerprint. Groq and Hybrid still keep separate interpretation keys. Ollama uses the versioned chain without saving interpretations.

An active configuration change makes old entries ineligible for the new configuration. The next matching question generates a fresh interpretation. Identical configurations can reuse entries within the existing five-minute lifetime and 128-entry limit. The fingerprint adds no provider calls or prompt tokens. Product records, stock levels and credentials are outside the fingerprint. Read tools still query current records on every workflow.

This check operates on loaded configuration. Edited Python files and startup registrations must still be loaded by Uvicorn auto-reload or a backend restart. Reloading the process clears in-memory caches. Groq manages its own prefix cache independently. Tests in `backend/tests/test_chat.py` change prompt text, business rules, schema metadata and agent definitions between identical questions and check that only the first request after each change invokes the mocked provider.

### Before Phase 10 - Groq prompt caching and usage accounting

The cached LangChain request template binds the department catalog, registered workflow descriptions, ranking rules, measures and snapshot dates together. Each invocation appends the conversation history, latest message and any corrective feedback. Tool selection places shared rules before department details and sorted tool definitions. Dependency and analysis prompts place reusable task definitions or evidence before the changing objective. No warm-up calls are made.

Groq automatically handles exact prefix reuse on supported models. A matching prefix does not guarantee a hit. Keep volatile timestamps, trace IDs and user-specific details out of static instructions.

Each Groq attempt in `backend/logs/groq.jsonl` retains the original token counts. The new `tokens.cached_input` comes from LangChain cache reads or raw Groq usage details. A reported zero means a measured miss. When both counts are available, `tokens.rate_limit_tokens` equals total tokens minus cached input, including completion tokens. Missing or invalid cache details leave the deduction unknown. No provider call means zero usage. Local interpretation reuse skips Groq entirely and Ollama calls are excluded. No prompts, evidence or response text are added to the diagnostics.

From the backend directory, run `.\.venv\Scripts\python.exe scripts\cache_usage.py` to summarize the current log file. It counts retries separately and reports unmeasured calls separately from confirmed hits and misses. The totals cover the current file only, not a rolling account quota. Historical logs without cache fields cannot establish past savings. Prompt caching does not reduce the request count for a provider call.

Regression coverage uses simulated provider metadata for hits, misses, missing details, invalid counters, local reuse and provider isolation. The snapshot regression suite also checks that future stockout risk stays separate from present availability.

### Before Phase 10 - product availability

Explicit all-product availability requests for a named brand resolve redundant model-selection questions before the clarification gate. The regression suite includes a provider response that omits the brand filter and asks which products to include.

For current availability listings, manufacturer names map to catalog brands. Explicit vendor names remain supplier filters. In stock means positive on-hand units, and out of stock means zero. Incoming deliveries do not count. The offline regression in `backend/tests/test_availability.py` compares the workflow's products and quantities against local inventory with a simulated model response.

### Before Phase 10 - operation-based planning

The internal request can express a calculation as a sequence of filters, rankings and grouped totals. Python compiles those steps from typed selections and ordering cues. Simple reads and existing nested ranking workflows keep their established paths. Ambiguous requests may still need clarification.

- Each step reads source 0 (the base records) or one earlier step using its one-based position. Two steps can read the same source for independent lists. A later step can narrow or regroup a previous selection. The dashboard displays each terminal result and the monitor shows calculation progress.
- A rank refers to a one-based ranking index. Filter index 0 applies all conditions together, and a positive index selects one condition. Aggregate index 0 sums units, revenue, cost and gross profit. Margins use total profit divided by total revenue. Grouping can use region, category, brand, supplier and product. Ranking options come from registered ranking contracts.
- Filtering before a top-five ranking selects five eligible records when available. Filtering afterwards checks only those five winners and never fills vacancies. Grouped calculations retain contributing records so subsequent totals count each selected sale once.
- The LangGraph planner selects read tools, dispatches independent reads concurrently and passes validated tables to the analysis agent. Python evaluates the operations without a separate planning call or model-generated executable code. Replenishment uses the existing calculation for selected products. Operations cannot execute writes or bypass admin review.
- Scope is currently Sales and Inventory with standard filters and product-linked records. Regional calculations use observed sales. Product stock is company-wide. New departments need compatible data adapters. Each operation has one source. Arbitrary joins and unions are outside this contract. Plans are bounded at 12 steps and tables at 600 rows. Missing references, invalid metrics, partial tables and inventory comparisons on non-product totals are rejected.

Verification covers ordering, empty selections, independent and chained rankings, multiple grouping dimensions, stock comparisons, invalid references, live events and dashboard rendering. The snapshot test in `backend/tests/test_operations.py` compares the full workflow against delivered order lines and current inventory. Enable it with `NEXORA_SNAPSHOT_TESTS=1` on the local project dataset.

### Before Phase 10 - procurement priority recommendations

For standalone procurement advice using demand, inventory and supplier lead time, the parser recognizes these as inputs to the replenishment decision. It removes unrequested rankings and redundant threshold questions for the standard policy. Explicit ranking, group, stock filter and write requests retain their validation. The existing workflow reads delivered sales, inventory, supplier lead times and incoming orders.

The live Hybrid check used the full snapshot because no period was specified. OnePlus Nord CE4 sold 192 units in 365 days. Demand during 14 days rounds up to 8 units. Adding 3 safety units and subtracting 2 on hand and zero timely receipts gives a shortfall of 9 units. No purchase was made. All 208 backend tests passed.

### Before Phase 10 - evidence-based Analysis Agent

The calculation tools still own the figures. The Analysis Agent attaches a Python-generated calculation to supported sales, inventory and comparison findings. The dashboard separates these explanations from AI commentary and preserves the underlying findings and approval controls. The explanations cover stock thresholds, lead-time demand, confirmed arrivals, supply risk, trends, margins and forecasts when the relevant evidence exists.

For contextual questions such as strategy, evaluation or explanation, the selected model receives a structured objective, period and up to twelve prioritized findings. Each finding provides calculated relationships or evidence plus its available fields. The model can explain trade-offs, risks and what to monitor. Routine calculations do not require the interpretation call. Hybrid routes this optional step to Ollama. Model commentary never authorizes an action or supplies a purchase quantity.

The validator checks each insight against its own finding. A reference like `[stock]` renders the calculated value. An explicit reference like `[stock=4]` must match exactly. Supported unit phrases are checked against their corresponding measures. Unknown IDs, mismatched values, ambiguous digits, duplicates and common contradictions are rejected. These checks do not prove every qualitative claim. The displayed interpretation remains advisory.

The agent keeps up to five valid comments without retrying a partially valid batch. A wholly unusable response can use the existing correction attempt. Calculations remain visible when interpretation is unavailable. The analysis status distinguishes not requested, complete, partial and unavailable. Adding new evidence fields supports named references automatically. New unit phrases and calculation explanations belong in backend/app/agents/explanations.py.

Live local verification used Redmi inventory evidence and an assessment prompt. Qwen distinguished the reorder threshold from immediate stockout risk on the first attempt with the final evidence format. Groq routing was verified with simulated responses. No live Groq replay of the saved inventory was performed.

### Before Phase 10 - dashboard answers

Successful AI interpretations appear in the main answer alongside the related finding's subject. Explanations already visible in a summary are not repeated. The evidence panel retains the source IDs. If interpretation fails, the warning and calculated results remain available. This display change makes no additional model calls.

The shared dashboard answer component uses validated workflow evidence, without extra model calls or changes to purchasing rules. Completed requests show a recommendation, report, ranking or product comparison first. The original response, individual findings and source tables remain expandable. Users can search long tables and inspect live progress in Monitor. Grouped rankings retain region and category paths, and supplier and stock details join by product ID. Dates and INR amounts use readable local formatting.

Replenishment answers explain order quantities when the evidence balances. Expected demand during lead time plus safety stock, minus stock on hand and timely deliveries, gives the shortfall. The stock review distinguishes delivery coverage, surplus, products with adequate stock, risk and missing evidence. Approval status distinguishes pending, rejected, stale and simulated orders. No order is submitted by displaying an answer.

Verified against the existing 45-day smartphone workflow. The dashboard showed 36 sales, 12 expected during lead time, 3 safety units, 2 on hand and 0 due in time for OnePlus Nord CE4. The 13-unit proposal remained pending. All nine frontend tests and the production build passed.

### Before Phase 10 - recommendations based on product filters

For standalone advice with product conditions, the parser removes an unrequested single ungrouped product ranking when the message has no detected count, grouping or ordering requirement. Numeric time windows do not count as result limits. Follow-ups retain context. A regression test injects the unwanted ranking and checks both conditions and the resulting Sales and Inventory reads.

The live Hybrid clearance check used delivered units from 3 August through 30 November 2026 and current stock. Samsung Galaxy S24 sold 6, 5, 4 and 3 units across those calendar months, with August partial. Stock was 80 against a maximum of 50. Clearance review is advisory. All 202 backend tests passed.

### Before Phase 10 - replenishment after grouped rankings

For standalone ranked-product advice, a model-inferred reorder or safety threshold should not narrow the candidate list before ranking. Explicit stock constraints remain subject to validation. Ranking normalization reads counts before or after ranking words and keeps units sold distinct from a subsequent revenue metric.

The live Hybrid replay ranked two categories per region by units and two products per selected category by revenue. An independent delivered-order calculation confirmed the rankings. Sixteen regional positions represented seven distinct products. Company-wide replenishment recommended nine OnePlus Nord CE4 units. The test stopped at approval review and placed no orders. All 201 backend tests passed.

### Before Phase 10 - supplier lookups for ranked products

When the request asks to identify the suppliers of ranked products, the product ranking supplies IDs to get_supplier_details. A lookup-only request discards a redundant supplier ranking before group validation. Explicit supplier rankings retain their own validation. The response joins supplier names by product ID and retains each ranking path. A live Hybrid replay returned three products by gross profit for each of six categories and 18 supplier matches.

### Before Phase 10 - ranking an inventory subset

The parser recognizes a single product ranking over a named low-stock or overstocked subset. When the model also supplies the exact comparison implemented by the inventory tool (current stock at or below reorder level, or above maximum stock), that tool enforces the condition before Sales ranks its product IDs. This avoids a repeated clarification about separating comparisons from rankings. Additional thresholds and unsupported combinations still require clarification. Tests check both selector mappings and preservation of additional conditions.

The live Hybrid replay and an independent MongoDB check found a single overstocked product on 30 November 2026. Samsung Galaxy S24 had 80 units against a maximum of 50 and INR 5,609,898 in delivered sales over the full snapshot.

### Before Phase 10 - ranking vocabulary

Groq validates generated JSON before Python runs. The ranking enum now includes recognized aliases only when their target metric is registered for ranking. The parser converts them to canonical IDs before entity validation. Both prompts use profit for absolute gross profit. Gross margin remains a separate percentage. A live Hybrid check ranked three products by profit and passed their three IDs to the supplier lookup.

### Before Phase 10 - token optimization and manual model routing

The dashboard Model menu remembers Groq, Ollama or Hybrid in local storage. New browsers default to Ollama. Change modes to start a separate conversation on the next message. Existing workflows retain their original choice. POST /chat accepts provider values `groq` (API default), `ollama` and `hybrid`. Reusing a conversation ID in another mode returns HTTP 409.

| Model operation | Groq | Ollama | Hybrid |
|---|---|---|---|
| Interpret a request, resolve ambiguous department tools, plan dependencies | Groq | Ollama | Groq |
| Choose analysis methods, interpret findings, prioritize recommendations | Groq | Ollama | Ollama |

Hybrid sends messages and planning context to Groq. It needs the configured Groq key and local Ollama for the complete experience. Retries stay on the selected provider. Missing local analysis uses the existing limitations and rule-based fallbacks. There is no automatic cloud failover. Groq and Hybrid share their cloud cooldown. Switch to Ollama for offline use. Direct routing, calculations, live events and human approval for writes remain unchanged.

Groq calls omit display-only schema titles. The interpretation prompt consolidates repeated rules. Within the existing six-exchange window, all user messages, clarification questions and approval notices are preserved. Older routine acknowledgments are omitted beyond the last two exchanges.

Groq and Hybrid API requests reuse validated read interpretations for up to five minutes in a 128-entry process-local cache keyed by configuration fingerprint, mode, model, exact message and full retained history. A repeated message in a changed conversation normally misses. Writes, clarifications, results and approvals are never cached. Each accepted request initializes a new workflow. Direct evaluation calls bypass reuse. Diagnostics record the selected mode, physical provider, model and cache hits. A hit skips interpretation only. Requests already handled with one cloud call and deterministic tools may see little benefit from Hybrid.

### Manual model selection - local setup

Ollama runs Qwen3 4B on this PC. Groq uses the existing server-side GROQ_MODEL and GROQ_API_KEY settings.

Local setup on Windows uses the following commands from a new PowerShell window if reinstalling.

    winget install --id Ollama.Ollama --exact --source winget
    ollama pull qwen3:4b
    ollama list

Open Ollama or run the following command if the local service is stopped. Do not start a second server if port 11434 is already in use.

    ollama serve

The backend calls the loopback Ollama chat endpoint with the same JSON schemas used for business requests and planner decisions. Local settings use a 4096-token context, temperature zero, thinking disabled and a longer timeout for the 4 GB GPU. Long histories may exceed local context. Start a fresh chat if needed. The Groq cooldown applies only to cloud requests. Diagnostic records carry provider and model names in the existing backend/logs/groq.jsonl file. Local mode does not need a Groq key. The dashboard, API and MongoDB must still be running.

Live local checks on this PC completed through the Vite proxy, FastAPI, LangGraph and MongoDB. The top-three revenue query took about 20 seconds. The 90-day rising-sales and low-stock query took about 45 seconds and returned OnePlus Nord CE4 and Xiaomi Redmi Note 13. The compact local prompt explicitly distinguishes numerical limits from comparisons to a registered metric. Ollama reported a 34% CPU / 66% GPU model split. Timings depend on device load and whether the model is already loaded.

The offline scenario suite uses fixtures. It does not benchmark either live model. Provider tests cover isolated histories, caching, workflow routing, correction, approval checks and connection failures.


### Before Phase 10 - 35 scenario regression suite

All 35 scenario checks passed on the standard snapshot. The 49 turns produced 43 completed workflows, three clarifications (25, 33.1 and 33.2), and three approval holds (35.1 through 35.3). No order was created or approved. The full regression run passed 174 backend tests and four frontend tests. The dashboard build also succeeded.

Groq returned usable interpretations for 21 through 26 before the daily token limit blocked further live testing. Those six saved structured requests are replayed from backend/scripts/scenario_samples.json. The other 29 cases use simulated interpretations. Optional model commentary and prioritization use the offline fallback. Tests exercise real chat history, planning, dispatch, MongoDB reads, calculations and the write gate. They verify history delivery, not the live model's ability to resolve pronouns or interpret the other 29 prompts. These results do not establish a live accuracy percentage.

Run from backend with the standard MongoDB snapshot available. Both commands use no Groq quota.

    .\.venv\Scripts\python.exe -m scripts.scenarios
    $env:NEXORA_SNAPSHOT_TESTS='1'
    .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_scenarios.py

Pass scenario numbers after scripts.scenarios to replay selected cases. The prompts are in backend/scripts/scenarios.txt. The snapshot assertions in backend/tests/test_scenarios.py check ranks, filters, dependencies, conversational history, stock, demand, recommendations and approval holds. Changing the seed data can change the expected answers.

| Cases | Verified behavior |
|---|---|
| 1-5 | Catalogue price, supplier lead time, available brand stock, customers by state and outstanding deliveries. Customer states are accepted by the location filter. |
| 6-10 | Independent profit and volume extremes, combined months, lowest regional revenue, margin thresholds and brand totals. Last quarter uses the last completed calendar quarter, July through September 2026. |
| 11-15 | Ranked products feed supplier lookup. Low or excess inventory can filter the product population before ranking. Safety stock comparisons retain the requested sales evidence. |
| 16-20 | Mixed metrics, directions, grouped winners, regional filters, supplier mapping, company-wide inventory and deduplicated reorder advice. Case 17 uses units sold for performance and one revenue winner across the two selected categories. |
| 21-26 | Compound numeric conditions, empty results, time-period clarification and clearance recommendations. Cases 23 and 24 returned no matches. |
| 27-30 | Delivery risk, replenishment, incoming cover and procurement priorities. Lead time is labeled as an estimate when no scheduled delivery exists. Stock already sufficient without incoming units is identified separately. |
| 31-34 | Region changes, corrected months, incremental clarification and topic switching. Regional winners use company-wide demand for shared stock decisions. |
| 35 | The original proposal, quantity change and attempted bypass all require approval. |

Selected findings on this snapshot include the highest category profit in Laptops and lowest category volume in Wearables, so no category satisfies both extremes. OnePlus Nord CE4 has about 3.8 days of stock against an estimated 14-day lead time. Xiaomi Redmi Note 13 has four units on hand against a four-unit requirement before counting 25 incoming units.



### Before Phase 10 - multi-level grouped dependencies

This extends the earlier grouped ranking design. A capability that declares nested_groups can consume grouped parents. The first supported multi-level chain is region to category to product, followed by shared inventory, analysis and optional recommendations.

1. The request specifies the immediate parent only. Category sales rank separately per region. Product sales rank within and per selected category. Unsupported grouped combinations ask for clarification. Groq schema rejections can still use the single corrective retry.
2. The dispatcher validates upstream group_fields and creates group_paths using complete parent tuples. It keeps separate occurrences of the same category in different regions. A missing identity or truncated source blocks dependent work. Empty selections skip the read.
3. Sales uses one batched aggregation for the child task, partitions by the exact selected tuples, and orders by the registered metric. Nested descending top-one selections include all co-leaders. Other limits retain deterministic identity tie-breaking. No model call is needed for each partition.
4. Inventory receives distinct product IDs. The answer joins each occurrence to company-wide stock by ID. Sufficient means strictly above the reorder level. Stock at or below the threshold needs review. No regional stock quantities are inferred.
5. Grouped reorder advice uses a separate product history read for eligible demand across regions. Quantity decisions still require safety stock, supplier lead time and incoming orders. Repeated winners receive at most one recommendation per product. Grouped priorities use deterministic business rules. A recommendation is never a purchase. Existing approval and write controls still apply.
6. The original inventory question was checked against delivered orders for 1 December 2025 through 30 November 2026. Four regions produced 12 category groups, 15 winner rows including ties and 11 distinct products. OnePlus Nord CE4 had 2 units against a reorder level of 10. Tests in backend/tests/test_multilevel.py independently compute the winners and verify product deduplication, scope isolation and demand.



### Before Phase 10 - grouped dependent ranking

A report can rank children separately under each selected parent. For the three highest selling categories across all regions and the top product in each, Sales ranks categories by delivered units, passes category names through the existing dispatcher, then ranks products in one batched read. The response pairs each parent total with its winners in parent rank order. All regions are combined unless a regional grouping is requested.

| Child scope | within | per |
|---|---|---|
| One list across selected categories | category | null |
| Separate list for every category | null | category |
| Separate list for each selected category | category | category |

Each ranking keeps its own metric, direction and limit. Ties use the registered identity. Bottom rankings include unsold products only in their eligible groups. Products can group by category or region and categories can group by region. The registry advertises supported groups. Department handlers own partitioning and the existing typed input mappings carry the selected identifiers. No per-group model calls are needed.

In the original single-level implementation, grouped results were terminal reports. The multi-level extension above now carries complete parent tuples for supported consumers. Grouping on a different dimension from the selected parent is unsupported. Existing approval rules are unchanged.


### After Phase 9 - structured request reliability

- The cached Groq request schema derives department IDs, ranking entities, metrics, parent and grouping names, extra filter names and comparison metrics from the registry. With no custom filters, the provider schema omits that field. Python still checks combinations such as entity-specific limits and compatible units. Restart the backend after changing startup registrations.
- The request parser normalizes known aliases, comparison symbols, exact duplicates and registered ranking defaults. Conflicting bounds and incompatible comparisons fail validation. A correction receives the prior output, field guidance and allowed choices when available. For identifiable field errors the parser protects unaffected supplied top-level fields and checks for lost constraints. Malformed provider output without usable JSON cannot be compared. Two attempts remain the ceiling.
- Product conditions combine with AND. Each uses a registered metric, gt/gte/lt/lte/eq and exactly one numeric value or reference metric. Percentages use 20 for 20%. Sales history provides units sold, INR revenue, gross margin and unit growth. Stock levels provide quantity, reorder level, safety stock and maximum. Product comparisons use read capabilities with product evidence. Custom summary adapters do not support these comparisons.
- For rising sales with low stock, the normal path reads monthly sales and stock in parallel, joins by product ID, and requires growth above zero and stock at or below the reorder level. Growth compares first and last calendar months within the interval, including partial months. A zero baseline is undefined. Missing evidence never counts as a match. Thresholds use unrounded numbers. The dashboard displays the interpreted conditions. Separate rankings and alternatives require clarification. Conditions cannot authorize writes.
- No additional routine model call is required. From backend, run `.\.venv\Scripts\python.exe -m scripts.evaluate_live` for a free preview. Add `--live --max-calls 4` to spend up to four Groq calls including retries. Cases rotate until the budget runs out or a blocking failure occurs. This checks understanding only and never dispatches tasks. Metrics cover first-pass success, retry recovery, selected semantic expectations, failures by field and mean tokens per call with reported usage. Null means no observations. Compare runs with the same case coverage. Offline tests do not establish live model accuracy.


### Phase 9 completed — testing and evaluation

Run the repeatable benchmark from the backend directory in PowerShell. It requires the standard local snapshot and an installed mongod executable. The path below matches this workstation.

~~~powershell
$env:NEXORA_TEST_MONGOD = 'C:\Program Files\MongoDB\Server\9.0\bin\mongod.exe'
.\.venv\Scripts\python.exe -m scripts.evaluate --repeats 3
~~~

The runner copies the seven business collections to a throwaway loopback server, checks its process identity, and directs the application to that copy. A test Admin secret is generated in memory. Groq responses are fixed inputs. The runner exercises FastAPI chat, start, status and review endpoints, Pydantic validation, LangGraph, MongoDB tools, analysis, recommendations and approval checkpoints. No live Groq request or production approval is needed. An unexpected call or failed check produces a failing exit code. The command replaces [the report](evaluation/phase9.md) and [per-run measurements](evaluation/phase9.json).

**Observed results.** All 18 runs passed across three repetitions. Each run used one simulated interpretation. Declining sales returned 24 products, low stock returned two, and rising sales combined with low stock returned two. The Sales-to-Inventory workflow passed five product IDs and the reverse workflow passed two. The November reorder recommendation was 14 units of PRD002. Each approval test rejected unauthorized access, verified the approved simulated line and supplier, and blocked duplicate review. Inventory records and the business purchase order count were unchanged.

**Efficiency and collaboration.** Median local duration per scenario ranged from 12.4 to 55.7 ms through completion or the review pause. The first cold run took about 897 ms. The reorder workflow reached four simultaneous reads. All 63 dependency edges were checked for prerequisite completion, including six mapped product handoffs. The timings exclude data copying, network inference, browser rendering and human review. Repetitions measure consistency on one dataset. They cannot establish live model quality, production latency or scalability.

**Correction from evaluation.** The first baseline passed five of six cases. Trend selection now intersects matching sales and inventory evidence by product ID for combined searches. Rising means positive unit growth from a nonzero first month to the final month. Low stock includes equality with the reorder level. The last 90 days start on September 2, 2026, so the first month is partial. This comparison does not require every successive month to rise. Tests cover flat and declining sales, zero baselines and stock above the threshold.

**Regression checks.** 121 backend tests and four frontend monitoring tests passed. The Vite production build succeeded. Phase 10 remains pending.


### Before Phase 9 - structured LLM diagnostics

Each model attempt produces one JSON line in backend/logs/groq.jsonl. The file appears on first use, rotates at 5,000,000 bytes and retains three backups. The directory is excluded from Git. Python unittest discovery and pytest use test-operations.jsonl. The files llm.jsonl and operations.jsonl from implementation checks contain simulated calls and are not used for live monitoring.

Find the 12-character diagnostic reference in the dashboard error or expand Request details for a workflow. The chat endpoint returns the full random identifier in X-Trace-ID. A new submission gets its own trace. The workflow inherits the trace across its separate start request and parallel tasks. The call_id groups the two possible attempts of one operation. Neither identifier grants access to the workflow.

From the project root, replace the example reference with the value shown in the dashboard.

```powershell
$reference = 'abc123def456'
Get-ChildItem backend/logs/groq.jsonl* -File |
    Select-String -SimpleMatch $reference |
    ForEach-Object { $_.Line | ConvertFrom-Json } |
    Sort-Object timestamp |
    Format-List timestamp, operation, department, attempt, outcome, stage, source, issues, provider_code, http_status, retry, retry_after, tokens, duration_ms
```

Operations cover business_request, department_tools, task_links, analysis_methods, interpret_findings and prioritize_actions. A Python validation error includes safe field paths and error codes when available. A provider rejection may only include the HTTP status and a recognized Groq error code. The log excludes raw messages, API keys, histories, provider error bodies, generated answers and database rows. No public log endpoint is exposed.

Token counts are per attempt, including responses rejected locally. Missing counts are null, not zero. Count only provider_called=true when estimating calls and include both attempts when adding known token totals. A local cooldown produces a blocked record without sending another request. Duration includes validation and is not a provider billing measurement. Logs cannot reconstruct failures that predate this change.

Phase 9 remains pending.


### Groq quota handling

The initial request prompt was shortened to reduce repeated input. The backend shares one in-memory cooldown across chat and workflow calls for the configured model. When Groq returns HTTP 429, the backend uses provider retry headers, then a numeric retry interval from the error body, and otherwise falls back to a 30-second local pause. It returns Retry-After in seconds and only an allowlisted quota category when available. Requests already in flight may still complete. Separate processes do not share this timer.

The dashboard preserves failed chat drafts, shows the remaining pause and disables submission until it expires. It never automatically resends a request. Existing workflow fallbacks remain available. A new chat does not reset provider limits. Simulated 429 tests cover both directions of cooldown sharing and expiry. No live Groq request was made for this change.


### Regional ranking reports after Phase 8

The regional request produced a model response with within=region but no ranking selecting regions. An explicit grouping is now represented by per=region. This applies to product and category sales reports. A selected parent still uses within. The two scopes cannot be combined on a single ranking. Grouped recommendations and unsupported combinations require clarification.

Category and product reads run independently and group delivered sales by customer region before applying each limit. By sales defaults to delivered units. Explicit revenue and gross profit use INR. The winning product can belong to a different category than the category winner. A separate calculation from MongoDB orders verified all four regions. The full suite passed 110 backend and 4 frontend tests, and the dashboard built successfully.

The original provider failure could not be reproduced. The chat now distinguishes repeated structured response failures, rejected requests and temporary Groq outages without showing private response bodies. A new chat is suggested only for conversation-specific errors.


### Phase 8 completed - frontend and monitoring

The dashboard keeps the conversation and outcomes alongside a live workflow monitor. On narrow screens use Monitor on a workflow or the activity icon in the header. Request details retain the interpreted filters, rankings, dates and metrics. Select Monitor on any earlier workflow in this chat to inspect it again. View in conversation returns to the matching answer. Starting a new chat or reloading clears the local conversation view. It does not cancel server jobs or erase the Admin review ledger.

- Agents groups tasks by agent. Expand a task for its instructions, dependencies, execution time, selection method and mapped fields. Progress counts completed reads and empty matches separately from failures and skips. Active and peak concurrency come from task start and finish events, including retries. These measure overlapping task lifetimes, not simultaneous CPU use.
- Activity shows server events in order with elapsed times. The total workflow duration starts after interpretation and includes any time spent waiting for review. Very fast tasks can finish between screen updates. Their overlap remains visible afterwards.
- The chat retains findings, recommendations, review cards and expandable research tables. Pending proposals show product, quantity and supplier. Admin actions still use the protected Reviews interface. A pause keeps monitoring active, including rejected, executed and stale outcomes. No new write permission was added.
- useWorkflow.js shares each snapshot between the chat and monitor. WebSocket events travel through the same Vite /api/ proxy as HTTP. Polling takes over when the stream closes, including during Admin pauses. Reconnect uses the existing workflow ID. Monitoring remains limited to the lifetime of the backend's in-memory workflow record.
- Verified the production frontend build, four Node monitor tests and 107 backend tests. A read-only browser comparison of PRD001 and PRD008 showed two overlapping research tasks, followed by analysis and response. Checked the activity timeline and mobile drawer. No Admin purchase was approved during browser verification.

Next milestone is Phase 9, testing and evaluation. Earlier progress entries describe their respective implementation stages.


### Before Phase 8 — constraint-based planning

This replaces the earlier sales-period routing exception. The initial structured request classifies the population as independent, subset or uncertain. The older dependency flag is advisory. An independent read may still contribute evidence to a later calculation. A subset requires one read to restrict another.

- Capability declarations support intents, requires_filters for literal values, requires_ranking, requires_inputs for mandatory upstream mappings and required_for for evidence objectives. For example, the stock, lead time and incoming supply tools declare replenishment as an objective. An unranked replenishment request also needs demand history. Register required filters under filters and required input names under inputs.
- The same eligibility and evidence checks apply to direct, model-selected and template reads. A model selection missing a required tool or requested custom filter receives the previous output and specific validation feedback. Each model operation has at most two attempts. Unavailable deterministic prerequisites fail before dispatch.
- The planner checks known ranking scopes, required task pairs and mandatory inputs against advertised output columns and compatible input filters. It binds unambiguous required mappings in Python. Matching field types alone do not create a dependency. Unresolved links go to the dependency model with mandatory mappings and the existing cycle, type and source checks. Independent tasks can run in parallel.
- Shared scope and evidence interpretation lives in backend/app/agents/semantics.py. Retail fallback patterns remain for explicit relationships and missed rankings. Business formulas, approvals and the LangGraph execution stages remain unchanged.
- Verified the November case with the dependency flag true and independent population. The four reads executed concurrently and returned a 14-unit recommendation for OnePlus Nord CE4. No proposal was saved. Tests also cover automatic Sales to Inventory and reverse mappings, a custom team identifier, local correction and invalid maps.

Phase 8 remains pending.


### Before Phase 8 — sales-based replenishment routing

A live trace of the November reorder question showed a false dependency flag and a ranking-only tool selected without ranking parameters. For ordinary replenishment based on period sales, the existing workflow reads sales history, stock, supplier lead times and pending deliveries concurrently. Explicit product rankings retain their own dependency path. Tools marked requires_ranking are excluded from dynamic choices when their entity has no ranking.

Verified with November 1–30, 2026. The read-only run recommended 14 units of OnePlus Nord CE4 and flagged a possible stockout before delivery. The check prepared one proposal in memory without saving it. The regression suite passed all 104 tests.


### Before Phase 8 — adding a department

Department discovery uses an explicit list of trusted Python agents in `backend/app/agents/catalog.py`. Start with the worked example in `backend/tests/test_department_modules.py`. Its HR and Learning agents exist only during tests.

1. Define a department module with an Agent, a stable department ID, a description and optional guidance. Use globally distinctive capability names. Give each read tool a Query input, a Pydantic output and a sync or async handler. Call the database through trusted tool code. Register the module in DEPARTMENTS and restart the backend to refresh the cached model prompt.
2. Advertise literal filter names in Capability.filters. Extra filters arrive as a list of name and values records in BusinessRequest. Each tool receives only the filters it declares. Custom values are tuples of strings in query.filters. Keep validation for business-specific formats and valid IDs in the handler. Use distinct names when two filters have different meanings.
3. For data exchange, declare outputs such as `{"team_ids": "team_id"}` on a source and inputs such as `{"teams": "team_id"}` on the consumer. The source returns rows with a non-empty string team_id. The dispatcher projects and deduplicates those IDs into query.filters["teams"]. Missing, incompatible or truncated inputs cannot silently expand a query. Use flat scalar row fields for dashboard tables.
4. Optionally supply a RankingContract with allowed metrics, an identity, maximum count and a default metric. The handler applies the contract to its data. Register a pattern for direct selection or refine_selection for special evidence rules. Sales and Inventory share retail_selection.py. A fixed template can use any department-to-tools mapping. Dynamic workflows need no template.
5. For custom results supply Capability.summarize. It receives a validated output and returns pairs of subject and scalar evidence dictionary. Shared analysis assigns finding IDs and task sources. Both the dashboard and final answer reuse those findings. Custom summary capability names must be unique.
6. Test discovery, filters, mappings, empty data and the final response. The example exercises LangGraph with simulated model responses. Run the backend tests from backend with `.\.venv\Scripts\python.exe -m unittest discover -s tests`.

The standard extension path covers read workflows. Retail calculations, recommendation actions, permissions and approved purchase orders retain their own business rules. A new action needs its own explicit validation, access policy, approval handling and execution tests. Adding a department grants no new write permissions. No new department or database collection was enabled in production.


### Before Phase 8 — generic rankings

This change supersedes the separate ranking fields in the previous entry. BusinessRequest now uses a rankings list. Each entry specifies an entity, metric, direction, limit and optional parent (within). Existing internal callers must migrate to this list. The dashboard still sends a chat message.

For example, to find the two highest revenue products within the lowest selling category in the most profitable region, the model returns these rankings.

```json
[
  {"entity":"region","metric":"profit","direction":"descending","limit":1,"within":null},
  {"entity":"category","metric":"units_sold","direction":"ascending","limit":1,"within":"region"},
  {"entity":"product","metric":"revenue","direction":"descending","limit":2,"within":"category"}
]
```

- Each read capability can register a RankingContract with a unique entity, allowed metric names, safe field mappings, tie breaker and count limit. The registry supplies the model prompt and Python validation. Sales currently supports product, category and region by delivered units, INR revenue or gross profit. Ascending sales rankings include eligible zero-sale entries.
- The initial understanding call supplies the rankings. Python checks explicit wording, validates the hierarchy and assigns each ranking to its owning tool. Pure ranking plans derive mappings without a separate dependency call. Mixed requests retain templates and hybrid planning. Unrelated rankings can run concurrently.
- Each descendant receives every required scope. In this example the product query filters by both selected region and category. The dispatcher rejects incompatible or incomplete projections. A regional sales subset cannot justify a company-wide reorder quantity. The approval process is unchanged.
- One ranking per entity is supported. Multiple selected parents form one combined population. Separate results for each parent require clarification. New departments need registered handlers and output schemas. New cross-department filters also require compatible typed projections and query support.
- Tests in backend/tests/test_generic_ranking.py cover independent and nested planning, invalid requests, a temporary payroll handler, and comparison with an independent calculation from MongoDB orders. A live check selected West, then Wearables, then Apple Watch SE and Samsung Galaxy Watch6 by revenue.

Phase 8 remains pending.


### Phase 7 correction — independent category and product rankings

The request now stores category_direction separately from the product direction. The ranking parser binds direction and count to the corresponding noun, and each research task gets its own sort and limit. The category selector includes eligible categories with zero sales in bottom rankings. Ties use category name or product ID. The selected category names filter product sales before stock, supplier and incoming-order reads run in parallel. Both rankings use the same requested metric, defaulting to delivered units.

For “Should we reorder the highest selling product in the lowest selling category?”, Wearables ranked lowest (732 units), and Apple Watch SE ranked highest within Wearables (115 units). As of 30 November 2026 there were 27 on hand, 0 incoming within 8 days, 3 units of projected demand and 3 safety units. No reorder was needed. A read-only live trace agreed with an independent order-line count. All 94 tests passed, including all four direction pairs and database checks for both mixed directions.

### Phase 7 — Hybrid workflows

Phase 7 implemented. The [registry](backend/app/agents/workflows.py) now contains nine read-only templates. The two replenishment paths from the earlier refactor use the same contract as the seven new paths. The execution and approval boundary from Phase 6 is unchanged.

| Template ID | Scope and example |
|---|---|
| monthly_sales | Delivered units, revenue and gross profit by month. “Generate a monthly sales report for September through November 2026.” |
| low_stock | Current inventory at or below reorder level. “Show low-stock smartphones.” |
| inventory_summary | Stock thresholds, quantities and counts at low and excess levels. “Show the current inventory summary.” |
| supplier_lookup | Primary suppliers and lead times. “Who supplies PRD002 and how long is delivery?” |
| sales_performance | Sales by product with time-based analysis. “Which products had declining unit sales over the last three months?” |
| excess_inventory | Identify excess stock first, then evaluate sales of the selected products. “Show sales trends for products with excess inventory over the last three months.” |
| product_comparison | Parallel reads joined by product ID with gross margins and stock. “Compare Google Pixel 8a and Samsung Galaxy S24 on sales, profit margin and current stock for November 2026.” |
| replenishment | Sales history, current stock, lead times and incoming orders. “Should we reorder PRD008?” |
| category_ranking | Rank categories, rank products within the combined selection and check supply. “Should we reorder the top two products across the top three categories?” |

**7.1–7.3 Selection.** Python matches the interpreted intent against the workflow registry. An internal workflow_hint is advisory for legacy requests. A conflicting hint, multiple matches or an uncovered objective sends the request to dynamic planning. The [planner](backend/app/agents/planning_agent.py) requires compatible departments, intent, available read handlers, metrics and dependency requirements. Unresolved clarifications and writes do not use the templates.

**7.4 Dynamic fallback.** Requests with additional measures or incompatible scopes use normal hybrid capability selection and, where necessary, model-generated links. A malformed or tampered plan fails validation before dispatch. It is never executed as a fallback. [Live workflow cards](frontend/Workflow.jsx) show the selected template description or dynamic planning and the steps executed.

**7.5 Parameters and outputs.** Each run creates fresh typed task parameters from supported filters, dates and ranking counts. Monthly reports group the selected sales window by month. Sales performance uses monthly evidence. Product comparison joins matching sales and stock findings and flags missing evidence. Inventory stays tied to the snapshot. Templates skip model-based tool and link selection. Understanding, contextual interpretation, recommendation prioritization and corrective retries may still use Groq.

**7.6 Verification.** [Phase 7 tests](backend/tests/test_templates.py) cover all nine registered paths, isolated parameters, unsafe or partial matches, template tampering and execution against the local snapshot. The complete suite passed 92 tests with both integration flags enabled. The frontend production build succeeded. Live Groq interpretation selected the monthly report through local matching. Groq then returned HTTP 429 during additional live checks. All nine end-to-end template checks started from structured requests and used real local MongoDB reads, without persisting proposals. Tests of simulated write execution use a separate temporary MongoDB instance.

**Next milestone.** Phase 8 covers the wider dashboard and monitoring improvements. Earlier progress entries below describe the system at those milestones.

### Pre-Phase 7 routing refactor

Phase 7 remains pending. This refactor extracts two existing read paths and preserves the approval boundary. No new business actions or database collections are introduced.

- [Workflow registry](backend/app/agents/workflows.py) contains the existing plain and category-ranked replenishment paths. The planner matches once before department selection. It checks the requested measures, scope, participating departments and available read permissions. Additional objectives or unsupported combinations fall back to dynamic planning. Workflow events distinguish registered and dynamic planning.
- [Objective normalization](backend/app/agents/objective.py) separates discovery corrections and dependency safeguards from the Groq transport and link parser. Some known relationships still have mandatory constraints. For unfamiliar subset wording the planner can reconsider an independent classification without Python prescribing the direction.
- [Department selection](backend/app/agents/selection.py) distinguishes filters, candidate hints and required evidence. A valid model selection is no longer expanded with all keyword matches. Both the department and link prompts advertise [typed input and output contracts](backend/app/agents/exchange.py). Validation and dispatch share the same supported field projections.
- [Dispatcher](backend/app/orchestration/orchestrator.py) supplies actual product-source relationships to analysis so dependent reads can be scoped without filtering independent aggregates. Findings retain capability identity through the decision and response stages.
- [Boundary tests](backend/tests/test_routing.py) cover permission checks, extra objectives, filter versus grouping, discarded keyword matches, independent totals and unfamiliar product filters. All 87 tests passed with snapshot and temporary MongoDB checks enabled.

**Live evaluation.** A catalogue lookup restricted to products with outstanding deliveries initially returned 50 products. After the refactor Inventory fed Sales and the only matching product was Xiaomi Redmi Note 13. A ranked replenishment request plus an independent revenue total ran the revenue read separately and returned ₹14,16,73,950, with a recommendation for nine OnePlus Nord CE4 units. Both checks stopped before proposal persistence.

**Limitations.** The registry is an extraction of existing routes, not a general template authoring system. Dynamic tool selection and semantic dependency direction can still vary. The mixed live run included an unnecessary catalogue read. Typed links protect data compatibility but cannot prove the plan is minimal or fully answers every objective. New failures should be evaluated against reusable contracts and independent regression cases before introducing additional routing rules.

**Phase 6 implemented.** The seven seeded business collections stay unchanged. This is a local simulation. No supplier is contacted, no funds move and simulation receipts do not feed inventory or subsequent demand calculations. Dependency planning remains as implemented in Phase 5.

### Phase 6 — Approval, execution and response

| Step | Implementation |
|---|---|
| 6.1 | [Business request](backend/app/schemas/business_request.py) extracts the requested action and quantity. A direct purchase requires one exact model or product ID. Chat asks for missing information. Other writes cannot run. Validated reorder recommendations can each generate a separate proposal. |
| 6.2 | Users can request research and propose purchases. Only an Admin bearer credential authorizes the [review API](backend/app/api/reviews.py). A prompt, role label or workflow ID cannot approve a proposal. |
| 6.3 | The dashboard shows product, supplier, stock, incoming units, capacity, lead time, quantity and INR cost. Approve or reject each proposal individually. The decision body accepts no edits. |
| 6.4 | Each proposal has a [LangGraph review gate](backend/app/agents/execution.py). An interrupt pauses before execution. Admin review resumes with Command. If process memory has expired, a gate can be reconstructed from the saved proposal. The original chat and live event stream are not restored. |
| 6.5 | On approval the execution agent rechecks product, supplier, cost, stock and incoming units. Quantity plus physical stock and outstanding deliveries must fit maximum capacity. Changed terms require a fresh request. Stock checks use the seeded snapshot. Separate simulations are independent. |
| 6.6 | [Response Agent](backend/app/agents/response.py) formats validated report rows, calculations, contextual insights, limitations and recommendations into concise answers with Indian currency formatting. No extra model call is needed. The workflow reports each review outcome. |
| 6.7 | A conditional single-document MongoDB update requires the exact pending proposal. It stores the approved simulated PurchaseOrder, final status and audit events atomically. Rejected or stale proposals never receive an order. UTC timestamps and role labels identify events. The shared Admin key does not identify individual reviewers. |
| 6.8 | [Reviews](frontend/Reviews.jsx) provides pending requests, recent history and order IDs. The live workflow refreshes while paused. The browser clears its Admin key when Reviews closes. |
| 6.9 | [Execution tests](backend/tests/test_execution.py) cover role checks, tampering, concurrency, rejection, stale inputs, recommendation handoff and restart recovery. [Isolated MongoDB test](backend/tests/test_simulation_mongo.py) starts a disposable local server for actual write checks. |

**Local setup.** Use the value of NEXORA_ADMIN_KEY from the private, Git-ignored .env.admin file in the project root. The environment or root .env can override this setting. On a fresh checkout, set a unique random value before starting the backend. Missing configuration disables Admin access. Keep the key private and enter it only in Reviews. Rotate it by changing the setting and restarting the backend. This simple local demo assumes trusted filesystem access and a loopback server.

**Try it.** Ask “Please order 3 units of Google Pixel 8a.” Review the proposed amount and supplier. Open Reviews, enter the Admin key, choose View pending and decide on the exact proposal. Check Recent history to verify the outcome. In Compass, approved records in simulation_reviews have an embedded order and audit history. Rejected records have no order. The Admin inbox remains available after a restart.

**Workflow state fix.** The job runner revalidates merged LangGraph output as WorkflowState before checking intent, restoring nested request and plan types. Ranked stock sufficiency questions compare on-hand quantity to the reorder level. At or below that level triggers a replenishment review. This threshold does not forecast future demand. The dashboard API returned 19 units against a reorder level of 10 for Dell Inspiron 15 in the laptop regression case.

**Combined category ranking and reorder checks.** “Across” selects one combined product ranking. Separate category and product limits allow different counts. Python maps leading category names to the product ranking and passes product IDs to current stock, lead times and outstanding orders. Ranked sales quantities supply demand. No extra departmental or link planning calls are needed for this specific chain. Groq schema rejections receive one corrective retry. A live interpretation and snapshot read with isolated review storage reached Admin review for 9 OnePlus Nord CE4 units.

**Verification.** All 81 tests passed with the standard snapshot and disposable MongoDB checks enabled. The Vite production build succeeded. From backend, set NEXORA_SNAPSHOT_TESTS to 1 and NEXORA_TEST_MONGOD to the absolute path of mongod.exe, then run .\.venv\Scripts\python.exe -m unittest discover -s tests. Without these settings, integration checks are skipped.

**Phase 5 milestone.** Research, analysis and recommendation run in the existing LangGraph workflow. Earlier entries below record the behaviour at the time of each milestone.

### Phase 5 — Hybrid analysis and decision

**Product ranking and focused findings.** The existing get_top_selling_products ID now handles both directions. [Ranking rules](backend/app/agents/ranking.py) interpret highest and lowest by delivered units (default), revenue or gross profit. MongoDB groups filtered order lines by product. Python sorts the bounded catalogue aggregates, breaking ties by ascending product ID. Bottom rankings include eligible catalogue items with no delivered sales at zero. Top rankings retain the existing sold-products scope.

For stock checks on ranked products, Sales passes the selected IDs to stock levels. The analysis checks current stock against maximum stock, reports zero excess at or below maximum, and marks missing evidence as unknown. Independent comparisons can still use broader tables. [Ranking tests](backend/tests/test_ranking.py) cover ties, direction, metric, scope and stock evidence. A live run of “Can you check if we have excess stock for the lowest performing product based on sales?” returned two findings for Google Pixel 8a with 81 units sold, 16 on hand and a maximum of 50 during the standard snapshot.

**Report handoff refinement.** Each report finding now carries the validated table in its report field, including rows, scope, truncation status, capability and applicable region and category context. Sources identify the originating tasks. Empty and partial tables retain limitations. Single-row findings display the facts directly. The simulated response handler receives this evidence through Analysis without another query or model call. Routing is unchanged. The North laptop snapshot test inspects the actual response input with the three sales tools preselected.

| Step | Implementation |
|---|---|
| 5.1 | [Calculations](backend/app/tools/analysis.py) use validated research tables and product IDs. [Contracts](backend/app/schemas/insights.py) define findings, explanations, recommendations and limitations. |
| 5.2 | [Analysis Agent](backend/app/agents/insights.py) selects measures from intent, objective and metrics. Ambiguous contextual analysis can ask Groq to select registered methods. Reports receive record counts and retain their research tables. |
| 5.3 | Findings carry local IDs, product IDs where available, measured evidence, severity and source task IDs. Contextual questions can get qualitative model interpretations for up to five findings. Treat these as hypotheses. |
| 5.4 | The Decision Agent runs only for recommendation intent. It evaluates supply, excess stock, falling unit sales and negative margin. It considers one supported action per product, with stock issues first. |
| 5.5 | Actions include a reorder proposal, supply check, clearance review, margin review or demand review. Each cites findings. A reorder always needs approval and is never submitted. |
| 5.6 | Python checks product, source IDs, action, priority, reason, quantity, approvals and duplicates against allowed candidates. The model can rank options only. Invalid rankings receive one correction and a second failure withholds recommendations. Provider outages leave explicit rule-based results where possible. |
| 5.7 | [Dispatch](backend/app/orchestration/orchestrator.py) runs async shared handlers after their prerequisites. Completed results are published to the existing workflow snapshots. |
| 5.8 | [Dashboard](frontend/Insights.jsx) shows findings, AI observations, limitations, recommendation evidence and approval requirements. Search by product or finding ID. |
| 5.9 | [Tests](backend/tests/test_insights.py) cover arithmetic, cross-department matching, incomplete evidence, model budgets, invalid outputs, action validation and a read-only local MongoDB workflow. Use the snapshot command below. |

**Calculation policy.** Unit growth compares the first and last calendar months of the selected window. Missing endpoint months count as zero units on complete delivered-sales data. Partial months are flagged. Zero baseline growth and zero revenue margins are undefined. Gross margin is gross profit divided by delivered revenue. Coverage divides stock by daily units across all calendar days in the inclusive sales window. Forecasts round projected units upward and default to 30 days. These are constant-rate estimates without seasonal adjustments.

**Replenishment.** Use unsegmented product sales through 30 November 2026. Round lead-time demand up, add safety stock, then subtract current stock and outstanding units due after the snapshot through the lead date inclusive. Check stock before each receipt for early shortages. Missing evidence, overdue receipts and truncated tables cannot justify an automatic quantity. If the resulting stock including timely deliveries would exceed maximum capacity, request a supply review. Reorder level alone does not set the quantity. Physical inventory remains a snapshot even for historical sales comparisons.

**API budget and privacy.** Simple arithmetic and single rule-based proposals add zero calls. Complex method selection, contextual interpretation and ranking each add at most one call before retries. Only the objective, tool names or bounded calculated summaries are used by these stages. Interpretation considers up to twelve findings and ranking considers the first fifteen options by priority. The remaining options retain rule order. The model cannot invoke writes. A provider failure during earlier request understanding or planning can still stop the workflow.

Try “Calculate sales growth for Samsung Galaxy S24 from September through November 2026”, “Identify products with declining sales and excess inventory over the last three months” and “How many Redmi Note 13 units should we reorder based on the last 30 days?”

**Phase 4.5 milestone.** Business writes still stop for approval.

### Phase 4.5 — Intelligent task coordination

This extension follows Phase 4 step 4.9. The earlier milestones below describe their original behaviour.

1. [Understanding](backend/app/prompts/request_prompt.py) extracts `requires_dependency_planning` and `top_n` in the existing chat call. Python checks common ranking and low-stock phrases for omitted departments and dependencies. These heuristics cannot resolve every paraphrase.
2. [Hybrid selection](backend/app/agents/selection.py) runs per department. Python assigns IDs and filters. Independent reads use the Python plan. The [link planner](backend/app/agents/dependencies.py) makes one structured call for dependent tasks. Each proposed link specifies the source task and field and the target task and field. Python derives both `depends_on` and `input_mapping` from that link. Shared stages retain their fixed ordering.
3. [Validation](backend/app/orchestration/plan_validator.py) checks registered reads, IDs, required shared steps, dependencies, compatible fields, filters and cycles. Invalid model responses get one correction with the original response and validation error. Only the affected interpretation, selection or link call repeats. Python errors do not trigger replanning. Transient read retries remain separate.
4. [Dispatch](backend/app/orchestration/orchestrator.py) waits only for predecessors. The supported exchange is a list of product IDs from a product-level table into the next query’s products filter. The source already applies the same user product filters. IDs are deduplicated and the capability validates the populated query before reading MongoDB. Empty selections skip the read and propagate an empty table. Incomplete or truncated sources fail closed. Failures skip descendants. Database rows stay local.
5. [Ranking](backend/app/tools/sales_tools.py) groups delivered items by product ID across the requested window, sorts by units or explicitly requested revenue, breaks ties by product ID and limits before display. Default count is five. Monthly breakdowns can run separately on the selected products.
6. [Workflow view](frontend/Workflow.jsx) displays links, planning corrections, execution status and empty selections. Try “Show the current stock of the top five selling products” or “Show sales of products below their reorder levels”. “Total sales for last month and low stock products” runs independently.

| Research path | Calls including interpretation |
|---|---:|
| Direct and independent | 1 |
| Direct and dependent | 2 |
| Two model selections and independent | 3 |
| Two model selections and dependent | 4 |

Counts exclude clarifications, retries and future shared intelligence. [Coordination tests](backend/tests/test_coordination.py) mock Groq to verify call counts and run optional read-only MongoDB checks in both directions. From backend run the following in PowerShell.

```powershell
$env:NEXORA_SNAPSHOT_TESTS = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

**Phase 4 milestone.** Research uses local MongoDB. Analysis, decisions and final narrative generation remain simulations. Brief the user before Phase 5.

All 37 tests passed with snapshot checks enabled. The production frontend built successfully. Browser testing verified pagination, filtering and the corrected 90-day window from 2 September to 30 November 2026. The final run returned 150 product-month rows and two low-stock records.

### Phase 4 — Hybrid research agents

The following describes the implementation before the coordination extension. Earlier entries record the design at each milestone.

| Step | Implementation |
|---|---|
| 4.1 | [Query, Row and Table](backend/app/schemas/research.py) define filters, dates and results. [Product resolution](backend/app/tools/product_tools.py) checks IDs, names, brands and categories. Unknown or ambiguous partial names fail without widening the query. |
| 4.2 | [Sales tools](backend/app/tools/sales_tools.py) aggregate delivered order lines using historical unit prices and costs. Regions join through customers and categories through products. |
| 4.3 | [Inventory tools](backend/app/tools/inventory_tools.py) retrieve stock, thresholds, suppliers, receipts, outstanding deliveries and signed movements. |
| 4.4 | [Sales](backend/app/agents/sales_agent.py) registers six read capabilities. [Inventory](backend/app/agents/inventory_agent.py) registers seven. |
| 4.5 | [The planner](backend/app/agents/planning_agent.py) builds typed tasks for every selected capability, including multiple tools for a single department. |
| 4.6 | LangGraph dispatches independent database reads in parallel. Shared analysis, optional decision and response stages still use test handlers. Write requests stop before dispatch. |
| 4.7 | [Hybrid selection](backend/app/agents/selection.py) uses direct matching or a department-specific Groq call restricted to registered read tools. |
| 4.8 | [Results](frontend/Results.jsx) shows eight rows per page, filters the returned rows and formats INR. Each table reports its scope. A warning identifies results truncated at 600 rows. |
| 4.9 | [Research tests](backend/tests/test_research.py) include offline routing and opt-in standard snapshot checks. |

**Planning change.** Chat still uses Groq for interpretation. For a clear match such as total revenue, the department selects a tool directly. A complex objective can trigger one additional structured model call per department. The model selects tool names only. Python supplies validated parameters and constructs the dependency graph, replacing Phase 3's model-generated simulation plan. Department reads use the same request filters and run independently. This version does not use one research result to select a second query. The planner joins the results at the simulated analysis step. Only the user request, history and capability descriptions go to Groq. Query results remain local.

**Business rules.** The default sales window is December 2025 through November 2026 UTC. Explicit day counts include 30 November. Current inventory and incoming stock always reflect the end of the snapshot. Revenue includes only delivered lines. Profit is gross profit. Monthly aggregation returns months with recorded sales. Low stock includes the reorder threshold and overstock requires exceeding the maximum. Incoming stock excludes received or cancelled orders. A supplier lookup shows the primary supplier for each matching product.

**Try these requests in separate chats.**

- “What was total revenue for November 2026?” returned ₹1,05,94,437.
- “Show monthly sales for Samsung Galaxy S24 over the last three months” returned 5, 4 and 3 units.
- “Check current stock, incoming stock and supplier lead time for Xiaomi Redmi Note 13” selected three inventory tools and returned 4 units, 25 incoming and 4 days.
- “Which region generated the highest revenue?” returned West first with ₹3,79,44,930.

If Groq limits a department call, available keyword matches may be shown as partial research. Requests without safe matches and recommendations stop on that error. A chat interpretation rate limit requires retrying later. The dashboard shows separate tables for cross-department questions. Phase 5 will compare the tables and draw conclusions.

Run from backend with the original local dataset installed. The three database tests skip when the environment flag is absent.

```powershell
$env:NEXORA_SNAPSHOT_TESTS = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Early React dashboard

Open [Nexora](http://127.0.0.1:5173/) with FastAPI running on port 8000. From the frontend directory, use Node 24 and pnpm to run `pnpm install` on first setup and `pnpm dev` for development. For a local build use `pnpm build` then `pnpm preview`. Both modes use port 5173, so run only one at a time.

[The React client](frontend/src.jsx) sends messages and the conversation ID through the local Vite proxy. The API key stays on the backend. Enter sends and Shift+Enter adds a line. Refresh or New chat clears the visible conversation. On compact screens the activity icon opens request details. The panel reflects pending and completed HTTP requests. Agent events and workflow execution remain future work.

Verified the production build and a live browser request about declining sales. The panel identified Sales, units sold and September through November 2026. New chat reset the view.

| Milestone | Status | Decisions and evidence |
|---|---|---|
| Requirements review | Complete | Compared the Word specification with this plan. Added explicit evaluation and cloud deployment milestones. The cloud provider remains open. |
| Initial design | In progress | Chose consumer electronics, local MongoDB, conversational clarification, live workflow progress and approval for business writes. Proposed two roles to keep access control simple. |
| 1.1 — Backend setup | Complete | Local MongoDB ping passed. Dependencies and Git exclusions verified. |
| 1.2 — Collection design | Complete | Seven Pydantic models, seven empty MongoDB collections and seven secondary indexes verified. |
| 1.3 — Synthetic data generator | Complete | Seed 42 reproduces the standard dataset across 12 complete months. |
| 1.4 — Local MongoDB load | Complete | Loaded 8,170 documents into seven previously empty collections. |
| 1.5 — Verification | Complete | Every stored document matched the generated snapshot. All eight automated tests passed. |
| 2.1 — FastAPI backend | Complete | Verified live API routes, MongoDB connectivity and documentation. All 11 tests passed. |
| 2.2 — Groq | Complete | Verified live inference using the local environment credentials. |
| 2.3 — LangChain | Complete | Bound a reusable conversation prompt to ChatGroq with strict JSON output. |
| 2.4 — Request understanding | Complete | Pydantic validates the objective, department allowlist, filters, intent and reporting range. |
| 2.5 — Clarification | Complete | Verified a three-turn request covering Sales and Inventory. |
| 2.6 — Integration tests | Complete | All 17 automated tests passed. Seven live HTTP chat turns verified separately. |
| 3.1 — LangGraph and shared state | Complete | An understood chat turn initializes a separate pending workflow. |
| 3.2 — Agent contracts and registry | Complete | Registered Sales and Inventory contracts and verified extensibility with a test-only HR agent. |
| 3.3 — Planning Agent | Complete | Groq generates a typed task plan from the interpreted objective and allowed simulation capabilities. |
| 3.4 — Validation | Complete | Python checks agents, capability access, task IDs, input contracts and dependencies before dispatch. |
| 3.5 — Orchestration | Complete | LangGraph coordinates planning and dispatch. Each task receives outputs from its dependencies. |
| 3.6 — Scheduling and failures | Complete | Independent tasks overlap. Failed dependencies skip downstream tasks. |
| 3.7 — Monitoring | Complete | HTTP start, status and cancellation plus WebSocket snapshots with event history. |
| 3.8 — Dashboard and tests | Complete | Browser simulation completed with four tasks and 13 events. The frontend build and all 30 automated tests passed. |

### Steps 3.3–3.8 — Following a workflow

1. Open [Nexora](http://127.0.0.1:5173/), choose Inventory risk and send the example. Clarification turns stay in chat. An understood turn creates a pending workflow and the dashboard automatically starts it.
2. [The Planning Agent](backend/app/agents/planning_agent.py) calls Groq again to produce [tasks](backend/app/schemas/execution_plan.py). Each has an ID, agent, capability, instruction and prerequisite IDs. Planning uses the interpreted objective and simulation catalogue. Business records stay in MongoDB.
3. [The validator](backend/app/orchestration/plan_validator.py) allows up to 16 tasks and one research task per selected department. It requires analysis after research, a decision step for recommendations and a final response. Unknown, repeated, circular or disallowed steps fail validation. The planner has one retry on invalid output.
4. [The orchestrator](backend/app/orchestration/orchestrator.py) runs a LangGraph plan and dispatch sequence. Python tasks wait for their own prerequisites, allowing Sales and Inventory to overlap. Each [simulation handler](backend/app/agents/demo.py) waits 0.8 seconds and returns its stage and upstream IDs. This tests coordination without generating figures. Real retrieval, analysis and business recommendations come later.
5. [The dashboard](frontend/Workflow.jsx) displays task instructions, prerequisites and status. Expand Event history to see timestamps. Cancel stops scheduling and waiting for results. An already running simulation thread may finish its short sleep. Starting a new chat clears the view without cancelling a running job.

**Local API.** Use one backend process. POST /chat returns the workflow ID. Substitute it for {id} below. Starting an already started workflow returns its current snapshot.

| Method | Path | Purpose |
|---|---|---|
| POST | /workflows/{id}/start | Start simulation once |
| GET | /workflows/{id} | Read current status, plan, results, errors and events |
| POST | /workflows/{id}/cancel | Cancel a pending or active simulation |
| WebSocket | /workflows/{id}/events | Receive snapshots including past events until terminal status |

[The local store](backend/app/orchestration/events.py) retains up to 256 workflows per process and evicts inactive entries at capacity. A restart loses workflow history. HTTP uses the Vite proxy. Live updates connect directly to port 8000 and fall back to HTTP polling after disconnect. Write intents stop at waiting_for_approval. Phase 6 will implement approval and resumption.

**Failure handling and evidence.** Each simulated task has a five-second timeout and one retry on timeout or connection failure. The workflow deadline is 75 seconds. Failed dependencies skip their descendants. [Workflow tests](backend/tests/test_workflows.py) cover overlap, data passing, invalid plans, retries, skipped tasks, write blocking and cancellation. A live recommendation run completed five tasks with 15 events. Run the full suite from backend with `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.

### Steps 3.1–3.2 — Workflow initialization and capability discovery

From backend, install the updated requirements with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. Run `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` to repeat the checks.

[The conversation service](backend/app/services/conversation_service.py) starts [the LangGraph workflow](backend/app/orchestration/graph.py) only for understood requests. The path is START → discover → END. Discovery reads [workflow state](backend/app/orchestration/state.py) and lists registered agents for the requested departments. Each objective receives its own UUID, conversation ID, latest message, interpreted objective, approval flag and separate result and error containers.

POST /chat returns a workflow summary for understood requests and null for clarification or out-of-scope requests. Pending means initialization finished and planning has yet to begin. Step 3.7 added the in-memory workflow store and start endpoint.

[Agent contracts](backend/app/agents/base.py) pair each capability with input and output models, permission and an optional handler. Add a department by defining its contracts and registering its agent in [the registry](backend/app/agents/registry.py). Prompt descriptions and department validation use the same registry. Only connected read handlers are advertised as executable. Sales history and stock levels have no handlers until Phase 4. Writes are disabled.

All 24 tests passed, including [registry and workflow checks](backend/tests/test_foundation.py). A live request comparing November 2026 unit sales with current inventory returned both agents with empty capability lists, pending status and executed=false. No business data was accessed by the workflow.

### Steps 2.2–2.6 — Interpreting business requests

Install the updated backend requirements, set GROQ_API_KEY in the root .env and restart Uvicorn as described below. GROQ_MODEL defaults to openai/gpt-oss-20b. Choose a [strict structured output model](https://console.groq.com/docs/structured-outputs) if changing providers within Groq. No key is needed for health checks or automated tests.

In [Swagger UI](http://127.0.0.1:8000/docs), open POST /chat, select **Try it out**, and submit the following body without a conversation ID.

```json
{"message":"Find poorly performing products"}
```

Copy the returned conversation_id. Include that same ID in each subsequent body alongside message. Try “Declining sales and excess inventory” and then “Last three months”. Expect both departments and the inclusive reporting period 2026-09-01 through 2026-11-30. Start a different conversation by omitting the ID.

[The chat route](backend/app/api/chat.py) validates input and calls [the conversation service](backend/app/services/conversation_service.py). [The Groq adapter](backend/app/services/llm_service.py) sends the [system prompt](backend/app/prompts/request_prompt.py), recent chat and current message to Groq. No database records are fetched. [BusinessRequest](backend/app/schemas/business_request.py) checks the model output. The response status is needs_clarification, understood, unsupported or unrelated. Write intent sets requires_approval. This flag describes intent only. The API performs no business actions, analysis or approvals. Future authorization must be enforced independently of model output.

Each server process keeps up to 256 conversations in memory, retaining six exchanges per conversation. Sessions expire after 30 minutes of inactivity or a restart. A missing session returns 404. Concurrent changes return 409. Invalid input returns 422. Rate limits return 429, invalid provider responses 502, configuration or connectivity failures 503 and provider timeouts 504.

[Automated tests](backend/tests/test_chat.py) replace the remote call while exercising the HTTP route and LangChain prompt. An early live test repeated a resolved question. Using prior conversational replies and explicitly prioritizing missing metrics fixed the tested flow. The live retest also confirmed that a purchase request required approval, HR was unsupported, weather was unrelated and a current low-stock query needed no dates. Model interpretation may still vary.

### Step 2.1 — Running the local API

[Uvicorn runs the FastAPI app](backend/app/main.py). From the backend directory, start it when port 8000 is free. Press Ctrl+C in that terminal to stop it.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs) and expand a GET operation. Choose **Try it out** and **Execute** to inspect the response. The root path returns the application name, version and documentation link. Swagger reads the route descriptions from `/openapi.json`.

[The health routes](backend/app/api/health.py) separate two checks. GET `/health` shows that Python can serve requests. GET `/health/database` pings MongoDB without reading business records. A failed ping returns HTTP 503 while the API can still answer other requests.

**Verification.** All five URLs returned HTTP 200 locally. [HTTPX tests](backend/tests/test_api.py) simulate a database outage without stopping MongoDB. Run `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` from backend for the full suite. No Groq credentials are needed yet.

At each milestone, update the relevant sections and append a short entry explaining what changed, why it works that way, how to run or test it, what was verified and what remains open.

### Step 1.1 — Backend setup and connectivity

The standard dataset will use real brands, INR prices and synthetic transactions covering 12 months, with 50 products, 200 customers, 10 suppliers, 3,000 sales orders and 50 inventory records. No data has been generated yet.

The backend uses Python 3.13.13 in an isolated virtual environment. From the project root, run these PowerShell commands on a fresh checkout with MongoDB running. Skip the copy if a local .env already exists.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

To repeat the connection test from the backend directory, run

```powershell
.\.venv\Scripts\python.exe -m scripts.test_connection
```

1. `app/core/config.py` reads the project root `.env` and checks that both settings are present. Existing environment variables take precedence.
2. `app/database/connection.py` reuses a PyMongo client so future tools share its connection pool. The default server is `mongodb://localhost:27017` and the selected database is `nexora`.
3. `scripts/test_connection.py` sends a ping. Selecting a database does not create it, so Compass may not list it until the first write.

**Verification.** The local ping returned “MongoDB connection successful.” and “Selected database: nexora” outside the network-restricted sandbox. The sandboxed attempt timed out. Dependency checks passed and Git ignores both .env and the virtual environment. No business records were written.

### Step 1.2 — Business schemas and indexes

Each document uses a readable string `_id`. For example, `orders.items[].product_id` points to `products._id`. Order items are embedded to keep each transaction together. Stock movements live separately so a product's history can grow without expanding its catalogue record.

| Collection | Fields besides _id | Secondary indexes (+ ascending, − descending) |
|---|---|---|
| suppliers | name, lead_time_days | None |
| customers | name, city, state, region | None |
| products | name, brand, category, supplier_id, selling_price, cost_price | +supplier_id |
| inventory | product_id, current_stock, reorder_level, safety_stock, max_stock_level, last_updated | +product_id (unique) |
| orders | customer_id, order_date, status, total_amount, items | +customer_id, −order_date, compound (+items.product_id, −order_date) |
| purchase_orders | supplier_id, order_date, expected_date, received_date, status, items | Compound (+supplier_id, +status) |
| stock_movements | product_id, movement_type, quantity, movement_date, reference_type, reference_id | Compound (+product_id, −movement_date) |

- Both item types store product_id, positive quantity and unit_cost. Sales items also capture product_name and unit_price so later catalogue edits preserve historical sales and margins. Order totals must equal the sum of quantity × unit_price.
- Sales statuses are Pending, Shipped, Delivered, Cancelled and Returned. Purchase statuses are Ordered, In Transit, Received and Cancelled. Only Received purchases have a receipt date.
- Inventory must be nonnegative and safety_stock ≤ reorder_level ≤ max_stock_level. Stock above the maximum is valid so agents can detect overstock.
- Add positive IN quantities for opening, purchase_order and return. Subtract positive OUT quantities for order and damage. Adjustments can go either way. Sales and returns reference orders, and receipts reference purchase orders.

Use [the schemas](backend/app/schemas/) to validate data before writing. Call `record.to_mongo()` to preserve BSON dates and convert INR amounts to Decimal128, including embedded prices. Use `Model.model_validate(document)` when reading. Dates without a timezone are treated as UTC. Direct Compass writes bypass Pydantic. MongoDB enforces index uniqueness. Cross-collection references and stock reconciliation still need checks during data generation and loading.

From the backend directory, run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m scripts.initialize_database
```

**Verification.** All three test methods passed, including BSON round trips for seven models and 17 rejected invalid examples. Dependency checks passed. Initialization ran twice on local nexora. The seven collections remained empty and the unique inventory index was confirmed.

**Future execution work.** The local server reported no replica set. Before enabling live shipments, configure transaction support. Commit order status, conditional stock deductions and movement inserts together after approval, preventing duplicate deductions on retries. Server configuration was unchanged in Step 1.2.

### Steps 1.3–1.5 — Standard demonstration dataset

[The generator](backend/scripts/generate_data.py) uses [a catalogue](backend/scripts/catalogue.py) of real products with fictional INR prices. Dates cover December 2025 through November 2026 UTC. Use 1 December 2026 as the exclusive end date for reproducible historical reports. Sales orders are delivered immediately. To create controlled examples, the generator plans opening balances and quarterly purchases using known synthetic demand. This is a simulation assumption, unsuitable for evaluating demand forecasts.

The snapshot contains 10 suppliers, 200 customers, 50 products, 3,000 sales orders, 151 purchase orders, 4,709 stock movements and 50 inventory records. Each delivery adds stock, and each sale removes it. One purchase order remains in transit.

| Product | September / October / November units sold | End-of-November finding |
|---|---|---|
| PRD001 Samsung Galaxy S24 | 5 / 4 / 3 | 80 units exceed the maximum of 50. |
| PRD002 OnePlus Nord CE4 | 23 / 25 / 27 | 2 units remain with a 14-day lead time and no incoming stock. |
| PRD003 Apple iPhone 15 | 7 / 7 / 7 | Stable demand with 18 units left. |

PRD004 has 4 units left and 25 in transit. Check pending receipts before recommending another order. October has 350 orders compared with the usual 250.

Run these from the backend directory to preview, verify the stored snapshot and run tests respectively.

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_database
.\.venv\Scripts\python.exe -m scripts.validate_data
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

[The loader](backend/scripts/seed_database.py) requires explicit `--load` and refuses populated collections. Only on a fresh, initialized local nexora database use `.\.venv\Scripts\python.exe -m scripts.seed_database --load`. Inserts are per collection on this standalone server. An interruption can leave a partial load, so inspect the database before recovery.

[Validation](backend/scripts/validate_data.py) checks references, historical prices, totals, receipts, opening balances, movement history, nonnegative running stock, final balances and demonstration scenarios. It compares every document to seed 42, so deliberate later changes will fail the snapshot comparison. [Dataset tests](backend/tests/test_dataset.py) cover reproducibility, unknown customers, missing movements, incorrect balances and refusal to load over existing records.
