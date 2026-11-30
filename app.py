"""arXiv Search - giao diện tìm kiếm (Streamlit) trên Elasticsearch.

Chạy:  streamlit run app.py
Cần Elasticsearch đã nạp dữ liệu (xem README). Địa chỉ mặc định lấy từ biến môi trường ES_URL.
"""
import html
import math
import os
import time
from datetime import date

import pandas as pd
import streamlit as st

st.set_page_config(page_title="arXiv Search", layout="wide")

ACCENT = "#b31b1b"
MAX_WINDOW = 10000  # ES giới hạn from + size <= index.max_result_window

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&family=IBM+Plex+Sans:wght@400;500&family=IBM+Plex+Mono&display=swap');
:root { --ink:#1d1d1b; --muted:#6e6c66; --rule:#e4e1da; --accent:#b31b1b; --bg:#fcfbf8; }
html, body, .stApp, [class*="css"] { font-family:'IBM Plex Sans', sans-serif; color:var(--ink); }
.stApp { background:var(--bg); }
header[data-testid="stHeader"], footer, #MainMenu { display:none; }
.block-container { padding-top:2rem; max-width:1120px; }
section[data-testid="stSidebar"] { background:#f4f2ed; border-right:1px solid var(--rule); }
section[data-testid="stSidebar"] h3 { font-size:.78rem; font-weight:500; text-transform:uppercase;
    letter-spacing:.06em; color:var(--muted); margin:1.2rem 0 .3rem 0; }

.brand { font-family:'Source Serif 4', Georgia, serif; font-size:1.9rem; font-weight:600; margin:0; line-height:1.1; }
.brand span { color:var(--accent); }
.sub { color:var(--muted); font-size:.85rem; margin:.25rem 0 1rem 0; }

div[data-testid="stTextInput"] input { font-size:1.05rem; padding:.7rem .9rem; border-radius:3px; }

.meta-line { display:flex; justify-content:space-between; color:var(--muted); font-size:.82rem;
    border-bottom:1px solid var(--ink); padding-bottom:.45rem; margin:.4rem 0 0 0; }
.result { padding:1.05rem 0; border-bottom:1px solid var(--rule); }
.rhead { font-family:'IBM Plex Mono', monospace; font-size:.74rem; color:var(--muted); }
.rhead a { color:var(--accent); text-decoration:none; }
.rhead .score { float:right; }
.rtitle { font-family:'Source Serif 4', Georgia, serif; font-size:1.2rem; font-weight:600; line-height:1.32; margin:.25rem 0 .2rem 0; }
.rtitle a { color:var(--ink); text-decoration:none; }
.rtitle a:hover { color:var(--accent); }
.rauth { font-size:.84rem; color:#45433f; }
.rauth .date { color:var(--muted); }
.rabs { font-size:.92rem; line-height:1.6; margin-top:.4rem; color:#2c2b28; }
.tag { font-family:'IBM Plex Mono', monospace; font-size:.68rem; color:var(--muted);
    border:1px solid var(--rule); padding:0 .3rem; margin-left:.3rem; border-radius:2px; }
mark { background:#f6e3a3; color:inherit; padding:0 1px; }
.empty { padding:2.5rem 0; color:var(--muted); }

.side-title { font-size:.78rem; font-weight:500; text-transform:uppercase; letter-spacing:.06em;
    color:var(--muted); border-bottom:1px solid var(--ink); padding-bottom:.45rem; margin:.4rem 0 .6rem 0; }

/* phân trang */
.pg-info { color:var(--muted); font-size:.8rem; text-align:center; margin-top:.3rem; }
.pg-gap { text-align:center; color:var(--muted); padding-top:.45rem; }
[class*="st-key-pg_"] button { min-height:2.1rem; padding:0 .4rem; border-radius:3px;
    border:1px solid var(--rule); background:#fff; color:var(--ink); font-size:.86rem; width:100%; }
[class*="st-key-pg_"] button:hover:not(:disabled) { border-color:var(--ink); color:var(--ink); }
[class*="st-key-pg_"] button[kind="primary"] { background:var(--ink); border-color:var(--ink); color:#fff; }
[class*="st-key-pg_"] button:disabled { background:transparent; color:#b9b6ae; }
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------- Elasticsearch
@st.cache_resource
def get_es(url):
    from elasticsearch import Elasticsearch
    return Elasticsearch(url, request_timeout=30)


def es_search(url, index, q, cats, y0, y1, fuzzy, boost, size, page):
    es = get_es(url)
    if q.strip():
        mm = {"query": q, "fields": [f"title^{boost}", "abstract", "authors"]}
        if fuzzy:
            mm["fuzziness"] = "AUTO"
        must = [{"multi_match": mm}]
    else:
        must = [{"match_all": {}}]
    flt = [{"range": {"update_date": {"gte": f"{y0}-01-01", "lte": f"{y1}-12-31"}}}]
    if cats:
        flt.append({"terms": {"categories": cats}})
    res = es.search(
        index=index,
        query={"bool": {"must": must, "filter": flt}},
        aggs={
            "cats": {"terms": {"field": "categories", "size": 15}},
            "years": {"date_histogram": {"field": "update_date", "calendar_interval": "year", "format": "yyyy"}},
        },
        highlight={"pre_tags": ["<mark>"], "post_tags": ["</mark>"], "encoder": "html",
                   "fields": {"title": {"number_of_fragments": 0},
                              "abstract": {"fragment_size": 300, "number_of_fragments": 1}}},
        size=size, from_=(page - 1) * size, track_total_hits=True,
    )
    hits = []
    for h in res["hits"]["hits"]:
        s, hl = h["_source"], h.get("highlight", {})
        c = s.get("categories", [])
        c = c.split() if isinstance(c, str) else c
        hits.append(dict(
            id=s.get("id", h["_id"]),
            title=hl["title"][0] if "title" in hl else html.escape(s.get("title", "")),
            authors=s.get("authors", ""), categories=c, date=s.get("update_date", ""),
            score=h["_score"] or 0,
            abstract=hl["abstract"][0] + " …" if "abstract" in hl else html.escape(s.get("abstract", "")[:300]) + " …",
        ))
    return dict(
        total=res["hits"]["total"]["value"], hits=hits,
        cats={b["key"]: b["doc_count"] for b in res["aggregations"]["cats"]["buckets"]},
        years={int(b["key_as_string"]): b["doc_count"] for b in res["aggregations"]["years"]["buckets"]},
    )


@st.cache_data(ttl=300, show_spinner=False)
def _es_categories(url, index, n):
    res = get_es(url).search(index=index, size=0, aggs={"c": {"terms": {"field": "categories", "size": n}}})
    return [b["key"] for b in res["aggregations"]["c"]["buckets"]]


def es_categories(url, index, n=50):
    """Các lĩnh vực có nhiều bài nhất trong index; lỗi thì trả danh sách rỗng (không cache lỗi)."""
    try:
        return _es_categories(url, index, n)
    except Exception:  # noqa: BLE001
        return []


def es_analyze(url, index, text):
    return [t["token"] for t in get_es(url).indices.analyze(index=index, field="abstract", text=text)["tokens"]]


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown("### Bộ lọc")
    with st.expander("Kết nối Elasticsearch", expanded=False):
        es_url = st.text_input("Địa chỉ", os.environ.get("ES_URL", "http://localhost:9200"))
        index = st.text_input("Index", "arxiv")
    cats = st.multiselect("Lĩnh vực", es_categories(es_url, index), placeholder="Tất cả lĩnh vực")
    this_year = date.today().year
    y0, y1 = st.slider("Năm cập nhật", 1991, this_year, (1991, this_year))

    st.markdown("### Xếp hạng")
    fuzzy = st.toggle("Chịu lỗi gõ (fuzzy)", value=True)
    boost = st.slider("Trọng số tiêu đề", 1.0, 5.0, 3.0, 0.5,
                      help="Tiêu đề được nhân hệ số này khi tính điểm BM25, abstract giữ hệ số 1.")
    size = st.select_slider("Kết quả mỗi trang", [10, 20, 50], value=10)

# ---------------------------------------------------------------- tìm kiếm
st.markdown('<p class="brand">arXiv<span>.</span>search</p>'
            '<p class="sub">Tìm bài báo theo tiêu đề, tóm tắt và tác giả · xếp hạng BM25</p>',
            unsafe_allow_html=True)
q = st.text_input("Truy vấn", placeholder="graph neural network traffic prediction",
                  label_visibility="collapsed")

# Đổi truy vấn hoặc bộ lọc thì quay về trang 1.
sig = (q, tuple(cats), y0, y1, fuzzy, boost, size, es_url, index)
if st.session_state.get("sig") != sig:
    st.session_state.sig = sig
    st.session_state.page = 1
page = st.session_state.page

t0 = time.perf_counter()
try:
    r = es_search(es_url, index, q, cats, y0, y1, fuzzy, boost, size, page)
except Exception as e:  # noqa: BLE001
    st.error(f"Không truy vấn được Elasticsearch tại {es_url} (index `{index}`). "
             f"Kiểm tra container đã chạy và tên index đúng.\n\nChi tiết: {e}")
    st.stop()
ms = (time.perf_counter() - t0) * 1000

last_page = max(1, min(math.ceil(r["total"] / size), MAX_WINDOW // size))


def go(p):
    st.session_state.page = p


def page_items(cur, last):
    """Các số trang cần hiện: 1 … cur-1 cur cur+1 … last (None = dấu …)."""
    keep = {1, last} | set(range(max(1, cur - 1), min(last, cur + 1) + 1))
    if cur <= 3:
        keep |= set(range(1, min(last, 4) + 1))
    if cur >= last - 2:
        keep |= set(range(max(1, last - 3), last + 1))
    out, prev = [], 0
    for p in sorted(keep):
        if p - prev > 1:
            out.append(None)
        out.append(p)
        prev = p
    return out


def pagination(cur, last):
    if last <= 1:
        return
    items = page_items(cur, last)
    widths = [1.7] + [1] * len(items) + [1.7]
    pad = max(0.5, (13 - sum(widths)) / 2)  # căn giữa dải nút bằng hai cột trống
    cols = st.columns([pad] + widths + [pad], gap="small")[1:-1]
    cols[0].button("‹ Trước", key="pg_prev", on_click=go, args=(cur - 1,), disabled=cur == 1)
    for i, (col, p) in enumerate(zip(cols[1:-1], items)):
        if p is None:
            col.markdown('<div class="pg-gap">…</div>', unsafe_allow_html=True)
        else:
            col.button(f"{p:,}", key=f"pg_{i}_{p}", on_click=go, args=(p,),
                       type="primary" if p == cur else "secondary")
    cols[-1].button("Sau ›", key="pg_next", on_click=go, args=(cur + 1,), disabled=cur == last)
    capped = " · ES chỉ cho xem 10.000 kết quả đầu" if math.ceil(r["total"] / size) > last else ""
    st.markdown(f'<div class="pg-info">Trang {cur:,} / {last:,}{capped}</div>', unsafe_allow_html=True)


left, right = st.columns([2.3, 1], gap="large")

with left:
    first = (page - 1) * size + 1 if r["hits"] else 0
    shown = f"{first:,}–{first + len(r['hits']) - 1:,} trong " if r["hits"] else ""
    st.markdown(f'<div class="meta-line"><span>{shown}{r["total"]:,} kết quả</span>'
                f'<span>{ms:.0f} ms</span></div>', unsafe_allow_html=True)
    if not r["hits"]:
        st.markdown('<div class="empty">Không có bài nào khớp. Thử bỏ bớt bộ lọc, mở rộng khoảng năm '
                    'hoặc bật chịu lỗi gõ.</div>', unsafe_allow_html=True)
    for h in r["hits"]:
        tags = "".join(f'<span class="tag">{html.escape(c)}</span>' for c in h["categories"])
        score = f'<span class="score">{h["score"]:.2f}</span>' if q.strip() else ""
        st.markdown(
            f"""<div class="result">
<div class="rhead"><a href="https://arxiv.org/abs/{h['id']}" target="_blank">arXiv:{h['id']}</a>{tags}{score}</div>
<div class="rtitle"><a href="https://arxiv.org/abs/{h['id']}" target="_blank">{h['title']}</a></div>
<div class="rauth">{html.escape(str(h['authors']))} <span class="date">· {h['date']}</span></div>
<div class="rabs">{h['abstract']}</div></div>""",
            unsafe_allow_html=True,
        )
    st.write("")
    pagination(page, last_page)

with right:
    if r["cats"]:
        st.markdown('<div class="side-title">Lĩnh vực</div>', unsafe_allow_html=True)
        st.bar_chart(pd.Series(r["cats"]).sort_values(ascending=False).head(8),
                     horizontal=True, color=ACCENT, height=240)
    if r["years"]:
        st.markdown('<div class="side-title">Theo năm</div>', unsafe_allow_html=True)
        st.bar_chart(pd.Series(r["years"]).sort_index(), color=ACCENT, height=200)
    if q.strip():
        st.markdown('<div class="side-title">Truy vấn sau analyzer</div>', unsafe_allow_html=True)
        try:
            st.code(" · ".join(es_analyze(es_url, index, q)), language=None)
        except Exception as e:  # noqa: BLE001
            st.caption(f"Không gọi được _analyze: {e}")
