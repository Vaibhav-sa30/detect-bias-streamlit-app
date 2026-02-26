import streamlit as st
import pandas as pd
from aif360.datasets import StandardDataset
from aif360.metrics import BinaryLabelDatasetMetric

# --- Page Config ---
st.set_page_config(page_title="Bias Detection Demo", page_icon="⚖️", layout="centered")

st.title("⚖️ AI Bias Detection Demo")
st.markdown("""
This is a standalone demo of the Aicademia bias detection engine. Upload a dataset, specify the label and protected attribute, and discover hidden bias using [IBM AIF360](https://aif360.res.ibm.com/).
""")

# --- Core Bias Function ---
@st.cache_data
def check_bias(data, label, protected_attr, favorable_class, privileged_value):
    try:
        # 1. Work on a strict two-column copy
        if label not in data.columns or protected_attr not in data.columns:
            raise ValueError(f"Missing columns: {label} or {protected_attr}")
            
        df = data[[label, protected_attr]].copy()

        # 2. Drop NaN rows
        df = df.dropna()

        # 3. Cast label to numeric
        try:
            df[label] = pd.to_numeric(df[label])
            favorable_class_val = float(favorable_class)
        except (ValueError, TypeError):
            favorable_class_val = favorable_class

        # 4. Encode protected attribute as integer codes
        df[protected_attr] = df[protected_attr].astype(str)
        categories = df[protected_attr].astype('category')
        cat_codes = dict(enumerate(categories.cat.categories))
        df[protected_attr] = categories.cat.codes

        # Map user's string privileged_value to the generated integer code
        str_to_code = {v: k for k, v in cat_codes.items()}
        privileged_val_str = str(privileged_value)
        
        if privileged_val_str not in str_to_code:
            raise ValueError(f"Privileged value '{privileged_value}' not found in column '{protected_attr}'. Found: {list(str_to_code.keys())}")
            
        privileged_code = str_to_code[privileged_val_str]
        unprivileged_codes = [c for c in df[protected_attr].unique() if c != privileged_code]

        # 5. Force float types for AIF360
        df = df.astype(float)
        privileged_classes = [[float(privileged_code)]]

        # 6. Build AIF360 Dataset
        dataset = StandardDataset(
            df=df,
            label_name=label,
            favorable_classes=[favorable_class_val],
            protected_attribute_names=[protected_attr],
            privileged_classes=privileged_classes
        )

        # 7. Compute Metrics
        metric = BinaryLabelDatasetMetric(
            dataset,
            privileged_groups=[{protected_attr: float(privileged_code)}],
            unprivileged_groups=[{protected_attr: float(c)} for c in unprivileged_codes[:1]]
        )

        return {
            'mean_difference': round(metric.mean_difference(), 4),
            'disparate_impact': round(metric.disparate_impact(), 4),
            'rows_used': len(df)
        }
    except Exception as e:
        return {"error": str(e)}

# --- UI ---
st.divider()

uploaded_file = st.file_uploader("📂 Upload Dataset (CSV)", type=['csv'])

if uploaded_file is not None:
    df = pd.read_csv(uploaded_file)
    st.success(f"Loaded dataset with **{len(df):,}** rows and **{len(df.columns)}** columns.")
    
    with st.expander("👀 View Data Preview"):
        st.dataframe(df.head())

    st.subheader("⚙️ Configuration")
    col1, col2 = st.columns(2)
    with col1:
        label_col = st.selectbox("Label Column (Target)", df.columns, index=len(df.columns)-1)
        fav_class = st.text_input("Favorable Class Value (e.g. 0 or 1)", value="0")
    with col2:
        prot_col = st.selectbox("Protected Attribute (e.g. gender, race)", df.columns)
        
        # Auto-detect options if the selected protected column has few unique values
        unique_vals = [str(x) for x in df[prot_col].dropna().unique()]
        if len(unique_vals) <= 20:
            priv_val = st.selectbox("Privileged Group Value", unique_vals)
        else:
            priv_val = st.text_input("Privileged Group Value")

    if st.button("🚀 Run Bias Audit", type="primary"):
        with st.spinner("Calculating IBM AIF360 Metrics..."):
            results = check_bias(df, label_col, prot_col, fav_class, priv_val)
            
            if "error" in results:
                st.error(f"Error: {results['error']}")
            else:
                st.divider()
                st.subheader("📊 Audit Results")
                
                # Layout metrics
                r1, r2, r3 = st.columns(3)
                r1.metric("Rows Analysed", f"{results['rows_used']:,}", help="Rows with NaN in the label or protected attribute were dropped.")
                
                # Mean Difference logic
                md = results['mean_difference']
                md_color = "normal" if abs(md) <= 0.1 else "inverse"
                r2.metric("Mean Difference", md, delta="Ideal: 0.0", delta_color=md_color, help="Difference in favorable outcome rates between groups. Close to 0 is perfectly fair.")
                
                # Disparate Impact logic
                di = results['disparate_impact']
                di_color = "normal" if (0.8 <= di <= 1.25) else "inverse"
                r3.metric("Disparate Impact", di, delta="Ideal: 1.0", delta_color=di_color, help="Ratio of favorable outcome rates. The 80% rule defines < 0.8 as legally biased.")

                # Explainer box
                st.caption("---")
                if di < 0.8:
                    st.error(f"**🔴 Severe Bias Detected (Disparate Impact < 0.8):** The unprivileged group receives the favorable outcome at significantly lower rates than the privileged group ('{priv_val}').")
                elif di > 1.25:
                    st.warning(f"**🟡 Reverse Bias Detected (Disparate Impact > 1.25):** The unprivileged group explicitly receives *more* favorable outcomes than the privileged group.")
                else:
                    st.success("**🟢 Fair:** The dataset passes the standard 80% legal threshold for disparate impact.")
