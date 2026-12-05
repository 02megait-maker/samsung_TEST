"""삼성닷컴 냉장고 모니터링 대시보드  (실행: streamlit run app.py)"""
import glob
import os
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

BASE = Path(__file__).resolve().parent
LOG_PATH = BASE / "변경사항" / "변경사항.xlsx"
BLUE, ORANGE, RED, GRAY = "#1428A0", "#F28C28", "#D64545", "#8A94A6"

st.set_page_config(page_title="삼성닷컴 냉장고 모니터링", page_icon="🧊", layout="wide")
st.markdown(
    """<style>
    div[data-testid="stMetric"]{background:#fff;border:1px solid #E3E7EF;border-radius:12px;padding:14px 18px;}
    div[data-testid="stMetricValue"]{font-size:2rem;}
    </style>""",
    unsafe_allow_html=True,
)


# ───────────────────────── 파일 탐색 ─────────────────────────
def find_latest_db() -> Path | None:
    """삼성닷컴Product_DB{YYYY_MM_DD}.xlsx 중 파일명 날짜가 가장 최신인 파일 (없으면 ProductDB.xlsx)."""
    dated = []
    for f in glob.glob(str(BASE / "삼성닷컴Product_DB*.xlsx")):
        m = re.search(r"(\d{4})_(\d{2})_(\d{2})", Path(f).name)
        if m and not Path(f).name.startswith("~$"):
            dated.append((tuple(map(int, m.groups())), Path(f)))
    if dated:
        return max(dated)[1]
    fallback = BASE / "삼성닷컴_ProductDB.xlsx"
    return fallback if fallback.exists() else None


def find_external_files() -> list[Path]:
    files = []
    for pat in ("*/수집/*_data_*.xlsx", "*/수집/*_data_*.csv"):
        files += [Path(f) for f in glob.glob(str(BASE / pat)) if not Path(f).name.startswith("~$")]
    return sorted(files)


def norm_model(s) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(s)).upper()


# ───────────────────────── 데이터 로딩 (파일 mtime을 캐시 키에 포함) ─────────────────────────
@st.cache_data(show_spinner=False)
def load_db(path: str, mtime: float) -> pd.DataFrame:
    df = pd.read_excel(path)
    df["용량(L)"] = pd.to_numeric(df["용량(L)"], errors="coerce")
    df["가격"] = pd.to_numeric(df["가격"], errors="coerce")
    df["리뷰"] = pd.to_numeric(df["리뷰"], errors="coerce").fillna(0)
    return df


@st.cache_data(show_spinner=False)
def load_changes(path: str, mtime: float) -> pd.DataFrame:
    df = pd.read_excel(path, dtype={"날짜": str, "용량": str})
    df["날짜"] = pd.to_datetime(df["날짜"], format="%Y%m%d", errors="coerce")
    df["변동"] = df["변동사항(신규/단종)"]
    # 용량이 'L' 단위인 행만 냉장고로 간주 (GB 등 타 카테고리 이력 구분용)
    df["냉장고"] = df["용량"].fillna("").str.upper().str.endswith("L") & ~df["용량"].fillna("").str.upper().str.endswith("GB")
    return df


@st.cache_data(show_spinner=False)
def load_external(paths: tuple, mtimes: tuple) -> pd.DataFrame:
    frames = []
    for p in paths:
        try:
            if p.lower().endswith(".csv"):
                for enc in ("utf-8-sig", "cp949"):
                    try:
                        f = pd.read_csv(p, encoding=enc)
                        break
                    except UnicodeDecodeError:
                        continue
            else:
                f = pd.read_excel(p)
            f["_파일"] = Path(p).name
            frames.append(f)
        except Exception:
            continue
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def mtime(p: Path) -> float:
    return os.path.getmtime(p)


# ───────────────────────── 로드 ─────────────────────────
db_path = find_latest_db()
if db_path is None:
    st.error("기준 DB가 없습니다. `삼성닷컴Product_DB{YYYY_MM_DD}.xlsx` 또는 `삼성닷컴_ProductDB.xlsx`를 앱 폴더에 두세요.")
    st.stop()
