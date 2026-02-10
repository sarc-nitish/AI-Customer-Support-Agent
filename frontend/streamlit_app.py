import json
import sys
from pathlib import Path
from urllib import error, request

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

API_URL = "http://localhost:8000/chat"
PENDING_HINTS = {
    "SUPPORT_CONTACT": "📞 Please enter your contact number to connect with customer support.",
}


def call_backend(message: str, pending_intent: str | None) -> dict:
    payload = {
        "message": message,
        "pending_intent": pending_intent,
    }
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(API_URL, data=data, headers={"Content-Type": "application/json"})
    with request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_pending_hint(pending_intent: str) -> str:
    if pending_intent.startswith("CANCEL_REASON::"):
        return "📝 Please share the cancellation reason to continue."
    if pending_intent.startswith("RETURN_REASON::"):
        return "📝 Please share the return/refund reason to continue."
    return PENDING_HINTS.get(
        pending_intent,
        "📋 Please enter your order ID to continue this request.",
    )


st.set_page_config(
    page_title="AI Customer Support Agent", 
    layout="wide",
    initial_sidebar_state="collapsed",
    menu_items={
        'Get Help': 'https://github.com',
        'Report a bug': 'https://github.com',
        'About': "# AI Customer Support Agent\nPowered by LangGraph & RAG"
    }
)

# Custom CSS for attractive UI
st.markdown(
    """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Poppins:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600;700&display=swap');
    
    * {
        margin: 0;
        padding: 0;
        box-sizing: border-box;
    }
    
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }
    
    [data-testid="stAppViewContainer"] {
        background: linear-gradient(135deg, #0f1419 0%, #1a1f2e 50%, #0d1520 100%);
        color: #f0f4f8;
    }
    
    [data-testid="stMainBlockContainer"] {
        padding-top: 2rem;
        padding-bottom: 2rem;
    }
    
    /* Main Title */
    .main-title {
        font-size: 3.5rem;
        font-weight: 800;
        background: linear-gradient(135deg, #00d4ff 0%, #0099ff 50%, #6366f1 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        margin-bottom: 0.5rem;
        letter-spacing: -1px;
        font-family: 'Poppins', sans-serif;
    }
    
    /* Subtitle */
    .sub-title {
        color: #a0aec0;
        margin-bottom: 2rem;
        font-size: 1.1rem;
        font-weight: 300;
        line-height: 1.6;
    }
    
    /* Hint box */
    .hint {
        padding: 1rem 1.5rem;
        border-radius: 12px;
        background: linear-gradient(135deg, rgba(0, 212, 255, 0.1) 0%, rgba(99, 102, 241, 0.1) 100%);
        border: 1px solid rgba(0, 212, 255, 0.3);
        margin-bottom: 1.5rem;
        color: #7dd3fc;
        font-weight: 500;
    }
    
    /* Chat container */
    .chat-container {
        max-width: 900px;
        margin: 0 auto;
    }
    
    /* Message styling */
    [data-testid="chatMessageContent"] {
        padding: 1rem 1.5rem;
        border-radius: 12px;
        line-height: 1.6;
    }
    
    /* User message */
    .user-message {
        background: linear-gradient(135deg, #6366f1 0%, #4f46e5 100%);
        color: white;
        padding: 1rem 1.5rem;
        border-radius: 12px;
        margin: 0.75rem 0;
        border-left: 4px solid #818cf8;
    }
    
    /* Assistant message */
    .assistant-message {
        background: rgba(30, 41, 59, 0.8);
        color: #e2e8f0;
        padding: 1rem 1.5rem;
        border-radius: 12px;
        margin: 0.75rem 0;
        border-left: 4px solid #00d4ff;
    }
    
    /* Chat input */
    [data-testid="stChatInputContainer"] {
        padding: 1.5rem 0;
    }
    
    .stChatInputContainer input {
        border-radius: 12px !important;
        border: 2px solid rgba(0, 212, 255, 0.2) !important;
        background: rgba(20, 25, 35, 0.8) !important;
        color: #f0f4f8 !important;
        padding: 0.75rem 1.5rem !important;
        font-size: 1rem !important;
        transition: all 0.3s ease !important;
    }
    
    .stChatInputContainer input:focus {
        border-color: #00d4ff !important;
        background: rgba(20, 25, 35, 1) !important;
        box-shadow: 0 0 20px rgba(0, 212, 255, 0.2) !important;
    }
    
    /* Scrollbar */
    ::-webkit-scrollbar {
        width: 8px;
    }
    
    ::-webkit-scrollbar-track {
        background: rgba(30, 41, 59, 0.5);
        border-radius: 10px;
    }
    
    ::-webkit-scrollbar-thumb {
        background: linear-gradient(180deg, #00d4ff, #6366f1);
        border-radius: 10px;
    }
    
    ::-webkit-scrollbar-thumb:hover {
        background: linear-gradient(180deg, #00e5ff, #818cf8);
    }
    
    /* Error styling */
    [data-testid="stAlert"] {
        padding: 1rem;
        border-radius: 12px;
        border-left: 4px solid #ff6b6b;
    }
    
    /* Loading animation */
    .loading-dots {
        display: inline-block;
    }
    
    .loading-dots span {
        display: inline-block;
        background: #00d4ff;
        border-radius: 50%;
        width: 8px;
        height: 8px;
        margin: 0 4px;
        animation: loading 1.4s infinite;
    }
    
    .loading-dots span:nth-child(2) {
        animation-delay: 0.2s;
    }
    
    .loading-dots span:nth-child(3) {
        animation-delay: 0.4s;
    }
    
    @keyframes loading {
        0%, 60%, 100% {
            opacity: 0.3;
        }
        30% {
            opacity: 1;
        }
    }
</style>
""",
    unsafe_allow_html=True,
)

st.markdown('<div class="main-title">🤖 AI Customer Support Agent</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-title">Get instant help with refunds, orders, cancellations, delivery, and more. Available 24/7!</div>',
    unsafe_allow_html=True,
)

if "history" not in st.session_state:
    st.session_state.history = []
if "pending_intent" not in st.session_state:
    st.session_state.pending_intent = None

if st.session_state.pending_intent:
    st.markdown(
        f'<div class="hint">{get_pending_hint(st.session_state.pending_intent)}</div>',
        unsafe_allow_html=True,
    )

# Chat display section
st.markdown('<div class="chat-container">', unsafe_allow_html=True)

for item in st.session_state.history:
    with st.chat_message(item["role"], avatar="🧑" if item["role"] == "user" else "🤖"):
        st.markdown(item["content"])

message = st.chat_input("Type your message here...", key="message_input")
if message:
    st.session_state.history.append({"role": "user", "content": message})
    with st.chat_message("user", avatar="🧑"):
        st.markdown(message)

    with st.chat_message("assistant", avatar="🤖"):
        try:
            with st.spinner("Thinking..."):
                response = call_backend(message=message, pending_intent=st.session_state.pending_intent)
            reply = response.get("response", "")
            st.markdown(reply)
            st.session_state.history.append({"role": "assistant", "content": reply})

            st.session_state.pending_intent = response.get("pending_intent")
        except error.URLError:
            backend_error = "❌ Backend not reachable. Please ensure FastAPI is running on http://localhost:8000"
            st.error(backend_error)
            st.session_state.history.append({"role": "assistant", "content": backend_error})
        except Exception as exc:
            unexpected = f"⚠️ Unexpected error: {exc}"
            st.error(unexpected)
            st.session_state.history.append({"role": "assistant", "content": unexpected})

st.markdown('</div>', unsafe_allow_html=True)
