import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import time
import json
from typing import Dict, List, Optional
from dataclasses import dataclass
from enum import Enum

# --- PAGE CONFIG ---
st.set_page_config(page_title="Coffee AI Lab 2026", layout="wide")

# --- LLM PROVIDER CONFIGURATION ---

class LLMProvider(Enum):
    GEMINI = "gemini"
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GROQ = "groq"

@dataclass
class LLMConfig:
    """Configuration for an LLM provider"""
    provider: LLMProvider
    model: str
    requests_per_minute: int
    requests_per_day: int
    context_window: int
    api_key: Optional[str] = None
    
    def __post_init__(self):
        self.request_count = 0
        self.last_request_time = 0
        self.daily_count = 0
        self.daily_reset_time = time.time()

# Free tier configurations
LLM_CONFIGS = {
    LLMProvider.GEMINI: LLMConfig(
        provider=LLMProvider.GEMINI,
        model="gemini-2.0-flash-exp",  # Free tier
        requests_per_minute=15,
        requests_per_day=1500,
        context_window=1_000_000
    ),
    LLMProvider.ANTHROPIC: LLMConfig(
        provider=LLMProvider.ANTHROPIC,
        model="claude-sonnet-4-20250514",  # Has free tier via API
        requests_per_minute=5,
        requests_per_day=50,  # Conservative for free tier
        context_window=200_000
    ),
    LLMProvider.OPENAI: LLMConfig(
        provider=LLMProvider.OPENAI,
        model="gpt-4o-mini",  # Cheapest/free tier option
        requests_per_minute=3,
        requests_per_day=200,
        context_window=128_000
    ),
    LLMProvider.GROQ: LLMConfig(
        provider=LLMProvider.GROQ,
        model="llama-3.3-70b-versatile",  # Free tier, very fast
        requests_per_minute=30,
        requests_per_day=14400,
        context_window=8_000
    ),
}

