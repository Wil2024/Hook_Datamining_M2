import streamlit as st
import pandas as pd
import uuid
import io
from datetime import datetime

# --- CONFIGURACIÓN DE LA PÁGINA ---
st.set_page_config(page_title="TechStore - Lab Data Mining", page_icon="🛒", layout="wide")

# --- ALMACENAMIENTO GLOBAL EN MEMORIA (Compartido entre todos los estudiantes) ---
@st.cache_resource
def get_global_logs():
    return []

logs = get_global_logs()

# --- IDENTIFICADOR DE SESIÓN POR ESTUDIANTE ---
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())[:8]
    st.session_state.start_time = datetime.now()
    st.session_state.cart = []
    st.session_state.persona = "Sin definir"

# --- FUNCIÓN DE TRACKING SILENCIOSO ---
def log_event(event_type, item_name="", category="", price=0.0, extra_info=""):
    now = datetime.now()
    elapsed = round((now - st.session_state.start_time).total_seconds(), 2)
    logs.append({
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "session_id": st.session_state.session_id,
        "perfil_declarado": st.session_state.persona,
        "segundos_desde_inicio": elapsed,
        "tipo_evento": event_type,
        "elemento": item_name,
        "categoria": category,
        "precio": price,
        "detalle_extra": extra_info
    })

# --- CATÁLOGO DE PRODUCTOS (Con patrones ocultos para descubrir en clase) ---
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

# --- BARRA LATERAL: PERFIL DEL USUARIO + PANEL DEL PROFESOR ---
with st.sidebar:
    st.header("👤 Tu Perfil de Compra")
    perfil = st.selectbox(
        "¿Con qué perfil te identificas más?",
        ["Selecciona...", "Estudiante / Universitario", "Gamer / Entusiasta", "Trabajo Remoto / Oficina", "Diseñador / Creativo"],
        key="select_perfil"
    )
    if perfil != "Selecciona..." and perfil != st.session_state.persona:
        st.session_state.persona = perfil
        log_event("seleccion_perfil", item_name=perfil)

    st.divider()
    st.subheader(f"🛍️ Tu Carrito ({len(st.session_state.cart)})")
    total_cart = sum(item["price"] for item in st.session_state.cart)
    for item in st.session_state.cart:
        st.write(f"- {item['name']} (${item['price']})")
    st.write(f"**Total: ${total_cart}**")

    if st.session_state.cart:
        if st.button("✅ Finalizar Compra Simulada", type="primary", use_container_width=True):
            items_str = ", ".join([i["name"] for i in st.session_state.cart])
            log_event("compra_finalizada", item_name=items_str, price=total_cart, extra_info=f"Cantidad: {len(st.session_state.cart)}")
            st.success("¡Compra registrada en el experimento!")
            st.session_state.cart = []

    st.divider()
    # --- ZONA EXCLUSIVA PARA EL PROFESOR ---
    with st.expander("🔐 Panel del Profesor (Data Export)"):
        pwd = st.text_input("Contraseña docente:", type="password")
        if pwd == "datamining2026":  # <-- PUEDES CAMBIAR ESTA CONTRASEÑA
            st.metric("Eventos capturados en vivo", len(logs))
            if logs:
                df_logs = pd.DataFrame(logs)
                st.dataframe(df_logs.tail(5), use_container_width=True)
                
                # Generar archivo Excel en memoria con columnas autoajustadas
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                    df_logs.to_excel(writer, index=False, sheet_name="Eventos_Web")
                    worksheet = writer.sheets["Eventos_Web"]
                    for col in worksheet.columns:
                        max_len = max(len(str(cell.value or "")) for cell in col) + 3
                        worksheet.column_dimensions[col[0].column_letter].width = min(max_len, 45)
                
                st.download_button(
                    label="📥 Descargar Dataset en Excel (.xlsx)",
                    data=buffer.getvalue(),
                    file_name=f"dataset_datamining_{datetime.now().strftime('%H%M')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )
            else:
                st.info("Aún no hay interacciones registradas.")

# --- INTERFAZ PRINCIPAL DE LA TIENDA ---
st.title("🛒 TechStore Interactive")
st.caption(f"ID de Sesión Anónimo: `{st.session_state.session_id}` | Explora, filtra y arma tu setup ideal.")

# Filtros (Generan eventos de comportamiento)
col_f1, col_f2 = st.columns([2, 1])
with col_f1:
    categorias = ["Todas"] + sorted(list(set(p["cat"] for p in PRODUCTS)))
    cat_selected = st.selectbox("Filtrar por Categoría:", categorias)
with col_f2:
    max_price = st.slider("Presupuesto máximo ($):", 50, 1500, 1500, step=50)

# Registrar cambio de filtros
filtro_actual = f"{cat_selected}|{max_price}"
if "ultimo_filtro" not in st.session_state:
    st.session_state.ultimo_filtro = filtro_actual
elif st.session_state.ultimo_filtro != filtro_actual:
    st.session_state.ultimo_filtro = filtro_actual
    log_event("filtro_aplicado", item_name=cat_selected, price=max_price, extra_info=f"Max: ${max_price}")

# Mostrar productos filtrados
filtered_products = [
    p for p in PRODUCTS
    if (cat_selected == "Todas" or p["cat"] == cat_selected) and p["price"] <= max_price
]

cols = st.columns(4)
for idx, prod in enumerate(filtered_products):
    with cols[idx % 4]:
        with st.container(border=True):
            st.subheader(prod["name"])
            st.caption(f"Categoría: {prod['cat']}")
            st.write(f"### ${prod['price']}")
            
            # Botón 1: Ver detalles (mide interés sin compromiso)
            if st.button("🔍 Ver detalles", key=f"view_{prod['id']}", use_container_width=True):
                log_event("ver_detalle", item_name=prod["name"], category=prod["cat"], price=prod["price"])
                st.info(prod["desc"])
            
            # Botón 2: Agregar al carrito (mide intención fuerte)
            if st.button("➕ Agregar", key=f"add_{prod['id']}", use_container_width=True):
                st.session_state.cart.append(prod)
                log_event("agregar_carrito", item_name=prod["name"], category=prod["cat"], price=prod["price"])
                st.toast(f"Agregaste {prod['name']}")
                st.rerun()
 
