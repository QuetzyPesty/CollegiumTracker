import streamlit as st
import pandas as pd
from datetime import datetime
import plotly.express as px
import plotly.graph_objects as go
import os

st.set_page_config(page_title="Indian HC Judges Elevation Tracker", page_icon="⚖️", layout="wide")

st.markdown("""
<style>
.main-header {font-size: 2.8rem; font-weight: 800; background: linear-gradient(90deg, #1f3a93 0%, #6a1b9a 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent;}
.metric-card {background: linear-gradient(135deg, #f5f7fa 0%, #e4e8f0 100%); padding: 1.2rem; border-radius: 0.8rem; border-left: 5px solid #1f3a93; box-shadow: 0 2px 8px rgba(0,0,0,0.05);}
.judge-card {background: white; padding: 1.5rem; border-radius: 1rem; box-shadow: 0 4px 12px rgba(0,0,0,0.08); border: 1px solid #e0e0e0;}
</style>
""", unsafe_allow_html=True)

CURRENT_DATE = datetime.now()
DATA_FILE = "judges_data_enriched.csv"

def safe_parse_date(date_str):
    try:
        if pd.isna(date_str) or not isinstance(date_str, str) or date_str.strip() in ('', '--', 'nan'): return None
        return datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except: return None

@st.cache_data
def load_data():
    if not os.path.exists(DATA_FILE):
        st.error(f"❌ '{DATA_FILE}' not found. Please run `clean_and_enrich.py` first.")
        st.stop()
    df = pd.read_csv(DATA_FILE)
    df['Date of retirement'] = pd.to_datetime(df['Date of retirement'], errors='coerce').dt.strftime('%d %b %Y')
    return df

def calculate_advanced_scores(row):
    ret_date = safe_parse_date(row.get('Date of retirement'))
    addl_date = safe_parse_date(row.get('Date of Appointment as Addl. Judge'))
    pmt_date = safe_parse_date(row.get('Date of Appointment As Pmt. Judge'))
    
    remarks = str(row.get('Remarks', '')).upper()
    is_cj = 'CJ' in remarks
    is_permanent = pmt_date is not None
    years_left = (ret_date - CURRENT_DATE).days / 365.25 if ret_date else None
    seniority = (CURRENT_DATE - addl_date).days / 365.25 if addl_date else 0.0
    
    # --- SC ELEVATION SCORE ---
    sc_bd = {'base': 10, 'permanent': 30 if is_permanent else 0, 'cj': 25 if is_cj else 0}
    
    if years_left is not None:
        if years_left > 5: sc_bd['years_left'] = 35
        elif 3 <= years_left <= 5: sc_bd['years_left'] = 20
        elif 1 <= years_left < 3: sc_bd['years_left'] = 5
        else: sc_bd['years_left'] = -10
        
    sc_bd['seniority'] = min(int(seniority) * 2, 20) if seniority > 0 else 0
    
    # NEW: Collegium Dynamics
    sc_judges_from_hc = int(row.get('SC_Judges_From_Same_HC', 0))
    if sc_judges_from_hc >= 3: sc_bd['hc_quota_penalty'] = -20
    elif sc_judges_from_hc <= 1: sc_bd['hc_quota_bonus'] = 15
    else: sc_bd['hc_quota_bonus'] = 0
    
    rank = int(row.get('Rank_in_HC', 99))
    if rank <= 3: sc_bd['rank_bonus'] = 15
    elif rank <= 10: sc_bd['rank_bonus'] = 5
    else: sc_bd['rank_bonus'] = 0
    
    # NEW: Diversity
    sc_bd['diversity'] = 10 if str(row.get('Gender', '')).upper() == 'F' else 0
    
    # NEW: Veto
    veto = str(row.get('Veto_Flag', 'None')).strip().lower()
    if veto == 'major': sc_bd['veto'] = -100 # Hard floor to 0 later
    elif veto == 'minor': sc_bd['veto'] = -30
    else: sc_bd['veto'] = 0
    
    sc_total = sum(sc_bd.values())
    sc_total = max(0, min(100, sc_total))
    
    # --- ADDL -> PMT SCORE ---
    if is_permanent:
        pmt_total = 'N/A'
    else:
        pmt_bd = {'base': 20, 'years_as_addl': min(int(seniority) * 15, 45) if seniority > 0 else 0}
        vacancy_rate = float(row.get('HC_Vacancy_Rate', 0.25))
        if vacancy_rate > 0.30: pmt_bd['vacancy_urgency'] = 20 # High vacancy = push to regularize locally
        else: pmt_bd['vacancy_urgency'] = 0
        if years_left is not None and years_left < 1.5: pmt_bd['retirement_urgency'] = 30
        else: pmt_bd['retirement_urgency'] = 0
        pmt_total = max(0, min(100, sum(pmt_bd.values())))
        
    return {
        'SC_Score': int(sc_total), 'Pmt_Score': pmt_total, 'Breakdown': sc_bd,
        'Years_Left': years_left, 'Seniority_Years': seniority, 'Is_CJ': is_cj,
        'CJI_Prob': int(row.get('CJI_Probability', 0))
    }

