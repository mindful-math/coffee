import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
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

# --- SIDEBAR FILTERS ---
st.sidebar.header("Settings")
gemini_key = st.sidebar.text_input("Enter Gemini API Key", type="password")
uploaded_file = st.sidebar.file_uploader("Upload Scraper CSV", type=["csv"])

if uploaded_file:
    # Initial Cleaning
    raw_df = pd.read_csv(uploaded_file)
    df = raw_df[(raw_df["Price ($)"] > 0) & (raw_df["Weight (g)"] > 0)].copy()
    
    if st.button("✨ Use AI to Extract Process & Origin"):
        if not gemini_key:
            st.error("Missing API Key")
        else:
            df = enrich_with_ai(df, gemini_key)
            st.session_state['enriched_df'] = df
    
    final_df = st.session_state.get('enriched_df', df)
    
    # --- FILTERING SECTION ---
    st.sidebar.divider()
    st.sidebar.subheader("🔍 Filters")
    
    # Availability filter
    if 'Available' in final_df.columns:
        show_available = st.sidebar.checkbox("Show only available beans", value=False)
        if show_available:
            final_df = final_df[final_df['Available'] == True]
    
    # Description filter
    has_description = st.sidebar.checkbox("Has description", value=False)
    if has_description:
        final_df = final_df[final_df['Description_Snippet'].notna() & (final_df['Description_Snippet'].str.len() > 0)]
    
    # Roaster filter
    roasters = ['All'] + sorted(final_df['Roaster'].unique().tolist())
    selected_roaster = st.sidebar.selectbox("Filter by Roaster", roasters)
    if selected_roaster != 'All':
        final_df = final_df[final_df['Roaster'] == selected_roaster]
    
    # Origin filter (if available)
    if 'Origin' in final_df.columns and final_df['Origin'].notna().any():
        origins = ['All'] + sorted([o for o in final_df['Origin'].unique() if pd.notna(o) and o not in ['N/A', 'Error']])
        selected_origin = st.sidebar.selectbox("Filter by Origin", origins)
        if selected_origin != 'All':
            final_df = final_df[final_df['Origin'] == selected_origin]
    
    # Process filter (if available)
    if 'Process' in final_df.columns and final_df['Process'].notna().any():
        processes = ['All'] + sorted([p for p in final_df['Process'].unique() if pd.notna(p) and p not in ['N/A', 'Error']])
        selected_process = st.sidebar.selectbox("Filter by Process", processes)
        if selected_process != 'All':
            final_df = final_df[final_df['Process'] == selected_process]
    
    # Price range filter
    st.sidebar.subheader("💰 Price Range")
    min_price = float(final_df['Price/Gram'].min())
    max_price = float(final_df['Price/Gram'].max())
    price_range = st.sidebar.slider(
        "Price per Gram ($)",
        min_value=min_price,
        max_value=max_price,
        value=(min_price, max_price),
        step=0.01
    )
    final_df = final_df[(final_df['Price/Gram'] >= price_range[0]) & (final_df['Price/Gram'] <= price_range[1])]
    
    # Sorting
    st.sidebar.divider()
    st.sidebar.subheader("📊 Sorting")
    sort_col = st.sidebar.selectbox("Sort By", final_df.columns, index=list(final_df.columns).index('Price/Gram') if 'Price/Gram' in final_df.columns else 0)
    sort_order = st.sidebar.radio("Order", ["Ascending", "Descending"])
    final_df = final_df.sort_values(by=sort_col, ascending=(sort_order == "Ascending"))
    
    # Display filtered count
    st.sidebar.info(f"Showing {len(final_df)} of {len(df)} beans")
    
    # --- DATA EDITOR ---
    st.subheader("Inventory Manager")
    edited_df = st.data_editor(
        final_df,
        num_rows="dynamic",
        width='stretch', 
        column_config={"URL": st.column_config.LinkColumn("Product Link")}
    )
    
    st.divider()
    
    # --- ENHANCED PRICE-FOCUSED VISUALIZATIONS ---
    st.subheader("📊 Price Analytics")
    
    # Row 1: Price by Process and Origin
    c1, c2 = st.columns(2)
    
    with c1:
        if 'Process' in edited_df.columns and edited_df['Process'].notna().any():
            # Filter out N/A and Error values
            process_data = edited_df[~edited_df['Process'].isin(['N/A', 'Error'])]
            if len(process_data) > 0:
                st.markdown("#### Price/Gram by Processing Method")
                fig1 = px.box(
                    process_data,
                    x="Process",
                    y="Price/Gram",
                    color="Process",
                    points="all",
                    hover_data=["Bean Name", "Roaster", "Origin"]
                )
                fig1.update_layout(
                    showlegend=False,
                    height=400,
                    xaxis_title="Processing Method",
                    yaxis_title="Price per Gram ($)"
                )
                st.plotly_chart(fig1, use_container_width=True)
            else:
                st.info("No processing data available. Run AI enrichment first.")
        else:
            st.info("Run AI enrichment to see price by process")
    
    with c2:
        if 'Origin' in edited_df.columns and edited_df['Origin'].notna().any():
            # Filter out N/A and Error values
            origin_data = edited_df[~edited_df['Origin'].isin(['N/A', 'Error'])]
            if len(origin_data) > 0:
                st.markdown("#### Price/Gram by Origin")
                fig2 = px.box(
                    origin_data,
                    x="Origin",
                    y="Price/Gram",
                    color="Origin",
                    points="all",
                    hover_data=["Bean Name", "Roaster", "Process"]
                )
                fig2.update_layout(
                    showlegend=False,
                    xaxis_tickangle=-45,
                    height=400,
                    xaxis_title="Country of Origin",
                    yaxis_title="Price per Gram ($)"
                )
                st.plotly_chart(fig2, use_container_width=True)
            else:
                st.info("No origin data available. Run AI enrichment first.")
        else:
            st.info("Run AI enrichment to see price by origin")
    
    # Row 2: Violin plots for deeper price distribution
    c3, c4 = st.columns(2)
    
    with c3:
        st.markdown("#### Price Distribution by Roaster")
        fig3 = px.violin(
            edited_df,
            x="Roaster",
            y="Price/Gram",
            color="Roaster",
            box=True,
            points="all",
            hover_data=["Bean Name"]
        )
        fig3.update_layout(
            showlegend=False,
            xaxis_tickangle=-45,
            height=400,
            xaxis_title="Roaster",
            yaxis_title="Price per Gram ($)"
        )
        st.plotly_chart(fig3, use_container_width=True)
    
    with c4:
        if 'Process' in edited_df.columns and 'Origin' in edited_df.columns:
            process_origin_data = edited_df[
                ~edited_df['Process'].isin(['N/A', 'Error']) & 
                ~edited_df['Origin'].isin(['N/A', 'Error'])
            ]
            if len(process_origin_data) > 0:
                st.markdown("#### Average Price: Process × Origin")
                
                # Create pivot table
                pivot_data = process_origin_data.groupby(['Process', 'Origin'])['Price/Gram'].mean().reset_index()
                
                fig4 = px.bar(
                    pivot_data,
                    x="Process",
                    y="Price/Gram",
                    color="Origin",
                    barmode="group",
                    hover_data={"Price/Gram": ":.4f"}
                )
                fig4.update_layout(
                    height=400,
                    xaxis_title="Processing Method",
                    yaxis_title="Avg Price per Gram ($)"
                )
                st.plotly_chart(fig4, use_container_width=True)
            else:
                st.info("Need both process and origin data")
        else:
            st.info("Run AI enrichment to see process × origin analysis")
    
    # Row 3: Advanced comparisons
    c5, c6 = st.columns(2)
    
    with c5:
        st.markdown("#### Price vs Weight (Scatter)")
        
        # Build hover_data dynamically based on available columns
        hover_cols = ["Bean Name"]
        if 'Process' in edited_df.columns:
            hover_cols.append("Process")
        if 'Origin' in edited_df.columns:
            hover_cols.append("Origin")
        
        fig5 = px.scatter(
            edited_df,
            x="Weight (g)",
            y="Price ($)",
            color="Roaster",
            size="Price/Gram",
            hover_data=hover_cols,
            size_max=20,
            trendline="ols"
        )
        fig5.update_layout(
            height=400,
            xaxis_title="Weight (grams)",
            yaxis_title="Total Price ($)"
        )
        st.plotly_chart(fig5, use_container_width=True)
    
    with c6:
        if 'Process' in edited_df.columns and edited_df['Process'].notna().any():
            process_data = edited_df[~edited_df['Process'].isin(['N/A', 'Error'])]
            if len(process_data) > 0:
                st.markdown("#### Price Range by Process (Min/Avg/Max)")
                
                process_stats = process_data.groupby('Process')['Price/Gram'].agg(['min', 'mean', 'max']).reset_index()
                
                fig6 = go.Figure()
                fig6.add_trace(go.Bar(
                    name='Min',
                    x=process_stats['Process'],
                    y=process_stats['min'],
                    marker_color='lightblue'
                ))
                fig6.add_trace(go.Bar(
                    name='Average',
                    x=process_stats['Process'],
                    y=process_stats['mean'],
                    marker_color='royalblue'
                ))
                fig6.add_trace(go.Bar(
                    name='Max',
                    x=process_stats['Process'],
                    y=process_stats['max'],
                    marker_color='darkblue'
                ))
                
                fig6.update_layout(
                    barmode='group',
                    height=400,
                    xaxis_title="Processing Method",
                    yaxis_title="Price per Gram ($)"
                )
                st.plotly_chart(fig6, use_container_width=True)
            else:
                st.info("No processing data available")
        else:
            st.info("Run AI enrichment for process price ranges")
    
    # Row 4: Heatmap if enough data
    if 'Process' in edited_df.columns and 'Origin' in edited_df.columns:
        process_origin_data = edited_df[
            ~edited_df['Process'].isin(['N/A', 'Error']) & 
            ~edited_df['Origin'].isin(['N/A', 'Error'])
        ]
        
        if len(process_origin_data) > 5:
            st.markdown("#### Price Heatmap: Origin × Process")
            
            # Create pivot for heatmap
            heatmap_data = process_origin_data.pivot_table(
                values='Price/Gram',
                index='Origin',
                columns='Process',
                aggfunc='mean'
            )
            
            fig7 = px.imshow(
                heatmap_data,
                labels=dict(x="Processing Method", y="Origin", color="Avg Price/Gram"),
                aspect="auto",
                color_continuous_scale="RdYlGn_r"
            )
            fig7.update_layout(height=400)
            st.plotly_chart(fig7, use_container_width=True)
    
    # --- SUMMARY STATISTICS ---
    st.divider()
    st.subheader("📈 Summary Statistics")
    
    col1, col2, col3, col4, col5 = st.columns(5)
    
    with col1:
        st.metric("Total Beans", len(edited_df))
    with col2:
        st.metric("Avg Price/Gram", f"${edited_df['Price/Gram'].mean():.4f}")
    with col3:
        st.metric("Median Price/Gram", f"${edited_df['Price/Gram'].median():.4f}")
    with col4:
        st.metric("Price Range", f"${edited_df['Price/Gram'].min():.4f} - ${edited_df['Price/Gram'].max():.4f}")
    with col5:
        if 'Available' in edited_df.columns:
            avail_count = edited_df['Available'].sum() if edited_df['Available'].dtype == bool else len(edited_df[edited_df['Available'] == True])
            st.metric("Available", f"{avail_count}/{len(edited_df)}")
        else:
            st.metric("Roasters", edited_df['Roaster'].nunique())
    
else:
    st.info("Upload your CSV to begin.")