db = load_db(str(db_path), mtime(db_path))

changes = load_changes(str(LOG_PATH), mtime(LOG_PATH)) if LOG_PATH.exists() else pd.DataFrame(
    columns=["날짜", "변동", "상품명", "모델명", "용량", "옵션", "냉장고"])

ext_files = find_external_files()
ext_raw = load_external(tuple(map(str, ext_files)), tuple(mtime(p) for p in ext_files))

# ───────────────────────── 사이드바 ─────────────────────────
with st.sidebar:
    st.header("필터")
    cap_min, cap_max = int(db["용량(L)"].min()), int(db["용량(L)"].max())
    cap_range = st.slider("용량 범위 (L)", cap_min, cap_max, (cap_min, cap_max), step=10)
    only_fridge = st.toggle("냉장고 이력만 보기 (변경사항)", value=True)
    st.divider()
    st.caption("기준 DB")
    st.code(db_path.name, language=None)
    st.caption("갱신: " + datetime.fromtimestamp(mtime(db_path)).strftime("%Y-%m-%d %H:%M"))

view = db[db["용량(L)"].isna() | db["용량(L)"].between(*cap_range)].copy()
chg = changes[changes["냉장고"]] if only_fridge else changes
real_chg = chg[chg["변동"].isin(["신규", "단종"])]

new_models = set(real_chg.loc[real_chg["변동"] == "신규", "모델명"])
view["구분"] = view["모델명"].map(lambda m: "신규" if m in new_models else "기존")

# 최근 변경일
last_date = real_chg["날짜"].max() if not real_chg.empty else pd.NaT
last_new = real_chg[(real_chg["날짜"] == last_date) & (real_chg["변동"] == "신규")] if pd.notna(last_date) else real_chg.iloc[0:0]
last_gone = real_chg[(real_chg["날짜"] == last_date) & (real_chg["변동"] == "단종")] if pd.notna(last_date) else real_chg.iloc[0:0]

# ───────────────────────── 외부몰: 변경사항 제품과 동일한 상품만 ─────────────────────────
ext = pd.DataFrame()
if not ext_raw.empty and {"기준_모델명", "상품명"}.issubset(ext_raw.columns):
    chg_keys = {norm_model(m) for m in changes["모델명"].dropna()}
    e = ext_raw.dropna(subset=["상품명"]).copy()
    e["_key"] = e["기준_모델명"].map(norm_model)
    same = e.apply(lambda r: r["_key"] in chg_keys and r["_key"] in norm_model(r["상품명"]), axis=1)
    ext = e[same].copy()
    ext["할인가"] = pd.to_numeric(ext["할인가"], errors="coerce")
    ext["가격표기"] = ext.get("가격표기", "일반")
    ext["가격표기"] = ext["가격표기"].fillna("일반")

# 삼성닷컴 가격 대비 외부몰 평균가 (월 렌털 제외)
gap = pd.DataFrame()
if not ext.empty:
    price_map = db.dropna(subset=["가격"]).groupby("모델명")["가격"].mean()
    g = ext[(ext["가격표기"] != "월 렌털") & ext["할인가"].notna()]
    g = g.groupby("기준_모델명").agg(외부몰_평균가=("할인가", "mean"), 매칭수=("할인가", "size")).reset_index()
    g["삼성닷컴가"] = g["기준_모델명"].map(price_map)
    g = g.dropna(subset=["삼성닷컴가"])
    g["차이(%)"] = (g["외부몰_평균가"] - g["삼성닷컴가"]) / g["삼성닷컴가"] * 100
    gap = g.sort_values("차이(%)")

# ───────────────────────── 헤더 · KPI ─────────────────────────
st.title("🧊 삼성닷컴 냉장고 모니터링")
st.caption(f"기준 DB: {db_path.name} · 최근 변경일: {last_date.strftime('%Y-%m-%d') if pd.notna(last_date) else '없음'}")

