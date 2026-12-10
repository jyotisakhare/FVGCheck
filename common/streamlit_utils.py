"""Small helpers shared by the Streamlit apps."""
import time

import streamlit as st


def auto_refresh(seconds, key):
    """Rerun the page every `seconds` without blocking.

    Replaces `time.sleep(seconds); st.rerun()`, which froze the session (and page
    switching in the multipage launcher) for the whole wait.
    """
    state_key = f"_auto_refresh_{key}"
    st.session_state.setdefault(state_key, time.time())

    @st.fragment(run_every=seconds)
    def _tick():
        if time.time() - st.session_state[state_key] >= seconds:
            st.session_state[state_key] = time.time()
            st.rerun()

    _tick()