class LLMRotator:
    """Manages rotation between multiple LLM providers with rate limiting"""
    
    def __init__(self, configs: Dict[LLMProvider, LLMConfig]):
        self.configs = configs
        self.current_provider_index = 0
        self.providers = list(configs.keys())
        
    def _check_rate_limits(self, config: LLMConfig) -> bool:
        """Check if provider is within rate limits"""
        current_time = time.time()
        
        # Reset daily counter if 24 hours passed
        if current_time - config.daily_reset_time > 86400:
            config.daily_count = 0
            config.daily_reset_time = current_time
        
        # Check daily limit
        if config.daily_count >= config.requests_per_day:
            return False
        
        # Check per-minute limit
        if current_time - config.last_request_time < 60:
            if config.request_count >= config.requests_per_minute:
                return False
        else:
            config.request_count = 0
        
        return True
    
    def _get_next_available_provider(self) -> Optional[LLMConfig]:
        """Find next available provider that's within rate limits"""
        attempts = 0
        max_attempts = len(self.providers)
        
        while attempts < max_attempts:
            provider = self.providers[self.current_provider_index]
            config = self.configs[provider]
            
            if config.api_key and self._check_rate_limits(config):
                return config
            
            # Move to next provider
            self.current_provider_index = (self.current_provider_index + 1) % len(self.providers)
            attempts += 1
        
        return None
    
    def _call_gemini(self, config: LLMConfig, prompt: str) -> Dict:
        """Call Google Gemini API"""
        from google import genai
        
        client = genai.Client(api_key=config.api_key)
        response = client.models.generate_content(
            model=config.model,
            contents=prompt
        )
        return self._parse_response(response.text)
    
    def _call_anthropic(self, config: LLMConfig, prompt: str) -> Dict:
        """Call Anthropic Claude API"""
        import anthropic
        
        client = anthropic.Anthropic(api_key=config.api_key)
        message = client.messages.create(
            model=config.model,
            max_tokens=1024,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return self._parse_response(message.content[0].text)
    
    def _call_openai(self, config: LLMConfig, prompt: str) -> Dict:
        """Call OpenAI API"""
        from openai import OpenAI
        
        client = OpenAI(api_key=config.api_key)
        response = client.chat.completions.create(
            model=config.model,
            messages=[
                {"role": "system", "content": "You are a coffee expert. Return only valid JSON."},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"}
        )
        return self._parse_response(response.choices[0].message.content)
    
    def _call_groq(self, config: LLMConfig, prompt: str) -> Dict:
        """Call Groq API"""
        from groq import Groq
        
        client = Groq(api_key=config.api_key)
        response = client.chat.completions.create(
            model=config.model,
            messages=[
                {"role": "system", "content": "You are a coffee expert. Return only valid JSON."},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"}
        )
        return self._parse_response(response.choices[0].message.content)
    
    def _parse_response(self, text: str) -> Dict:
        """Parse LLM response to extract JSON"""
        # Remove markdown code blocks
        text = text.replace("```json", "").replace("```", "").strip()
        
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Try to extract JSON from text
            import re
            json_match = re.search(r'\{.*\}', text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            raise
    
    def generate(self, prompt: str, max_retries: int = 3) -> Dict:
        """Generate response using available provider with automatic rotation"""
        retries = 0
        
        while retries < max_retries:
            config = self._get_next_available_provider()
            
            if not config:
                raise Exception("No available LLM providers. All rate limits exceeded or no API keys configured.")
            
            try:
                # Route to appropriate provider
                if config.provider == LLMProvider.GEMINI:
                    result = self._call_gemini(config, prompt)
                elif config.provider == LLMProvider.ANTHROPIC:
                    result = self._call_anthropic(config, prompt)
                elif config.provider == LLMProvider.OPENAI:
                    result = self._call_openai(config, prompt)
                elif config.provider == LLMProvider.GROQ:
                    result = self._call_groq(config, prompt)
                else:
                    raise ValueError(f"Unknown provider: {config.provider}")
                
                # Update rate limit counters on success
                config.request_count += 1
                config.daily_count += 1
                config.last_request_time = time.time()
                
                return result
                
            except Exception as e:
                st.warning(f"Error with {config.provider.value}: {str(e)}")
                retries += 1
                # Move to next provider on error
                self.current_provider_index = (self.current_provider_index + 1) % len(self.providers)
                time.sleep(1)
        
        raise Exception(f"Failed after {max_retries} retries across all providers")

# --- AI ENRICHMENT ---

def enrich_with_ai(df: pd.DataFrame, llm_rotator: LLMRotator) -> pd.DataFrame:
    """Enrich coffee data using rotating LLM providers"""
    df = df.reset_index(drop=True)
    total_rows = len(df)
    
    st.info(f"🤖 Processing {total_rows} beans with AI (rotating providers)...")
    progress_bar = st.progress(0.0)
    status_text = st.empty()
    
    success_count = 0
    error_count = 0
    provider_usage = {provider: 0 for provider in LLMProvider}
    
    for i, row in df.iterrows():
        progress_val = min((i + 1) / total_rows, 1.0)
        progress_bar.progress(progress_val)
        
        prompt = f"""
Analyze this coffee bean description and extract structured information.

Description: "{row['Description_Snippet']}"

Return ONLY a valid JSON object with these exact fields:
- "Process": The processing method (e.g., "Washed", "Natural", "Honey", "Anaerobic")
- "Origin": The country of origin (just the country name)
- "Notes": A list of exactly 3 tasting notes (e.g., ["chocolate", "berry", "citrus"])

If information is not available, use "Unknown" for Process/Origin and ["Unknown"] for Notes.
"""
        
        try:
            # Get current provider before making request
            current_config = llm_rotator._get_next_available_provider()
            if current_config:
                current_provider = current_config.provider.value
            else:
                current_provider = "none"
            
            ai_data = llm_rotator.generate(prompt)
            
            df.at[i, 'Process'] = ai_data.get('Process', 'Unknown')
            df.at[i, 'Origin'] = ai_data.get('Origin', 'Unknown')
            notes = ai_data.get('Notes', ['Unknown'])
            df.at[i, 'Notes'] = ', '.join(notes) if isinstance(notes, list) else str(notes)
            
            success_count += 1
            provider_usage[LLMProvider(current_provider)] = provider_usage.get(LLMProvider(current_provider), 0) + 1
            
            status_text.text(f"✓ Processed {i+1}/{total_rows} | Using: {current_provider} | Success: {success_count} | Errors: {error_count}")
            
            # Respectful rate limiting
            time.sleep(0.5)
            
        except Exception as e:
            df.at[i, 'Process'] = 'Error'
            df.at[i, 'Origin'] = 'Error'
            df.at[i, 'Notes'] = f'Error: {str(e)[:50]}'
            error_count += 1
            status_text.text(f"✗ Error at {i+1}/{total_rows} | Success: {success_count} | Errors: {error_count}")
    
    # Show final statistics
    st.success(f"✓ Completed! Success: {success_count} | Errors: {error_count}")
    
    with st.expander("Provider Usage Statistics"):
        usage_df = pd.DataFrame([
            {"Provider": provider.value, "Requests": count}
            for provider, count in provider_usage.items()
            if count > 0
        ])
        st.dataframe(usage_df)
    
    return df

# --- APP UI ---
st.title("☕ Specialty Coffee Intelligence")

# --- SIDEBAR CONFIGURATION ---
st.sidebar.header("🤖 LLM Configuration")

with st.sidebar.expander("API Keys", expanded=True):
    st.markdown("*Configure at least one provider (more = better rotation)*")
    
    gemini_key = st.text_input("Google Gemini API Key", type="password", key="gemini")
    anthropic_key = st.text_input("Anthropic API Key", type="password", key="anthropic")
    openai_key = st.text_input("OpenAI API Key", type="password", key="openai")
    groq_key = st.text_input("Groq API Key", type="password", key="groq")
    
    # Update configs with provided keys
    if gemini_key:
        LLM_CONFIGS[LLMProvider.GEMINI].api_key = gemini_key
    if anthropic_key:
        LLM_CONFIGS[LLMProvider.ANTHROPIC].api_key = anthropic_key
    if openai_key:
        LLM_CONFIGS[LLMProvider.OPENAI].api_key = openai_key
    if groq_key:
        LLM_CONFIGS[LLMProvider.GROQ].api_key = groq_key
    
    # Show which providers are configured
    configured = [p.value for p, c in LLM_CONFIGS.items() if c.api_key]
    if configured:
        st.success(f"✓ Configured: {', '.join(configured)}")
    else:
        st.warning("⚠️ No API keys configured")

st.sidebar.divider()
st.sidebar.header("Data Upload")
uploaded_file = st.sidebar.file_uploader("Upload Scraper CSV", type=["csv"])

if uploaded_file:
    # Initial Cleaning
    raw_df = pd.read_csv(uploaded_file)
    df = raw_df[(raw_df["Price ($)"] > 0) & (raw_df["Weight (g)"] > 0)].copy()
    
    # Initialize LLM rotator
    llm_rotator = LLMRotator(LLM_CONFIGS)
    
    if st.button("✨ Use AI to Extract Process & Origin"):
        configured_providers = [p for p, c in LLM_CONFIGS.items() if c.api_key]
        if not configured_providers:
            st.error("❌ Please configure at least one API key")
        else:
            st.info(f"Using providers: {', '.join([p.value for p in configured_providers])}")
            df = enrich_with_ai(df, llm_rotator)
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
        origins = ['All'] + sorted([o for o in final_df['Origin'].unique() if pd.notna(o) and o not in ['N/A', 'Error', 'Unknown']])
        selected_origin = st.sidebar.selectbox("Filter by Origin", origins)
        if selected_origin != 'All':
            final_df = final_df[final_df['Origin'] == selected_origin]
    
    # Process filter (if available)
    if 'Process' in final_df.columns and final_df['Process'].notna().any():
        processes = ['All'] + sorted([p for p in final_df['Process'].unique() if pd.notna(p) and p not in ['N/A', 'Error', 'Unknown']])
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
            process_data = edited_df[~edited_df['Process'].isin(['N/A', 'Error', 'Unknown'])]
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
            origin_data = edited_df[~edited_df['Origin'].isin(['N/A', 'Error', 'Unknown'])]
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
                ~edited_df['Process'].isin(['N/A', 'Error', 'Unknown']) & 
                ~edited_df['Origin'].isin(['N/A', 'Error', 'Unknown'])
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
            process_data = edited_df[~edited_df['Process'].isin(['N/A', 'Error', 'Unknown'])]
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
            ~edited_df['Process'].isin(['N/A', 'Error', 'Unknown']) & 
            ~edited_df['Origin'].isin(['N/A', 'Error', 'Unknown'])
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
