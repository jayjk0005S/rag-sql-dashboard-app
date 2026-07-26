import pandas as pd
import chromadb
import httpx

CHROMA_DIR = "../data/chroma"

# Load Excel
df = pd.read_csv(r"C:\Users\JayaKrishnaSomu\rag-sql-dashboard-app\data\updated_domains_0-500.multillm.xls")
texts = []

for _, row in df.iterrows():
    text = f"""
    Domain: {row['DomainName']}.
    Registrar: {row['Registrar']}.
    Registered on: {row['DateOfRegistration']}.
    Active for: {row['NoOfYears']} years.
    Expires on: {row['DateOfExpiry']}.
    """
    texts.append(text.strip())

client = chromadb.PersistentClient(path=CHROMA_DIR)
collection = client.get_or_create_collection("domains")

for i, text in enumerate(texts):
    response = httpx.post(
        "http://localhost:11434/api/embeddings",
        json={"model": "nomic-embed-text", "prompt": text}
    )

    embedding = response.json()["embedding"]

    collection.add(
        ids=[str(i)],
        documents=[text],
        embeddings=[embedding]
    )

print("✅ Chroma created")