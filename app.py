import hmac
import io
import sqlite3
import threading
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

# =====================================================================
# CONFIGURACIÓN
# =====================================================================
st.set_page_config(page_title="TechStore - Lab Data Mining", page_icon="🛒", layout="wide")

TZ = ZoneInfo("America/Lima")          # Hora de Perú (el servidor suele estar en UTC)
DB_PATH = "techstore_eventos.db"       # Persistencia: sobrevive a reinicios de sesión y reruns


def get_teacher_password():
    """Lee la contraseña desde st.secrets (TEACHER_PASSWORD); si no existe, usa la de respaldo."""
    try:
        return str(st.secrets["TEACHER_PASSWORD"])
    except Exception:
        return "datamining2026"


# =====================================================================
# BASE DE DATOS COMPARTIDA (SQLite + lock, segura con varios estudiantes)
# =====================================================================
@st.cache_resource
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS eventos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            session_id TEXT,
            perfil_declarado TEXT,
            orden_evento INTEGER,
            segundos_desde_inicio REAL,
            segundos_desde_evento_anterior REAL,
            tipo_evento TEXT,
            elemento TEXT,
            categoria TEXT,
            precio REAL,
            items_en_carrito INTEGER,
            order_id TEXT,
            detalle_extra TEXT
        )
        """
    )
    conn.commit()
    return conn, threading.Lock()


CONN, DB_LOCK = get_db()

# =====================================================================
# CATÁLOGO
# =====================================================================
PRODUCTS = [
    {"id": 1, "name": "Laptop UltraSlim Pro", "cat": "Computadoras", "price": 1200, "desc": "16GB RAM, ideal para programar y analizar datos."},
    {"id": 2, "name": "Mouse Ergonómico Vertical", "cat": "Accesorios", "price": 45, "desc": "Reduce la fatiga en sesiones largas."},
    {"id": 3, "name": "Monitor 27'' 4K", "cat": "Monitores", "price": 350, "desc": "Colores precisos y amplio espacio de trabajo."},
    {"id": 4, "name": "Teclado Mecánico RGB", "cat": "Accesorios", "price": 95, "desc": "Switches táctiles de alta respuesta."},
    {"id": 5, "name": "Audífonos Noise Cancelling", "cat": "Audio", "price": 220, "desc": "Aislamiento total para concentración."},
    {"id": 6, "name": "Hub USB-C 7 en 1", "cat": "Accesorios", "price": 35, "desc": "Indispensable para laptops modernas."},
    {"id": 7, "name": "Tablet Gráfica Studio", "cat": "Diseño", "price": 180, "desc": "Para ilustración y toma de apuntes."},
    {"id": 8, "name": "Silla Ergonómica Mesh", "cat": "Mobiliario", "price": 290, "desc": "Soporte lumbar ajustable."},
]
PROD_BY_ID = {p["id"]: p for p in PRODUCTS}
CATEGORIAS = ["Todas"] + sorted({p["cat"] for p in PRODUCTS})
PERFILES = ["Selecciona...", "Estudiante / Universitario", "Gamer / Entusiasta",
            "Trabajo Remoto / Oficina", "Diseñador / Creativo"]

# =====================================================================
# TRACKING
# =====================================================================
def log_event(tipo, elemento="", categoria="", precio=0.0, order_id="", extra=""):
    """Registra un evento de la sesión actual en la base compartida."""
    ss = st.session_state
    now = datetime.now(TZ)
    ss.event_n += 1
    desde_inicio = round((now - ss.start_time).total_seconds(), 2)
    desde_previo = round((now - ss.last_event_time).total_seconds(), 2)
    ss.last_event_time = now
    with DB_LOCK:
        CONN.execute(
            """INSERT INTO eventos (timestamp, session_id, perfil_declarado, orden_evento,
               segundos_desde_inicio, segundos_desde_evento_anterior, tipo_evento, elemento,
               categoria, precio, items_en_carrito, order_id, detalle_extra)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (now.strftime("%Y-%m-%d %H:%M:%S"), ss.session_id, ss.persona, ss.event_n,
             desde_inicio, desde_previo, tipo, elemento, categoria, float(precio),
             len(ss.cart), order_id, extra),
        )
        CONN.commit()


# --- Estado inicial de cada estudiante ---
if "session_id" not in st.session_state:
    ss = st.session_state
    ss.session_id = str(uuid.uuid4())[:8]
    ss.start_time = datetime.now(TZ)
    ss.last_event_time = ss.start_time
    ss.event_n = 0
    ss.cart = []
    ss.persona = "Sin definir"
    ss.detalle_id = None
    ss.ultima_compra = None
    log_event("inicio_sesion")


# =====================================================================
# CALLBACKS (se ejecutan ANTES del rerun: el carrito siempre se ve actualizado)
# =====================================================================
def on_profile_change():
    p = st.session_state.select_perfil
    if p != "Selecciona..." and p != st.session_state.persona:
        st.session_state.persona = p
        log_event("seleccion_perfil", elemento=p)


