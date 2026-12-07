"""Dashboard de deuda SYGADE (DMFAS). Solo lectura sobre DMFAS.LOANS."""
import os, json, time
from werkzeug.exceptions import HTTPException
import pandas as pd
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
from flask import Flask, jsonify, request, Response, send_from_directory

B = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(B, "static"))
COLS = ["LO_NO","NAME","CRED_REF","AMT","CU_BASE","D_SIGN","D_EFF","D_DRAW_LIM","D_FINAL_MATURITY",
        "CD_LO_STATUS","CD_DEBT_TYPE","CD_DEBT_SOURCE","CD_CREDITOR_TYPE","CD_LENDER_CAT","CD_CONCESSIONALITY"]
# Etiquetas inferidas de los datos (DE/DI/PC y valores con vencimiento). Verifica con DMFASREF
# y ajusta en labels.json: {"estado": {"0": "..."}, "acreedor": {...}}
LABELS = {"tipo": {1: "Préstamo", 2: "Valor de deuda"},
          "origen": {1: "Externa", 2: "Interna", 3: "Otra (PC)"},
          "estado": {}, "acreedor": {}, "concesionalidad": {}}
p = os.path.join(B, "labels.json")
if os.path.exists(p):
    for k, v in json.load(open(p, encoding="utf-8")).items():
        LABELS.setdefault(k, {}).update({int(a): b for a, b in v.items()})
RATES = {"XAF": 1.0, "EUR": 655.957}
RATES.update({k: float(v) for k, v in json.loads(os.getenv("RATES_XAF", "{}")).items() if float(v) > 0})
_cache = {"t": 0, "df": None}

def lab(kind, s, prefix):
    return s.map(lambda c: LABELS[kind].get(int(c), f"{prefix} {int(c)}") if pd.notna(c) else "Sin dato")

