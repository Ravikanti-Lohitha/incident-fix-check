import requests
import streamlit as st

st.title("Incident Fix Checker")
st.write("Starter app — Step 1")

if st.button("Check backend"):
    try:
        response = requests.get("http://127.0.0.1:8000/health", timeout=5)
        st.success(f"Backend connected: {response.json()}")
    except Exception as e:
        st.error(f"Could not reach backend: {e}")