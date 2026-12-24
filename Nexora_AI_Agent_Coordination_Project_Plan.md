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

**7.1–7.3 Selection.** The existing request interpretation prompt includes short descriptions derived from the registry. A workflow_hint is advisory. A null hint permits local matching. A conflicting hint, multiple matches or an uncovered objective sends the request to dynamic planning. The [planner](backend/app/agents/planning_agent.py) requires compatible departments, intent, available read handlers, metrics and dependency requirements. Unresolved clarifications and writes do not use the templates.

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
