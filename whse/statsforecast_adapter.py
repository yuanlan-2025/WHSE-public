"""Optional Nixtla StatsForecast adapter for monthly numeric series.

Install with: pip install 'whse[statsforecast]'. Core WHSE remains stdlib-only.
"""
from __future__ import annotations
from datetime import date
import math


def forecast_monthly(rows: list[dict], horizon: int=1, interval_levels: list[int] | None=None) -> dict:
    if horizon < 1 or horizon > 24: raise ValueError("horizon must be between 1 and 24 months")
    levels=interval_levels or [80,95]
    if not levels or any(not isinstance(x,int) or not 1 <= x <= 99 for x in levels):
        raise ValueError("interval levels must be integer percentages from 1 to 99")
    clean=[]
    for r in rows:
        period=str(r['period']); d=date.fromisoformat(period+'-01'); val=float(r['value'])
        if not math.isfinite(val): raise ValueError("series values must be finite")
        clean.append((d, val))
    clean.sort()
    if len(clean)<24: raise ValueError("at least 24 monthly observations are required")
    if len({d for d,_ in clean}) != len(clean): raise ValueError("duplicate monthly periods")
    for (a,_),(b,_) in zip(clean,clean[1:]):
        expected=date(a.year+(a.month==12),1 if a.month==12 else a.month+1,1)
        if b != expected: raise ValueError(f"monthly series has a gap between {a:%Y-%m} and {b:%Y-%m}")
    try:
        import pandas as pd
        from statsforecast import StatsForecast
        from statsforecast.models import AutoARIMA, AutoETS, Naive, SeasonalNaive, Theta
    except ImportError as e:
        raise RuntimeError("StatsForecast extras are missing; install with pip install 'whse[statsforecast]'") from e
    frame=pd.DataFrame({'unique_id':['whse_series']*len(clean),
                        'ds':[pd.Timestamp(d) for d,_ in clean],
                        'y':[v for _,v in clean]})
    models=[Naive(),SeasonalNaive(season_length=12),Theta(season_length=12),
            AutoETS(season_length=12),AutoARIMA(season_length=12)]
    sf=StatsForecast(models=models,freq='MS',n_jobs=1)
    result=sf.forecast(df=frame,h=horizon,level=levels)
    output=[]
    for _,r in result.iterrows():
        item={'period':r['ds'].strftime('%Y-%m')}
        for model in ['Naive','SeasonalNaive','Theta','AutoETS','AutoARIMA']:
            if model in result.columns:
                item[model] = float(r[model]) if pd.notna(r[model]) else None
            for level in levels:
                lo=f'{model}-lo-{level}'; hi=f'{model}-hi-{level}'
                if lo in result.columns and hi in result.columns:
                    item[f'{model}_interval_{level}']=[float(r[lo]),float(r[hi])]
        output.append(item)
    return {'adapter':'nixtla-statsforecast','frequency':'MS','horizon':horizon,
            'training_observations':len(clean),'models':[m for m in ['Naive','SeasonalNaive','Theta','AutoETS','AutoARIMA']],
            'forecasts':output}