def on_filter_change():
    cat = st.session_state.filtro_cat
    budget = st.session_state.filtro_precio
    log_event("filtro_aplicado", elemento=cat, extra=f"categoria={cat}|presupuesto_max={budget}")


def view_detail(pid):
    p = PROD_BY_ID[pid]
    st.session_state.detalle_id = pid
    log_event("ver_detalle", p["name"], p["cat"], p["price"])


def add_to_cart(pid):
    p = PROD_BY_ID[pid]
    st.session_state.cart.append(p)
    log_event("agregar_carrito", p["name"], p["cat"], p["price"])
    st.toast(f"Agregaste {p['name']}")


def remove_from_cart(idx):
    if 0 <= idx < len(st.session_state.cart):
        p = st.session_state.cart.pop(idx)
        log_event("quitar_carrito", p["name"], p["cat"], p["price"])


def clear_cart():
    if st.session_state.cart:
        total = sum(i["price"] for i in st.session_state.cart)
        log_event("vaciar_carrito", extra=f"items={len(st.session_state.cart)}|total={total}")
        st.session_state.cart = []


def checkout():
    ss = st.session_state
    if not ss.cart:
        return
    order_id = f"ORD-{uuid.uuid4().hex[:6].upper()}"
    n_items = len(ss.cart)
    total = sum(i["price"] for i in ss.cart)
    # Una fila por producto comprado (permite análisis de canasta / reglas de asociación)
    for it in ss.cart:
        log_event("compra_item", it["name"], it["cat"], it["price"], order_id=order_id)
    # Fila resumen del pedido (precio=0 para no duplicar ingresos; el total va en detalle_extra)
    log_event("compra_finalizada", order_id=order_id, extra=f"items={n_items}|total={total}")
    ss.cart = []
    ss.ultima_compra = order_id


# =====================================================================
# EXPORTACIÓN A EXCEL
# =====================================================================
DICCIONARIO = pd.DataFrame(
    [
        ("id", "Identificador autoincremental del evento"),
        ("timestamp", "Fecha y hora (Perú, America/Lima)"),
        ("session_id", "ID anónimo de la sesión (un estudiante = una sesión)"),
        ("perfil_declarado", "Perfil elegido por el usuario ('Sin definir' si aún no eligió)"),
        ("orden_evento", "Número secuencial del evento dentro de la sesión"),
        ("segundos_desde_inicio", "Segundos transcurridos desde que abrió la app"),
        ("segundos_desde_evento_anterior", "Segundos desde su evento previo (indica duda o rapidez)"),
        ("tipo_evento", "inicio_sesion, seleccion_perfil, filtro_aplicado, ver_detalle, agregar_carrito, "
                        "quitar_carrito, vaciar_carrito, compra_item, compra_finalizada"),
        ("elemento", "Producto, perfil o categoría involucrada"),
        ("categoria", "Categoría del producto"),
        ("precio", "Precio unitario USD. Ingresos reales = suma de precio en tipo_evento = compra_item"),
        ("items_en_carrito", "Cantidad de productos en el carrito al momento del evento"),
        ("order_id", "Identificador del pedido (solo en eventos de compra)"),
        ("detalle_extra", "Información adicional (filtros usados, totales)"),
    ],
    columns=["columna", "descripcion"],
)


def load_events():
    with DB_LOCK:
        return pd.read_sql_query("SELECT * FROM eventos ORDER BY id", CONN)


def session_summary(df):
    g = df.groupby("session_id")
    res = g.agg(
        perfil=("perfil_declarado", "last"),
        inicio=("timestamp", "min"),
        n_eventos=("tipo_evento", "size"),
        duracion_seg=("segundos_desde_inicio", "max"),
    )
    for name, tipo in [("n_filtros", "filtro_aplicado"), ("n_vistas", "ver_detalle"),
                       ("n_agregados", "agregar_carrito"), ("n_quitados", "quitar_carrito")]:
        res[name] = df[df.tipo_evento == tipo].groupby("session_id").size()
    items = df[df.tipo_evento == "compra_item"]
    res["n_compras"] = items.groupby("session_id")["order_id"].nunique()
    res["gasto_total_usd"] = items.groupby("session_id")["precio"].sum()
    res = res.fillna(0).reset_index()
    for c in ["n_filtros", "n_vistas", "n_agregados", "n_quitados", "n_compras"]:
        res[c] = res[c].astype(int)
    res["abandono_carrito"] = ((res.n_agregados > 0) & (res.n_compras == 0)).astype(int)
    return res