k1, k2, k3, k4 = st.columns(4)
net = len(last_new) - len(last_gone)
k1.metric("현재 등록 모델", f"{view['모델명'].nunique():,}개", f"{net:+d} (최근 변경 순증감)" if pd.notna(last_date) else None)
k2.metric("최근 신규", f"{len(last_new)}건", last_date.strftime("%Y-%m-%d") if pd.notna(last_date) else None, delta_color="off")
k3.metric("최근 단종", f"{len(last_gone)}건", last_date.strftime("%Y-%m-%d") if pd.notna(last_date) else None, delta_color="off")
if not gap.empty:
    avg_gap = gap["차이(%)"].mean()
    k4.metric("외부몰 가격차 (평균)", f"{avg_gap:+.1f}%", f"매칭 {len(gap)}개 모델", delta_color="off")
else:
    k4.metric("외부몰 가격차 (평균)", "-", "매칭 데이터 없음", delta_color="off")

st.write("")

# ───────────────────────── 차트 ─────────────────────────
def style(fig, h=360):
    fig.update_layout(height=h, margin=dict(l=10, r=10, t=50, b=10), legend_title_text="",
                      plot_bgcolor="white", font=dict(size=13))
    fig.update_yaxes(gridcolor="#EEF0F5")
    return fig


c1, c2 = st.columns(2)

# ① 그룹막대 — 용량대별 가격 (최저·평균·최고)
with c1:
    priced = view.dropna(subset=["가격", "용량(L)"]).copy()
    bins = [0, 300, 450, 600, 800, 10_000]
    labels = ["~300L", "301~450L", "451~600L", "601~800L", "801L~"]
    priced["용량대"] = pd.cut(priced["용량(L)"], bins=bins, labels=labels)
    agg = priced.groupby("용량대", observed=True)["가격"].agg(최저="min", 평균="mean", 최고="max").reset_index()
    cnt = priced.groupby("용량대", observed=True).size()
    fig = go.Figure()
    for col, color in (("최저", BLUE), ("평균", GRAY), ("최고", ORANGE)):
        fig.add_bar(name=col, x=agg["용량대"].astype(str), y=agg[col], marker_color=color,
                    customdata=agg["용량대"].map(cnt), hovertemplate="%{x} · " + col + " %{y:,.0f}원<br>상품 %{customdata}개<extra></extra>")
    fig.update_layout(barmode="group", title="① 용량대별 가격 (최저·평균·최고)", yaxis_title="가격(원)", xaxis_title="용량대")
    st.plotly_chart(style(fig), width="stretch")
    st.caption(f"가격 미표기 {len(view) - len(priced)}개 상품은 제외")

# ② 라인 — 날짜별 신규/단종 추이
with c2:
    if chg["날짜"].notna().any():
        dates = sorted(chg["날짜"].dropna().unique())
        cross = pd.crosstab(real_chg["날짜"], real_chg["변동"]).reindex(dates, fill_value=0)
        fig = go.Figure()
        for col, color in (("신규", ORANGE), ("단종", RED)):
            y = cross[col] if col in cross else [0] * len(dates)
            fig.add_scatter(x=dates, y=y, name=col, mode="lines+markers", line=dict(color=color, width=3))
        fig.update_layout(title="② 변경일별 신규·단종 추이", yaxis_title="건수", xaxis_title="변경일")
        fig.update_xaxes(tickformat="%Y-%m-%d", type="date")
        fig.update_yaxes(dtick=1, rangemode="tozero")
        st.plotly_chart(style(fig), width="stretch")
    else:
        st.info("변경 내역 없음")

c3, c4 = st.columns(2)

