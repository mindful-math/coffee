import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import time
import json
from typing import Dict, List, Optional
from dataclasses import dataclass
from enum import Enum
import os

# --- PAGE CONFIG ---
st.set_page_config(page_title="Coffee AI Lab 2026", layout="wide")

# --- LLM PROVIDER CONFIGURATION ---

class LLMProvider(Enum):
    GROQ = "groq"  # Prioritized - most generous free tier
    GEMINI = "gemini"
    ANTHROPIC = "anthropic"
    OPENAI = "openai"

@dataclass
class LLMConfig:
    """Configuration for an LLM provider"""
    provider: LLMProvider
    model: str
    requests_per_minute: int
    requests_per_day: int
    context_window: int
    priority: int  # Lower = higher priority
    api_key: Optional[str] = None
    installed: bool = False
    
    def __post_init__(self):
        self.request_count = 0
        self.last_request_time = 0
        self.daily_count = 0
        self.daily_reset_time = time.time()
        self.backoff_until = 0  # Timestamp when provider can be used again

# Free tier configurations - PRIORITIZED BY GENEROSITY
LLM_CONFIGS = {
    LLMProvider.GROQ: LLMConfig(
        provider=LLMProvider.GROQ,
        model="llama-3.3-70b-versatile",
        requests_per_minute=30,
        requests_per_day=14400,  # Very generous!
        context_window=8_000,
        priority=1  # HIGHEST PRIORITY
    ),
    LLMProvider.GEMINI: LLMConfig(
        provider=LLMProvider.GEMINI,
        model="gemini-1.5-flash",  # More stable than 2.0
        requests_per_minute=10,  # Conservative
        requests_per_day=1000,   # Conservative
        context_window=1_000_000,
        priority=2
    ),
    LLMProvider.ANTHROPIC: LLMConfig(
        provider=LLMProvider.ANTHROPIC,
        model="claude-sonnet-4-20250514",
        requests_per_minute=2,
        requests_per_day=20,
        context_window=200_000,
        priority=3
    ),
    LLMProvider.OPENAI: LLMConfig(
        provider=LLMProvider.OPENAI,
        model="gpt-4o-mini",
        requests_per_minute=3,
        requests_per_day=100,
        context_window=128_000,
        priority=4
    ),
}

# Check which libraries are installed
def check_installed_libraries():
    """Check which LLM libraries are available"""
    try:
        import groq
        LLM_CONFIGS[LLMProvider.GROQ].installed = True
    except ImportError:
        pass
    
    try:
        import google.generativeai
        LLM_CONFIGS[LLMProvider.GEMINI].installed = True
    except ImportError:
        pass
    
    try:
        import anthropic
        LLM_CONFIGS[LLMProvider.ANTHROPIC].installed = True
    except ImportError:
        pass
    
    try:
        import openai
        LLM_CONFIGS[LLMProvider.OPENAI].installed = True
    except ImportError:
        pass

check_installed_libraries()

