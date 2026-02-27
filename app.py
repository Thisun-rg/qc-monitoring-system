# app.py
import bcrypt
import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt

from db import fetchall, execute
from qc_engine import sdi, westgard_flags, qc_status, rule_definitions, recommendations

st.set_page_config(page_title="QC Monitoring System", layout="wide")

# ---------- Session ----------
if "user" not in st.session_state:
    st.session_state.user = None


def login_ui():
    st.title("QC Monitoring System")
    st.subheader("Login")

    username = st.text_input("Username")
    password = st.text_input("Password", type="password")

    if st.button("Login"):
        rows = fetchall("SELECT * FROM users WHERE username=%s", (username,))
        if not rows:
            st.error("Invalid username or password.")
            return
        user = rows[0]
        if bcrypt.checkpw(password.encode(), user["password_hash"].encode()):
            st.session_state.user = {"id": user["id"], "username": user["username"], "role": user["role"]}
            st.success(f"Logged in as {user['role']}")
            st.rerun()
        else:
            st.error("Invalid username or password.")


def require_role(*roles):
    if st.session_state.user is None:
        st.stop()
    if st.session_state.user["role"] not in roles:
        st.error("Access denied.")
        st.stop()


def logout_button():
    if st.sidebar.button("Logout"):
        st.session_state.user = None
        st.rerun()


# ---------- If not logged in ----------
if st.session_state.user is None:
    login_ui()
    st.stop()

# ---------- Sidebar ----------
st.sidebar.write(f"User: **{st.session_state.user['username']}**")
st.sidebar.write(f"Role: **{st.session_state.user['role']}**")
logout_button()

pages = ["Dashboard", "Enter QC Values", "Analyze & Charts"]
if st.session_state.user["role"] == "QC_ADMIN":
    pages.insert(1, "Setup (Admin)")

page = st.sidebar.radio("Navigation", pages)


# ---------- Helpers ----------
def get_instruments():
    return fetchall("SELECT id, name FROM instruments ORDER BY name")


def get_analytes():
    return fetchall("SELECT id, name, unit FROM analytes ORDER BY name")


def get_latest_reference(instrument_id, analyte_id, level):
    q = """
    SELECT * FROM reference_values
    WHERE instrument_id=%s AND analyte_id=%s AND qc_level=%s
    ORDER BY effective_date DESC
    LIMIT 1
    """
    rows = fetchall(q, (instrument_id, analyte_id, level))
    return rows[0] if rows else None


def get_qc_results(instrument_id, analyte_id, level):
    q = """
    SELECT qc_date, value FROM qc_results
    WHERE instrument_id=%s AND analyte_id=%s AND qc_level=%s
    ORDER BY qc_date
    """
    return fetchall(q, (instrument_id, analyte_id, level))


# ---------- Dashboard ----------
if page == "Dashboard":
    st.title("Dashboard")

    instruments = get_instruments()
    analytes = get_analytes()

    c1, c2 = st.columns(2)
    with c1:
        st.metric("Configured instruments", len(instruments))
    with c2:
        st.metric("Configured analytes", len(analytes))

    st.info("Tip: Use 'Analyze & Charts' to view Levey–Jennings charts and Westgard rule evaluation.")


# ---------- Admin Setup ----------
elif page == "Setup (Admin)":
    require_role("QC_ADMIN")
    st.title("Admin Setup")

    tab1, tab2, tab3 = st.tabs(["Instruments", "Analytes", "Reference Values"])

    with tab1:
        st.subheader("Add instrument")
        name = st.text_input("Instrument name")
        manuf = st.text_input("Manufacturer (optional)")
        if st.button("Save instrument"):
            execute("INSERT INTO instruments(name, manufacturer) VALUES(%s,%s)", (name, manuf))
            st.success("Saved.")
            st.rerun()

    with tab2:
        st.subheader("Add analyte")
        an = st.text_input("Analyte name")
        unit = st.text_input("Unit (optional)")
        if st.button("Save analyte"):
            execute("INSERT INTO analytes(name, unit) VALUES(%s,%s)", (an, unit))
            st.success("Saved.")
            st.rerun()

    with tab3:
        st.subheader("Set reference values (Mean/SD)")
        instruments = get_instruments()
        analytes = get_analytes()

        inst = st.selectbox("Instrument", instruments, format_func=lambda x: x["name"])
        ana = st.selectbox("Analyte", analytes, format_func=lambda x: f"{x['name']} ({x['unit'] or ''})")

        level = st.selectbox("QC Level", [1, 2])
        mean = st.number_input("Reference Mean", format="%.4f")
        sd = st.number_input("Reference SD", min_value=0.0001, format="%.4f")
        eff = st.date_input("Effective date")

        if st.button("Save reference"):
            execute(
                """
                INSERT INTO reference_values(instrument_id, analyte_id, qc_level, mean_value, sd_value, effective_date, created_by)
                VALUES(%s,%s,%s,%s,%s,%s,%s)
                """,
                (inst["id"], ana["id"], level, mean, sd, eff, st.session_state.user["id"]),
            )
            st.success("Reference saved.")
            st.rerun()


