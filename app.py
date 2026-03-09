import streamlit as st
import pandas as pd
from sourcer import run_search

st.set_page_config(page_title="The Sourcerer", layout="wide")

st.title("🧙 The Sourcerer")
st.caption("High-end public-profile sourcing tool")

col1, col2 = st.columns(2)

with col1:
    job_titles = st.text_input(
        "Job Title(s) — comma separated",
        value="Data Scientist",
        placeholder="Data Scientist, Machine Learning Engineer",
    )
    primary_skills = st.text_input(
        "Primary Skills (comma separated)",
        value="Python, SQL",
        placeholder="Python, SQL, Machine Learning",
    )
    location = st.text_input(
        "Location",
        value="Denver",
        placeholder="Denver, CO",
    )
    max_results = st.number_input(
        "Max Results",
        min_value=1,
        max_value=25,
        value=10,
        step=1,
    )

with col2:
    secondary_skills = st.text_input(
        "Secondary Skills (comma separated)",
        value="PyTorch",
        placeholder="PyTorch, NLP, Spark",
    )
    target_companies = st.text_input(
        "Target Companies (comma separated)",
        value="",
        placeholder="Snowflake, Databricks",
    )
    exclude_companies = st.text_input(
        "Exclude Companies (comma separated)",
        value="",
        placeholder="Amazon, Meta",
    )

job_description = st.text_area(
    "Optional Job Description / Notes",
    value="",
    placeholder="Paste JD, notes, domain preferences, or candidate profile guidance here.",
    height=140,
)

if st.button("Run Search"):
    with st.spinner("Sourcing candidate profiles..."):
        results = run_search(
            job_titles=job_titles,
            primary_skills=primary_skills,
            secondary_skills=secondary_skills,
            location=location,
            target_companies=target_companies,
            exclude_companies=exclude_companies,
            job_description=job_description,
            max_results=max_results,
        )

    st.subheader("Candidate Results")

    if results:
        df = pd.DataFrame(results)
        st.dataframe(df, use_container_width=True)

        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download Results CSV",
            data=csv,
            file_name="candidate_results.csv",
            mime="text/csv",
        )
    else:
        st.error(
            "No candidate profiles found. Try simpler inputs like: Data Scientist / Python, SQL / Denver"
        )