def build_excel(df):
    buffer = io.BytesIO()
    catalogo = pd.DataFrame(PRODUCTS).rename(
        columns={"id": "id", "name": "producto", "cat": "categoria", "price": "precio", "desc": "descripcion"})
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Eventos_Web")
        session_summary(df).to_excel(writer, index=False, sheet_name="Resumen_Sesiones")
        catalogo.to_excel(writer, index=False, sheet_name="Catalogo")
        DICCIONARIO.to_excel(writer, index=False, sheet_name="Diccionario")
        for ws in writer.sheets.values():
            ws.freeze_panes = "A2"
            for col in ws.columns:
                max_len = max(len(str(c.value or "")) for c in col) + 3
                ws.column_dimensions[col[0].column_letter].width = min(max_len, 50)
    return buffer.getvalue()


# =====================================================================
# BARRA LATERAL
# =====================================================================
with st.sidebar:
    st.header("👤 Tu Perfil de Compra")
    st.selectbox("¿Con qué perfil te identificas más?", PERFILES,
                 key="select_perfil", on_change=on_profile_change)

    st.divider()
    cart = st.session_state.cart
    st.subheader(f"🛍️ Tu Carrito ({len(cart)})")
    for i, item in enumerate(cart):
        c1, c2 = st.columns([4, 1])
        c1.write(f"- {item['name']} (${item['price']})")
        c2.button("❌", key=f"rm_{i}_{item['id']}", on_click=remove_from_cart, args=(i,),
                  help="Quitar del carrito")
    st.write(f"**Total: ${sum(i['price'] for i in cart)}**")

    if cart:
        st.button("✅ Finalizar Compra Simulada", type="primary", width="stretch", on_click=checkout)
        st.button("🗑️ Vaciar carrito", width="stretch", on_click=clear_cart)
    if st.session_state.ultima_compra:
        st.success(f"¡Compra registrada! Pedido {st.session_state.ultima_compra}")

    st.divider()
    # ---------------- PANEL EXCLUSIVO DEL PROFESOR ----------------
    with st.expander("🔐 Panel del Profesor (Data Export)"):
        pwd = st.text_input("Contraseña docente:", type="password")
        if pwd and hmac.compare_digest(pwd.encode(), get_teacher_password().encode()):
            df_logs = load_events()
            c1, c2 = st.columns(2)
            c1.metric("Eventos", len(df_logs))
            c2.metric("Sesiones", df_logs["session_id"].nunique() if len(df_logs) else 0)

            if len(df_logs):
                st.dataframe(df_logs.tail(10), width="stretch")
                stamp = datetime.now(TZ).strftime("%Y%m%d_%H%M")
                st.download_button(
                    "📥 Descargar Dataset en Excel (.xlsx)",
                    data=build_excel(df_logs),
                    file_name=f"dataset_datamining_{stamp}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )
                st.download_button(
                    "📄 Descargar CSV (respaldo)",
                    data=df_logs.to_csv(index=False).encode("utf-8-sig"),
                    file_name=f"dataset_datamining_{stamp}.csv",
                    mime="text/csv",
                    width="stretch",
                )
                st.divider()
                confirmar = st.checkbox("Confirmo que quiero borrar todos los datos")
                if st.button("⚠️ Reiniciar experimento", disabled=not confirmar, width="stretch"):
                    with DB_LOCK:
                        CONN.execute("DELETE FROM eventos")
                        CONN.commit()
                    st.rerun()
            else:
                st.info("Aún no hay interacciones registradas.")
        elif pwd:
            st.error("Contraseña incorrecta.")

# =====================================================================
# INTERFAZ PRINCIPAL
# =====================================================================
st.title("🛒 TechStore Interactive")
st.caption(
    f"ID de Sesión Anónimo: `{st.session_state.session_id}` | Explora, filtra y arma tu setup ideal. "
    "Tus clics se registran de forma anónima con fines académicos."
)

col_f1, col_f2 = st.columns([2, 1])
with col_f1:
    cat_selected = st.selectbox("Filtrar por Categoría:", CATEGORIAS, key="filtro_cat", on_change=on_filter_change)
with col_f2:
    max_price = st.slider("Presupuesto máximo ($):", 50, 1500, 1500, step=50,
                          key="filtro_precio", on_change=on_filter_change)

filtered_products = [
    p for p in PRODUCTS
    if (cat_selected == "Todas" or p["cat"] == cat_selected) and p["price"] <= max_price
]

if not filtered_products:
    st.warning("No hay productos con esos filtros. Prueba subir el presupuesto o cambiar la categoría.")

cols = st.columns(4)
for idx, prod in enumerate(filtered_products):
    with cols[idx % 4]:
        with st.container(border=True):
            st.subheader(prod["name"])
            st.caption(f"Categoría: {prod['cat']}")
            st.write(f"### ${prod['price']}")

            st.button("🔍 Ver detalles", key=f"view_{prod['id']}", width="stretch",
                      on_click=view_detail, args=(prod["id"],))
            if st.session_state.detalle_id == prod["id"]:
                st.info(prod["desc"])

            st.button("➕ Agregar", key=f"add_{prod['id']}", width="stretch",
                      on_click=add_to_cart, args=(prod["id"],))