def load():
    if _cache["df"] is not None and time.time() - _cache["t"] < int(os.getenv("CACHE_SECONDS", 300)):
        return _cache["df"]
    import oracledb
    try:
        cfg = dict(user=os.environ["ORACLE_USER"], password=os.environ["ORACLE_PASSWORD"], dsn=os.environ["ORACLE_DSN"])
    except KeyError as e:
        raise RuntimeError(f"Falta la variable {e.args[0]} (ver .env.example)")
    with oracledb.connect(tcp_connect_timeout=10, **cfg) as c:
        cur = c.cursor()
        cur.execute("SELECT " + ",".join(COLS) + " FROM dmfas.loans")
        df = pd.DataFrame(cur.fetchall(), columns=COLS)
    df["AMT"] = pd.to_numeric(df.AMT, errors="coerce")
    for c in ["D_SIGN","D_EFF","D_DRAW_LIM","D_FINAL_MATURITY"]:
        df[c] = pd.to_datetime(df[c], errors="coerce")
    for c in ["CD_LO_STATUS","CD_DEBT_TYPE","CD_DEBT_SOURCE","CD_CREDITOR_TYPE","CD_LENDER_CAT","CD_CONCESSIONALITY"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["ANIO"] = df.D_SIGN.dt.year
    df["XAF"] = df.AMT * df.CU_BASE.map(RATES)
    df["tipo"] = lab("tipo", df.CD_DEBT_TYPE, "Tipo")
    df["origen"] = lab("origen", df.CD_DEBT_SOURCE, "Origen")
    df["estado"] = lab("estado", df.CD_LO_STATUS, "Estado")
    df["acreedor"] = lab("acreedor", df.CD_CREDITOR_TYPE, "Tipo de acreedor")
    df["concesionalidad"] = lab("concesionalidad", df.CD_CONCESSIONALITY, "Nivel")
    _cache.update(t=time.time(), df=df)
    return df

def filtered():
    df, a = load(), request.args
    for k, col in [("origen","origen"),("tipo","tipo"),("moneda","CU_BASE"),("estado","estado")]:
        if a.get(k): df = df[df[col] == a[k]]
    if a.get("desde"): df = df[df.ANIO >= int(a["desde"])]
    if a.get("hasta"): df = df[df.ANIO <= int(a["hasta"])]
    if a.get("q"):
        q = a["q"].lower()
        df = df[df.NAME.fillna("").str.lower().str.contains(q, regex=False) |
                df.LO_NO.str.lower().str.contains(q, regex=False) |
                df.CRED_REF.fillna("").str.lower().str.contains(q, regex=False)]
    return df

def grp(df, col):
    g = df.groupby(col, dropna=False).agg(n=("LO_NO","count"), xaf=("XAF","sum")).reset_index()
    return [{"k": str(r[0]), "n": int(r[1]), "xaf": float(r[2])} for r in g.itertuples(index=False)]

@app.before_request
def auth():
    u, pw = os.getenv("DASH_USER"), os.getenv("DASH_PASS")
    if u and not (request.authorization and request.authorization.username == u and request.authorization.password == pw):
        return Response("Acceso restringido", 401, {"WWW-Authenticate": 'Basic realm="SYGADE"'})

@app.errorhandler(Exception)
def fail(e):
    if isinstance(e, HTTPException):
        return e
    if request.path.startswith("/api/"):
        return jsonify(error=str(e)), 502
    raise e

@app.get("/")
def index():
    for d in (app.static_folder, B):
        if os.path.exists(os.path.join(d, "index.html")):
            return send_from_directory(d, "index.html")
    return "Falta index.html: colócalo en la carpeta static/ junto a app.py", 404

@app.get("/api/data")
def data():
    full, df = load(), filtered()
    mon = df.groupby("CU_BASE").agg(n=("LO_NO","count"), total=("AMT","sum")).reset_index()
    anio = df.dropna(subset=["ANIO"]).groupby("ANIO").agg(n=("LO_NO","count"), xaf=("XAF","sum")).reset_index()
    rows = df.sort_values("D_SIGN", ascending=False).assign(
        firma=lambda d: d.D_SIGN.dt.strftime("%Y-%m-%d"), venc=lambda d: d.D_FINAL_MATURITY.dt.strftime("%Y-%m-%d"))
    rows = rows.rename(columns={"LO_NO":"lo_no","NAME":"nombre","CRED_REF":"ref","AMT":"monto","CU_BASE":"moneda","XAF":"xaf"})
    rows = rows[["lo_no","nombre","ref","monto","moneda","xaf","firma","venc","estado","tipo","origen","acreedor"]]
    rows = rows.astype(object).where(rows.notna(), None)
    venc = df.dropna(subset=["D_FINAL_MATURITY"]).groupby(df.D_FINAL_MATURITY.dt.year).agg(n=("LO_NO","count")).reset_index()
    top = df.dropna(subset=["XAF"]).nlargest(10, "XAF")
    sin_tasa = sorted(set(df.CU_BASE[df.XAF.isna()]))
    return jsonify(
        kpi={"n": len(df), "prestamos": int((df.CD_DEBT_TYPE == 1).sum()), "valores": int((df.CD_DEBT_TYPE == 2).sum()),
             "xaf": float(df.XAF.sum()), "sin_tasa": sin_tasa,
             "ultima": df.D_SIGN.max().strftime("%Y-%m-%d") if df.D_SIGN.notna().any() else None,
             "mayor": float(df.XAF.max()) if df.XAF.notna().any() else 0},
        moneda=[{"k": r.CU_BASE, "n": int(r.n), "total": float(r.total)} for r in mon.itertuples()],
        anio=[{"k": int(r.ANIO), "n": int(r.n), "xaf": float(r.xaf)} for r in anio.itertuples()],
        origen=grp(df, "origen"), acreedor=grp(df, "acreedor"), estado=grp(df, "estado"), concesion=grp(df, "concesionalidad"),
        venc=[{"k": int(r[0]), "n": int(r[1])} for r in venc.itertuples(index=False)],
        top=[{"k": f"{r.LO_NO} {str(r.NAME)[:28]}", "xaf": float(r.XAF)} for r in top.itertuples()],
        opciones={"origen": sorted(full.origen.unique()), "tipo": sorted(full.tipo.unique()),
                  "moneda": sorted(full.CU_BASE.unique()), "estado": sorted(full.estado.unique()),
                  "anios": [int(full.ANIO.min()), int(full.ANIO.max())]},
        rows=rows.to_dict("records"))

@app.get("/api/export.csv")
def export():
    return Response(filtered().drop(columns=["ANIO"]).to_csv(index=False), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=deuda_sygade.csv"})

if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", 5000)))