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

**Open question:** May the system automatically save conversation context, workflow state, logs and approval requests? This would let it record and resume a paused workflow while business data stays unchanged.

## 16. Progress log

**Phase 1 complete.** Brief the user before starting Phase 2 (FastAPI and Groq).

| Milestone | Status | Decisions and evidence |
|---|---|---|
| Requirements review | Complete | Compared the Word specification with this plan. Added explicit evaluation and cloud deployment milestones. The cloud provider remains open. |
| Initial design | In progress | Chose consumer electronics, local MongoDB, conversational clarification, live workflow progress and approval for business writes. Proposed two roles to keep access control simple. |
| 1.1 — Backend setup | Complete | Local MongoDB ping passed. Dependencies and Git exclusions verified. |
| 1.2 — Collection design | Complete | Seven Pydantic models, seven empty MongoDB collections and seven secondary indexes verified. |
| 1.3 — Synthetic data generator | Complete | Seed 42 reproduces the standard dataset across 12 complete months. |
| 1.4 — Local MongoDB load | Complete | Loaded 8,170 documents into seven previously empty collections. |
| 1.5 — Verification | Complete | Every stored document matched the generated snapshot. All eight automated tests passed. |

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
