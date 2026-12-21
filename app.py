import streamlit as st
import pandas as pd
from datetime import datetime
import plotly.express as px
import plotly.graph_objects as go
import os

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
        font-size: 3rem; 
        font-weight: 800; 
        background: linear-gradient(90deg, #1f3a93 0%, #6a1b9a 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.2rem;
    }
    .sub-header {color: #555; font-size: 1.1rem; margin-bottom: 1.5rem;}
    .metric-card {
        background: linear-gradient(135deg, #f5f7fa 0%, #e4e8f0 100%);
        padding: 1.2rem; 
        border-radius: 0.8rem; 
        border-left: 5px solid #1f3a93;
        box-shadow: 0 2px 8px rgba(0,0,0,0.05);
    }
    .judge-card {
        background: white;
        padding: 1.5rem;
        border-radius: 1rem;
        box-shadow: 0 4px 12px rgba(0,0,0,0.08);
        border: 1px solid #e0e0e0;
    }
    .score-badge {
        display: inline-block;
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        font-weight: bold;
        font-size: 0.9rem;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }
    .stTabs [data-baseweb="tab"] {
        padding: 10px 20px;
        border-radius: 8px 8px 0 0;
    }
    </style>
""", unsafe_allow_html=True)

CURRENT_DATE = datetime.now()
DATA_FILE = "judges_data.csv"

# -----------------------------------------------------------------------------
# 2. DATA LOADING & DETAILED SCORING ENGINE
# -----------------------------------------------------------------------------
@st.cache_data
def load_data():
    if not os.path.exists(DATA_FILE):
        st.error(f"❌ Data file '{DATA_FILE}' not found! Please run `update_data.py` first.")
        st.stop()
    return pd.read_csv(DATA_FILE)

def parse_date(date_str):
    if pd.isna(date_str) or not isinstance(date_str, str) or date_str == "":
        return None
    try:
        return datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except ValueError:
        return None

def calculate_detailed_scores(row):
    """Returns both final scores AND a breakdown of each component"""
    breakdown = {
        'sc': {'base': 10, 'permanent': 0, 'cj': 0, 'years_left': 0, 'seniority': 0, 'total': 0},
        'pmt': {'base': 20, 'years_as_addl': 0, 'urgency': 0, 'total': 0}
    }
    
    remarks = str(row.get('Remarks', '')).upper()
    is_cj = 'CJ' in remarks
    
    ret_date = parse_date(row.get('Date of retirement'))
    addl_date = parse_date(row.get('Date of Appointment as Addl. Judge'))
    pmt_date = parse_date(row.get('Date of Appointment As Pmt. Judge'))
    is_permanent = pmt_date is not None
    
    # --- SC ELEVATION BREAKDOWN ---
    if is_permanent:
        breakdown['sc']['permanent'] = 30
    if is_cj:
        breakdown['sc']['cj'] = 25
        
    if ret_date:
        years_left = (ret_date - CURRENT_DATE).days / 365.25
        if years_left > 5:
            breakdown['sc']['years_left'] = 35
        elif 3 <= years_left <= 5:
            breakdown['sc']['years_left'] = 20
        elif 1 <= years_left < 3:
            breakdown['sc']['years_left'] = 5
        else:
            breakdown['sc']['years_left'] = -10
            
    if addl_date:
        seniority = (CURRENT_DATE - addl_date).days / 365.25
        breakdown['sc']['seniority'] = min(int(seniority) * 2, 20)
        
    sc_total = sum(breakdown['sc'].values())
    breakdown['sc']['total'] = min(max(sc_total, 0), 100)
    
    # --- ADDL -> PMT BREAKDOWN ---
    if is_permanent:
        breakdown['pmt'] = {'total': 'N/A'}
    else:
        if addl_date:
            years_as_addl = (CURRENT_DATE - addl_date).days / 365.25
            breakdown['pmt']['years_as_addl'] = min(int(years_as_addl) * 15, 45)
        if ret_date:
            years_left = (ret_date - CURRENT_DATE).days / 365.25
            if years_left < 1.5:
                breakdown['pmt']['urgency'] = 30
        pmt_total = sum(v for v in breakdown['pmt'].values() if isinstance(v, (int, float)))
        breakdown['pmt']['total'] = min(max(pmt_total, 0), 100)
    
    # Watchlist flag
    watchlist = (not is_permanent) and (ret_date is not None) and ((ret_date - CURRENT_DATE).days < 550)
    
    # Derive status
    if is_cj:
        status = 'Chief Justice'
    elif is_permanent:
        status = 'Permanent'
    else:
        status = 'Additional'
        
    return {
        'SC_Score': breakdown['sc']['total'],
        'Pmt_Score': breakdown['pmt']['total'],
        'Breakdown': breakdown,
        'Status': status,
        'Watchlist': watchlist,
        'Years_Left': (ret_date - CURRENT_DATE).days / 365.25 if ret_date else None,
        'Seniority_Years': (CURRENT_DATE - addl_date).days / 365.25 if addl_date else 0,
        'Is_CJ': is_cj,
        'Is_Permanent': is_permanent
    }

def get_judge_details(df, judge_name):
    """Get full details for a single judge"""
    row = df[df['Name'] == judge_name].iloc[0]
    scores = calculate_detailed_scores(row)
    return {
        'name': judge_name,
        'hc': row['High Court'],
        'remarks': row.get('Remarks', ''),
        'retirement': row.get('Date of retirement', ''),
        'addl_date': row.get('Date of Appointment as Addl. Judge', ''),
        'pmt_date': row.get('Date of Appointment As Pmt. Judge', ''),
        'source': row.get('Source', ''),
        **scores
    }

# -----------------------------------------------------------------------------
# 3. VISUALIZATION HELPERS
# -----------------------------------------------------------------------------
def create_radar_chart(judge_data, title="Judge Profile"):
    """Create a radar chart showing the 5 SC elevation factors"""
    bd = judge_data['Breakdown']['sc']
    categories = ['Base', 'Permanent', 'CJ Status', 'Years Left', 'Seniority']
    values = [
        min(bd['base'], 40),        # Normalize base to max 40
        bd['permanent'],              # Max 30
        bd['cj'],                     # Max 25
        max(bd['years_left'], 0),     # Max 35
        bd['seniority']               # Max 20
    ]
    
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=values + [values[0]],
        theta=categories + [categories[0]],
        fill='toself',
        name=judge_data['name'],
        line_color='#1f3a93',
        fillcolor='rgba(31, 58, 147, 0.3)'
    ))
    fig.update_layout(
        polar=dict(
            radialaxis=dict(visible=True, range=[0, 40]),
            angularaxis=dict(tickfont=dict(size=12))
        ),
        showlegend=False,
        height=350,
        margin=dict(l=50, r=50, t=50, b=50),
        title=dict(text=title, x=0.5)
    )
    return fig

def create_comparison_radar(judge1, judge2):
    """Create radar chart comparing two judges"""
    def get_values(jd):
        bd = jd['Breakdown']['sc']
        return [
            min(bd['base'], 40),
            bd['permanent'],
            bd['cj'],
            max(bd['years_left'], 0),
            bd['seniority']
        ]
    
    categories = ['Base', 'Permanent', 'CJ Status', 'Years Left', 'Seniority']
    v1 = get_values(judge1)
    v2 = get_values(judge2)
    
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=v1 + [v1[0]], theta=categories + [categories[0]],
        fill='toself', name=judge1['name'],
        line_color='#1f3a93', fillcolor='rgba(31, 58, 147, 0.3)'
    ))
    fig.add_trace(go.Scatterpolar(
        r=v2 + [v2[0]], theta=categories + [categories[0]],
        fill='toself', name=judge2['name'],
        line_color='#d62728', fillcolor='rgba(214, 39, 40, 0.3)'
    ))
    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 40])),
        height=450,
        legend=dict(orientation="h", yanchor="bottom", y=-0.2, xanchor="center", x=0.5)
    )
    return fig

def score_to_color(score):
    """Convert score to color"""
    if isinstance(score, str): return '#888'
    if score >= 80: return '#28a745'
    if score >= 60: return '#ffc107'
    if score >= 40: return '#fd7e14'
    return '#dc3545'

def score_to_label(score):
    if isinstance(score, str): return score
    if score >= 80: return 'Very High'
    if score >= 60: return 'High'
    if score >= 40: return 'Moderate'
    if score >= 20: return 'Low'
    return 'Very Low'

# -----------------------------------------------------------------------------
# 4. MAIN APP
# -----------------------------------------------------------------------------
def main():
    st.markdown('<p class="main-header">⚖️ Indian High Court Judges Elevation Tracker</p>', unsafe_allow_html=True)
    st.markdown('<p class="sub-header">Track elevation probabilities, compare judges, and monitor the Collegium watchlist.</p>', unsafe_allow_html=True)
    
    # Load and enrich data
    df = load_data()
    
    # Pre-compute scores for all judges
    enriched_data = []
    for _, row in df.iterrows():
        scores = calculate_detailed_scores(row)
        enriched_data.append({
            'Name': row['Name'],
            'High Court': row['High Court'],
            'Source': row.get('Source', ''),
            'Remarks': row.get('Remarks', ''),
            'Date of retirement': row.get('Date of retirement', ''),
            'Date of Appointment as Addl. Judge': row.get('Date of Appointment as Addl. Judge', ''),
            'Date of Appointment As Pmt. Judge': row.get('Date of Appointment As Pmt. Judge', ''),
            'SC_Score': scores['SC_Score'],
            'Pmt_Score': scores['Pmt_Score'],
            'Status': scores['Status'],
            'Watchlist': scores['Watchlist'],
            'Years_Left': scores['Years_Left'],
            'Seniority_Years': scores['Seniority_Years'],
            'Is_CJ': scores['Is_CJ'],
            'Is_Permanent': scores['Is_Permanent']
        })
    enriched_df = pd.DataFrame(enriched_data)
    
    # Format dates for display
    for date_col in ['Date of retirement', 'Date of Appointment as Addl. Judge', 'Date of Appointment As Pmt. Judge']:
        enriched_df[date_col] = pd.to_datetime(enriched_df[date_col], errors='coerce').dt.strftime('%d %b %Y')
    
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
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.markdown(f"""<div class='metric-card'>
                <div style='font-size:0.9rem;color:#666;'>Total Judges</div>
                <div style='font-size:2rem;font-weight:bold;color:#1f3a93;'>{len(enriched_df)}</div>
            </div>""", unsafe_allow_html=True)
        with col2:
            avg_sc = enriched_df['SC_Score'].mean()
            st.markdown(f"""<div class='metric-card'>
                <div style='font-size:0.9rem;color:#666;'>Avg. SC Elevation Score</div>
                <div style='font-size:2rem;font-weight:bold;color:#1f3a93;'>{avg_sc:.1f}<span style='font-size:1rem;'>/100</span></div>
            </div>""", unsafe_allow_html=True)
        with col3:
            cjs = len(enriched_df[enriched_df['Status'] == 'Chief Justice'])
            st.markdown(f"""<div class='metric-card'>
                <div style='font-size:0.9rem;color:#666;'>Chief Justices</div>
                <div style='font-size:2rem;font-weight:bold;color:#6a1b9a;'>{cjs}</div>
            </div>""", unsafe_allow_html=True)
        with col4:
            watchlist_count = len(enriched_df[enriched_df['Watchlist'] == True])
            st.markdown(f"""<div class='metric-card'>
                <div style='font-size:0.9rem;color:#666;'>🚨 Watchlist</div>
                <div style='font-size:2rem;font-weight:bold;color:#dc3545;'>{watchlist_count}</div>
            </div>""", unsafe_allow_html=True)
        
        st.markdown("---")
        
        col_chart1, col_chart2 = st.columns(2)
        with col_chart1:
            st.subheader("🏆 Top 10 SC Elevation Candidates")
            top_10 = enriched_df.nlargest(10, 'SC_Score')
            fig1 = px.bar(
                top_10, x='SC_Score', y='Name', color='High Court',
                orientation='h', text='SC_Score',
                color_discrete_sequence=px.colors.sequential.Blues_r
            )
            fig1.update_layout(yaxis={'categoryorder':'total ascending'}, height=400, showlegend=False)
            fig1.update_traces(textposition='outside')
            st.plotly_chart(fig1, use_container_width=True)
            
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
        hc_stats = enriched_df.groupby('High Court').agg(
            Total=('Name', 'count'),
            Avg_SC=('SC_Score', 'mean'),
            CJs=('Status', lambda x: (x == 'Chief Justice').sum())
        ).reset_index().sort_values('Total', ascending=True)
        
        fig3 = px.bar(
            hc_stats, x='Total', y='High Court',
            orientation='h', color='Avg_SC',
            color_continuous_scale='Viridis',
            text='Total'
        )
        fig3.update_layout(height=600, xaxis_title='Number of Judges')
        st.plotly_chart(fig3, use_container_width=True)
    
    # =========================================================================
    # TAB 2: JUDGE SEARCH (Single Judge Deep Dive)
    # =========================================================================
    with tab_search:
        st.subheader("🔍 Deep Dive: Single Judge Analysis")
        st.markdown("Search for any judge to see their complete elevation probability breakdown.")
        
        judge_names = sorted(enriched_df['Name'].unique().tolist())
        selected_judge = st.selectbox(
            "Select or search for a judge:",
            options=judge_names,
            placeholder="Type a name to search...",
            label_visibility="collapsed"
        )
        
        if selected_judge:
            judge_data = get_judge_details(enriched_df, selected_judge)
            
            # Header card
            st.markdown(f"""
            <div class='judge-card'>
                <div style='display:flex;justify-content:space-between;align-items:center;'>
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
                        <div style='font-size:3rem;font-weight:bold;color:{score_to_color(judge_data["SC_Score"])};'>
                            {judge_data['SC_Score']}
                        </div>
                        <div style='font-size:0.9rem;color:#666;'>SC Elevation Score</div>
                        <div style='font-size:1rem;font-weight:bold;color:{score_to_color(judge_data["SC_Score"])};'>
                            {score_to_label(judge_data['SC_Score'])}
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
                
                # Key dates
                st.markdown("#### 📅 Key Dates")
                st.markdown(f"""
                - **Appointed Additional Judge**: {judge_data['addl_date'] or 'N/A'}
                - **Appointed Permanent Judge**: {judge_data['pmt_date'] or 'N/A'}
                - **Retirement Date**: {judge_data['retirement'] or 'N/A'}
                - **Years Until Retirement**: {judge_data['Years_Left']:.1f} years
                - **Total Seniority**: {judge_data['Seniority_Years']:.1f} years
                """)
                
            with col_breakdown:
                st.markdown("#### 🧮 Detailed Score Breakdown")
                st.markdown("*Each factor contributing to the SC elevation score:*")
                
                bd = judge_data['Breakdown']['sc']
                
                # Render each factor as a progress bar with explanation
                factors = [
                    ('Base Score', bd['base'], 40, "Every judge starts with a base probability."),
                    ('Permanent Judge', bd['permanent'], 30, "Permanent judges have significantly higher elevation chances than Additional judges."),
                    ('Chief Justice', bd['cj'], 25, "CJs are prioritized for SC elevation due to their administrative experience."),
                    ('Years Until Retirement', max(bd['years_left'], 0), 35, "Judges with 5+ years left get maximum points. <3 years is conventionally disqualifying."),
                    ('Seniority', bd['seniority'], 20, "Longer-serving judges accumulate seniority points (2 points per year, max 20).")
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
                            <div style='background:{color};width:{pct}%;height:100%;transition:width 0.5s;'></div>
                        </div>
                        <div style='font-size:0.85rem;color:#666;margin-top:0.3rem;font-style:italic;'>
                            💡 {reason}
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                
                # Addl -> Pmt score if applicable
                if judge_data['Pmt_Score'] != 'N/A':
                    st.markdown("---")
                    st.markdown(f"#### 📋 Additional → Permanent Score: **{judge_data['Pmt_Score']}/100**")
                    pmt_bd = judge_data['Breakdown']['pmt']
                    st.markdown(f"""
                    - Base: +{pmt_bd['base']}
                    - Years as Additional Judge: +{pmt_bd['years_as_addl']}
                    - Urgency (retiring soon): +{pmt_bd['urgency']}
                    """)
    
    # =========================================================================
    # TAB 3: COMPARE JUDGES
    # =========================================================================
    with tab_compare:
        st.subheader("⚔️ Head-to-Head Judge Comparison")
        st.markdown("Select two judges to compare their elevation chances side-by-side with detailed reasoning.")
        
        col_j1, col_j2 = st.columns(2)
        with col_j1:
            judge1_name = st.selectbox("Judge 1", judge_names, index=0, key="j1")
        with col_j2:
            judge2_name = st.selectbox("Judge 2", judge_names, index=min(1, len(judge_names)-1), key="j2")
        
        if judge1_name == judge2_name:
            st.warning("⚠️ Please select two different judges to compare.")
        else:
            j1 = get_judge_details(enriched_df, judge1_name)
            j2 = get_judge_details(enriched_df, judge2_name)
            
            # Winner banner
            if j1['SC_Score'] > j2['SC_Score']:
                winner, loser, w_score, l_score = j1, j2, j1['SC_Score'], j2['SC_Score']
                win_color = '#1f3a93'
            else:
                winner, loser, w_score, l_score = j2, j1, j2['SC_Score'], j1['SC_Score']
                win_color = '#d62728'
            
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
            
            # Side-by-side cards
            col_c1, col_c2 = st.columns(2)
            for col, judge in [(col_c1, j1), (col_c2, j2)]:
                with col:
                    color = score_to_color(judge['SC_Score'])
                    st.markdown(f"""
                    <div class='judge-card' style='border-top:4px solid {color};'>
                        <h3 style='margin:0;color:#1f3a93;'>{judge['name']}</h3>
                        <p style='margin:0.3rem 0;color:#666;'>{judge['hc']} • {judge['Status']}</p>
                        <div style='font-size:2.5rem;font-weight:bold;color:{color};margin:0.5rem 0;'>
                            {judge['SC_Score']}<span style='font-size:1rem;color:#888;'>/100</span>
                        </div>
                        <div style='font-size:0.9rem;color:{color};font-weight:bold;'>
                            {score_to_label(judge['SC_Score'])} Probability
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
            
            st.markdown("")
            
            # Radar comparison
            st.markdown("#### 📊 Profile Comparison")
            fig_compare = create_comparison_radar(j1, j2)
            st.plotly_chart(fig_compare, use_container_width=True)
            
            # Factor-by-factor breakdown
            st.markdown("#### 🧮 Factor-by-Factor Breakdown")
            
            factors_comparison = [
                ('Base Score', j1['Breakdown']['sc']['base'], j2['Breakdown']['sc']['base'], 40),
                ('Permanent Status', j1['Breakdown']['sc']['permanent'], j2['Breakdown']['sc']['permanent'], 30),
                ('CJ Status', j1['Breakdown']['sc']['cj'], j2['Breakdown']['sc']['cj'], 25),
                ('Years Left', max(j1['Breakdown']['sc']['years_left'], 0), max(j2['Breakdown']['sc']['years_left'], 0), 35),
                ('Seniority', j1['Breakdown']['sc']['seniority'], j2['Breakdown']['sc']['seniority'], 20)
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
            
            # Detailed reasoning
            st.markdown("#### 💡 Why the Difference?")
            
            def explain_factor(name, v1, v2, max_val, reason):
                if v1 > v2:
                    winner_name, diff = j1['name'], v1 - v2
                elif v2 > v1:
                    winner_name, diff = j2['name'], v2 - v1
                else:
                    return f"**{name}**: Tied ({v1} each). {reason}"
                
                return f"**{name}**: {winner_name} leads by **+{diff}** ({v1} vs {v2}). {reason}"
            
            st.markdown(explain_factor(
                "Permanent Status", 
                j1['Breakdown']['sc']['permanent'], j2['Breakdown']['sc']['permanent'], 30,
                "Permanent judges are prioritized over Additional judges for SC elevation."
            ))
            st.markdown(explain_factor(
                "CJ Status",
                j1['Breakdown']['sc']['cj'], j2['Breakdown']['sc']['cj'], 25,
                "Chief Justices have administrative experience that makes them SC-ready."
            ))
            st.markdown(explain_factor(
                "Years Until Retirement",
                max(j1['Breakdown']['sc']['years_left'], 0), max(j2['Breakdown']['sc']['years_left'], 0), 35,
                f"{j1['name']} has {j1['Years_Left']:.1f} years left; {j2['name']} has {j2['Years_Left']:.1f} years. Convention favors judges with 5+ years."
            ))
            st.markdown(explain_factor(
                "Seniority",
                j1['Breakdown']['sc']['seniority'], j2['Breakdown']['sc']['seniority'], 20,
                f"{j1['name']} has {j1['Seniority_Years']:.1f} years seniority; {j2['name']} has {j2['Seniority_Years']:.1f} years."
            ))
    
    # =========================================================================
    # TAB 4: WATCHLIST
    # =========================================================================
    with tab_watchlist:
        st.subheader("🚨 Collegium Watchlist")
        st.markdown("*Additional Judges whose terms are expiring within ~18 months. High priority for Permanent elevation.*")
        
        watchlist_df = enriched_df[enriched_df['Watchlist'] == True].sort_values('Pmt_Score', ascending=False)
        
        if watchlist_df.empty:
            st.success("✅ No judges currently on the urgent watchlist!")
        else:
            st.markdown(f"**{len(watchlist_df)} judges need urgent regularization.**")
            
            for _, row in watchlist_df.iterrows():
                color = score_to_color(row['Pmt_Score'])
                st.markdown(f"""
                <div class='judge-card' style='margin-bottom:0.8rem;border-left:5px solid {color};'>
                    <div style='display:flex;justify-content:space-between;align-items:center;'>
                        <div>
                            <h3 style='margin:0;'>{row['Name']}</h3>
                            <p style='margin:0.2rem 0;color:#666;'>{row['High Court']} • Appointed Addl: {row['Date of Appointment as Addl. Judge']}</p>
                            <p style='margin:0;color:#dc3545;font-size:0.9rem;'>⏰ Retirement/Term End: {row['Date of retirement']}</p>
                        </div>
                        <div style='text-align:right;'>
                            <div style='font-size:2rem;font-weight:bold;color:{color};'>{row['Pmt_Score']}</div>
                            <div style='font-size:0.85rem;color:#666;'>Urgency Score</div>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
    
    # =========================================================================
    # TAB 5: FULL DATA
    # =========================================================================
    with tab_data:
        st.subheader("📋 Complete Judge Database")
        
        # Filters
        col_f1, col_f2, col_f3 = st.columns(3)
        with col_f1:
            courts = sorted(enriched_df['High Court'].unique().tolist())
            selected_courts = st.multiselect("High Court(s)", courts, default=courts[:3])
        with col_f2:
            statuses = ['Chief Justice', 'Permanent', 'Additional']
            selected_status = st.multiselect("Status", statuses, default=statuses)
        with col_f3:
            sort_by = st.selectbox("Sort by", ['SC_Score', 'Pmt_Score', 'Name', 'High Court'], index=0)
        
        filtered = enriched_df[
            (enriched_df['High Court'].isin(selected_courts)) &
            (enriched_df['Status'].isin(selected_status))
        ].sort_values(sort_by, ascending=(sort_by == 'Name' or sort_by == 'High Court'))
        
        # Display
        display_df = filtered[['Name', 'High Court', 'Status', 'Date of retirement', 'SC_Score', 'Pmt_Score']].copy()
        display_df['SC_Score'] = display_df['SC_Score'].apply(lambda x: f"{x}%")
        display_df['Pmt_Score'] = display_df['Pmt_Score'].apply(lambda x: f"{x}%" if isinstance(x, (int, float)) else x)
        
        def highlight_sc(val):
            if isinstance(val, str) and '%' in val:
                num = int(val.replace('%', ''))
                if num >= 80: return 'background-color: #d4edda; color: #155724; font-weight: bold;'
                if num >= 60: return 'background-color: #fff3cd; color: #856404;'
            return ''
        
        st.dataframe(
            display_df.style.applymap(highlight_sc, subset=['SC_Score']),
            use_container_width=True, hide_index=True, height=600
        )
        
        # Export
        csv = filtered.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="📥 Download Filtered Data as CSV",
            data=csv,
            file_name='hc_judges_tracker_export.csv',
            mime='text/csv'
        )

if __name__ == "__main__":
    main()