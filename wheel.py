"""隨機轉盤。執行：streamlit run wheel.py"""
import json
import secrets
import time
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from sqlalchemy import create_engine, text as sql_text

DB = Path(__file__).with_name("wheels.db")
YES_NO = "Yes / No"
MAX_OPTIONS = 8


# ---------- 儲存 ----------
def secret(key, default=None):
    try:
        return st.secrets.get(key, default)
    except FileNotFoundError:
        return default


@st.cache_resource
def engine():
    return create_engine(secret("DB_URL", f"sqlite:///{DB}"), pool_pre_ping=True)


def query(sql, **args):
    with engine().begin() as con:
        result = con.execute(sql_text(sql), args)
        return result.fetchall() if result.returns_rows else []


def item(x):
    """相容第一版的純文字選項。"""
    return {"n": x, "off": False} if isinstance(x, str) else x


def init_db():
    query("CREATE TABLE IF NOT EXISTS wheels(name TEXT PRIMARY KEY, options TEXT NOT NULL)")
    query("INSERT INTO wheels VALUES(:n, :o) ON CONFLICT (name) DO NOTHING",
          n=YES_NO, o=json.dumps(["Yes", "No"]))


def load_wheels():
    rows = query("SELECT name, options FROM wheels ORDER BY name")
    rows = sorted(rows, key=lambda r: r[0] == YES_NO)  # Yes/No 排最後
    return {name: [item(x) for x in json.loads(o)] for name, o in rows}


def save(name, items):
    query("INSERT INTO wheels VALUES(:n, :o) ON CONFLICT (name) DO UPDATE SET options=excluded.options",
          n=name, o=json.dumps(items, ensure_ascii=False))


# ---------- 轉盤動畫 ----------
HTML = """
<div style="text-align:center;font-family:sans-serif">
<canvas id="c" width="640" height="680" style="width:100%;max-width:360px"></canvas>
<div id="r" style="font-size:26px;font-weight:700;color:#e4572e;min-height:36px"></div>
</div>
<script>
const d = __DATA__, n = d.options.length;
const size = d.options.map(()=>2*Math.PI/n);
const from = size.map((x,i)=>i*x);
const g = document.getElementById("c").getContext("2d");
const colors = ["#ffc857","#5bc0be","#f28482","#9bc53d","#b8a1e3","#7fb7f0"];
// 讓中獎扇形停在正上方指針處
const end = 12*Math.PI - Math.PI/2 - (d.winner === null ? 0 : from[d.winner] + d.offset*size[d.winner]);
function draw(rot){
  g.clearRect(0,0,640,680);
  d.options.forEach((t,i)=>{
    g.beginPath(); g.moveTo(320,360);
    g.arc(320,360,300,rot+from[i],rot+from[i]+size[i]); g.closePath();
    g.fillStyle = colors[(i===n-1 && i%6===0) ? 1 : i%6]; g.fill();
    g.save(); g.translate(320,360); g.rotate(rot+from[i]+size[i]/2);
    g.fillStyle="#222"; g.textAlign="right"; g.textBaseline="middle";
    g.font = Math.max(14, Math.min(30, 500/n))+"px sans-serif";
    g.fillText(t.length>10 ? t.slice(0,9)+"…" : t, 280, 0); g.restore();
  });
  g.beginPath(); g.moveTo(295,30); g.lineTo(345,30); g.lineTo(320,90);
  g.fillStyle="#e4572e"; g.fill();
}
let start;
function step(ts){
  start ??= ts;
  const p = Math.min((ts-start)/4000, 1);
  draw(end*(1-Math.pow(1-p,4)));
  if(p<1) requestAnimationFrame(step);
  else document.getElementById("r").textContent = "結果：" + d.options[d.winner];
}
if(d.winner === null) draw(-Math.PI/2); else requestAnimationFrame(step);
</script>
"""


def show_wheel(options, spin):
    data = {"options": options, "winner": None, "offset": 0.5, **(spin or {})}
    html = HTML.replace("__DATA__", json.dumps(data).replace("<", "\\u003c"))
    if hasattr(st, "iframe"):  # 新版 Streamlit
        st.iframe(html, height=430)
    else:
        components.html(html, height=430)