# ③ 다이버징막대 — 삼성닷컴가 대비 외부몰 평균가 차이(%)
with c3:
    if not gap.empty:
        colors = [BLUE if v < 0 else ORANGE for v in gap["차이(%)"]]
        fig = go.Figure(go.Bar(
            x=gap["차이(%)"], y=gap["기준_모델명"], orientation="h", marker_color=colors,
            text=[f"{v:+.1f}%" for v in gap["차이(%)"]], textposition="outside",
            customdata=gap[["삼성닷컴가", "외부몰_평균가", "매칭수"]],
            hovertemplate="%{y}<br>삼성닷컴 %{customdata[0]:,.0f}원<br>외부몰 평균 %{customdata[1]:,.0f}원 (%{customdata[2]}건)<extra></extra>"))
        fig.add_vline(x=0, line_color="#333", line_width=1)
        fig.update_layout(title="③ 신상품 가격차: 외부몰 평균 vs 삼성닷컴 (음수=외부몰이 저렴)", xaxis_title="차이(%)")
        st.plotly_chart(style(fig), width="stretch")
        st.caption("월 렌털 상품은 제외 · 변경사항의 모델과 동일한 외부몰 상품만 사용")
    else:
        st.info("외부몰 매칭 데이터 없음 (변경사항의 모델과 동일한 외부몰 수집 상품이 필요)")

# ④ 산점도 — 용량 × 가격
with c4:
    sc = view.dropna(subset=["가격", "용량(L)"])
    fig = go.Figure()
    for name, color in (("기존", BLUE), ("신규", ORANGE)):
        s = sc[sc["구분"] == name]
        fig.add_scatter(x=s["용량(L)"], y=s["가격"], mode="markers", name=name,
                        marker=dict(color=color, opacity=0.65 if name == "기존" else 1, line=dict(width=0.5, color="white"),
                                    size=(s["리뷰"].clip(upper=800) ** 0.5 + 7)),
                        customdata=s[["상품명", "모델명", "리뷰"]],
                        hovertemplate="%{customdata[0]}<br>%{customdata[1]} · 리뷰 %{customdata[2]:,.0f}<br>%{x}L · %{y:,.0f}원<extra></extra>")
    fig.update_layout(title="④ 용량 × 가격 (크기=리뷰 수)", xaxis_title="용량(L)", yaxis_title="가격(원)")
    st.plotly_chart(style(fig), width="stretch")

c5, c6 = st.columns([1, 2])

# ⑤ 도넛 — 색상 옵션 구성
with c5:
    opt = view["옵션"].fillna("옵션 없음").value_counts()
    top = opt.head(6)
    if len(opt) > 6:
        top = pd.concat([top, pd.Series({"기타": opt.iloc[6:].sum()})])
    fig = go.Figure(go.Pie(labels=top.index, values=top.values, hole=0.6, sort=False,
                           marker=dict(colors=[BLUE, "#3F57C9", "#7C8DE0", ORANGE, "#F6B26B", "#B8C0D4", GRAY][: len(top)]),
                           textinfo="percent"))
    fig.update_layout(title="⑤ 옵션(색상) 구성", annotations=[dict(text=f"{len(view)}<br>모델", x=0.5, y=0.5, showarrow=False, font_size=18)])
    st.plotly_chart(style(fig, 380), width="stretch")

# 표: 신규 / 단종 / 외부몰 매칭
with c6:
    st.subheader("상품 변화 상세")
    t1, t2, t3 = st.tabs(["신규", "단종", "외부몰 매칭"])
    cols = ["날짜", "모델명", "상품명", "용량", "옵션"]
    for tab, kind in ((t1, "신규"), (t2, "단종")):
        with tab:
            t = real_chg[real_chg["변동"] == kind].sort_values("날짜", ascending=False)[cols]
            if t.empty:
                st.info(f"{kind} 내역 없음")
            else:
                t = t.assign(날짜=t["날짜"].dt.strftime("%Y-%m-%d"))
                st.dataframe(t, hide_index=True, width="stretch")
    with t3:
        if ext.empty:
            st.info("외부몰 매칭 데이터 없음")
        else:
            show = ["쇼핑몰", "기준_모델명", "순위", "상품명", "할인가", "별점", "리뷰수", "가격표기", "상품URL"]
            show = [c for c in show if c in ext.columns]
            st.dataframe(ext[show], hide_index=True, width="stretch",
                         column_config={"상품URL": st.column_config.LinkColumn("상품URL", display_text="열기"),
                                        "할인가": st.column_config.NumberColumn(format="%d원")})
