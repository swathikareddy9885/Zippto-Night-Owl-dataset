import streamlit as st
import pandas as pd
import numpy as np
import io
import zipfile
import requests

ZIP_URL = "https://raw.githubusercontent.com/swathikareddy9885/Zippto-Night-Owl-dataset/main/1797833337810-zippto_night_owl_v1.1%20%281%29.zip"
@st.cache_data
def load_data():
    response = requests.get(ZIP_URL, timeout=120)
    response.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        csv_file = next(
            name for name in archive.namelist()
            if name.lower().endswith("orders.csv")
        )
        df = pd.read_csv(archive.open(csv_file))

    return df
