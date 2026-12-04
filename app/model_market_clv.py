"""Same-book, paired no-vig model-market price movement diagnostics."""
import math
from pathlib import Path
import pandas as pd
from models.projection import _norm_team

def _number(value):
    try: x=float(value)
    except (TypeError,ValueError,OverflowError): return None
    return x if math.isfinite(x) else None

def _implied(value, fmt, source):
    x=_number(value); f=str(fmt or "").strip().lower()
    if f not in {"american","decimal"} and str(source or "").lower()=="hoopsapi": f="decimal"
    if x is None: return None
    if f=="decimal": return 1/x if x>1 else None
    if f=="american":
        if x==0 or abs(x)<100: return None
        return abs(x)/(abs(x)+100) if x<0 else 100/(x+100)
    return None

def _line_key(row):
    market=str(row.get("_market","")).lower(); line=_number(row.get("line"))
    if line is None: return "MONEYLINE" if market=="moneyline" else None
    return round(abs(line) if market=="spread" else line,6)

def _paired_nv(group, side):
    a=group[group["_side"]==side]; b=group[group["_side"]!=side]
    if a.empty or b.empty: return None
    p=_implied(a.iloc[-1].get("odds"),a.iloc[-1].get("odds_format"),a.iloc[-1].get("source"))
    q=_implied(b.iloc[-1].get("odds"),b.iloc[-1].get("odds_format"),b.iloc[-1].get("source"))
    return p/(p+q) if p is not None and q is not None and p+q>0 else None

