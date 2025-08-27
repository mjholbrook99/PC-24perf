
import json
import streamlit as st

st.set_page_config(page_title="PC‑24 Performance", page_icon="🛫", layout="centered")

st.title("PC‑24 Performance Calculator")
st.caption("Streamlit app using JSON datasets (works with your QRH-derived data).")

@st.cache_data
def load_dataset(source: str, raw_text: str = ""):
    if source == "Upload JSON":
        return json.loads(raw_text)
    else:
        import requests
        r = requests.get(source, timeout=15)
        r.raise_for_status()
        return r.json()

def bounds(axis, x):
    if x <= axis[0]: return 0, 0, 0.0
    if x >= axis[-1]: return len(axis)-1, len(axis)-1, 0.0
    lo, hi = 0, len(axis)-1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if axis[mid] <= x: lo = mid
        else: hi = mid
    x0, x1 = axis[lo], axis[hi]
    t = (x - x0) / (x1 - x0) if x1 != x0 else 0.0
    return lo, hi, float(t)

def tri(cube, xAxis, yAxis, zAxis, x, y, z):
    x0,x1,tx = bounds(xAxis, x)
    y0,y1,ty = bounds(yAxis, y)
    z0,z1,tz = bounds(zAxis, z)
    def v(zi, yi, xi): return cube[zi][yi][xi]
    c000 = v(z0,y0,x0); c100 = v(z0,y0,x1)
    c010 = v(z0,y1,x0); c110 = v(z0,y1,x1)
    c001 = v(z1,y0,x0); c101 = v(z1,y0,x1)
    c011 = v(z1,y1,x0); c111 = v(z1,y1,x1)
    c00 = c000 + tx*(c100 - c000)
    c01 = c001 + tx*(c101 - c001)
    c10 = c010 + tx*(c110 - c010)
    c11 = c011 + tx*(c111 - c011)
    c0 = c00 + ty*(c10 - c00)
    c1 = c01 + ty*(c11 - c01)
    return c0 + tz*(c1 - c0)

st.sidebar.header("Dataset")
mode = st.sidebar.selectbox("Load from:", ["GitHub Raw URL", "Upload JSON"])
if mode == "GitHub Raw URL":
    url = st.sidebar.text_input("Raw JSON URL (e.g. raw.githubusercontent.com/you/repo/main/PerfDataset.json)", "")
    data = None
    if url:
        try:
            data = load_dataset(url)
            st.success("Loaded dataset from URL.")
        except Exception as e:
            st.error(f"Failed to load: {e}")
else:
    up = st.sidebar.file_uploader("Upload PerfDataset JSON", type=["json"])
    data = None
    if up:
        try:
            data = load_dataset("Upload JSON", up.read().decode("utf-8"))
            st.success("Loaded uploaded dataset.")
        except Exception as e:
            st.error(f"Failed to parse JSON: {e}")

if not data:
    st.info("No dataset loaded yet. Using bundled sample to demonstrate.")
    data = json.load(open("SampleData.json"))

# Select table
takeoff_tables = data.get("takeoff", [])
if not takeoff_tables:
    st.error("No takeoff tables found in dataset.")
    st.stop()

def label(t):
    return f"FLAPS {t.get('flap','?')} • {t.get('runway','?')} • Anti-ice {t.get('antiIce','?')} ({t.get('key','')})"

idx = st.selectbox("Select table", list(range(len(takeoff_tables))), format_func=lambda i: label(takeoff_tables[i]))
t = takeoff_tables[idx]

w = st.slider("Weight (lb)", min_value=float(t["weight_lb"][0]), max_value=float(t["weight_lb"][-1]), value=float(t["weight_lb"][0]))
o = st.slider("OAT (°C)", min_value=float(t["oat_c"][0]), max_value=float(t["oat_c"][-1]), value=float(t["oat_c"][0]))
p = st.slider("Pressure Altitude (ft)", min_value=float(t["pressAlt_ft"][0]), max_value=float(t["pressAlt_ft"][-1]), value=float(t["pressAlt_ft"][0]))

slope = st.number_input("Runway Slope (%) (+uphill / -downhill)", value=0.0, step=0.1, format="%.1f")
headwind = st.number_input("Headwind (+) / Tailwind (−) (kt)", value=0.0, step=1.0, format="%.0f")

base = tri(t["tofl_ft"], t["weight_lb"], t["oat_c"], t["pressAlt_ft"], w, o, p)

# Placeholder correction models: replace with QRH factors
tofl = base * (1 + 0.02 * slope) + base * (-(headwind/2.0) * 0.01)

st.subheader("Result")
st.metric("Takeoff Field Length (ft)", f"{int(round(tofl)):,}")
if t.get("notes"):
    with st.expander("Notes"):
        for n in t["notes"]:
            st.write("• " + n)

st.caption("Replace placeholder correction logic with exact QRH factors for slope/wind/anti‑ice/runway state.")
