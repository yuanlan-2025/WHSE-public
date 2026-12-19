"""World Bank WDI bulk adapter. WDI observations are downloaded as final/current revisions;
this adapter intentionally labels them final_only and leaves published_at blank because
an observation's original public release date is not supplied by the standard API response.
"""
from __future__ import annotations
import argparse,csv,json,urllib.request,urllib.parse,datetime,hashlib,os,time
from pathlib import Path

INDICATORS={
 'GDP_GROWTH':'NY.GDP.MKTP.KD.ZG',
 'INFLATION_CPI':'FP.CPI.TOTL.ZG',
 'POPULATION_GROWTH':'SP.POP.GROW',
 'TRADE_GDP':'NE.TRD.GNFS.ZS',
 'UNEMPLOYMENT':'SL.UEM.TOTL.ZS',
 'GOV_DEBT_GDP':'GC.DOD.TOTL.GD.ZS',
}
BASE='https://api.worldbank.org/v2/country/all/indicator/{indicator}'

def fetch_indicator(indicator,start,end,per_page=20000,timeout=45):
    page=1; rows=[]; meta=None
    while True:
        qs=urllib.parse.urlencode({'date':f'{start}:{end}','format':'json','per_page':per_page,'page':page})
        url=BASE.format(indicator=urllib.parse.quote(indicator,safe='.'))+'?'+qs
        req=urllib.request.Request(url,headers={'User-Agent':'WHSE/1.3.0'})
        with urllib.request.urlopen(req,timeout=timeout) as resp: payload=json.loads(resp.read().decode('utf-8'))
        if not isinstance(payload,list) or len(payload)<2: raise RuntimeError(f'Unexpected World Bank API response for {indicator}: {payload!r}')
        meta=payload[0]; batch=payload[1] or []
        rows.extend(batch)
        if page>=int(meta.get('pages',1)):break
        page+=1;time.sleep(.15)
    return rows,meta

def download_wdi(out_csv,start=1960,end=None,indicators=None):
    end=end or datetime.date.today().year-1
    indicators=indicators or INDICATORS
    output=[]; provenance=[]
    for short,code in indicators.items():
        raw,meta=fetch_indicator(code,start,end)
        n=0
        for x in raw:
            country=x.get('country') or {}; iso=country.get('id')
            region=(country.get('region') or {}).get('value','')
            if not iso or len(iso)!=3 or region=='Aggregates':continue
            value=x.get('value')
            output.append({'entity_id':iso,'indicator_id':short,'year':int(x['date']),
                'value':'' if value is None else value,'published_at':'','source_id':f'WORLD_BANK_WDI:{code}',
                'vintage_quality':'final_only'})
            n+=1
        provenance.append({'indicator_id':short,'world_bank_code':code,'api_records':len(raw),'country_year_rows':n,'api_pages':meta.get('pages')})
    output.sort(key=lambda x:(x['entity_id'],x['indicator_id'],x['year']))
    Path(out_csv).parent.mkdir(parents=True,exist_ok=True)
    with open(out_csv,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['entity_id','indicator_id','year','value','published_at','source_id','vintage_quality']);w.writeheader();w.writerows(output)
    digest=hashlib.sha256(Path(out_csv).read_bytes()).hexdigest()
    manifest={'created_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'provider':'World Bank World Development Indicators API v2',
        'api_base':'https://api.worldbank.org/v2','period':{'start':start,'end':end},'indicators':provenance,
        'rows_written':len(output),'sha256':digest,'vintage_policy':'final_only; published_at intentionally blank; not admissible in strict realtime mode',
        'limitations':['Current WDI responses may contain revisions to historical values.','The API response does not establish each observation original publication date.','This dataset supports coverage checks and final-data pseudo-backtests only, not strict point-in-time claims.']}
    manifest_path=str(out_csv)+'.manifest.json';Path(manifest_path).write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return manifest

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',default='data/raw/wdi_final_only.csv');p.add_argument('--start',type=int,default=1960);p.add_argument('--end',type=int,default=None)
    a=p.parse_args();print(json.dumps(download_wdi(a.out,a.start,a.end),indent=2))
if __name__=='__main__':main()