def main():
    st.markdown('<p class="main-header">⚖️ Indian High Court Judges Elevation Tracker</p>', unsafe_allow_html=True)
    st.info("📌 **Collegium Context**: Projected Supreme Court vacancies (2024-2026): ~6-8. Regional balance and diversity are heavily weighted in current elevation cycles.")
    
    df = load_data()
    
    # Enrich with scores
    enriched = []
    for _, row in df.iterrows():
        scores = calculate_advanced_scores(row)
        enriched.append({**row.to_dict(), **scores})
    enriched_df = pd.DataFrame(enriched)
    
    tab1, tab2, tab3, tab4 = st.tabs(["📊 Overview & CJI Pipeline", "🔍 Judge Deep Dive", "⚔️ Compare Judges", "📋 Full Database"])
    
    with tab1:
        col1, col2, col3 = st.columns(3)
        col1.metric("Total Active HC Judges", len(enriched_df))
        col2.metric("Avg. SC Elevation Score", f"{enriched_df['SC_Score'].mean():.1f}/100")
        col3.metric("High CJI Pipeline Candidates", len(enriched_df[enriched_df['CJI_Prob'] >= 40]))
        
        st.subheader("👑 Top CJI Pipeline Candidates")
        cji_top = enriched_df.nlargest(8, 'CJI_Prob')
        fig = px.bar(cji_top, x='CJI_Prob', y='Name', color='High Court', orientation='h', text='CJI_Prob')
        fig.update_layout(yaxis={'categoryorder':'total ascending'}, height=400)
        st.plotly_chart(fig, use_container_width=True)

    with tab2:
        st.subheader("🔍 Single Judge Deep Dive")
        judge_names = sorted(enriched_df['Name'].dropna().unique().tolist())
        selected = st.selectbox("Search Judge", judge_names, placeholder="Type a name...")
        
        if selected:
            j = enriched_df[enriched_df['Name'] == selected].iloc[0]
            sc_color = '#28a745' if j['SC_Score'] >= 70 else '#ffc107' if j['SC_Score'] >= 50 else '#dc3545'
            
            st.markdown(f"""
            <div class='judge-card'>
                <div style='display:flex;justify-content:space-between;flex-wrap:wrap;'>
                    <div>
                        <h2 style='margin:0;color:#1f3a93;'>{j['Name']}</h2>
                        <p style='margin:0.3rem 0;color:#666;'>{j['High Court']} • Rank #{j['Rank_in_HC']} in HC • {j['Gender']}</p>
                        <p style='margin:0;color:#888;'>{j['Remarks']}</p>
                    </div>
                    <div style='text-align:right;'>
                        <div style='font-size:3rem;font-weight:bold;color:{sc_color};'>{j['SC_Score']}</div>
                        <div style='font-size:0.9rem;color:#666;'>SC Elevation Score</div>
                        <div style='font-size:1.2rem;font-weight:bold;color:#6a1b9a;'>CJI Pipeline: {j['CJI_Prob']}/100</div>
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)
            
            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown("#### 🧮 SC Elevation Breakdown")
                bd = j['Breakdown']
                factors = [
                    ("Base Probability", bd.get('base', 0), 40, "Starting baseline."),
                    ("Permanent Status", bd.get('permanent', 0), 30, "Permanent judges prioritized."),
                    ("Chief Justice", bd.get('cj', 0), 25, "Administrative experience valued."),
                    ("Years to Retirement", max(bd.get('years_left', 0), 0), 35, "Sweet spot: 3-5 years."),
                    ("Seniority", bd.get('seniority', 0), 20, "2 pts per year, max 20."),
                    ("HC Quota Dynamics", bd.get('hc_quota_bonus', 0) + bd.get('hc_quota_penalty', 0), 20, f"SC judges from this HC: {j['SC_Judges_From_Same_HC']}"),
                    ("Rank in HC", bd.get('rank_bonus', 0), 15, f"Current seniority rank: #{j['Rank_in_HC']}"),
                    ("Diversity Bonus", bd.get('diversity', 0), 10, "Gender diversity push."),
                    ("Veto / Controversy", bd.get('veto', 0), 0, f"Flag: {j['Veto_Flag']}")
                ]
                for name, val, max_val, reason in factors:
                    if max_val == 0: max_val = 30 # For display scaling
                    pct = (val / max_val) * 100 if max_val > 0 else 0
                    color = '#28a745' if val >= max_val*0.7 else '#ffc107' if val >= max_val*0.4 else '#dc3545'
                    if val == 0 and name != "Veto / Controversy": color = '#ccc'
                    st.markdown(f"**{name}**: +{val} <span style='color:#888;font-size:0.85rem;'>({reason})</span><div style='background:#e0e0e0;border-radius:5px;height:8px;'><div style='background:{color};width:{pct}%;height:8px;'></div></div>", unsafe_allow_html=True)
            
            with col_b:
                st.markdown("#### 📋 Collegium Dynamics Context")
                st.markdown(f"""
                - **HC Vacancy Rate**: {j['HC_Vacancy_Rate']*100:.0f}% 
                  *(>30% vacancy heavily incentivizes local Permanent elevation over SC elevation)*
                - **SC Judges from this HC**: {j['SC_Judges_From_Same_HC']} 
                  *(≥3 triggers 'quota fatigue' penalty)*
                - **Gender**: {j['Gender']} 
                  *(Female candidates receive +10 diversity weighting in tie-breakers)*
                - **Veto Flag**: {j['Veto_Flag']} 
                  *(Major adverse remarks = automatic 0 score)*
                """)
                if j['Pmt_Score'] != 'N/A':
                    st.markdown(f"**Additional → Permanent Urgency Score**: **{j['Pmt_Score']}/100**")

    with tab3:
        st.subheader("⚔️ Head-to-Head Comparison")
        c1, c2 = st.columns(2)
        j1_name = c1.selectbox("Judge 1", judge_names, index=0, key="c1")
        j2_name = c2.selectbox("Judge 2", judge_names, index=min(1, len(judge_names)-1), key="c2")
        
        if j1_name != j2_name:
            j1 = enriched_df[enriched_df['Name'] == j1_name].iloc[0]
            j2 = enriched_df[enriched_df['Name'] == j2_name].iloc[0]
            
            st.markdown(f"### 🏆 Winner: **{j1_name if j1['SC_Score'] > j2['SC_Score'] else j2_name}** (Score: {max(j1['SC_Score'], j2['SC_Score'])} vs {min(j1['SC_Score'], j2['SC_Score'])})")
            
            comp_data = pd.DataFrame([
                {"Factor": "SC Elevation Score", j1_name: j1['SC_Score'], j2_name: j2['SC_Score']},
                {"Factor": "CJI Pipeline Score", j1_name: j1['CJI_Prob'], j2_name: j2['CJI_Prob']},
                {"Factor": "Rank in HC", j1_name: j1['Rank_in_HC'], j2_name: j2['Rank_in_HC']},
                {"Factor": "Years to Retirement", j1_name: f"{j1['Years_Left']:.1f}" if j1['Years_Left'] else "N/A", j2_name: f"{j2['Years_Left']:.1f}" if j2['Years_Left'] else "N/A"},
                {"Factor": "SC Judges from HC", j1_name: j1['SC_Judges_From_Same_HC'], j2_name: j2['SC_Judges_From_Same_HC']}
            ])
            st.dataframe(comp_data, use_container_width=True, hide_index=True)

    with tab4:
        st.subheader("📋 Full Database")
        display = enriched_df[['Name', 'High Court', 'Rank_in_HC', 'Gender', 'Date of retirement', 'SC_Score', 'CJI_Prob', 'Veto_Flag']].copy()
        display['SC_Score'] = display['SC_Score'].astype(str) + '%'
        display['CJI_Prob'] = display['CJI_Prob'].astype(str) + '%'
        st.dataframe(display, use_container_width=True, height=600, hide_index=True)

if __name__ == "__main__":
    main()