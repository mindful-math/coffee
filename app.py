import streamlit as st
import pandas as pd
import plotly.express as px
import time
import json
import re

# --- PAGE CONFIG ---
st.set_page_config(page_title="Coffee AI Lab 2026", layout="wide")

# --- GROQ CONFIGURATION ---
GROQ_MODEL = "llama-3.1-8b-instant"  # Fast model with 30 RPM
GROQ_RPM = 30
GROQ_MAX_TOKENS = 128_000
BATCH_TOKEN_LIMIT = 1500  # Conservative limit to avoid 413 errors

def estimate_tokens(text: str) -> int:
    """Rough token estimation (1 token ≈ 4 characters)"""
    return len(text) // 4

def is_coffee_product(name: str, description: str) -> bool:
    """Filter out non-coffee products"""
    combined = f"{name} {description}".lower()
    
    # Non-coffee keywords
    non_coffee = ['tea', 'sticker', 'merchandise', 'merch', 'shirt', 't-shirt', 
                  'hat', 'cap', 'mug', 'cup', 'bag', 'tote', 'gift card',
                  'subscription', 'grinder', 'filter', 'brewer', 'kettle']
    
    # Check if it's clearly not coffee
    if any(keyword in combined for keyword in non_coffee):
        # But keep it if it also mentions coffee
        if 'coffee' not in combined and 'bean' not in combined and 'espresso' not in combined:
            return False
    
    return True