# ---------- 介面 ----------
def editor(items, key):
    raw = st.text_area(f"選項（一行一個，2–{MAX_OPTIONS} 個）",
                       "\n".join(i["n"] for i in items), height=220, key=key)
    names = list(dict.fromkeys(x.strip() for x in raw.splitlines() if x.strip()))
    st.caption(f"目前 {len(names)} / {MAX_OPTIONS} 個（重複的選項只算一次）")
    off = {i["n"]: i["off"] for i in items}
    return [{"n": n, "off": off.get(n, False)} for n in names]


def valid(items):
    if 2 <= len(items) <= MAX_OPTIONS:
        return True
    st.error(f"選項需要 2 到 {MAX_OPTIONS} 個。")
    return False


def restore(topic, items):
    save(topic, [{**i, "off": False} for i in items])
    st.session_state.pop("spin", None)


def spin_view(topic, items):
    state = st.session_state
    asked = state.setdefault("asked", set())  # 本次使用中不必再詢問的主題
    removed = [i["n"] for i in items if i["off"]]
    if removed and topic not in asked:
        st.warning(f"上次移除了：{'、'.join(removed)}。要恢復成原始轉盤嗎？")
        a, b = st.columns(2)
        if a.button("恢復原始轉盤"):
            restore(topic, items)
            st.rerun()
        if b.button("維持目前狀態"):
            asked.add(topic)
            st.rerun()
        return
    active = [i for i in items if not i["off"]]
    names = [i["n"] for i in active]
    if st.button("開始轉", type="primary"):
        rng = secrets.SystemRandom()
        state.spin = {"topic": topic, "options": names,
                      "winner": rng.randrange(len(names)),
                      "offset": rng.uniform(0.1, 0.9), "id": secrets.token_hex(4)}
        state.answered = False
    spin = state.get("spin")
    if spin and (spin["topic"], spin["options"]) != (topic, names):
        spin = None
    show_wheel(names, spin)

    if spin and topic != YES_NO and not state.get("answered"):
        if state.get("waited") != spin["id"]:
            time.sleep(4.2)  # 等動畫結束再詢問，避免提早洩漏結果
            state.waited = spin["id"]
        winner = names[spin["winner"]]
        if len(active) <= 2:
            st.caption("只剩 2 個選項，無法再移除。")
        else:
            st.write(f"要暫時從轉盤移除「{winner}」嗎？")
            a, b = st.columns(2)
            if a.button("移除"):
                save(topic, [{**i, "off": i["off"] or i["n"] == winner} for i in items])
                asked.add(topic)
                state.answered = True
                st.rerun()
            if b.button("保留"):
                state.answered = True
                st.rerun()
    if removed:
        st.caption(f"目前已移除：{'、'.join(removed)}")
        if st.button("立即恢復全部選項"):
            restore(topic, items)
            st.rerun()


def render():
    init_db()
    st.title("隨機轉盤")
    wheels = load_wheels()
    if "pending" in st.session_state:
        st.session_state.topic = st.session_state.pop("pending")
    topic = st.selectbox("選擇主題", list(wheels), key="topic")
    items = wheels[topic]
    spin_tab, edit_tab, new_tab = st.tabs(["轉轉盤", "編輯主題", "新增主題"])

    with new_tab:
        version = st.session_state.get("version", 0)
        name = st.text_input("主題名稱", key=f"name_{version}").strip()
        new_items = editor([], f"new_{version}")
        if st.button("儲存主題"):
            if not name:
                st.error("請輸入主題名稱。")
            elif not valid(new_items):
                pass
            elif name in wheels:
                st.error("這個主題已經存在，請到「編輯主題」修改。")
            else:
                save(name, new_items)
                st.session_state.pending = name
                st.session_state.version = version + 1
                st.rerun()

    with edit_tab:
        if topic == YES_NO:
            st.info("Yes / No 是固定轉盤，不能修改或刪除。")
        else:
            edited = editor(items, f"edit_{topic}_{json.dumps(items)}")
            if st.button("儲存修改"):
                if valid(edited):
                    if sum(not i["off"] for i in edited) < 2:
                        edited = [{**i, "off": False} for i in edited]
                    save(topic, edited)
                    st.rerun()
            sure = st.checkbox("我確定要刪除這個主題", key=f"sure_{topic}")
            if st.button("刪除主題", disabled=not sure):
                query("DELETE FROM wheels WHERE name=:n", n=topic)
                st.rerun()

    with spin_tab:
        spin_view(topic, items)


st.set_page_config(page_title="隨機轉盤", page_icon="🎡")
render()