class LLMRotator:
    """Manages rotation between multiple LLM providers with intelligent rate limiting"""
    
    def __init__(self, configs: Dict[LLMProvider, LLMConfig]):
        self.configs = configs
        # Sort providers by priority
        self.providers = sorted(
            [p for p in configs.keys() if configs[p].installed and configs[p].api_key],
            key=lambda p: configs[p].priority
        )
        self.current_provider_index = 0
        self.failed_providers = set()
        
    def _check_rate_limits(self, config: LLMConfig) -> bool:
        """Check if provider is within rate limits"""
        current_time = time.time()
        
        # Check if provider is in backoff period
        if current_time < config.backoff_until:
            return False
        
        # Reset daily counter if 24 hours passed
        if current_time - config.daily_reset_time > 86400:
            config.daily_count = 0
            config.daily_reset_time = current_time
            # Reset failed status on new day
            if config.provider in self.failed_providers:
                self.failed_providers.discard(config.provider)
            config.backoff_until = 0
        
        # Check daily limit
        if config.daily_count >= config.requests_per_day:
            return False
        
        # Check per-minute limit with sliding window
        time_since_last = current_time - config.last_request_time
        if time_since_last < 60:
            if config.request_count >= config.requests_per_minute:
                return False
        else:
            config.request_count = 0
        
        return True
    
    def _get_next_available_provider(self) -> Optional[LLMConfig]:
        """Find next available provider that's within rate limits"""
        if not self.providers:
            return None
        
        current_time = time.time()
        
        # First, try to find a provider not in backoff
        for provider in self.providers:
            if provider in self.failed_providers:
                continue
            config = self.configs[provider]
            if current_time >= config.backoff_until and self._check_rate_limits(config):
                return config
        
        # If all are in backoff, find the one with shortest wait
        min_wait_provider = None
        min_wait_time = float('inf')
        
        for provider in self.providers:
            if provider in self.failed_providers:
                continue
            config = self.configs[provider]
            wait_time = config.backoff_until - current_time
            if wait_time < min_wait_time:
                min_wait_time = wait_time
                min_wait_provider = config
        
        return min_wait_provider
    
    def _call_groq(self, config: LLMConfig, prompt: str) -> Dict:
        """Call Groq API"""
        from groq import Groq
        
        client = Groq(api_key=config.api_key)
        response = client.chat.completions.create(
            model=config.model,
            messages=[
                {"role": "system", "content": "You are a coffee expert. Analyze coffee descriptions and return structured data in JSON format."},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.3
        )
        return self._parse_response(response.choices[0].message.content)
    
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
    
    def generate(self, prompt: str, max_retries: int = 5) -> Dict:
        """Generate response using available provider with automatic rotation"""
        retries = 0
        last_error = None
        
        while retries < max_retries:
            config = self._get_next_available_provider()
            
            if not config:
                available = [p.value for p in self.providers if p not in self.failed_providers]
                failed = [p.value for p in self.failed_providers]
                
                # Check if any providers are in backoff
                backoff_info = []
                for p in self.providers:
                    c = self.configs[p]
                    if c.backoff_until > time.time():
                        wait_time = int(c.backoff_until - time.time())
                        backoff_info.append(f"{p.value} ({wait_time}s)")
                
                error_msg = f"No available providers. "
                if backoff_info:
                    error_msg += f"Waiting: {', '.join(backoff_info)}. "
                if failed:
                    error_msg += f"Failed: {', '.join(failed)}."
                
                raise Exception(error_msg)
            
            # If provider is in backoff, wait
            wait_time = config.backoff_until - time.time()
            if wait_time > 0:
                st.info(f"⏳ Waiting {int(wait_time)}s for {config.provider.value}...")
                time.sleep(min(wait_time, 60))  # Max wait 60s at a time
                continue
            
            try:
                # Route to appropriate provider
                if config.provider == LLMProvider.GROQ:
                    result = self._call_groq(config, prompt)
                elif config.provider == LLMProvider.GEMINI:
                    result = self._call_gemini(config, prompt)
                elif config.provider == LLMProvider.ANTHROPIC:
                    result = self._call_anthropic(config, prompt)
                elif config.provider == LLMProvider.OPENAI:
                    result = self._call_openai(config, prompt)
                else:
                    raise ValueError(f"Unknown provider: {config.provider}")
                
                # Update rate limit counters on success
                config.request_count += 1
                config.daily_count += 1
                config.last_request_time = time.time()
                
                return result
                
            except Exception as e:
                error_msg = str(e).lower()
                last_error = e
                
                # Check if it's a quota/rate limit error
                if any(keyword in error_msg for keyword in ['429', 'quota', 'rate limit', 'resource_exhausted', 'insufficient_quota']):
                    # Set backoff period (exponential: 60s, 120s, 240s...)
                    backoff_seconds = min(60 * (2 ** retries), 300)  # Max 5 minutes
                    config.backoff_until = time.time() + backoff_seconds
                    st.warning(f"⚠️ {config.provider.value} rate limited, backing off {backoff_seconds}s...")
                elif 'credit balance' in error_msg or 'billing' in error_msg:
                    # Permanent failure
                    self.failed_providers.add(config.provider)
                    st.warning(f"❌ {config.provider.value} has no credits, marking as unavailable")
                else:
                    st.warning(f"⚠️ Error with {config.provider.value}: {str(e)[:100]}")
                
                retries += 1
                # Small delay between retries
                time.sleep(2)
        
        raise Exception(f"Failed after {max_retries} retries. Last error: {last_error}")

# --- AI ENRICHMENT ---

def enrich_with_ai(df: pd.DataFrame, llm_rotator: LLMRotator, batch_size: int = 100) -> pd.DataFrame:
    """Enrich coffee data using rotating LLM providers with batch saving"""
    df = df.reset_index(drop=True)
    total_rows = len(df)
    
    # Initialize columns if they don't exist
    if 'Process' not in df.columns:
        df['Process'] = None
    if 'Origin' not in df.columns:
        df['Origin'] = None
    if 'Notes' not in df.columns:
        df['Notes'] = None
    
    st.info(f"🤖 Processing {total_rows} beans with AI (rotating providers by priority)...")
    progress_bar = st.progress(0.0)
    status_text = st.empty()
    
    success_count = 0
    error_count = 0
    skip_count = 0
    provider_usage = {provider: 0 for provider in LLMProvider}
    
    for i, row in df.iterrows():
        # Skip if already processed successfully
        if pd.notna(row.get('Process')) and row.get('Process') not in ['Error', 'Unknown', None]:
            skip_count += 1
            success_count += 1
            continue
            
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
                current_provider = "waiting"
            
            ai_data = llm_rotator.generate(prompt)
            
            df.at[i, 'Process'] = ai_data.get('Process', 'Unknown')
            df.at[i, 'Origin'] = ai_data.get('Origin', 'Unknown')
            notes = ai_data.get('Notes', ['Unknown'])
            df.at[i, 'Notes'] = ', '.join(notes) if isinstance(notes, list) else str(notes)
            
            success_count += 1
            if current_provider != "waiting":
                provider_key = next((p for p in LLMProvider if p.value == current_provider), None)
                if provider_key:
                    provider_usage[provider_key] = provider_usage.get(provider_key, 0) + 1
            
            status_text.text(f"✓ {i+1}/{total_rows} | Provider: {current_provider} | ✓ {success_count} | ⊘ {skip_count} | ✗ {error_count}")
            
            # Save progress every batch_size rows
            if (i + 1) % batch_size == 0:
                st.session_state['enriched_df'] = df.copy()
                status_text.text(f"💾 Saved progress at {i+1}/{total_rows}")
            
            # Adaptive rate limiting based on provider
            if current_config and current_config.provider == LLMProvider.GROQ:
                time.sleep(0.3)  # Groq can handle faster
            else:
                time.sleep(1.0)  # Be more conservative with others
            
        except Exception as e:
            df.at[i, 'Process'] = 'Error'
            df.at[i, 'Origin'] = 'Error'
            df.at[i, 'Notes'] = f'Error: {str(e)[:50]}'
            error_count += 1
            status_text.text(f"✗ Error at {i+1}/{total_rows}: {str(e)[:50]}")
            
            # If too many consecutive errors, pause
            if error_count > 20 and success_count < 10:
                st.error("⚠️ Too many errors. Pausing... Check your API keys and quotas.")
                break
    
    # Final save
    st.session_state['enriched_df'] = df.copy()
    
    # Show final statistics
    st.success(f"✓ Completed! Success: {success_count} | Skipped: {skip_count} | Errors: {error_count}")
    
    with st.expander("Provider Usage Statistics"):
        usage_data = [
            {"Provider": provider.value, "Requests": count, "Priority": LLM_CONFIGS[provider].priority}
            for provider, count in provider_usage.items()
            if count > 0
        ]
        if usage_data:
            usage_df = pd.DataFrame(usage_data).sort_values('Priority')
            st.dataframe(usage_df)
        else:
            st.info("No successful requests")
    
    return df

# --- APP UI ---
st.title("☕ Specialty Coffee Intelligence")

# --- SIDEBAR CONFIGURATION ---
st.sidebar.header("🤖 LLM Configuration")

# Show installation status
with st.sidebar.expander("📦 Library Status", expanded=False):
    for provider in sorted(LLM_CONFIGS.keys(), key=lambda p: LLM_CONFIGS[p].priority):
        config = LLM_CONFIGS[provider]
        status = "✅ Installed" if config.installed else "❌ Not installed"
        priority = f"Priority {config.priority}"
        st.text(f"{provider.value}: {status} ({priority})")
    
    st.markdown("""
    **Recommended (install in order):**
```bash
    pip install groq  # BEST - 14,400/day free!
    pip install google-generativeai
    pip install openai anthropic
```
    """)

with st.sidebar.expander("🔑 API Keys", expanded=True):
    st.markdown("*Add keys in priority order for best results*")
    
    if LLM_CONFIGS[LLMProvider.GROQ].installed:
        st.markdown("**🌟 Groq (RECOMMENDED - Most Generous)**")
        groq_key = st.text_input("Groq API Key", type="password", key="groq", help="Get free key: https://console.groq.com/keys")
        if groq_key:
            LLM_CONFIGS[LLMProvider.GROQ].api_key = groq_key
    
    if LLM_CONFIGS[LLMProvider.GEMINI].installed:
        gemini_key = st.text_input("Google Gemini API Key", type="password", key="gemini", help="Get free key: https://aistudio.google.com/apikey")
        if gemini_key:
            LLM_CONFIGS[LLMProvider.GEMINI].api_key = gemini_key
    
    if LLM_CONFIGS[LLMProvider.OPENAI].installed:
        openai_key = st.text_input("OpenAI API Key", type="password", key="openai")
        if openai_key:
            LLM_CONFIGS[LLMProvider.OPENAI].api_key = openai_key
    
    if LLM_CONFIGS[LLMProvider.ANTHROPIC].installed:
        anthropic_key = st.text_input("Anthropic API Key", type="password", key="anthropic")
        if anthropic_key:
            LLM_CONFIGS[LLMProvider.ANTHROPIC].api_key = anthropic_key
    
    # Show which providers are ready
    configured = [
        f"{p.value} (P{c.priority})" for p, c in sorted(LLM_CONFIGS.items(), key=lambda x: x[1].priority)
        if c.api_key and c.installed
    ]
    if configured:
        st.success(f"✓ Ready: {', '.join(configured)}")
    else:
        st.warning("⚠️ No providers configured")

st.sidebar.divider()
st.sidebar.header("Data Upload")
uploaded_file = st.sidebar.file_uploader("Upload Scraper CSV", type=["csv"])

if uploaded_file:
    # Initial Cleaning
    raw_df = pd.read_csv(uploaded_file)
    df = raw_df[(raw_df["Price ($)"] > 0) & (raw_df["Weight (g)"] > 0)].copy()
    
    # Initialize LLM rotator
    llm_rotator = LLMRotator(LLM_CONFIGS)
    
    col1, col2 = st.columns([3, 1])
    with col1:
        if st.button("✨ Use AI to Extract Process & Origin"):
            configured_providers = [p for p, c in LLM_CONFIGS.items() if c.api_key and c.installed]
            if not configured_providers:
                st.error("❌ Please install libraries and configure at least one API key")
                st.info("💡 Groq is recommended - get a free key at https://console.groq.com/keys")
            else:
                st.info(f"Using providers: {', '.join([f'{p.value} (P{LLM_CONFIGS[p].priority})' for p in sorted(configured_providers, key=lambda x: LLM_CONFIGS[x].priority)])}")
                df = enrich_with_ai(df, llm_rotator)
                st.session_state['enriched_df'] = df
    
    with col2:
        if st.button("💾 Export Progress"):
            if 'enriched_df' in st.session_state:
                csv = st.session_state['enriched_df'].to_csv(index=False)
                st.download_button(
                    label="Download CSV",
                    data=csv,
                    file_name="coffee_enriched.csv",
                    mime="text/csv"
                )
    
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
    
    # --- VISUALIZATIONS (same as before) ---
    st.subheader("📊 Price Analytics")
    
    c1, c2 = st.columns(2)
    
    with c1:
        if 'Process' in edited_df.columns and edited_df['Process'].notna().any():
            process_data = edited_df[~edited_df['Process'].isin(['N/A', 'Error', 'Unknown'])]
            if len(process_data) > 0:
                st.markdown("#### Price/Gram by Processing Method")
                fig1 = px.box(process_data, x="Process", y="Price/Gram", color="Process", points="all", hover_data=["Bean Name", "Roaster", "Origin"])
                fig1.update_layout(showlegend=False, height=400)
                st.plotly_chart(fig1, use_container_width=True)
            else:
                st.info("No processing data available. Run AI enrichment first.")
        else:
            st.info("Run AI enrichment to see price by process")
    
    with c2:
        if 'Origin' in edited_df.columns and edited_df['Origin'].notna().any():
            origin_data = edited_df[~edited_df['Origin'].isin(['N/A', 'Error', 'Unknown'])]
            if len(origin_data) > 0:
                st.markdown("#### Price/Gram by Origin")
                fig2 = px.box(origin_data, x="Origin", y="Price/Gram", color="Origin", points="all", hover_data=["Bean Name", "Roaster", "Process"])
                fig2.update_layout(showlegend=False, xaxis_tickangle=-45, height=400)
                st.plotly_chart(fig2, use_container_width=True)
            else:
                st.info("No origin data available. Run AI enrichment first.")
        else:
            st.info("Run AI enrichment to see price by origin")
    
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