def batch_enrich_with_groq(df: pd.DataFrame, api_key: str) -> pd.DataFrame:
    """Enrich coffee data using Groq with intelligent batching"""
    try:
        from groq import Groq
    except ImportError:
        st.error("❌ Groq library not installed. Run: `pip install groq`")
        return df
    
    client = Groq(api_key=api_key)
    df = df.reset_index(drop=True)
    
    # Filter out non-coffee products first
    st.info("🔍 Filtering non-coffee products...")
    initial_count = len(df)
    df['is_coffee'] = df.apply(
        lambda row: is_coffee_product(
            str(row.get('Bean Name', '')), 
            str(row.get('Description_Snippet', ''))
        ), 
        axis=1
    )
    df = df[df['is_coffee']].drop('is_coffee', axis=1).reset_index(drop=True)
    removed_count = initial_count - len(df)
    if removed_count > 0:
        st.success(f"✓ Removed {removed_count} non-coffee products")
    
    # Filter beans that need processing
    if 'Process' not in df.columns:
        df['Process'] = pd.NA
    needs_processing = df[
        (df['Description_Snippet'].notna()) & 
        (df['Description_Snippet'].str.len() > 10) &
        ((df['Process'].isna()) | (df['Process'].isin(['Error', 'Unknown', None])))
    ].copy()
    
    if len(needs_processing) == 0:
        st.info("No beans need processing")
        return df
    
    total_to_process = len(needs_processing)
    st.info(f"🤖 Processing {total_to_process} beans with Groq in batches...")
    
    # Initialize columns
    if 'Process' not in df.columns:
        df['Process'] = None
    if 'Origin' not in df.columns:
        df['Origin'] = None
    if 'Notes' not in df.columns:
        df['Notes'] = None
    
    progress_bar = st.progress(0.0)
    status_text = st.empty()
    
    batches = []
    current_batch = []
    current_tokens = 0
    
    # Create batches based on token limits
    for idx, row in needs_processing.iterrows():
        desc = row['Description_Snippet']
        item = {
            'index': idx,
            'name': row['Bean Name'],
            'description': desc
        }
        item_tokens = estimate_tokens(json.dumps(item))
        
        if current_tokens + item_tokens > BATCH_TOKEN_LIMIT and current_batch:
            batches.append(current_batch)
            current_batch = [item]
            current_tokens = item_tokens
        else:
            current_batch.append(item)
            current_tokens += item_tokens
    
    if current_batch:
        batches.append(current_batch)
    
    avg_batch_size = total_to_process // len(batches) if batches else 0
    st.info(f"📦 Created {len(batches)} batches (~{avg_batch_size} beans/batch)")
    
    success_count = 0
    error_count = 0
    
    for batch_idx, batch in enumerate(batches):
        try:
            # Create batch prompt
            batch_data = [
                {
                    "id": i,
                    "name": item['name'],
                    "description": item['description']
                }
                for i, item in enumerate(batch)
            ]
            
            prompt = f"""Analyze these coffee beans and extract structured information for each one.

Input (JSON array of {len(batch)} coffee beans):
{json.dumps(batch_data, indent=2)}

For each bean, extract:
- "Process": Processing method (Washed, Natural, Honey, Anaerobic, etc.)
- "Origin": Country of origin (just country name)
- "Notes": Exactly 3 tasting notes as array (e.g., ["chocolate", "berry", "citrus"])

Return ONLY a JSON array with this structure:
[
  {{"id": 0, "Process": "Washed", "Origin": "Ethiopia", "Notes": ["floral", "bergamot", "honey"]}},
  {{"id": 1, "Process": "Natural", "Origin": "Colombia", "Notes": ["chocolate", "caramel", "nuts"]}}
]

If info is missing, use "Unknown" for Process/Origin and ["Unknown"] for Notes.
Return ONLY the JSON array, no other text."""

            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "You are a coffee expert. Return ONLY valid JSON arrays."},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.3
            )
            
            # Parse response
            response_text = response.choices[0].message.content.strip()
            response_text = response_text.replace("```json", "").replace("```", "").strip()
            
            # Parse JSON - handle both array and object wrapper
            parsed = json.loads(response_text)
            if isinstance(parsed, list):
                results = parsed
            elif isinstance(parsed, dict):
                # If it's wrapped in an object, try common keys
                results = parsed.get('results', parsed.get('data', parsed.get('coffees', [])))
                if not isinstance(results, list):
                    # Last resort: look for any array in the object
                    for value in parsed.values():
                        if isinstance(value, list):
                            results = value
                            break
                    else:
                        raise ValueError(f"No array found in response: {parsed}")
            
            # Apply results to dataframe
            for item, result in zip(batch, results):
                idx = item['index']
                df.at[idx, 'Process'] = result.get('Process', 'Unknown')
                df.at[idx, 'Origin'] = result.get('Origin', 'Unknown')
                notes = result.get('Notes', ['Unknown'])
                df.at[idx, 'Notes'] = ', '.join(notes) if isinstance(notes, list) else str(notes)
                success_count += 1
            
            # Update progress
            progress = (batch_idx + 1) / len(batches)
            progress_bar.progress(progress)
            status_text.text(
                f"✓ Batch {batch_idx + 1}/{len(batches)} | "
                f"Processed {success_count}/{total_to_process} beans | "
                f"Errors: {error_count}"
            )
            
            # Rate limiting - Groq allows 30/min
            time.sleep(2.5)  # ~24 requests/min to be safe
            
        except Exception as e:
            error_msg = str(e)
            
            # Check for specific error types
            if '413' in error_msg or 'too large' in error_msg.lower():
                st.warning(f"⚠️ Batch {batch_idx + 1} too large ({len(batch)} items). Splitting...")
                # Split batch in half and process separately
                mid = len(batch) // 2
                mini_batches = [batch[:mid], batch[mid:]]
                
                for mini_batch in mini_batches:
                    if not mini_batch:
                        continue
                    try:
                        # Process mini batch (same code as main batch)
                        mini_data = [{"id": i, "name": item['name'], "description": item['description']} 
                                    for i, item in enumerate(mini_batch)]
                        
                        mini_prompt = f"""Analyze these coffee beans and extract structured information for each one.

Input (JSON array of {len(mini_batch)} coffee beans):
{json.dumps(mini_data, indent=2)}

For each bean, extract:
- "Process": Processing method (Washed, Natural, Honey, Anaerobic, etc.)
- "Origin": Country of origin (just country name)
- "Notes": Exactly 3 tasting notes as array (e.g., ["chocolate", "berry", "citrus"])

Return ONLY a JSON array with this structure:
[
  {{"id": 0, "Process": "Washed", "Origin": "Ethiopia", "Notes": ["floral", "bergamot", "honey"]}},
  {{"id": 1, "Process": "Natural", "Origin": "Colombia", "Notes": ["chocolate", "caramel", "nuts"]}}
]

If info is missing, use "Unknown" for Process/Origin and ["Unknown"] for Notes.
Return ONLY the JSON array, no other text."""

                        mini_response = client.chat.completions.create(
                            model=GROQ_MODEL,
                            messages=[
                                {"role": "system", "content": "You are a coffee expert. Return ONLY valid JSON arrays."},
                                {"role": "user", "content": mini_prompt}
                            ],
                            response_format={"type": "json_object"},
                            temperature=0.3
                        )
                        
                        mini_text = mini_response.choices[0].message.content.strip().replace("```json", "").replace("```", "").strip()
                        parsed = json.loads(mini_text)
                        results = parsed if isinstance(parsed, list) else parsed.get('results', parsed.get('data', parsed.get('coffees', [])))
                        
                        for item, result in zip(mini_batch, results):
                            idx = item['index']
                            df.at[idx, 'Process'] = result.get('Process', 'Unknown')
                            df.at[idx, 'Origin'] = result.get('Origin', 'Unknown')
                            notes = result.get('Notes', ['Unknown'])
                            df.at[idx, 'Notes'] = ', '.join(notes) if isinstance(notes, list) else str(notes)
                            success_count += 1
                        
                        time.sleep(2.5)
                        
                    except Exception as mini_error:
                        # Fall back to individual processing for this mini batch
                        for item in mini_batch:
                            try:
                                individual_prompt = f"""Analyze this coffee bean:

Name: {item['name']}
Description: {item['description']}

Extract:
- Process: Processing method (Washed, Natural, Honey, etc.)
- Origin: Country name
- Notes: 3 tasting notes as array

Return JSON:
{{"Process": "...", "Origin": "...", "Notes": ["...", "...", "..."]}}"""

                                individual_response = client.chat.completions.create(
                                    model=GROQ_MODEL,
                                    messages=[
                                        {"role": "system", "content": "You are a coffee expert. Return only valid JSON."},
                                        {"role": "user", "content": individual_prompt}
                                    ],
                                    response_format={"type": "json_object"},
                                    temperature=0.3
                                )
                                
                                result_text = individual_response.choices[0].message.content.strip()
                                result_text = result_text.replace("```json", "").replace("```", "").strip()
                                result = json.loads(result_text)
                                
                                idx = item['index']
                                df.at[idx, 'Process'] = result.get('Process', 'Unknown')
                                df.at[idx, 'Origin'] = result.get('Origin', 'Unknown')
                                notes = result.get('Notes', ['Unknown'])
                                df.at[idx, 'Notes'] = ', '.join(notes) if isinstance(notes, list) else str(notes)
                                success_count += 1
                                
                                time.sleep(2.5)
                                
                            except Exception as ind_error:
                                idx = item['index']
                                df.at[idx, 'Process'] = 'Error'
                                df.at[idx, 'Origin'] = 'Error'
                                df.at[idx, 'Notes'] = f'Error: {str(ind_error)[:50]}'
                                error_count += 1
            else:
                st.warning(f"⚠️ Batch {batch_idx + 1} failed: {error_msg[:100]}")
            
            # Try processing items individually as fallback
            st.info(f"🔄 Retrying {len(batch)} items individually...")
            for item in batch:
                try:
                    individual_prompt = f"""Analyze this coffee bean:

Name: {item['name']}
Description: {item['description']}

Extract:
- Process: Processing method (Washed, Natural, Honey, etc.)
- Origin: Country name
- Notes: 3 tasting notes as array

Return JSON:
{{"Process": "...", "Origin": "...", "Notes": ["...", "...", "..."]}}"""

                    individual_response = client.chat.completions.create(
                        model=GROQ_MODEL,
                        messages=[
                            {"role": "system", "content": "You are a coffee expert. Return only valid JSON."},
                            {"role": "user", "content": individual_prompt}
                        ],
                        response_format={"type": "json_object"},
                        temperature=0.3
                    )
                    
                    result_text = individual_response.choices[0].message.content.strip()
                    result_text = result_text.replace("```json", "").replace("```", "").strip()
                    result = json.loads(result_text)
                    
                    idx = item['index']
                    df.at[idx, 'Process'] = result.get('Process', 'Unknown')
                    df.at[idx, 'Origin'] = result.get('Origin', 'Unknown')
                    notes = result.get('Notes', ['Unknown'])
                    df.at[idx, 'Notes'] = ', '.join(notes) if isinstance(notes, list) else str(notes)
                    success_count += 1
                    
                    time.sleep(2.5)  # Rate limiting
                    
                except Exception as individual_error:
                    idx = item['index']
                    df.at[idx, 'Process'] = 'Error'
                    df.at[idx, 'Origin'] = 'Error'
                    df.at[idx, 'Notes'] = f'Error: {str(individual_error)[:50]}'
                    error_count += 1
            
            # Update progress after individual processing
            progress = (batch_idx + 1) / len(batches)
            progress_bar.progress(progress)
            status_text.text(
                f"✓ Batch {batch_idx + 1}/{len(batches)} (individual fallback) | "
                f"Processed {success_count}/{total_to_process} beans | "
                f"Errors: {error_count}"
            )
    
    st.success(f"✓ Completed! Success: {success_count} | Errors: {error_count}")
    return df

