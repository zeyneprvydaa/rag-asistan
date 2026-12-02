"""Shared settings for the local RAG assistant."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "knowledge.db"
SOURCE_DIR = BASE_DIR / "source"
ALIAS_PATH = BASE_DIR / "aliases_tr.txt"

# Foundry Local app name. Do NOT change it: a new name makes Foundry Local re-download
# models and the assistant becomes very slow.
FOUNDRY_APP_NAME = "rag_asistan"

# Embedding model served by Foundry Local (the same SDK as the chat model)
EMBED_MODEL_ALIAS = "qwen3-embedding-0.6b"
# Qwen3-Embedding is instruction-aware: queries get a short task instruction, passages get none.
# If scores look poor after a change, try QUERY_PREFIX = "" first.
QUERY_PREFIX = "Instruct: Given a question, retrieve the FAQ entry that answers it\nQuery: "
PASSAGE_PREFIX = ""

# LLM served by Foundry Local
LLM_ALIAS = "qwen3.5-2b"

# Retrieval
TOP_K = 3          # records fetched per question
THRESHOLD = 0.46   # midpoint between the highest refused score (0.372) and the lowest correct score (0.551)
W_QUESTION = 0.6   # weight of the question-line similarity in the hybrid score
VERIFY_BELOW = 0.70  # matches scoring below this are checked by the LLM before answering