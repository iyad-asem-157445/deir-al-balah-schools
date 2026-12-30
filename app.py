import pandas as pd
import geopandas as gpd
import folium
import streamlit as st
from streamlit_folium import st_folium

# ---------- معلومات الطالب: عدّل هذه الأسطر ----------
STUDENT_NAME = "اياد عزمي شلح"
STUDENT_ID = "120243866"
last_digit = 6  # آخر رقم في رقمك الجامعي
my_distance = 300 + (last_digit * 50)

st.set_page_config(page_title="تغطية الخدمات", layout="wide")
# جعل اتجاه النص من اليمين إلى اليسار
st.markdown("<style>.stMarkdown, .stMetric, .stAlert p, h1, h2, h3, label {direction: rtl; text-align: right;}</style>",
            unsafe_allow_html=True)


# ---------- قراءة البيانات ----------
@st.cache_data
def load_data():
    df = pd.read_csv("data/services.csv")
    df["capacity"] = df["capacity"].fillna(df["capacity"].median())
    points = gpd.GeoDataFrame(
        df, geometry=gpd.points_from_xy(df.longitude, df.latitude), crs="EPSG:4326")
    hoods = gpd.read_file("data/neighborhoods.geojson")
    return points, hoods


# ---------- التحليل (نفس خطوات دفتر الكود) ----------
def analyze(points, hoods, distance):
    points_m = points.to_crs("EPSG:32636")
    hoods_m = hoods.to_crs("EPSG:32636")
    hoods_m["area"] = hoods_m.area

    # عدد الخدمات في كل حي
    joins = gpd.sjoin(points_m, hoods_m, how="inner", predicate="within")
    count = joins.groupby("name_right").size()
    hoods_m["services"] = hoods_m["name"].map(count).fillna(0).astype(int)

    # النطاقات ثم دمجها
    buffers = points_m[["geometry"]].copy()
    buffers["geometry"] = points_m.buffer(distance)
    buffers["all"] = 0
    service_area = buffers.dissolve(by="all")

    # المساحة المخدومة ونسبة التغطية
    covered = gpd.overlay(hoods_m, service_area, how="intersection")
    covered_area = covered.set_index("name").area
    hoods_m["coverage"] = (hoods_m["name"].map(covered_area).fillna(0) / hoods_m["area"] * 100).round(1)
    hoods_m["unserved_pop"] = (hoods_m["population"] * (1 - hoods_m["coverage"] / 100)).round().astype(int)

    # المسافة من مركز الحي إلى أقرب خدمة
    hoods_m["nearest_m"] = hoods_m.centroid.apply(lambda c: points_m.distance(c).min()).round().astype(int)
    return hoods_m, service_area


points, hoods = load_data()

# ---------- العنوان ----------
st.title("هل تصل الخدمة إلى جميع الناس؟")
st.write("يوضح التطبيق أي أحياء دير البلح تصلها المدارس ضمن مسافة محددة، وأيها أولى بمدرسة جديدة.")
st.write(f"{STUDENT_NAME} - {STUDENT_ID}")

# ---------- أدوات التحكم ----------
with st.sidebar:
    hood = st.selectbox("اختر الحي", ["كل الأحياء"] + hoods["name"].tolist())
    distance = st.slider("مسافة التغطية (متر)", 100, 1500, my_distance, 50)

result, service_area = analyze(points, hoods, distance)
selected = result if hood == "كل الأحياء" else result[result["name"] == hood]

# ---------- البطاقات ----------
coverage = (selected["coverage"] * selected["area"]).sum() / selected["area"].sum()
c1, c2, c3 = st.columns(3)
c1.metric("عدد الخدمات", int(selected["services"].sum()), border=True)
c2.metric("نسبة التغطية", f"{coverage:.1f}%", border=True)
c3.metric("عدد السكان", f"{selected['population'].sum():,}", border=True)

# ---------- الخريطة والجدول ----------
map_col, table_col = st.columns([2, 1])
with map_col:
    st.subheader("الخريطة")
    result_wgs = result.to_crs("EPSG:4326")
    min_x, min_y, max_x, max_y = selected.to_crs("EPSG:4326").total_bounds
    m = folium.Map()
    m.fit_bounds([[min_y, min_x], [max_y, max_x]])

    folium.Choropleth(geo_data=result_wgs.to_json(),
                      name="نسبة التغطية",
                      data=result_wgs,
                      columns=["name", "coverage"],
                      key_on="feature.properties.name",
                      fill_color="YlGn",
                      legend_name="Coverage %",
                      fill_opacity=0.6,
                      line_opacity=0.5).add_to(m)
    folium.GeoJson(service_area.to_crs("EPSG:4326").to_json(),
                   name="المساحة المخدومة",
                   style_function=lambda x: {"color": "blue", "weight": 1, "fillOpacity": 0.1}).add_to(m)
    folium.GeoJson(result_wgs.to_json(),
                   name="الأحياء",
                   style_function=lambda x: {"color": "red" if x["properties"]["name"] == hood else "black",
                                             "weight": 3 if x["properties"]["name"] == hood else 1,
                                             "fillOpacity": 0},
                   tooltip=folium.GeoJsonTooltip(
                       fields=["name", "population", "services", "coverage"],
                       aliases=["الحي:", "السكان:", "الخدمات:", "التغطية %:"])).add_to(m)
    for i, row in points.iterrows():
        folium.CircleMarker(location=[row["latitude"], row["longitude"]],
                            radius=7,
                            color="white",
                            weight=1,
                            fill=True,
                            fill_color="red",
                            fill_opacity=1,
                            popup=f"{row['name']} - السعة: {row['capacity']:.0f}",
                            tooltip=row["name"]).add_to(m)
    folium.LayerControl().add_to(m)
    st_folium(m, height=500, use_container_width=True, returned_objects=[])

with table_col:
    st.subheader("الأحياء")
    table = result[["name", "services", "coverage", "unserved_pop", "nearest_m"]].sort_values(by="unserved_pop", ascending=False)
    table.columns = ["الحي", "الخدمات", "التغطية %", "غير مخدومين", "أقرب خدمة"]
    st.dataframe(table, hide_index=True)

# ---------- الاستنتاج ----------
top = result.sort_values(by="unserved_pop", ascending=False).iloc[0]
if top["unserved_pop"] == 0:
    st.success(f"كل الأحياء مغطاة بالكامل عند مسافة {distance} متر.")
else:
    st.success(f"الأولى بخدمة جديدة هو {top['name']}: نسبة تغطيته {top['coverage']}% "
               f"وفيه نحو {top['unserved_pop']:,} نسمة خارج مسافة {distance} متر.")
