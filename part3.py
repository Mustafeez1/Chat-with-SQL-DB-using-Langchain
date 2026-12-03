import os
import sqlite3
from pathlib import Path
from urllib.parse import quote_plus

import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompts import (
    ChatPromptTemplate,
    HumanMessagePromptTemplate,
    MessagesPlaceholder,
)
from langchain_community.agent_toolkits.sql.base import create_sql_agent
from langchain_community.agent_toolkits.sql.prompt import SQL_FUNCTIONS_SUFFIX, SQL_PREFIX
from langchain_community.agent_toolkits.sql.toolkit import SQLDatabaseToolkit
from langchain_community.callbacks import StreamlitCallbackHandler
from langchain_groq import ChatGroq

from sql_guard import ReadOnlySQLDatabase

# Loads GROQ_API_KEY and the optional LangSmith settings from .env (see .env.example).
load_dotenv()

MODEL_NAME = "openai/gpt-oss-20b"
HISTORY_TURNS = 6  # how many recent messages the agent sees, so follow-up questions work

LOCALDB = "USE_LOCALDB"
MYSQLDB = "USE_MYSQL"

st.set_page_config(page_title="Chat with SQL DB", page_icon="🗄️")
st.title("LangChain: Chat with SQL Database")

# ---------------- Sidebar: database choice ----------------
radio_option = ["Use SQLite3 Database (company.db)", "Connect to MySQL Database"]
selected_option = st.sidebar.radio("Choose the database you want to chat with:", options=radio_option)

mysql_host = mysql_user = mysql_password = mysql_db = None
if selected_option == radio_option[1]:
    db_uri = MYSQLDB
    mysql_host = st.sidebar.text_input("MySQL host", value="localhost")
    mysql_user = st.sidebar.text_input("MySQL username")
    mysql_password = st.sidebar.text_input("MySQL password", type="password")
    mysql_db = st.sidebar.text_input("MySQL database name")
    st.sidebar.caption(
        "Tip: use a MySQL user that only has SELECT permission. "
        "The app also opens the session read-only and blocks non-SELECT queries."
    )
else:
    db_uri = LOCALDB

groq_api = st.sidebar.text_input(
    "Groq API key", value=os.getenv("GROQ_API_KEY", ""), type="password"
)
if not groq_api:
    st.info("Enter your Groq API key in the sidebar to start.")
    st.stop()

model = ChatGroq(model=MODEL_NAME, groq_api_key=groq_api, temperature=0)


# ---------------- Database connection (read-only) ----------------
@st.cache_resource(ttl=7200)
def configure_db(db_uri, mysql_host=None, mysql_user=None, mysql_password=None, mysql_db=None):
    if db_uri == LOCALDB:
        dbfilepath = (Path(__file__).parent / "company.db").absolute()
        # Layer 1: the SQLite file is opened in read-only mode.
        creator = lambda: sqlite3.connect(f"file:{dbfilepath}?mode=ro", uri=True)
        return ReadOnlySQLDatabase(create_engine("sqlite:///", creator=creator))

    connection_str = (
        f"mysql+mysqlconnector://{quote_plus(mysql_user)}:{quote_plus(mysql_password)}"
        f"@{mysql_host}/{mysql_db}"
    )
    engine = create_engine(connection_str)

    # Layer 1: every MySQL session is read-only, so the server rejects writes
    # even if the user account has write permission.
    @event.listens_for(engine, "connect")
    def set_read_only(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("SET SESSION TRANSACTION READ ONLY")
        cursor.close()

    # Layer 2: ReadOnlySQLDatabase rejects any query that is not a single SELECT.
    return ReadOnlySQLDatabase(engine)


if db_uri == MYSQLDB:
    if not (mysql_host and mysql_user and mysql_password and mysql_db):
        st.info("Fill in all MySQL connection details in the sidebar.")
        st.stop()
    try:
        db = configure_db(db_uri, mysql_host, mysql_user, mysql_password, mysql_db)
    except Exception as e:
        st.error(f"Failed to connect to MySQL: {e}")
        st.stop()
    st.sidebar.success(f"Connected to MySQL database: {mysql_db}")
else:
    db = configure_db(db_uri)


# ---------------- Agent with conversation memory ----------------
# Same prompt LangChain's SQL agent uses by default, plus a chat_history slot so
# follow-up questions ("what department are they in?") resolve against earlier turns.
# SQL_PREFIX contains {dialect} and {top_k} placeholders; create_sql_agent fills them in.
prompt = ChatPromptTemplate.from_messages(
    [
        ("system", SQL_PREFIX),
        MessagesPlaceholder(variable_name="chat_history", optional=True),
        HumanMessagePromptTemplate.from_template("{input}"),
        AIMessage(content=SQL_FUNCTIONS_SUFFIX),
        MessagesPlaceholder(variable_name="agent_scratchpad"),
    ]
)

toolkit = SQLDatabaseToolkit(db=db, llm=model)
agent = create_sql_agent(
    llm=model,
    toolkit=toolkit,
    agent_type="tool-calling",
    prompt=prompt,
)


def build_chat_history(messages, max_turns=HISTORY_TURNS):
    """Convert the stored chat (minus the greeting and the new question) into LangChain messages."""
    history = []
    for msg in messages[1:-1][-max_turns:]:
        cls = HumanMessage if msg["role"] == "user" else AIMessage
        history.append(cls(content=msg["content"]))
    return history


# ---------------- Chat UI ----------------
if "messages" not in st.session_state or st.sidebar.button("Clear chat history"):
    st.session_state["messages"] = [{"role": "assistant", "content": "How can I help you?"}]

for msg in st.session_state["messages"]:
    st.chat_message(msg["role"]).write(msg["content"])

user_query = st.chat_input("Ask anything about the database")

if user_query:
    st.session_state["messages"].append({"role": "user", "content": user_query})
    st.chat_message("user").write(user_query)

    with st.chat_message("assistant"):
        st_callback = StreamlitCallbackHandler(st.container())
        response = agent.invoke(
            {
                "input": user_query,
                "chat_history": build_chat_history(st.session_state["messages"]),
            },
            {"callbacks": [st_callback]},
        )
        st.write(response["output"])
        st.session_state["messages"].append({"role": "assistant", "content": response["output"]})
### Task 9: Observation and insights

# 1. Why are SQL agents better than manual SQL generation?
# SQL agents can understand questions in natural language and automatically generate the 
# necessary SQL queries for the user query. They reduce manual effort, save time, and can 
# work with the database dynamically.


# 2. Difference between SQL Agent and RAG
# A SQL Agent works with structured data stored in databases and generates SQL queries 
# to retrieve the data. RAG (Retrieval-Augmented Generation) retrieves relevant 
# information from documents or other sources and uses it to generate an answer.

# 3. Risks of allowing unrestricted SQL access
# Unrestricted SQL access can lead to unneccessary data modification or deletion, unauthorized 
# access to sensitive information whichyou dont want the user to see, and security problems. 
# SQL agents should have limited permissions and proper access controls.