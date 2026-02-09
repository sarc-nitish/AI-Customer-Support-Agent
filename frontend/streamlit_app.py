import json
import sys
from pathlib import Path
from urllib import error, request

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

API_URL = "http://localhost:8000/chat"


def call_backend(message: str, pending_intent: str | None) -> dict:
    payload = {
        "message": message,
        "pending_intent": pending_intent,
    }
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(API_URL, data=data, headers={"Content-Type": "application/json"})
    with request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


st.set_page_config(page_title="AI Customer Support Agent", layout="centered")

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700;800&display=swap');

html, body, [class*="css"] {
  font-family: 'Nunito', sans-serif;
}

[data-testid="stAppViewContainer"] {
  background: linear-gradient(160deg, #060913, #0d1328 55%, #131d3a);
  color: #f4f6ff;
}

.main-title {
  font-size: 48px;
  font-weight: 800;
  margin-bottom: 6px;
}

.sub-title {
  color: #b7c0e8;
  margin-bottom: 20px;
}

.hint {
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.15);
  margin-bottom: 10px;
}
</style>
""",
    unsafe_allow_html=True,
)

st.markdown('<div class="main-title">AI Customer Support Agent</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-title">Ask about refund policy, order status, cancellation, delivery timeline, or human support.</div>',
    unsafe_allow_html=True,
)

if "history" not in st.session_state:
    st.session_state.history = []
if "pending_intent" not in st.session_state:
    st.session_state.pending_intent = None

if st.session_state.pending_intent:
    st.markdown(
        '<div class="hint">Please enter your order ID to continue this request.</div>',
        unsafe_allow_html=True,
    )

for item in st.session_state.history:
    with st.chat_message(item["role"]):
        st.markdown(item["content"])

message = st.chat_input("Type your message...")
if message:
    st.session_state.history.append({"role": "user", "content": message})
    with st.chat_message("user"):
        st.markdown(message)

    with st.chat_message("assistant"):
        try:
            response = call_backend(message=message, pending_intent=st.session_state.pending_intent)
            reply = response.get("response", "")
            st.markdown(reply)
            st.session_state.history.append({"role": "assistant", "content": reply})

            if response.get("needs_order_id"):
                st.session_state.pending_intent = response.get("pending_intent")
            else:
                st.session_state.pending_intent = None
        except error.URLError:
            backend_error = "Backend not reachable. Run FastAPI on http://localhost:8000."
            st.error(backend_error)
            st.session_state.history.append({"role": "assistant", "content": backend_error})
        except Exception as exc:
            unexpected = f"Unexpected error: {exc}"
            st.error(unexpected)
            st.session_state.history.append({"role": "assistant", "content": unexpected})