# --- APP UI ---
st.title("☕ Specialty Coffee Intelligence")

# --- SIDEBAR ---
st.sidebar.header("🤖 Groq API Configuration")

with st.sidebar.expander("ℹ️ About Groq", expanded=False):
    st.markdown("""
    **Why Groq only?**
    - 🚀 14,400 requests/day (free!)
    - ⚡ Ultra-fast inference
    - 🎯 Batch processing support
    
    **Model:** `llama-3.1-8b-instant`
    - 30 requests/minute
    - 128K context window
    - Optimized for JSON output
    
    **Get your free API key:**
    👉 [console.groq.com/keys](https://console.groq.com/keys)
    """)

groq_key = st.sidebar.text_input(
    "Groq API Key",
    type="password",
    help="Get free key at https://console.groq.com/keys"
)

st.sidebar.divider()
st.sidebar.header("📁 Data Upload")
uploaded_file = st.sidebar.file_uploader("Upload Scraper CSV", type=["csv"])

if uploaded_file:
    # Load and clean data
    raw_df = pd.read_csv(uploaded_file)
    df = raw_df[(raw_df["Price ($)"] > 0) & (raw_df["Weight (g)"] > 0)].copy()
    
    # Add Price/Gram if not present
    if 'Price/Gram' not in df.columns:
        df['Price/Gram'] = df['Price ($)'] / df['Weight (g)']
    
    col1, col2 = st.columns([3, 1])
    with col1:
        if st.button("✨ Extract Process & Origin with AI", type="primary"):
            if not groq_key:
                st.error("❌ Please enter your Groq API key in the sidebar")
            else:
                df = batch_enrich_with_groq(df, groq_key)
                st.session_state['enriched_df'] = df
    
    with col2:
        if st.button("💾 Export Data"):
            if 'enriched_df' in st.session_state:
                csv = st.session_state['enriched_df'].to_csv(index=False)
                st.download_button(
                    label="Download CSV",
                    data=csv,
                    file_name="coffee_enriched.csv",
                    mime="text/csv"
                )
    
    final_df = st.session_state.get('enriched_df', df)
    
    # --- FILTERING ---
    st.sidebar.divider()
    st.sidebar.subheader("🔍 Filters")
    
    # Availability
    if 'Available' in final_df.columns:
        show_available = st.sidebar.checkbox("Available only", value=False)
        if show_available:
            final_df = final_df[final_df['Available'] == True]
    
    # Has description
    has_description = st.sidebar.checkbox("Has description", value=False)
    if has_description:
        final_df = final_df[
            final_df['Description_Snippet'].notna() & 
            (final_df['Description_Snippet'].str.len() > 10)
        ]
    
    # Roaster
    roasters = ['All'] + sorted(final_df['Roaster'].unique().tolist())
    selected_roaster = st.sidebar.selectbox("Roaster", roasters)
    if selected_roaster != 'All':
        final_df = final_df[final_df['Roaster'] == selected_roaster]
    
    # Origin
    if 'Origin' in final_df.columns and final_df['Origin'].notna().any():
        valid_origins = [o for o in final_df['Origin'].unique() 
                        if pd.notna(o) and o not in ['N/A', 'Error', 'Unknown']]
        if valid_origins:
            origins = ['All'] + sorted(valid_origins)
            selected_origin = st.sidebar.selectbox("Origin", origins)
            if selected_origin != 'All':
                final_df = final_df[final_df['Origin'] == selected_origin]
    
    # Process
    if 'Process' in final_df.columns and final_df['Process'].notna().any():
        valid_processes = [p for p in final_df['Process'].unique() 
                          if pd.notna(p) and p not in ['N/A', 'Error', 'Unknown']]
        if valid_processes:
            processes = ['All'] + sorted(valid_processes)
            selected_process = st.sidebar.selectbox("Process", processes)
            if selected_process != 'All':
                final_df = final_df[final_df['Process'] == selected_process]
    
    # Price range
    st.sidebar.subheader("💰 Price Range")
    min_price = float(final_df['Price/Gram'].min())
    max_price = float(final_df['Price/Gram'].max())
    
    # Only show slider if there's a range
    if min_price < max_price:
        price_range = st.sidebar.slider(
            "Price per Gram ($)",
            min_value=min_price,
            max_value=max_price,
            value=(min_price, max_price),
            step=0.01
        )
        final_df = final_df[
            (final_df['Price/Gram'] >= price_range[0]) & 
            (final_df['Price/Gram'] <= price_range[1])
        ]
    else:
        st.sidebar.info(f"All beans: ${min_price:.4f}/g")
    
    # Sorting
    st.sidebar.divider()
    st.sidebar.subheader("📊 Sorting")
    sort_col = st.sidebar.selectbox(
        "Sort By",
        final_df.columns,
        index=list(final_df.columns).index('Price/Gram') if 'Price/Gram' in final_df.columns else 0
    )
    sort_order = st.sidebar.radio("Order", ["Ascending", "Descending"])
    final_df = final_df.sort_values(by=sort_col, ascending=(sort_order == "Ascending"))
    
    st.sidebar.info(f"Showing {len(final_df)} of {len(df)} beans")
    
    # --- DATA EDITOR ---
    st.subheader("📋 Inventory Manager")
    edited_df = st.data_editor(
        final_df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "URL": st.column_config.LinkColumn("Product Link"),
            "Price/Gram": st.column_config.NumberColumn("Price/Gram", format="$%.4f")
        }
    )
    
    st.divider()
    
    # --- VISUALIZATIONS ---
    st.subheader("📊 Price Analytics")
    
    c1, c2 = st.columns(2)
    
    with c1:
        if 'Process' in edited_df.columns and edited_df['Process'].notna().any():
            # Filter and clean process data
            process_data = edited_df[
                edited_df['Process'].notna() & 
                ~edited_df['Process'].isin(['N/A', 'Error', 'Unknown', None])
            ].copy()
            # Convert to string to avoid NA issues
            process_data['Process'] = process_data['Process'].astype(str)
            
            if len(process_data) > 0:
                st.markdown("#### Price/Gram by Process")
                fig1 = px.box(
                    process_data,
                    x="Process",
                    y="Price/Gram",
                    color="Process",
                    points="all",
                    hover_data=["Bean Name", "Roaster", "Origin"]
                )
                fig1.update_layout(showlegend=False, height=400)
                st.plotly_chart(fig1, use_container_width=True)
    
    with c2:
        if 'Origin' in edited_df.columns and edited_df['Origin'].notna().any():
            # Filter and clean origin data
            origin_data = edited_df[
                edited_df['Origin'].notna() & 
                ~edited_df['Origin'].isin(['N/A', 'Error', 'Unknown', None])
            ].copy()
            # Convert to string to avoid NA issues
            origin_data['Origin'] = origin_data['Origin'].astype(str)
            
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
                fig2.update_layout(showlegend=False, xaxis_tickangle=-45, height=400)
                st.plotly_chart(fig2, use_container_width=True)
    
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
        min_p = edited_df['Price/Gram'].min()
        max_p = edited_df['Price/Gram'].max()
        st.metric("Price Range", f"${min_p:.4f} - ${max_p:.4f}")
    with col5:
        if 'Available' in edited_df.columns:
            avail = edited_df['Available'].sum() if edited_df['Available'].dtype == bool else len(edited_df[edited_df['Available'] == True])
            st.metric("Available", f"{avail}/{len(edited_df)}")
        else:
            st.metric("Roasters", edited_df['Roaster'].nunique())

else:
    st.info("👆 Upload your CSV file to begin")
    st.markdown("""
    ### Features:
    - 🚀 **Batch AI Processing** - Process 30-40 beans per API call
    - 🔍 **Smart Filtering** - Auto-removes non-coffee products (tea, merch, etc.)
    - 📊 **Visual Analytics** - Price analysis by origin and process
    - 💾 **Export Results** - Download enriched data as CSV
    - 🔄 **Auto-Retry** - Individual fallback if batch fails
    
    ### Setup:
    1. Get free Groq API key: [console.groq.com/keys](https://console.groq.com/keys)
    2. Install library: `pip install groq`
    3. Upload your coffee scraper CSV
    4. Click "Extract Process & Origin with AI"
    """)
