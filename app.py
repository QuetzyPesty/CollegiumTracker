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
    .main-header {font-size: 2.5rem; font-weight: bold; color: #1f3a93; margin-bottom: 0.5rem;}
    .sub-header {color: #555; margin-bottom: 1.5rem;}
    .urgent-row {background-color: #ffe6e6 !important;}
    </style>
""", unsafe_allow_html=True)

CURRENT_DATE = datetime.now()
DATA_FILE = "judges_data.csv"

# -----------------------------------------------------------------------------
# 2. DATA LOADING & SCORING ENGINE
# -----------------------------------------------------------------------------
@st.cache_data
def load_and_score_data():
    if not os.path.exists(DATA_FILE):
        st.error(f"❌ Data file '{DATA_FILE}' not found! Please run `update_data.py` first.")
        st.stop()
        
    df = pd.read_csv(DATA_FILE)
    
    # Helper to parse YYYY-MM-DD
    def parse_date(date_str):
        if pd.isna(date_str) or not isinstance(date_str, str) or date_str == "":
            return None
        try:
            return datetime.strptime(date_str.strip(), "%Y-%m-%d")
        except ValueError:
            return None

    def calculate_scores(row):
        sc_score = 10
        pmt_score = 20
        
        remarks = str(row.get('Remarks', '')).upper()
        is_cj = 'CJ' in remarks
        
        ret_date = parse_date(row.get('Date of retirement'))
        addl_date = parse_date(row.get('Date of Appointment as Addl. Judge'))
        pmt_date = parse_date(row.get('Date of Appointment As Pmt. Judge'))
        
        is_permanent = pmt_date is not None
        
        # --- SC ELEVATION SCORE ---
        if is_permanent:
            sc_score += 30
        if is_cj:
            sc_score += 25
            
        if ret_date:
            years_left = (ret_date - CURRENT_DATE).days / 365.25
            if years_left > 5:
                sc_score += 35
            elif 3 <= years_left <= 5:
                sc_score += 20
            elif 1 <= years_left < 3:
                sc_score += 5
            else:
                sc_score -= 10
                
        if addl_date:
            seniority = (CURRENT_DATE - addl_date).days / 365.25
            sc_score += min(int(seniority) * 2, 20)
            
        # --- ADDL -> PMT SCORE ---
        if is_permanent:
            pmt_score = "N/A"
        else:
            if addl_date:
                years_as_addl = (CURRENT_DATE - addl_date).days / 365.25
                pmt_score += min(int(years_as_addl) * 15, 45)
                
            if ret_date:
                years_left = (ret_date - CURRENT_DATE).days / 365.25
                if years_left < 1.5:
                    pmt_score += 30 # Urgency boost
                    
        row['SC_Elevation_Score'] = min(max(sc_score, 0), 100)
        row['Addl_to_Pmt_Score'] = pmt_score if isinstance(pmt_score, str) else min(max(pmt_score, 0), 100)
        
        # Watchlist: Additional judge retiring/term ending within ~18 months (550 days)
        row['Collegium_Watchlist'] = (not is_permanent) and (ret_date is not None) and ((ret_date - CURRENT_DATE).days < 550)
        
        return row

    # Apply scoring
    df = df.apply(calculate_scores, axis=1)
    
    # Derive Status
    def get_status(row):
        if 'CJ' in str(row['Remarks']).upper():
            return 'Chief Justice'
        elif pd.notna(row['Date of Appointment As Pmt. Judge']) and str(row['Date of Appointment As Pmt. Judge']).strip() != "":
            return 'Permanent'
        else:
            return 'Additional'
            
    df['Status'] = df.apply(get_status, axis=1)
    
    # Format dates for display
    df['Date of retirement'] = pd.to_datetime(df['Date of retirement'], errors='coerce').dt.strftime('%d %b %Y')
    df['Date of Appointment as Addl. Judge'] = pd.to_datetime(df['Date of Appointment as Addl. Judge'], errors='coerce').dt.strftime('%d %b %Y')
    
    return df

# -----------------------------------------------------------------------------
# 3. STREAMLIT UI
# -----------------------------------------------------------------------------
def main():
    st.markdown('<p class="main-header">⚖️ Indian High Court Judges Elevation Tracker</p>', unsafe_allow_html=True)
    st.markdown('<p class="sub-header">Dynamic analytics dashboard tracking the probability of High Court judges being elevated to Permanent positions or the Supreme Court.</p>', unsafe_allow_html=True)
    
    with st.spinner("Loading local dataset..."):
        df = load_and_score_data()
    
    # Sidebar Filters
    st.sidebar.header("🔍 Filters")
    courts = sorted(df['High Court'].unique().tolist())
    selected_courts = st.sidebar.multiselect("Select High Court(s)", courts, default=courts[:3])
    
    statuses = ['Chief Justice', 'Permanent', 'Additional']
    selected_status = st.sidebar.multiselect("Judge Status", statuses, default=statuses)
    
    # Filter dataframe
    filtered_df = df[
        (df['High Court'].isin(selected_courts)) & 
        (df['Status'].isin(selected_status))
    ].copy()
    
    filtered_df = filtered_df.sort_values(by='SC_Elevation_Score', ascending=False)
    
    # KPI Metrics
    st.markdown("### 📊 Key Metrics")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Judges Tracked", len(filtered_df))
    with col2:
        avg_sc = filtered_df['SC_Elevation_Score'].mean()
        st.metric("Avg. SC Elevation Score", f"{avg_sc:.1f}/100")
    with col3:
        cjs = len(filtered_df[filtered_df['Status'] == 'Chief Justice'])
        st.metric("Chief Justices", cjs)
    with col4:
        watchlist_count = len(filtered_df[filtered_df['Collegium_Watchlist'] == True])
        st.metric("🚨 Watchlist (Urgent)", watchlist_count)

    st.markdown("---")
    
    # Visualizations
    col_chart1, col_chart2 = st.columns(2)
    
    with col_chart1:
        st.subheader("📈 Top 10 SC Elevation Candidates")
        top_10 = filtered_df.nlargest(10, 'SC_Elevation_Score')
        fig1 = px.bar(
            top_10, x='SC_Elevation_Score', y='Name', color='High Court',
            orientation='h', text='SC_Elevation_Score',
            color_discrete_sequence=px.colors.sequential.Blues_r
        )
        fig1.update_layout(yaxis={'categoryorder':'total ascending'}, height=400, showlegend=False, margin=dict(l=0, r=20, t=20, b=20))
        fig1.update_traces(textposition='outside')
        st.plotly_chart(fig1, use_container_width=True)
        
    with col_chart2:
        st.subheader("⏳ Retirement Timeline vs Elevation Chance")
        scatter_df = filtered_df[filtered_df['Date of retirement'].notna()].copy()
        # Extract year for X-axis
        scatter_df['Retirement Year'] = pd.to_datetime(scatter_df['Date of retirement'], format='%d %b %Y', errors='coerce').dt.year
        
        fig2 = px.scatter(
            scatter_df, x='Retirement Year', y='SC_Elevation_Score', color='Status',
            hover_data=['Name', 'High Court'], size='SC_Elevation_Score',
            color_discrete_map={'Chief Justice': '#d62728', 'Permanent': '#1f77b4', 'Additional': '#ff7f0e'}
        )
        fig2.update_layout(height=400, margin=dict(l=0, r=20, t=20, b=20))
        st.plotly_chart(fig2, use_container_width=True)

    st.markdown("---")
    
    # Collegium Watchlist
    watchlist_df = filtered_df[filtered_df['Collegium_Watchlist'] == True]
    if not watchlist_df.empty:
        st.markdown("### 🚨 Collegium Watchlist: Urgent Regularization Needed")
        st.markdown("*Additional Judges whose terms/retirement are within ~18 months. High priority for Permanent elevation.*")
        
        wl_display = watchlist_df[['Name', 'High Court', 'Date of Appointment as Addl. Judge', 'Date of retirement', 'Addl_to_Pmt_Score']].copy()
        wl_display.rename(columns={
            'Date of Appointment as Addl. Judge': 'Appointed Addl.',
            'Date of retirement': 'Retirement / Term End',
            'Addl_to_Pmt_Score': 'Urgency Score (%)'
        }, inplace=True)
        
        st.dataframe(
            wl_display.style.highlight_max(axis=0, subset=['Urgency Score (%)'], color='#ffe6e6'),
            use_container_width=True, hide_index=True
        )
    
    st.markdown("---")
    
    # Full Interactive Data Table
    st.markdown("### 📋 Full Judge Tracker Database")
    display_df = filtered_df[[
        'Name', 'High Court', 'Status', 'Date of retirement', 
        'SC_Elevation_Score', 'Addl_to_Pmt_Score', 'Remarks'
    ]].copy()
    
    display_df['SC_Elevation_Score'] = display_df['SC_Elevation_Score'].apply(lambda x: f"{int(x)}%")
    display_df['Addl_to_Pmt_Score'] = display_df['Addl_to_Pmt_Score'].apply(lambda x: f"{int(x)}%" if isinstance(x, (int, float)) else x)
    
    def highlight_high_sc(val):
        if isinstance(val, str) and '%' in val:
            num = int(val.replace('%', ''))
            if num >= 80:
                return 'background-color: #d4edda; color: #155724; font-weight: bold;'
            elif num >= 60:
                return 'background-color: #fff3cd; color: #856404;'
        return ''

    st.dataframe(
        display_df.style.applymap(highlight_high_sc, subset=['SC_Elevation_Score']),
        use_container_width=True, hide_index=True, height=500
    )
    
    # Export
    st.markdown("---")
    csv = filtered_df.to_csv(index=False).encode('utf-8')
    st.download_button(
        label="📥 Download Filtered Data as CSV",
        data=csv,
        file_name='hc_judges_elevation_tracker_export.csv',
        mime='text/csv',
    )

if __name__ == "__main__":
    main()