def build_model_market_clv(history_path: Path, close_window_minutes: int=60, minimum_review_sample: int=100):
    """First captured quote vs latest same-book pre-tip quote within 60m.
    Requires paired opposite-side prices at same capture time/line for no-vig CLV.
    This is a close proxy, not verified true CLV, placed-bet evidence, or ROI.
    """
    cols=["game_id","date","home_team","away_team","book","period","market","side","model_version",
      "entry_snapshot_at","close_snapshot_at","close_age_minutes","entry_line","close_line","point_clv",
      "entry_no_vig_probability","close_no_vig_probability","no_vig_probability_clv",
      "entry_model_probability","entry_edge_probability","entry_odds","entry_odds_format",
      "close_odds","close_odds_format","close_basis"]
    sums=["model_version","period","market","observations","book_level_rows","no_vig_probability_observations","point_clv_observations","positive_no_vig_clv","negative_no_vig_clv",
      "zero_no_vig_clv","mean_no_vig_probability_clv","median_no_vig_probability_clv",
      "positive_no_vig_clv_pct","mean_point_clv","positive_point_clv_pct","close_window_minutes",
      "status","true_close_verified","bet_roi_inferred"]
    empty=pd.DataFrame(columns=cols)
    if not Path(history_path).exists(): return empty,pd.DataFrame(columns=sums)
    try: f=pd.read_csv(history_path)
    except Exception: return empty,pd.DataFrame(columns=sums)
    required={"game_id","date","home_team","away_team","book","period","market","side","captured_at",
      "line","odds","model_probability","edge_probability","model_version"}
    if f.empty or not required.issubset(f.columns): return empty,pd.DataFrame(columns=sums)
    f=f.copy()
    f["_start"]=pd.to_datetime(f["date"],format="mixed",utc=True,errors="coerce")
    f["_time"]=pd.to_datetime(f["captured_at"],format="mixed",utc=True,errors="coerce")
    f=f.dropna(subset=["_start","_time"]); f=f[f["_time"]<f["_start"]].copy()
    if f.empty: return empty,pd.DataFrame(columns=sums)
    f["_date"]=f["_start"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    f["_home"]=f.home_team.map(_norm_team); f["_away"]=f.away_team.map(_norm_team)
    f["_side"]=f.side.astype(str).str.strip().str.lower()
    f["_market"]=f.market.astype(str).str.strip().str.lower()
    f["_prob"]=pd.to_numeric(f.model_probability,errors="coerce")
    f["_linekey"]=f.apply(_line_key,axis=1)
    f=f[f["_home"].ne("")&f["_away"].ne("")&f["_side"].ne("")&f["_linekey"].notna()&f["_prob"].between(0,1)].copy()
    rows=[]
    keys=["game_id","_date","_home","_away","book","period","_market","model_version","_side"]
    for _,g in f.groupby(keys,dropna=False,sort=False):
        g=g.sort_values("_time",kind="stable"); entry=g.iloc[0]
        # Evaluate only the model's positive-edge side at entry. Counting both
        # sides would mechanically cancel no-vig CLV and misstate selection quality.
        entry_edge=_number(entry.get("edge_probability"))
        if entry_edge is None or entry_edge <= 0:
            continue
        # Keep real line movement. If several alt lines share the final
        # timestamp, choose the line closest to the entry line.
        latest_time=g["_time"].max()
        latest=g[g["_time"]==latest_time].copy()
        latest["_distance"]=latest["_linekey"].map(lambda value: 0.0 if value=="MONEYLINE" else abs(float(value)-float(entry["_linekey"])))
        close=latest.sort_values(["_distance","_linekey"],kind="stable").iloc[0]
        if close["_time"]<=entry["_time"]: continue
        age=(close["_start"]-close["_time"]).total_seconds()/60
        if age<0 or age>close_window_minutes: continue
        def paired(snap):
            m=f[(f["game_id"].astype(str)==str(snap["game_id"]))&(f["_date"]==snap["_date"])&(f["_home"]==snap["_home"])&(f["_away"]==snap["_away"])
              &(f.book.astype(str)==str(snap.book))&(f.period.astype(str)==str(snap.period))
              &(f["_market"]==snap["_market"])&(f.model_version.astype(str)==str(snap.model_version))
              &(f["_time"]==snap["_time"])&(f["_linekey"]==snap["_linekey"])]
            return _paired_nv(m,snap["_side"])
        ep=paired(entry); cp=paired(close)
        if ep is None or cp is None: continue
        market=str(entry["_market"]); side=str(entry["_side"])
        el=_number(entry.get("line")); cl=_number(close.get("line")); pclv=None
        if el is not None and cl is not None:
            # HoopsAPI spread line is the home-team handicap for both sides.
            # A move from -4.5 to -5.5 helps a home favorite (-4.5 entry),
            # but hurts an away underdog (+4.5 entry), so orient point CLV
            # toward the selected side rather than treating both sides alike.
            if market == "spread":
                pclv = (el - cl) if side == "home" else (cl - el) if side == "away" else None
            elif side == "over":
                pclv = cl - el
            elif side == "under":
                pclv = el - cl
        rows.append({"game_id":str(entry.get("game_id","")),"date":entry["_date"],
          "home_team":str(entry.get("home_team","")),"away_team":str(entry.get("away_team","")),
          "book":str(entry.get("book","")),"period":str(entry.get("period","")),
          "market":market,"side":side,"model_version":str(entry.get("model_version","")),
          "entry_snapshot_at":entry["_time"].isoformat(),"close_snapshot_at":close["_time"].isoformat(),
          "close_age_minutes":round(age,2),"entry_line":el,"close_line":cl,
          "point_clv":round(pclv,6) if pclv is not None else None,
          "entry_no_vig_probability":round(ep,8) if entry["_linekey"]==close["_linekey"] else None,
          "close_no_vig_probability":round(cp,8) if entry["_linekey"]==close["_linekey"] else None,
          "no_vig_probability_clv":round(cp-ep,8) if entry["_linekey"]==close["_linekey"] else None,
          "entry_model_probability":_number(entry.get("model_probability")),
          "entry_edge_probability":entry_edge,
          "entry_odds":_number(entry.get("odds")),"entry_odds_format":str(entry.get("odds_format","")),
          "close_odds":_number(close.get("odds")),"close_odds_format":str(close.get("odds_format","")),
          "close_basis":"LATEST_SAME_BOOK_PRETIP_WITHIN_WINDOW; PAIRED_NO_VIG"})
    result=pd.DataFrame(rows,columns=cols)
    if result.empty: return result,pd.DataFrame(columns=sums)
    # Multiple books for one game are useful for the detailed audit, but
    # they are not independent settled-game samples. Select one best positive-
    # edge entry per game/model/period/market for aggregate review.
    unique_keys=["game_id","date","home_team","away_team","model_version","period","market"]
    game_level=(result.sort_values("entry_edge_probability",ascending=False,kind="stable")
        .drop_duplicates(subset=unique_keys,keep="first"))
    out=[]
    for (model,period,market),g in game_level.groupby(["model_version","period","market"],sort=True):
        book_rows=result[
            (result["model_version"]==model)&(result["period"]==period)&(result["market"]==market)
        ]
        p=pd.to_numeric(g.no_vig_probability_clv,errors="coerce").dropna()
        pts=pd.to_numeric(g.point_clv,errors="coerce").dropna(); n=len(p)
        pos=int((p>0).sum()); neg=int((p<0).sum()); zero=int((p==0).sum())
        out.append({"model_version":model,"period":period,"market":market,"observations":len(g),"book_level_rows":len(book_rows),
          "no_vig_probability_observations":n,"point_clv_observations":len(pts),
          "positive_no_vig_clv":pos,"negative_no_vig_clv":neg,"zero_no_vig_clv":zero,
          "mean_no_vig_probability_clv":round(float(p.mean()),8) if n else None,
          "median_no_vig_probability_clv":round(float(p.median()),8) if n else None,
          "positive_no_vig_clv_pct":round(100*pos/n,3) if n else None,
          "mean_point_clv":round(float(pts.mean()),6) if not pts.empty else None,
          "positive_point_clv_pct":round(100*float((pts>0).mean()),3) if not pts.empty else None,
          "close_window_minutes":close_window_minutes,
          "status":"INSUFFICIENT_SAMPLE" if max(n,len(pts))<minimum_review_sample else "REVIEW_ONLY",
          "true_close_verified":False,"bet_roi_inferred":False})
    return result,pd.DataFrame(out,columns=sums)
