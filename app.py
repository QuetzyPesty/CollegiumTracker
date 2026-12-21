import streamlit as st
import pandas as pd
from datetime import datetime
import plotly.express as px
import plotly.graph_objects as go
import os
import traceback

# -----------------------------------------------------------------------------
# 1. CONFIGURATION & THEME
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Indian HC Judges Elevation Tracker",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
.main-header {
    font-size: 3rem; font-weight: 800;
    background: linear-gradient(90deg, #1f3a93 0%, #6a1b9a 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    margin-bottom: 0.2rem;
}
.sub-header {color: #555; font-size: 1.1rem; margin-bottom: 1.5rem;}
.metric-card {
    background: linear-gradient(135deg, #f5f7fa 0%, #e4e8f0 100%);
    padding: 1.2rem; border-radius: 0.8rem;
    border-left: 5px solid #1f3a93;
    box-shadow: 0 2px 8px rgba(0,0,0,0.05);
}
.judge-card {
    background: white; padding: 1.5rem; border-radius: 1rem;
    box-shadow: 0 4px 12px rgba(0,0,0,0.08);
    border: 1px solid #e0e0e0;
}
.stTabs [data-baseweb="tab-list"] { gap: 8px; }
.stTabs [data-baseweb="tab"] { padding: 10px 20px; border-radius: 8px 8px 0 0; }
</style>
""", unsafe_allow_html=True)

CURRENT_DATE = datetime.now()
DATA_FILE = "judges_data.csv"

# -----------------------------------------------------------------------------
# 2. SAFE HELPER FUNCTIONS
# -----------------------------------------------------------------------------
def safe_parse_date(date_str):
    """Always returns a datetime or None, never crashes"""
    try:
        if date_str is None or pd.isna(date_str):
            return None
        if not isinstance(date_str, str):
            date_str = str(date_str)
        date_str = date_str.strip()
        if date_str in ('', '--', 'nan', 'None'):
            return None
        # Try YYYY-MM-DD first (from our CSV)
        for fmt in ("%Y-%m-%d", "%d %B %Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        return None
    except Exception:
        return None

def safe_float(val, default=0.0):
    """Always returns a float, never crashes"""
    try:
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return default
        return float(val)
    except (ValueError, TypeError):
        return default

def safe_int(val, default=0):
    """Always returns an int, never crashes"""
    try:
        return int(safe_float(val, float(default)))
    except Exception:
        return default

def years_between(date1, date2):
    """Returns years between two dates, or None if either is None"""
    if date1 is None or date2 is None:
        return None
    try:
        return (date1 - date2).days / 365.25
    except Exception:
        return None

def format_date_for_display(date_str):
    """Convert YYYY-MM-DD to 'DD Mon YYYY' safely"""
    dt = safe_parse_date(date_str)
    if dt is None:
        return "N/A"
    return dt.strftime("%d %b %Y")

def score_to_color(score):
    """Returns a hex color based on score"""
    score = safe_int(score, 0)
    if score >= 80: return '#28a745'
    if score >= 60: return '#ffc107'
    if score >= 40: return '#fd7e14'
    return '#dc3545'

def score_to_label(score):
    """Returns a text label based on score"""
    score = safe_int(score, 0)
    if score >= 80: return 'Very High'
    if score >= 60: return 'High'
    if score >= 40: return 'Moderate'
    if score >= 20: return 'Low'
    return 'Very Low'

# -----------------------------------------------------------------------------
# 3. DATA LOADING & SCORING ENGINE
# -----------------------------------------------------------------------------
@st.cache_data
def load_data():
    """Load CSV with validation"""
    if not os.path.exists(DATA_FILE):
        return None
    
    try:
        df = pd.read_csv(DATA_FILE)
        # Ensure required columns exist
        required = ['Name', 'High Court']
        for col in required:
            if col not in df.columns:
                return None
        # Fill NaN with empty strings for string columns
        for col in df.columns:
            if df[col].dtype == 'object':
                df[col] = df[col].fillna('')
        return df
    except Exception as e:
        st.error(f"Error loading data: {e}")
        return None

def calculate_scores(row):
    """
    Returns a dict with:
    - SC_Score (int 0-100)
    - Pmt_Score (int 0-100 or 'N/A')
    - Breakdown (dict of component scores)
    - Status (string)
    - Watchlist (bool)
    - Years_Left (float or None)
    - Seniority_Years (float)
    - Is_CJ (bool)
    - Is_Permanent (bool)
    """
    # Parse all dates safely
    ret_date = safe_parse_date(row.get('Date of retirement'))
    addl_date = safe_parse_date(row.get('Date of Appointment as Addl. Judge'))
    pmt_date = safe_parse_date(row.get('Date of Appointment As Pmt. Judge'))
    
    remarks = str(row.get('Remarks', '') or '').upper()
    is_cj = 'CJ' in remarks
    is_permanent = pmt_date is not None
    
    # Calculate derived values
    years_left = years_between(ret_date, CURRENT_DATE) if ret_date else None
    seniority = years_between(CURRENT_DATE, addl_date) if addl_date else 0.0
    if seniority is None:
        seniority = 0.0
    
    # --- SC ELEVATION BREAKDOWN ---
    sc_bd = {'base': 10, 'permanent': 0, 'cj': 0, 'years_left': 0, 'seniority': 0}
    
    if is_permanent:
        sc_bd['permanent'] = 30
    if is_cj:
        sc_bd['cj'] = 25
    
    if years_left is not None:
        if years_left > 5:
            sc_bd['years_left'] = 35
        elif 3 <= years_left <= 5:
            sc_bd['years_left'] = 20
        elif 1 <= years_left < 3:
            sc_bd['years_left'] = 5
        else:
            sc_bd['years_left'] = -10
    
    if seniority > 0:
        sc_bd['seniority'] = min(int(seniority) * 2, 20)
    
    sc_total = sum(sc_bd.values())
    sc_total = max(0, min(100, sc_total))
    
    # --- ADDL -> PMT BREAKDOWN ---
    if is_permanent:
        pmt_bd = {'base': 0, 'years_as_addl': 0, 'urgency': 0}
        pmt_total = 'N/A'
    else:
        pmt_bd = {'base': 20, 'years_as_addl': 0, 'urgency': 0}
        if seniority > 0:
            pmt_bd['years_as_addl'] = min(int(seniority) * 15, 45)
        if years_left is not None and years_left < 1.5:
            pmt_bd['urgency'] = 30
        pmt_total = sum(pmt_bd.values())
        pmt_total = max(0, min(100, pmt_total))
    
    # Watchlist: Additional judge with <18 months left
    watchlist = (not is_permanent) and (years_left is not None) and (years_left < 1.5)
    
    # Status
    if is_cj:
        status = 'Chief Justice'
    elif is_permanent:
        status = 'Permanent'
    else:
        status = 'Additional'
    
    return {
        'SC_Score': int(sc_total),
        'Pmt_Score': pmt_total,
        'Breakdown': {'sc': sc_bd, 'pmt': pmt_bd},
        'Status': status,
        'Watchlist': watchlist,
        'Years_Left': years_left,
        'Seniority_Years': float(seniority),
        'Is_CJ': is_cj,
        'Is_Permanent': is_permanent
    }

def enrich_dataframe(df):
    """Add all computed columns to the dataframe"""
    if df is None or df.empty:
        return pd.DataFrame()
    
    records = []
    for _, row in df.iterrows():
        scores = calculate_scores(row)
        records.append({
            'Name': str(row.get('Name', '')),
            'High Court': str(row.get('High Court', '')),
            'Source': str(row.get('Source', '')),
            'Remarks': str(row.get('Remarks', '')),
            'Date of retirement': str(row.get('Date of retirement', '')),
            'Date of Appointment as Addl. Judge': str(row.get('Date of Appointment as Addl. Judge', '')),
            'Date of Appointment As Pmt. Judge': str(row.get('Date of Appointment As Pmt. Judge', '')),
            'SC_Score': scores['SC_Score'],
            'Pmt_Score': scores['Pmt_Score'],
            'Breakdown': scores['Breakdown'],
            'Status': scores['Status'],
            'Watchlist': scores['Watchlist'],
            'Years_Left': scores['Years_Left'],
            'Seniority_Years': scores['Seniority_Years'],
            'Is_CJ': scores['Is_CJ'],
            'Is_Permanent': scores['Is_Permanent']
        })
    return pd.DataFrame(records)

def get_judge_details(df, judge_name):
    """Get full details for a single judge, safely"""
    if df is None or df.empty or not judge_name:
        return None
    
    matches = df[df['Name'] == judge_name]
    if matches.empty:
        return None
    
    row = matches.iloc[0]
    return {
        'name': str(row['Name']),
        'hc': str(row['High Court']),
        'remarks': str(row.get('Remarks', '')),
        'retirement': format_date_for_display(row.get('Date of retirement')),
        'addl_date': format_date_for_display(row.get('Date of Appointment as Addl. Judge')),
        'pmt_date': format_date_for_display(row.get('Date of Appointment As Pmt. Judge')),
        'source': str(row.get('Source', '')),
        'SC_Score': safe_int(row.get('SC_Score'), 0),
        'Pmt_Score': row.get('Pmt_Score', 'N/A'),
        'Breakdown': row.get('Breakdown', {'sc': {}, 'pmt': {}}),
        'Status': str(row.get('Status', 'Unknown')),
        'Watchlist': bool(row.get('Watchlist', False)),
        'Years_Left': row.get('Years_Left'),
        'Seniority_Years': safe_float(row.get('Seniority_Years'), 0),
        'Is_CJ': bool(row.get('Is_CJ', False)),
        'Is_Permanent': bool(row.get('Is_Permanent', False))
    }

# -----------------------------------------------------------------------------
# 4. VISUALIZATION HELPERS
# -----------------------------------------------------------------------------
def create_radar_chart(judge_data, title="Judge Profile"):
    """Create a radar chart showing the 5 SC elevation factors"""
    if judge_data is None:
        return go.Figure()
    
    bd = judge_data.get('Breakdown', {}).get('sc', {})
    categories = ['Base', 'Permanent', 'CJ Status', 'Years Left', 'Seniority']
    values = [
        min(safe_int(bd.get('base'), 0), 40),
        safe_int(bd.get('permanent'), 0),
        safe_int(bd.get('cj'), 0),
        max(safe_int(bd.get('years_left'), 0), 0),
        safe_int(bd.get('seniority'), 0)
    ]
    
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=values + [values[0]],
        theta=categories + [categories[0]],
        fill='toself',
        name=judge_data.get('name', 'Judge'),
        line_color='#1f3a93',
        fillcolor='rgba(31, 58, 147, 0.3)'
    ))
    fig.update_layout(
        polar=dict(
            radialaxis=dict(visible=True, range=[0, 40]),
            angularaxis=dict(tickfont=dict(size=11))
        ),
        showlegend=False,
        height=350,
        margin=dict(l=50, r=50, t=50, b=50),
        title=dict(text=title, x=0.5)
    )
    return fig

def create_comparison_radar(j1, j2):
    """Create radar chart comparing two judges"""
    def get_values(jd):
        bd = jd.get('Breakdown', {}).get('sc', {})
        return [
            min(safe_int(bd.get('base'), 0), 40),
            safe_int(bd.get('permanent'), 0),
            safe_int(bd.get('cj'), 0),
            max(safe_int(bd.get('years_left'), 0), 0),
            safe_int(bd.get('seniority'), 0)
        ]
    
    categories = ['Base', 'Permanent', 'CJ Status', 'Years Left', 'Seniority']
    v1 = get_values(j1)
    v2 = get_values(j2)
    
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=v1 + [v1[0]], theta=categories + [categories[0]],
        fill='toself', name=j1.get('name', 'Judge 1'),
        line_color='#1f3a93', fillcolor='rgba(31, 58, 147, 0.3)'
    ))
    fig.add_trace(go.Scatterpolar(
        r=v2 + [v2[0]], theta=categories + [categories[0]],
        fill='toself', name=j2.get('name', 'Judge 2'),
        line_color='#d62728', fillcolor='rgba(214, 39, 40, 0.3)'
    ))
    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 40])),
        height=450,
        legend=dict(orientation="h", yanchor="bottom", y=-0.2, xanchor="center", x=0.5)
    )
    return fig

# -----------------------------------------------------------------------------
# 5. MAIN APP
# -----------------------------------------------------------------------------
def main():
    st.markdown('<p class="main-header">⚖️ Indian High Court Judges Elevation Tracker</p>', unsafe_allow_html=True)
    st.markdown('<p class="sub-header">Track elevation probabilities, compare judges, and monitor the Collegium watchlist.</p>', unsafe_allow_html=True)
    
    # Load data
    raw_df = load_data()
    if raw_df is None or raw_df.empty:
        st.error(f"❌ Could not load '{DATA_FILE}'. Please run `update_data.py` first and ensure the file exists.")
        st.stop()
    
    enriched_df = enrich_dataframe(raw_df)
    if enriched_df.empty:
        st.error("❌ No valid judge data found after processing.")
        st.stop()
    
    # Build judge name list once
    judge_names = sorted(enriched_df['Name'].dropna().unique().tolist())
    if not judge_names:
        st.error("❌ No judge names found in data.")
        st.stop()
    
    # =========================================================================
    # TABS
    # =========================================================================
    tab_overview, tab_search, tab_compare, tab_watchlist, tab_data = st.tabs([
        "📊 Overview", "🔍 Judge Search", "⚔️ Compare Judges", "🚨 Watchlist", "📋 Full Data"
    ])
    
    # =========================================================================
    # TAB 1: OVERVIEW
    # =========================================================================
    with tab_overview:
        try:
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.markdown(f"""<div class='metric-card'>
                    <div style='font-size:0.9rem;color:#666;'>Total Judges</div>
                    <div style='font-size:2rem;font-weight:bold;color:#1f3a93;'>{len(enriched_df)}</div>
                </div>""", unsafe_allow_html=True)
            with col2:
                avg_sc = safe_float(enriched_df['SC_Score'].mean(), 0)
                st.markdown(f"""<div class='metric-card'>
                    <div style='font-size:0.9rem;color:#666;'>Avg. SC Elevation Score</div>
                    <div style='font-size:2rem;font-weight:bold;color:#1f3a93;'>{avg_sc:.1f}<span style='font-size:1rem;'>/100</span></div>
                </div>""", unsafe_allow_html=True)
            with col3:
                cjs = int((enriched_df['Status'] == 'Chief Justice').sum())
                st.markdown(f"""<div class='metric-card'>
                    <div style='font-size:0.9rem;color:#666;'>Chief Justices</div>
                    <div style='font-size:2rem;font-weight:bold;color:#6a1b9a;'>{cjs}</div>
                </div>""", unsafe_allow_html=True)
            with col4:
                watchlist_count = int(enriched_df['Watchlist'].sum())
                st.markdown(f"""<div class='metric-card'>
                    <div style='font-size:0.9rem;color:#666;'>🚨 Watchlist</div>
                    <div style='font-size:2rem;font-weight:bold;color:#dc3545;'>{watchlist_count}</div>
                </div>""", unsafe_allow_html=True)
            
            st.markdown("---")
            
            col_chart1, col_chart2 = st.columns(2)
            with col_chart1:
                st.subheader("🏆 Top 10 SC Elevation Candidates")
                top_10 = enriched_df.nlargest(10, 'SC_Score')
                if not top_10.empty:
                    fig1 = px.bar(
                        top_10, x='SC_Score', y='Name', color='High Court',
                        orientation='h', text='SC_Score',
                        color_discrete_sequence=px.colors.sequential.Blues_r
                    )
                    fig1.update_layout(yaxis={'categoryorder':'total ascending'}, height=400, showlegend=False)
                    fig1.update_traces(textposition='outside')
                    st.plotly_chart(fig1, use_container_width=True)
                else:
                    st.info("No data available.")
                
            with col_chart2:
                st.subheader("📈 Score Distribution")
                fig2 = px.histogram(
                    enriched_df, x='SC_Score', nbins=20,
                    color='Status',
                    color_discrete_map={'Chief Justice': '#d62728', 'Permanent': '#1f77b4', 'Additional': '#ff7f0e'}
                )
                fig2.update_layout(height=400, xaxis_title='SC Elevation Score', yaxis_title='Number of Judges')
                st.plotly_chart(fig2, use_container_width=True)
            
            st.subheader("🏛️ Judges by High Court")
            try:
                hc_stats = enriched_df.groupby('High Court').agg(
                    Total=('Name', 'count'),
                    Avg_SC=('SC_Score', 'mean'),
                    CJs=('Status', lambda x: (x == 'Chief Justice').sum())
                ).reset_index().sort_values('Total', ascending=True)
                
                if not hc_stats.empty:
                    fig3 = px.bar(
                        hc_stats, x='Total', y='High Court',
                        orientation='h', color='Avg_SC',
                        color_continuous_scale='Viridis',
                        text='Total'
                    )
                    fig3.update_layout(height=600, xaxis_title='Number of Judges')
                    st.plotly_chart(fig3, use_container_width=True)
            except Exception as e:
                st.warning(f"Could not render HC chart: {e}")
        except Exception as e:
            st.error(f"Overview tab error: {e}")
            with st.expander("Debug info"):
                st.code(traceback.format_exc())
    
    # =========================================================================
    # TAB 2: JUDGE SEARCH
    # =========================================================================
    with tab_search:
        try:
            st.subheader("🔍 Deep Dive: Single Judge Analysis")
            st.markdown("Search for any judge to see their complete elevation probability breakdown.")
            
            selected_judge = st.selectbox(
                "Select or search for a judge:",
                options=judge_names,
                placeholder="Type a name to search...",
                label_visibility="collapsed",
                key="search_judge"
            )
            
            if selected_judge:
                judge_data = get_judge_details(enriched_df, selected_judge)
                if judge_data is None:
                    st.warning("Could not load judge details.")
                else:
                    sc_score = safe_int(judge_data.get('SC_Score'), 0)
                    sc_color = score_to_color(sc_score)
                    sc_label = score_to_label(sc_score)
                    
                    # Header card
                    st.markdown(f"""
                    <div class='judge-card'>
                        <div style='display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;'>
                            <div>
                                <h2 style='margin:0;color:#1f3a93;'>{judge_data['name']}</h2>
                                <p style='margin:0.3rem 0;color:#666;font-size:1.1rem;'>
                                    {judge_data['hc']} • {judge_data['Status']}
                                </p>
                                <p style='margin:0;color:#888;font-size:0.9rem;'>
                                    {judge_data['remarks'] if judge_data['remarks'] else 'No remarks'}
                                </p>
                            </div>
                            <div style='text-align:right;'>
                                <div style='font-size:3rem;font-weight:bold;color:{sc_color};'>
                                    {sc_score}
                                </div>
                                <div style='font-size:0.9rem;color:#666;'>SC Elevation Score</div>
                                <div style='font-size:1rem;font-weight:bold;color:{sc_color};'>
                                    {sc_label}
                                </div>
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    st.markdown("")
                    
                    col_radar, col_breakdown = st.columns([1, 1])
                    
                    with col_radar:
                        st.markdown("#### 📊 Probability Profile")
                        fig_radar = create_radar_chart(judge_data)
                        st.plotly_chart(fig_radar, use_container_width=True)
                        
                        st.markdown("#### 📅 Key Dates")
                        years_left_str = f"{judge_data['Years_Left']:.1f} years" if judge_data.get('Years_Left') is not None else "N/A"
                        seniority_str = f"{judge_data['Seniority_Years']:.1f} years"
                        
                        st.markdown(f"""
                        - **Appointed Additional Judge**: {judge_data['addl_date']}
                        - **Appointed Permanent Judge**: {judge_data['pmt_date']}
                        - **Retirement Date**: {judge_data['retirement']}
                        - **Years Until Retirement**: {years_left_str}
                        - **Total Seniority**: {seniority_str}
                        """)
                        
                    with col_breakdown:
                        st.markdown("#### 🧮 Detailed Score Breakdown")
                        st.markdown("*Each factor contributing to the SC elevation score:*")
                        
                        bd = judge_data.get('Breakdown', {}).get('sc', {})
                        
                        factors = [
                            ('Base Score', safe_int(bd.get('base'), 10), 40, "Every judge starts with a base probability."),
                            ('Permanent Judge', safe_int(bd.get('permanent'), 0), 30, "Permanent judges have significantly higher elevation chances than Additional judges."),
                            ('Chief Justice', safe_int(bd.get('cj'), 0), 25, "CJs are prioritized for SC elevation due to their administrative experience."),
                            ('Years Until Retirement', max(safe_int(bd.get('years_left'), 0), 0), 35, "Judges with 5+ years left get maximum points. <3 years is conventionally disqualifying."),
                            ('Seniority', safe_int(bd.get('seniority'), 0), 20, "Longer-serving judges accumulate seniority points (2 points per year, max 20).")
                        ]
                        
                        for name, value, max_val, reason in factors:
                            pct = (value / max_val) * 100 if max_val > 0 else 0
                            color = '#28a745' if pct >= 70 else '#ffc107' if pct >= 40 else '#dc3545'
                            st.markdown(f"""
                            <div style='margin-bottom:1rem;'>
                                <div style='display:flex;justify-content:space-between;margin-bottom:0.3rem;'>
                                    <strong>{name}</strong>
                                    <span style='color:{color};font-weight:bold;'>+{value} / {max_val}</span>
                                </div>
                                <div style='background:#e0e0e0;border-radius:10px;height:10px;overflow:hidden;'>
                                    <div style='background:{color};width:{pct}%;height:100%;'></div>
                                </div>
                                <div style='font-size:0.85rem;color:#666;margin-top:0.3rem;font-style:italic;'>
                                    💡 {reason}
                                </div>
                            </div>
                            """, unsafe_allow_html=True)
                        
                        # Addl -> Pmt score
                        pmt_score = judge_data.get('Pmt_Score', 'N/A')
                        if pmt_score != 'N/A':
                            st.markdown("---")
                            st.markdown(f"#### 📋 Additional → Permanent Score: **{pmt_score}/100**")
                            pmt_bd = judge_data.get('Breakdown', {}).get('pmt', {})
                            st.markdown(f"""
                            - Base: +{safe_int(pmt_bd.get('base'), 0)}
                            - Years as Additional Judge: +{safe_int(pmt_bd.get('years_as_addl'), 0)}
                            - Urgency (retiring soon): +{safe_int(pmt_bd.get('urgency'), 0)}
                            """)
        except Exception as e:
            st.error(f"Judge Search tab error: {e}")
            with st.expander("Debug info"):
                st.code(traceback.format_exc())
    
    # =========================================================================
    # TAB 3: COMPARE JUDGES
    # =========================================================================
    with tab_compare:
        try:
            st.subheader("⚔️ Head-to-Head Judge Comparison")
            st.markdown("Select two judges to compare their elevation chances side-by-side with detailed reasoning.")
            
            default_idx2 = min(1, len(judge_names) - 1) if len(judge_names) > 1 else 0
            
            col_j1, col_j2 = st.columns(2)
            with col_j1:
                judge1_name = st.selectbox("Judge 1", judge_names, index=0, key="cmp_j1")
            with col_j2:
                judge2_name = st.selectbox("Judge 2", judge_names, index=default_idx2, key="cmp_j2")
            
            if judge1_name == judge2_name:
                st.warning("⚠️ Please select two different judges to compare.")
            else:
                j1 = get_judge_details(enriched_df, judge1_name)
                j2 = get_judge_details(enriched_df, judge2_name)
                
                if j1 is None or j2 is None:
                    st.error("Could not load one or both judges.")
                else:
                    j1_score = safe_int(j1.get('SC_Score'), 0)
                    j2_score = safe_int(j2.get('SC_Score'), 0)
                    
                    if j1_score > j2_score:
                        winner, loser, w_score, l_score = j1, j2, j1_score, j2_score
                        win_color = '#1f3a93'
                    elif j2_score > j1_score:
                        winner, loser, w_score, l_score = j2, j1, j2_score, j1_score
                        win_color = '#d62728'
                    else:
                        winner, loser, w_score, l_score = j1, j2, j1_score, j2_score
                        win_color = '#6a1b9a'
                    
                    st.markdown(f"""
                    <div style='background:linear-gradient(90deg, {win_color}22, {win_color}05);padding:1rem;border-radius:0.8rem;border-left:5px solid {win_color};margin:1rem 0;'>
                        <div style='font-size:1.2rem;font-weight:bold;color:{win_color};'>
                            🏆 {winner['name']} has a higher SC elevation probability
                        </div>
                        <div style='color:#333;margin-top:0.3rem;'>
                            Score: <strong>{w_score}</strong> vs <strong>{l_score}</strong> (Δ {w_score - l_score})
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    col_c1, col_c2 = st.columns(2)
                    for col, judge in [(col_c1, j1), (col_c2, j2)]:
                        with col:
                            j_score = safe_int(judge.get('SC_Score'), 0)
                            color = score_to_color(j_score)
                            label = score_to_label(j_score)
                            st.markdown(f"""
                            <div class='judge-card' style='border-top:4px solid {color};'>
                                <h3 style='margin:0;color:#1f3a93;'>{judge['name']}</h3>
                                <p style='margin:0.3rem 0;color:#666;'>{judge['hc']} • {judge['Status']}</p>
                                <div style='font-size:2.5rem;font-weight:bold;color:{color};margin:0.5rem 0;'>
                                    {j_score}<span style='font-size:1rem;color:#888;'>/100</span>
                                </div>
                                <div style='font-size:0.9rem;color:{color};font-weight:bold;'>
                                    {label} Probability
                                </div>
                            </div>
                            """, unsafe_allow_html=True)
                    
                    st.markdown("")
                    
                    st.markdown("#### 📊 Profile Comparison")
                    fig_compare = create_comparison_radar(j1, j2)
                    st.plotly_chart(fig_compare, use_container_width=True)
                    
                    st.markdown("#### 🧮 Factor-by-Factor Breakdown")
                    
                    j1_bd = j1.get('Breakdown', {}).get('sc', {})
                    j2_bd = j2.get('Breakdown', {}).get('sc', {})
                    
                    factors_comparison = [
                        ('Base Score', safe_int(j1_bd.get('base'), 0), safe_int(j2_bd.get('base'), 0), 40),
                        ('Permanent Status', safe_int(j1_bd.get('permanent'), 0), safe_int(j2_bd.get('permanent'), 0), 30),
                        ('CJ Status', safe_int(j1_bd.get('cj'), 0), safe_int(j2_bd.get('cj'), 0), 25),
                        ('Years Left', max(safe_int(j1_bd.get('years_left'), 0), 0), max(safe_int(j2_bd.get('years_left'), 0), 0), 35),
                        ('Seniority', safe_int(j1_bd.get('seniority'), 0), safe_int(j2_bd.get('seniority'), 0), 20)
                    ]
                    
                    comparison_df = pd.DataFrame(factors_comparison, columns=['Factor', j1['name'], j2['name'], 'Max'])
                    comparison_df['Δ'] = comparison_df[j1['name']] - comparison_df[j2['name']]
                    comparison_df['Winner'] = comparison_df.apply(
                        lambda r: j1['name'] if r['Δ'] > 0 else (j2['name'] if r['Δ'] < 0 else 'Tie'), axis=1
                    )
                    
                    def highlight_winner(row):
                        styles = [''] * len(row)
                        if row['Δ'] > 0:
                            styles[1] = 'background-color: #d4edda; font-weight: bold;'
                        elif row['Δ'] < 0:
                            styles[2] = 'background-color: #d4edda; font-weight: bold;'
                        return styles
                    
                    st.dataframe(
                        comparison_df.style.apply(highlight_winner, axis=1).hide(axis='index'),
                        use_container_width=True
                    )
                    
                    st.markdown("#### 💡 Why the Difference?")
                    
                    def explain_factor(name, v1, v2, reason):
                        if v1 > v2:
                            return f"**{name}**: {j1['name']} leads by **+{v1 - v2}** ({v1} vs {v2}). {reason}"
                        elif v2 > v1:
                            return f"**{name}**: {j2['name']} leads by **+{v2 - v1}** ({v2} vs {v1}). {reason}"
                        else:
                            return f"**{name}**: Tied ({v1} each). {reason}"
                    
                    st.markdown(explain_factor(
                        "Permanent Status",
                        safe_int(j1_bd.get('permanent'), 0), safe_int(j2_bd.get('permanent'), 0),
                        "Permanent judges are prioritized over Additional judges for SC elevation."
                    ))
                    st.markdown(explain_factor(
                        "CJ Status",
                        safe_int(j1_bd.get('cj'), 0), safe_int(j2_bd.get('cj'), 0),
                        "Chief Justices have administrative experience that makes them SC-ready."
                    ))
                    
                    y1 = j1.get('Years_Left')
                    y2 = j2.get('Years_Left')
                    y1_str = f"{y1:.1f}" if y1 is not None else "N/A"
                    y2_str = f"{y2:.1f}" if y2 is not None else "N/A"
                    st.markdown(explain_factor(
                        "Years Until Retirement",
                        max(safe_int(j1_bd.get('years_left'), 0), 0),
                        max(safe_int(j2_bd.get('years_left'), 0), 0),
                        f"{j1['name']} has {y1_str} years left; {j2['name']} has {y2_str} years. Convention favors judges with 5+ years."
                    ))
                    
                    s1 = safe_float(j1.get('Seniority_Years'), 0)
                    s2 = safe_float(j2.get('Seniority_Years'), 0)
                    st.markdown(explain_factor(
                        "Seniority",
                        safe_int(j1_bd.get('seniority'), 0), safe_int(j2_bd.get('seniority'), 0),
                        f"{j1['name']} has {s1:.1f} years seniority; {j2['name']} has {s2:.1f} years."
                    ))
        except Exception as e:
            st.error(f"Compare tab error: {e}")
            with st.expander("Debug info"):
                st.code(traceback.format_exc())
    
    # =========================================================================
    # TAB 4: WATCHLIST
    # =========================================================================
    with tab_watchlist:
        try:
            st.subheader("🚨 Collegium Watchlist")
            st.markdown("*Additional Judges whose terms are expiring within ~18 months. High priority for Permanent elevation.*")
            
            watchlist_df = enriched_df[enriched_df['Watchlist'] == True].copy()
            if not watchlist_df.empty:
                # Sort by Pmt_Score (handle 'N/A' values)
                watchlist_df['Pmt_Score_Num'] = watchlist_df['Pmt_Score'].apply(
                    lambda x: safe_int(x, 0) if x != 'N/A' else 0
                )
                watchlist_df = watchlist_df.sort_values('Pmt_Score_Num', ascending=False)
            
            if watchlist_df.empty:
                st.success("✅ No judges currently on the urgent watchlist!")
            else:
                st.markdown(f"**{len(watchlist_df)} judges need urgent regularization.**")
                
                for _, row in watchlist_df.iterrows():
                    pmt_score = row.get('Pmt_Score', 0)
                    pmt_score_num = safe_int(pmt_score, 0) if pmt_score != 'N/A' else 0
                    color = score_to_color(pmt_score_num)
                    ret_display = format_date_for_display(row.get('Date of retirement'))
                    addl_display = format_date_for_display(row.get('Date of Appointment as Addl. Judge'))
                    
                    st.markdown(f"""
                    <div class='judge-card' style='margin-bottom:0.8rem;border-left:5px solid {color};'>
                        <div style='display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;'>
                            <div>
                                <h3 style='margin:0;'>{row['Name']}</h3>
                                <p style='margin:0.2rem 0;color:#666;'>{row['High Court']} • Appointed Addl: {addl_display}</p>
                                <p style='margin:0;color:#dc3545;font-size:0.9rem;'>⏰ Retirement/Term End: {ret_display}</p>
                            </div>
                            <div style='text-align:right;'>
                                <div style='font-size:2rem;font-weight:bold;color:{color};'>{pmt_score_num}</div>
                                <div style='font-size:0.85rem;color:#666;'>Urgency Score</div>
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
        except Exception as e:
            st.error(f"Watchlist tab error: {e}")
            with st.expander("Debug info"):
                st.code(traceback.format_exc())
    
    # =========================================================================
    # TAB 5: FULL DATA
    # =========================================================================
    with tab_data:
        try:
            st.subheader("📋 Complete Judge Database")
            
            col_f1, col_f2, col_f3 = st.columns(3)
            with col_f1:
                courts = sorted(enriched_df['High Court'].unique().tolist())
                selected_courts = st.multiselect("High Court(s)", courts, default=courts[:3] if len(courts) >= 3 else courts)
            with col_f2:
                statuses = ['Chief Justice', 'Permanent', 'Additional']
                selected_status = st.multiselect("Status", statuses, default=statuses)
            with col_f3:
                sort_by = st.selectbox("Sort by", ['SC_Score', 'Name', 'High Court'], index=0)
            
            filtered = enriched_df[
                (enriched_df['High Court'].isin(selected_courts)) &
                (enriched_df['Status'].isin(selected_status))
            ].copy()
            
            if sort_by in ['Name', 'High Court']:
                filtered = filtered.sort_values(sort_by, ascending=True)
            else:
                filtered = filtered.sort_values(sort_by, ascending=False)
            
            if filtered.empty:
                st.info("No judges match the selected filters.")
            else:
                display_df = filtered[['Name', 'High Court', 'Status', 'Date of retirement', 'SC_Score', 'Pmt_Score']].copy()
                display_df['SC_Score'] = display_df['SC_Score'].apply(lambda x: f"{safe_int(x, 0)}%")
                display_df['Pmt_Score'] = display_df['Pmt_Score'].apply(
                    lambda x: f"{safe_int(x, 0)}%" if x != 'N/A' else 'N/A'
                )
                display_df['Date of retirement'] = display_df['Date of retirement'].apply(format_date_for_display)
                
                def highlight_sc(val):
                    try:
                        if isinstance(val, str) and '%' in val and val != 'N/A':
                            num = int(val.replace('%', ''))
                            if num >= 80: return 'background-color: #d4edda; color: #155724; font-weight: bold;'
                            if num >= 60: return 'background-color: #fff3cd; color: #856404;'
                    except Exception:
                        pass
                    return ''
                
                st.dataframe(
                    display_df.style.apply(highlight_sc, subset=['SC_Score']),
                    use_container_width=True, hide_index=True, height=600
                )
                
                csv = filtered.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="📥 Download Filtered Data as CSV",
                    data=csv,
                    file_name='hc_judges_tracker_export.csv',
                    mime='text/csv'
                )
        except Exception as e:
            st.error(f"Full Data tab error: {e}")
            with st.expander("Debug info"):
                st.code(traceback.format_exc())

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        st.error(f"Fatal error: {e}")
        with st.expander("Full traceback"):
            st.code(traceback.format_exc())