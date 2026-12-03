# 🗄️ LangChain SQL Database Chatbot

Ask questions about a SQL database in plain English. A LangChain tool-calling agent, powered by a Groq LLM, writes the SQL, runs it **read-only** against SQLite or MySQL, and answers in natural language through a Streamlit chat UI.

```
You:   Who has the highest salary?
Agent: Neha has the highest salary, at 72,000.
You:   What department are they in?      ← follow-up questions work (conversation memory)
Agent: Neha works in the Finance department.
```

## ✨ Features

- 🤖 **Natural language → SQL** with a LangChain tool-calling SQL agent (`SQLDatabaseToolkit`)
- 🧠 **Groq LLM** (`openai/gpt-oss-20b`, temperature 0 for consistent SQL)
- 💬 **Conversation memory**: the last 6 messages are passed to the agent, so follow-up questions resolve correctly
- 🔒 **Read-only by design**: three layers of protection (see [Security](#-security))
- 🗃️ **SQLite** (bundled `company.db`) and **MySQL** (bring your own database)
- 👀 **Live reasoning**: Streamlit shows each step the agent takes
- 📡 **LangSmith tracing** for latency, token usage, tool calls and errors

## 🏗️ Architecture

```
User question + recent chat history
              │
              ▼
     Streamlit chat interface
              │
              ▼
   LangChain SQL agent (tool calling, Groq LLM)
              │
              ▼
   SQLDatabaseToolkit: list tables → read schema → check query → run query
              │
              ▼
   ReadOnlySQLDatabase guard: only a single SELECT is allowed
              │
      ┌───────┴────────┐
      ▼                ▼
   SQLite           MySQL
 (mode=ro)    (read-only session)
      └───────┬────────┘
              ▼
   Result → natural-language answer
```

## 🔒 Security

An LLM writes the SQL, so the app never trusts it to stay read-only on its own. Writes are blocked at three levels:

| Layer | How it works | What it stops |
|---|---|---|
| 1. Prompt | The agent is instructed not to run INSERT/UPDATE/DELETE/DROP | Most attempts, but it's only an instruction |
| 2. Query guard (`sql_guard.py`) | Every query is parsed with `sqlglot` before it runs. Anything that isn't exactly one `SELECT` is rejected and returned to the agent as an error | `DELETE`, `DROP`, `UPDATE`, stacked queries (`SELECT 1; DROP TABLE x`), `SELECT … INTO OUTFILE`, `GRANT`, `SET` |
| 3. Read-only connection | SQLite is opened with `mode=ro`; every MySQL session runs `SET SESSION TRANSACTION READ ONLY` | Any write that somehow got past layer 2 is rejected by the database itself |

**For MySQL, also connect with a user that only has `SELECT` permission:**

```sql
CREATE USER 'chatbot_ro'@'%' IDENTIFIED BY 'a-strong-password';
GRANT SELECT ON your_database.* TO 'chatbot_ro'@'%';
```

Other practices: API keys go in `.env` (git-ignored) or the sidebar password field, never in code. Don't point the agent at a production database that holds sensitive data.

## 🧰 Tech Stack

| Technology | Purpose |
|---|---|
| Python | Core language |
| LangChain (`create_sql_agent`, `SQLDatabaseToolkit`) | Agent and tool orchestration |
| Groq | Fast LLM inference |
| Streamlit | Chat UI |
| SQLAlchemy | Database engines |
| SQLite / MySQL | Databases |
| sqlglot | SQL parsing for the read-only guard |
| LangSmith | Tracing and observability |
| python-dotenv | Environment variables |

## 📦 Project Structure

```
.
├── app.py             # Streamlit app: DB connection, agent, chat UI
├── sql_guard.py       # Read-only query guard (ReadOnlySQLDatabase)
├── company.db         # Sample SQLite database (employees, sales)
├── requirements.txt   # Pinned dependencies
├── .env.example       # Template for API keys and LangSmith settings
└── README.md
```

**Sample database (`company.db`):**
- `employees(id, name, department, salary)`
- `sales(sale_id, employee_id, amount, sale_date)`

## 📥 Installation

```bash
git clone https://github.com/Mustafeez1/Chat-with-SQL-DB-using-Langchain.git
cd Chat-with-SQL-DB-using-Langchain

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env            # then add your keys
```

## ▶️ Run

```bash
streamlit run app.py
```

1. Pick **SQLite** (sample data) or **MySQL** in the sidebar.
2. Enter your Groq API key. It's pre-filled if `GROQ_API_KEY` is set in `.env`.
3. Ask a question.

## 📡 LangSmith Tracing (optional)

Set these in `.env` to record every agent run in LangSmith:

```
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=your_langsmith_api_key
LANGCHAIN_PROJECT=SQL-Database-Chatbot
```

Each trace shows the SQL generated, the tool calls, latency, token usage and errors.

## 💡 Example Questions

- How many employees are there?
- What is the average salary by department?
- Which department has the most employees?
- Show employees with a salary greater than 50000.
- Who made the highest total sales? *(then follow up: "What's their salary?")*
- Delete all employees. *(blocked: the agent replies that it can only read data)*

## 🧠 Key Concepts

**SQL Agent vs. manual SQL.** Users ask in plain language instead of writing SQL. The agent inspects the schema, writes the query, checks it, runs it, and retries if it hits an error.

**SQL Agent vs. RAG.** A SQL agent queries *structured* data by generating SQL. RAG retrieves passages from *unstructured* documents and passes them to an LLM.

```
SQL Agent:  Question → Agent → SQL query → Database → Answer
RAG:        Question → Retriever → Relevant documents → LLM → Answer
```

**Risks of unrestricted SQL access.** If an LLM can write SQL with full permissions, it can modify or delete data, expose sensitive tables, or be manipulated by a malicious prompt. That's why this project enforces read-only access at several levels instead of trusting the prompt.