# ---------- Enter QC Values ----------
elif page == "Enter QC Values":
    require_role("LAB_USER", "QC_ADMIN")
    st.title("Enter QC Values")

    instruments = get_instruments()
    analytes = get_analytes()

    inst = st.selectbox("Instrument", instruments, format_func=lambda x: x["name"])
    ana = st.selectbox("Analyte", analytes, format_func=lambda x: f"{x['name']} ({x['unit'] or ''})")
    level = st.selectbox("QC Level", [1, 2])
    qc_date = st.date_input("QC Date")
    value = st.number_input("QC Value", format="%.4f")

    ref = get_latest_reference(inst["id"], ana["id"], level)
    if not ref:
        st.warning("No reference values set for this analyte/instrument/level yet (Admin must add mean & SD).")
    else:
        z = sdi(float(value), float(ref["mean_value"]), float(ref["sd_value"]))
        st.write(f"SDI (z-score): **{z:.2f}**")

    if st.button("Save QC Result"):
        execute(
            """
            INSERT INTO qc_results(instrument_id, analyte_id, qc_level, qc_date, value, entered_by)
            VALUES(%s,%s,%s,%s,%s,%s)
            """,
            (inst["id"], ana["id"], level, qc_date, value, st.session_state.user["id"]),
        )
        st.success("Saved QC result (immutable record).")


# ---------- Analysis & Charts ----------
elif page == "Analyze & Charts":
    require_role("LAB_USER", "QC_ADMIN", "ENGINEER")
    st.title("Analysis & Charts")

    instruments = get_instruments()
    analytes = get_analytes()

    inst = st.selectbox("Instrument", instruments, format_func=lambda x: x["name"], key="an_inst")
    ana = st.selectbox("Analyte", analytes, format_func=lambda x: f"{x['name']} ({x['unit'] or ''})", key="an_ana")
    level = st.selectbox("QC Level", [1, 2], key="an_level")

    ref = get_latest_reference(inst["id"], ana["id"], level)
    if not ref:
        st.warning("No reference values found for this instrument/analyte/level. Ask Admin to add Mean & SD.")
        st.stop()

    mean = float(ref["mean_value"])
    sd = float(ref["sd_value"])

    rows = get_qc_results(inst["id"], ana["id"], level)
    if not rows:
        st.info("No QC results found yet. Please enter some values first.")
        st.stop()

    df = pd.DataFrame(rows)
    df["qc_date"] = pd.to_datetime(df["qc_date"])
    df["value"] = df["value"].astype(float)
    df["SDI"] = (df["value"] - mean) / sd

    values = df["value"].tolist()

    flags = westgard_flags(values, mean, sd)
    status = qc_status(flags)

    # --- Status card ---
    if status == "GREEN":
        st.success("🟢 QC Status: In-control")
    elif status == "YELLOW":
        st.warning("🟡 QC Status: Warning (Investigate)")
    else:
        st.error("🔴 QC Status: Out-of-control (Reject run)")

    # --- Rules + Recommendations ---
    c1, c2 = st.columns([1, 1])

    with c1:
        st.markdown("### Westgard Rules")
        defs = rule_definitions()

        active = []
        inactive = []
        for key, (short, severity, desc) in defs.items():
            (active if flags.get(key) else inactive).append((short, severity, desc))

        st.markdown("**Triggered**")
        if not active:
            st.info("None triggered ✅")
        else:
            for short, severity, desc in active:
                (st.error if severity == "Reject" else st.warning)(f"{'🔴' if severity=='Reject' else '🟡'} {short} — {desc}")

        with st.expander("Not Triggered"):
            for short, severity, desc in inactive:
                st.caption(f"⚪ {short}")

    with c2:
        st.markdown("### Recommendations")
        for r in recommendations(flags):
            if status == "RED":
                st.error("• " + r)
            elif status == "YELLOW":
                st.warning("• " + r)
            else:
                st.success("• " + r)

    # --- Levey–Jennings Chart ---
    st.markdown("### Levey–Jennings Chart")
    fig, ax = plt.subplots(figsize=(8, 4))  # width, height
    ax.plot(df["qc_date"], df["value"], marker="o", linewidth=1)

    # mean and SD lines
    ax.axhline(mean, linewidth=1)
    ax.axhline(mean + sd, linestyle="--", linewidth=1)
    ax.axhline(mean - sd, linestyle="--", linewidth=1)
    ax.axhline(mean + 2 * sd, linestyle="--", linewidth=1)
    ax.axhline(mean - 2 * sd, linestyle="--", linewidth=1)
    ax.axhline(mean + 3 * sd, linestyle=":", linewidth=1)
    ax.axhline(mean - 3 * sd, linestyle=":", linewidth=1)

    ax.set_xlabel("Date")
    ax.set_ylabel(f"Value ({ana['unit'] or ''})")
    fig.autofmt_xdate()
    st.pyplot(fig)

    st.markdown("### QC Records")
    st.dataframe(df[["qc_date", "value", "SDI"]].rename(columns={"qc_date": "date"}), use_container_width=True)