import os
import tempfile

# tests never write to the real Supabase project: an empty key makes db.py use the in-memory store
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""
os.environ["WATCH"] = "false"
os.environ["LEARNED_FILE"] = os.path.join(tempfile.mkdtemp(), "learned.jsonl")       # and never teach the real app
