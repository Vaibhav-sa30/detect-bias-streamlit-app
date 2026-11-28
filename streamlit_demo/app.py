import streamlit as st
import pandas as pd
from aif360.datasets import StandardDataset
from aif360.metrics import BinaryLabelDatasetMetric
from aif360.algorithms.preprocessing import Reweighing

# --- Page Config ---
st.set_page_config(page_title="Bias Detection Demo", page_icon="⚖️", layout="centered")

st.title("⚖️ AI Bias Detection Demo")
st.markdown("""
This is a standalone demo of the Aicademia bias detection engine. Upload a dataset, specify the label and protected attribute, and discover hidden bias using [IBM AIF360](https://aif360.res.ibm.com/).
""")

# --- Core Bias Function ---
def prepare_aif360_data(data, label, protected_attr, favorable_class, privileged_value):
    # 1. Work on a strict two-column copy + keeping index for weight mapping later if needed
    if label not in data.columns or protected_attr not in data.columns:
        raise ValueError(f"Missing columns: {label} or {protected_attr}")
        
    df = data.copy()

    # 2. Drop NaN rows from the whole dataset so it aligns
    df = df.dropna(subset=[label, protected_attr])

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

    # 5. Extract just the columns for AIF360, but keep the original df aligned
    aif_df = df[[label, protected_attr]].astype(float)
    privileged_classes = [[float(privileged_code)]]

    # 6. Build AIF360 Dataset
    dataset = StandardDataset(
        df=aif_df,
        label_name=label,
        favorable_classes=[favorable_class_val],
        protected_attribute_names=[protected_attr],
        privileged_classes=privileged_classes
    )

    privileged_groups = [{protected_attr: float(privileged_code)}]
    unprivileged_groups = [{protected_attr: float(c)} for c in unprivileged_codes[:1]]
    
    return dataset, privileged_groups, unprivileged_groups, df

def get_metrics(dataset, privileged_groups, unprivileged_groups):
    metric = BinaryLabelDatasetMetric(
        dataset,
        privileged_groups=privileged_groups,
        unprivileged_groups=unprivileged_groups
    )
    return {
        'mean_difference': round(metric.mean_difference(), 4),
        'disparate_impact': round(metric.disparate_impact(), 4),
    }

def check_bias(data, label, protected_attr, favorable_class, privileged_value):
    try:
        dataset, priv_groups, unpriv_groups, df_clean = prepare_aif360_data(data, label, protected_attr, favorable_class, privileged_value)
        metrics = get_metrics(dataset, priv_groups, unpriv_groups)
        metrics['rows_used'] = len(df_clean)
        return metrics
    except Exception as e:
        return {"error": str(e)}

def mitigate_bias(data, label, protected_attr, favorable_class, privileged_value):
    try:
        dataset, priv_groups, unpriv_groups, df_clean = prepare_aif360_data(data, label, protected_attr, favorable_class, privileged_value)
        
        # Apply Reweighing
        RW = Reweighing(unprivileged_groups=unpriv_groups, privileged_groups=priv_groups)
        dataset_transf = RW.fit_transform(dataset)
        
        metrics = get_metrics(dataset_transf, priv_groups, unpriv_groups)
        metrics['rows_used'] = len(df_clean)
        
        # Add weights to the original cleaned dataframe
        df_clean['Fairness_Weight'] = dataset_transf.instance_weights
        
        return metrics, df_clean
    except Exception as e:
        return {"error": str(e)}, None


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
        
        unique_vals = [str(x) for x in df[prot_col].dropna().unique()]
        if len(unique_vals) <= 20:
            priv_val = st.selectbox("Privileged Group Value", unique_vals)
        else:
            priv_val = st.text_input("Privileged Group Value")

    # Use session state to manage mitigation state
    if "audit_done" not in st.session_state:
        st.session_state.audit_done = False
    
    if st.button("🚀 Run Bias Audit", type="primary"):
        st.session_state.audit_done = True
        # Clear mitigation results if running a new audit
        st.session_state.mitigation_results = None
        st.session_state.audit_results = check_bias(df, label_col, prot_col, fav_class, priv_val)

    if st.session_state.audit_done:
        results = st.session_state.audit_results
        
        if "error" in results:
            st.error(f"Error: {results['error']}")
        else:
            st.divider()
            st.subheader("📊 Audit Results")
            
            # Layout metrics
            r1, r2, r3 = st.columns(3)
            r1.metric("Rows Analysed", f"{results['rows_used']:,}", help="Rows with NaN in the label or protected attribute were dropped.")
            
            md = results['mean_difference']
            md_color = "normal" if abs(md) <= 0.1 else "inverse"
            r2.metric("Mean Difference", md, delta="Ideal: 0.0", delta_color=md_color)
            
            di = results['disparate_impact']
            di_color = "normal" if (0.8 <= di <= 1.25) else "inverse"
            r3.metric("Disparate Impact", di, delta="Ideal: 1.0", delta_color=di_color)

            st.caption("---")
            if di < 0.8:
                st.error(f"**🔴 Severe Bias Detected (Disparate Impact < 0.8):** The unprivileged group receives the favorable outcome at significantly lower rates than the privileged group ('{priv_val}').")
            elif di > 1.25:
                st.warning(f"**🟡 Reverse Bias Detected (Disparate Impact > 1.25):** The unprivileged group explicitly receives *more* favorable outcomes than the privileged group.")
            else:
                st.success("**🟢 Fair:** The dataset passes the standard 80% legal threshold for disparate impact.")

            st.divider()
            st.subheader("🛠️ Mitigation")
            st.markdown("We can computationally remove this bias by assigning a statistical **Fairness Weight** to each row. This teaches a machine learning model to be fair without altering the original feature values.")
            
            if st.button("✨ Mitigate Bias with Reweighing"):
                with st.spinner("Applying Reweighing..."):
                    mitigated_metrics, mitigated_df = mitigate_bias(df, label_col, prot_col, fav_class, priv_val)
                    st.session_state.mitigation_results = mitigated_metrics
                    st.session_state.mitigated_df = mitigated_df
            
            # Show mitigation results if they exist in session state
            if st.session_state.get("mitigation_results") is not None:
                m_results = st.session_state.mitigation_results
                
                if "error" in m_results:
                     st.error(f"Error mitigating bias: {m_results['error']}")
                else:
                    st.success("✅ Mitigation successful! Compare the original vs. mitigated metrics below.")
                    
                    c1, c2 = st.columns(2)
                    with c1:
                         st.markdown("### Original Metrics")
                         st.metric("Disparate Impact", di)
                         st.metric("Mean Difference", md)
                    with c2:
                         st.markdown("### Mitigated Metrics")
                         st.metric("Disparate Impact", m_results['disparate_impact'])
                         st.metric("Mean Difference", m_results['mean_difference'])
                         
                    st.divider()
                    st.markdown("Download the transformed dataset. A new `Fairness_Weight` column has been appended. Use this weight column when training your scikit-learn or standard machine learning models `(e.g., model.fit(X, y, sample_weight=df['Fairness_Weight']))`.")
                    
                    csv = st.session_state.mitigated_df.to_csv(index=False).encode('utf-8')
                    st.download_button(
                        label="⬇️ Download Mitigated CSV",
                        data=csv,
                        file_name="mitigated_dataset.csv",
                        mime="text/csv",
                        type="primary"
                    )
