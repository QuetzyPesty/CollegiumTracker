import requests
from bs4 import BeautifulSoup
import pandas as pd
from datetime import datetime

def parse_date(date_str):
    if not date_str or str(date_str).strip() in ['', '--']:
        return ""
    try:
        dt = datetime.strptime(str(date_str).strip(), "%d %B %Y")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return str(date_str).strip()

def main():
    print("🌐 Fetching data from Wikipedia...")
    url = "https://en.wikipedia.org/wiki/List_of_sitting_judges_of_the_high_courts_of_India"
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    
    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
    except Exception as e:
        print(f"❌ Failed to fetch data: {e}")
        return

    all_judges = []
    headings = soup.find_all(['h2', 'h3'])
    print(f"Found {len(headings)} headings. Searching for High Court tables...")
    
    for heading in headings:
        hc_name = heading.get_text(strip=True).replace('[edit]', '').strip()
        if not hc_name or 'High Court' not in hc_name:
            continue
            
        # find_next safely skips over any intermediate HTML tags
        table = heading.find_next('table', {'class': 'wikitable'})
        if not table:
            continue
            
        th_tags = table.find_all('th')
        col_names = [th.get_text(strip=True) for th in th_tags]
        
        name_idx = next((i for i, c in enumerate(col_names) if 'Name' in c), -1)
        if name_idx == -1:
            continue
            
        print(f"✅ Parsing table for: {hc_name}")
        
        source_idx = next((i for i, c in enumerate(col_names) if 'Source' in c), -1)
        addl_idx = next((i for i, c in enumerate(col_names) if 'Addl.' in c or 'Additional' in c), -1)
        pmt_idx = next((i for i, c in enumerate(col_names) if 'Pmt.' in c or 'Permanent' in c), -1)
        ret_idx = next((i for i, c in enumerate(col_names) if 'retirement' in c.lower()), -1)
        rem_idx = next((i for i, c in enumerate(col_names) if 'Remarks' in c), -1)
        
        for row in table.find_all('tr')[1:]:
            cols = row.find_all('td')
            if not cols:
                continue
                
            def get_col(idx):
                val = cols[idx].get_text(strip=True) if idx < len(cols) and idx != -1 else ""
                return val.replace('**', '')
                
            name = get_col(name_idx)
            if not name or name == '--':
                continue
                
            judge_data = {
                'High Court': hc_name,
                'Name': name,
                'Source': get_col(source_idx),
                'Date of Appointment as Addl. Judge': parse_date(get_col(addl_idx)),
                'Date of Appointment As Pmt. Judge': parse_date(get_col(pmt_idx)),
                'Date of retirement': parse_date(get_col(ret_idx)),
                'Remarks': get_col(rem_idx)
            }
            all_judges.append(judge_data)
            
    if not all_judges:
        print("⚠️ No data found. Check Wikipedia page structure.")
        return

    df = pd.DataFrame(all_judges).drop_duplicates()
    filename = "judges_data.csv"
    df.to_csv(filename, index=False)
    print(f"\n🎉 Successfully saved {len(df)} judges to '{filename}'")

if __name__ == "__main__":
    main()