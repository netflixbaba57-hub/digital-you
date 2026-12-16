"""Download open WordNet data for offline dictionary (run on VM once):
   backend/.venv/bin/pip install nltk && backend/.venv/bin/python corpus/setup_dictionary.py
"""
import nltk
nltk.download("wordnet")
nltk.download("omw-1.4")
print("WordNet ready")
