import streamlit as st
import pandas as pd
import plotly.express as px
from google import genai
import time

# --- PAGE CONFIG ---
st.set_page_config(page_title="Coffee AI Lab 2026", layout="wide")

# --- AI LOGIC (GEMINI) ---
def enrich_with_ai(df, api_key):
    client = genai.Client(api_key=api_key)
    # Reset index to ensure i + 1 math stays consistent
    df = df.reset_index(drop=True)
    total_rows = len(df)
    
    st.info("🤖 Processing beans with Gemini AI... Please wait.")
    progress_bar = st.progress(0.0)
    
    for i, row in df.iterrows():
        # Clamp progress value between 0.0 and 1.0 to prevent API Exception
        progress_val = min((i + 1) / total_rows, 1.0)
        progress_bar.progress(progress_val)
        
        prompt = f"""
        Analyze this coffee bean description: "{row['Description_Snippet']}"
        Return ONLY a valid JSON object with:
        - "Process": (Washed, Natural, etc.)
        - "Origin": (Country)
        - "Notes": (List of 3 notes)
        """
        
        try:
            response = client.models.generate_content(
                model="gemini-3-flash-preview",
                contents=prompt
            )
            raw_text = response.text.replace("```json", "").replace("```", "").strip()
            ai_data = pd.read_json(pd.io.common.StringIO(raw_text), typ='series')
            
            df.at[i, 'Process'] = ai_data.get('Process', 'N/A')
            df.at[i, 'Origin'] = ai_data.get('Origin', 'N/A')
            df.at[i, 'Notes'] = ai_data.get('Notes', 'N/A')
            
            time.sleep(1) # Free tier pacing
        except Exception:
            df.at[i, 'Process'], df.at[i, 'Origin'], df.at[i, 'Notes'] = "Error", "Error", "Error"
            
    return df

# --- APP UI ---
st.title("☕ Specialty Coffee Intelligence")

st.sidebar.header("Settings")
gemini_key = st.sidebar.text_input("Enter Gemini API Key", type="password")
uploaded_file = st.sidebar.file_uploader("Upload Scraper CSV", type=["csv"])

if uploaded_file:
    # Initial Cleaning
    raw_df = pd.read_csv(uploaded_file)
    df = raw_df[(raw_df["Price ($)"] > 0) & (raw_df["Weight (g)"] > 0)].copy()

    # Column Sorting
    sort_col = st.sidebar.selectbox("Default Sort By", df.columns, index=0)
    df = df.sort_values(by=sort_col, ascending=True)

    if st.button("✨ Use AI to Extract Process & Origin"):
        if not gemini_key:
            st.error("Missing API Key")
        else:
            df = enrich_with_ai(df, gemini_key)
            st.session_state['enriched_df'] = df

    final_df = st.session_state.get('enriched_df', df)

    st.subheader("Inventory Manager")
    # UPDATED: width='stretch' replaces use_container_width=True
    edited_df = st.data_editor(
        final_df,
        num_rows="dynamic",
        width='stretch', 
        column_config={"URL": st.column_config.LinkColumn("Product Link")}
    )

    st.divider()
    c1, c2 = st.columns(2)
    with c1:
        # UPDATED: width='stretch' for Plotly
        fig = px.bar(edited_df, x="Bean Name", y="Price/Gram", color="Roaster")
        st.plotly_chart(fig, width='stretch')
    
    with c2:
        if 'Origin' in edited_df.columns:
            fig2 = px.pie(edited_df, names="Origin", title="Origins")
            st.plotly_chart(fig2, width='stretch')

else:
    st.info("Upload your CSV to begin.")
